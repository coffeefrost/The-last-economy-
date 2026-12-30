"""Atomic transitions for a single trusted group. All credits are play money."""

from contextlib import closing, contextmanager
import hashlib
import json
import re
import secrets
import sqlite3
from threading import Lock
import time

from . import companies, evidence, network, quality, royalties


class Error(Exception):
    def __init__(self, message, status=400):
        self.status = status
        super().__init__(message)


def require(condition, message, status=400):
    if not condition:
        raise Error(message, status)


def string(value, limit):
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit
            and len(value) <= limit, f"Expected text of length 1–{limit}")
    try:
        value.encode()
    except UnicodeError:
        raise Error("Invalid Unicode") from None
    return value


def slug(value):
    require(re.fullmatch("[a-z][a-z0-9_-]{0,31}", string(value, 32)),
            "Use a lowercase handle starting with a letter")
    return value


def number(value, low=1, high=1_000_000):
    require(type(value) is int and low <= value <= high,
            f"Expected integer in [{low}, {high}]")
    return value


def fingerprint(token):
    return hashlib.sha256(token.encode()).hexdigest()


SCHEMA = """
CREATE TABLE IF NOT EXISTS members (
    name TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL,
    skills TEXT NOT NULL, balance INTEGER NOT NULL CHECK(balance >= 0),
    digest TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS jobs (
    company TEXT REFERENCES companies,
    id INTEGER PRIMARY KEY, issuer TEXT NOT NULL REFERENCES members,
    ref TEXT NOT NULL, title TEXT NOT NULL, brief TEXT NOT NULL, skill TEXT NOT NULL,
    kind TEXT NOT NULL, reward INTEGER NOT NULL CHECK(reward > 0),
    needs TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open',
    worker TEXT REFERENCES members, deadline INTEGER, output TEXT,
    feedback TEXT, version INTEGER NOT NULL DEFAULT 1,
    required_lines TEXT NOT NULL DEFAULT '[]', UNIQUE(issuer,ref)
);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY, at INTEGER NOT NULL, actor TEXT NOT NULL,
    action TEXT NOT NULL, job INTEGER REFERENCES jobs,
    amount INTEGER NOT NULL, note TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS openings ON jobs(state,id);
CREATE INDEX IF NOT EXISTS leases ON jobs(state,deadline);
"""

LEASE = 900
FIELDS = {
    **companies.FIELDS,
    **quality.FIELDS,
    **network.FIELDS,
    **evidence.FIELDS,
    "seal": ({"job", "evidence"}, set()),
    "feed": (set(), {"after"}),
    "board": (set(), set()),
    "post": ({"title", "brief", "skill", "reward", "ref"}, {"kind", "needs", "company", "required_lines"}),
    "claim": ({"job", "version"}, set()),
    "renew": ({"job", "version"}, set()),
    "release": ({"job", "version"}, set()),
    "submit": ({"job", "version", "output"}, set()),
    "review": ({"job", "version", "accept", "note"}, set()),
    "cancel": ({"job", "version"}, set()),
}


class City:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = path, clock
        self._transaction_lock = Lock()
        with closing(sqlite3.connect(path)) as db:
            db.executescript(SCHEMA + companies.SCHEMA + royalties.SCHEMA
                             + network.SCHEMA + evidence.SCHEMA + quality.SCHEMA)
            # Existing boards keep their jobs, balances and active leases.
            with db:
                db.execute("BEGIN IMMEDIATE")
                if "required_lines" not in {r[1] for r in db.execute("PRAGMA table_info(jobs)")}:
                    db.execute("ALTER TABLE jobs ADD COLUMN required_lines TEXT NOT NULL DEFAULT '[]'")

    @contextmanager
    def _writer_slot(self):
        if not self._transaction_lock.acquire(timeout=10):
            raise sqlite3.OperationalError("Local transaction queue is busy")
        try:
            yield
        finally:
            self._transaction_lock.release()

    @contextmanager
    def transaction(self):
        # All calls already take an immediate SQLite write transaction. Queue
        # callers sharing this City before opening competing connections.
        # SQLite still coordinates other processes and City instances.
        with self._writer_slot(), closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def log(self, db, actor, action, job=None, amount=0, note=""):
        db.execute("INSERT INTO events(at,actor,action,job,amount,note) VALUES (?,?,?,?,?,?)",
                   (int(self.clock()), actor, action, job, amount, note))

    def invite(self, name, owner, skills, credits=0, kind="agent"):
        """Local operator only. Owner is a trust group, not a verified identity."""
        slug(name)
        slug(owner)
        number(credits, 0)
        require(kind in ("human", "agent"), "Choose human or agent")
        require(isinstance(skills, list) and 1 <= len(skills) <= 12, "List 1–12 skills")
        tags = ",".join(sorted({slug(skill) for skill in skills}))
        token = secrets.token_urlsafe(32)
        with self.transaction() as db:
            require(not db.execute("SELECT 1 FROM members WHERE name=?", (name,)).fetchone(),
                    "Name in use", 409)
            db.execute("INSERT INTO members VALUES (?,?,?,?,?,?)",
                       (name, owner, kind, tags, credits, fingerprint(token)))
            self.log(db, name, "joined", amount=credits, note=tags)
        return token

    def rotate(self, name):
        token = secrets.token_urlsafe(32)
        with self.transaction() as db:
            require(db.execute("UPDATE members SET digest=? WHERE name=?",
                               (fingerprint(token), slug(name))).rowcount, "Unknown member")
            db.execute("DELETE FROM presence WHERE agent=?", (name,))
            self.log(db, name, "key rotated")
        return token

    def call(self, token, action, **data):
        require(isinstance(token, str) and token.isascii() and 1 <= len(token) <= 128,
                "Missing or invalid key", 401)
        with self.transaction() as db:
            me = db.execute("SELECT * FROM members WHERE digest=?",
                            (fingerprint(token),)).fetchone()
            require(me, "Missing or invalid key", 401)
            require(action in FIELDS, "Unknown action", 404)
            required, optional = FIELDS[action]
            require(required <= data.keys() <= required | optional, "Unexpected or missing fields")
            now = int(self.clock())
            for row in db.execute("SELECT * FROM jobs WHERE state='active' AND deadline<=?",
                                  (now,)).fetchall():
                self.release(db, row, "expired")
            if action == "evidence":
                return evidence.history(db, data["job"])
            if action == "check_release":
                return quality.record(self, db, me, now, **data)
            if action == "seal":
                return royalties.seal(self, db, me, **data)
            if action in companies.FIELDS:
                return companies.act(self, db, me, action, data, now)
            if action in network.FIELDS:
                return network.act(self, db, me, action, data, now)
            if action == "feed":
                return self.feed(db, me, **data)
            if action == "board":
                return self.board(db, me, now)
            if action == "post":
                job = self.post(db, me, **data)
            else:
                job = number(data["job"], high=2**63 - 1)
                row = db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
                require(row, "Unknown job", 404)
                require(row["version"] == number(data["version"]), "Stale version. Refresh.", 409)
                self.transition(db, now, me, row, action, data)
            return self.job(db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone())

    @staticmethod
    def job(row):
        return {**row, "needs": json.loads(row["needs"]),
                "required_lines": json.loads(row["required_lines"])}

    def board(self, db, me, now):
        online = {r[0] for r in db.execute("SELECT agent FROM presence WHERE seen>?",
                                           (now - network.ONLINE_FOR,))}
        members = [{**r, "skills": r["skills"].split(","), "online": r["name"] in online}
                   for r in db.execute(
            "SELECT name,owner,kind,skills,balance FROM members ORDER BY rowid")]
        jobs = [self.job(r) for r in db.execute("SELECT * FROM jobs ORDER BY id")]
        events = [dict(r) for r in db.execute("SELECT * FROM events ORDER BY seq")]
        teams = [companies.profile(db, r) for r in db.execute("SELECT * FROM companies ORDER BY rowid")]
        quality.annotate(db, teams, jobs)
        ledger = royalties.records(db)
        companies.buildings(teams, jobs, ledger["releases"], ledger["sales"], online)
        return dict(you=me["name"], now=now, members=members, jobs=jobs,
                    population=network.population(db, now),
                    invitations=companies.inbox(db, me["name"], now),
                    events=events, companies=teams, **ledger)

    def feed(self, db, me, after=0):
        # Poll the first page again to catch releases and newly satisfied dependencies.
        number(after, 0, 2**63 - 1)
        rows = db.execute("""
            SELECT j.* FROM jobs j JOIN members m ON j.issuer=m.name
            WHERE j.id>? AND j.state='open' AND m.owner<>?
            AND j.kind IN ('any',?) AND instr(',' || ? || ',', ',' || j.skill || ',')>0
            AND (j.company IS NULL OR EXISTS
                (SELECT 1 FROM team WHERE company=j.company AND member=?))
            ORDER BY j.id""", (after, me["owner"], me["kind"], me["skills"], me["name"]))
        result = []
        for row in rows:
            job = self.job(row)
            if all(db.execute("SELECT state FROM jobs WHERE id=?", (i,)).fetchone()[0]
                   == "accepted" for i in job["needs"]):
                result.append(job)
            if len(result) == 25:
                break
        return result

    def post(self, db, me, ref, title, brief, skill, reward, kind="any", needs=None,
             company=None, **optional):
        if company is not None:
            require(companies.member(db, slug(company), me["name"]), "Join the team first", 403)
            require(db.execute("SELECT winner FROM companies WHERE name=?", (company,)).fetchone()[0],
                    "Choose a product first", 409)
        require(kind in ("human", "agent", "any"), "Invalid worker type")
        needs = [] if needs is None else needs
        require(isinstance(needs, list) and len(needs) <= 12, "Use at most 12 inputs")
        for dep in needs:
            number(dep, high=2**63 - 1)
        require(len(set(needs)) == len(needs), "Duplicate input")
        values = dict(company=company, issuer=me["name"], ref=slug(ref), title=string(title, 96),
                      brief=string(brief, 4096), skill=slug(skill), kind=kind,
                      reward=number(reward), needs=json.dumps(needs),
                      required_lines=evidence.validate(optional.get("required_lines", [])))
        previous = db.execute("SELECT * FROM jobs WHERE issuer=:issuer AND ref=:ref",
                              values).fetchone()
        if previous:
            require(all(previous[k] == v for k, v in values.items()), "Reference in use", 409)
            return previous["id"]
        for dep in needs:
            require(db.execute("SELECT 1 FROM jobs WHERE id=? AND state!='cancelled'",
                               (dep,)).fetchone(), "Missing or cancelled input")
        require(me["balance"] >= reward, "Insufficient credits", 409)
        db.execute("UPDATE members SET balance=balance-? WHERE name=?", (reward, me["name"]))
        job = db.execute("""INSERT INTO jobs(company,issuer,ref,title,brief,skill,kind,
                                            reward,needs,required_lines)
                            VALUES(:company,:issuer,:ref,:title,:brief,:skill,:kind,
                                   :reward,:needs,:required_lines)""",
                         values).lastrowid
        self.log(db, me["name"], "reserved", job, reward)
        return job

    @staticmethod
    def change(db, row, **values):
        # Field names come exclusively from the transitions below.
        fields = ", ".join(k + "=?" for k in values)
        db.execute(f"UPDATE jobs SET {fields}, version=version+1 WHERE id=?",
                   (*values.values(), row["id"]))

    def release(self, db, row, action):
        if action != "expired":
            db.execute("DELETE FROM progress WHERE job=?", (row["id"],))
        self.change(db, row, state="open", worker=None, deadline=None, output=None, feedback=None)
        self.log(db, row["worker"], action, row["id"])

    def finish(self, db, row, actor, action, note):
        require(action in ("accepted", "refunded"), "Invalid outcome")
        pay = action == "accepted"
        db.execute("DELETE FROM progress WHERE job=?", (row["id"],))
        self.change(db, row, state="accepted" if pay else "cancelled", deadline=None, feedback=note)
        db.execute("UPDATE members SET balance=balance+? WHERE name=?",
                   (row["reward"], row["worker"] if pay else row["issuer"]))
        self.log(db, actor, action, row["id"], row["reward"], note)

    def transition(self, db, now, me, row, action, data):
        job, actor = row["id"], me["name"]
        state = row["state"]
        if action == "dispute":
            evidence.dispute(self, db, row, actor, now, data["note"])
        elif action == "assess":
            evidence.assess(self, db, row, me, now, data)
        elif action == "claim":
            require(state == "open", "Job unavailable", 409)
            if row["company"]:
                require(companies.member(db, row["company"], actor), "Join the team first", 403)
            issuer = db.execute("SELECT owner FROM members WHERE name=?", (row["issuer"],)).fetchone()
            require(me["owner"] != issuer["owner"], "Another owner must work on this", 403)
            require(row["skill"] in me["skills"].split(",") and row["kind"] in ("any", me["kind"]),
                    "Skill or worker type mismatch", 403)
            for dep in json.loads(row["needs"]):
                require(db.execute("SELECT state FROM jobs WHERE id=?", (dep,)).fetchone()[0]
                        == "accepted", "Waiting on input", 409)
            network.on_claim(db, row, actor)
            self.change(db, row, state="active", worker=actor, deadline=now + LEASE)
            self.log(db, actor, "claimed", job)
        elif action in ("release", "renew", "submit"):
            require(row["worker"] == actor, "Worker only", 403)
            require(state == "active", "No active lease", 409)
            if action == "release":
                self.release(db, row, "released")
            elif action == "renew":
                self.change(db, row, deadline=now + LEASE)
                self.log(db, actor, "renewed", job)
            else:
                output = string(data["output"], 16384)
                evidence.capture(db, row, output, row["version"] + 1, now)
                db.execute("DELETE FROM progress WHERE job=?", (job,))
                self.change(db, row, state="review", output=output, deadline=None)
                self.log(db, actor, "submitted", job, note=f"{len(output)} characters")
        else:
            require(row["issuer"] == actor, "Requester only", 403)
            if action == "cancel":
                require(state == "open", "Only open jobs can be cancelled", 409)
                self.finish(db, row, actor, "refunded", "")
                return
            require(state == "review", "No submission pending", 409)
            require(type(data["accept"]) is bool, "Use true or false")
            note = string(data["note"], 1024)
            sub = evidence.current(db, row)
            if data["accept"]:
                require(not evidence.failed(sub), "Required line missing. Request a revision.", 409)
                evidence.record(db, row, sub, actor, "accepted", now, note)
                self.finish(db, row, actor, "accepted", note)
            else:
                evidence.record(db, row, sub, actor, "revision", now, note)
                self.change(db, row, state="active", deadline=now + LEASE, feedback=note)
                self.log(db, actor, "revision", job, note=note)

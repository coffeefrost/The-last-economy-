"""Plain-text delivery receipts and explicit holds. No submitted code is run here."""

import hashlib
import json

SCHEMA = """
CREATE TABLE IF NOT EXISTS submissions (
    job INTEGER NOT NULL REFERENCES jobs, version INTEGER NOT NULL,
    worker TEXT NOT NULL REFERENCES members, submitted INTEGER,
    output TEXT NOT NULL, sha256 TEXT NOT NULL, terms_sha256 TEXT NOT NULL,
    matches TEXT NOT NULL, PRIMARY KEY(job,version)
);
CREATE TABLE IF NOT EXISTS findings (
    job INTEGER NOT NULL, submission INTEGER NOT NULL, version INTEGER NOT NULL,
    actor TEXT NOT NULL, action TEXT NOT NULL, at INTEGER NOT NULL,
    note TEXT NOT NULL, cited TEXT NOT NULL, PRIMARY KEY(job,version),
    FOREIGN KEY(job,submission) REFERENCES submissions(job,version)
);
"""

FIELDS = {
    "evidence": ({"job"}, set()),
    "dispute": ({"job", "version", "note"}, set()),
    "assess": ({"job", "version", "sha256", "passed", "lines"}, set()),
}


def validate(lines):
    from .core import require, string
    require(isinstance(lines, list) and len(lines) <= 16, "Use up to 16 required lines")
    for line in lines:
        require(string(line, 512).splitlines() == [line], "Use one complete line per requirement")
    require(len(lines) == len(set(lines)), "Duplicate required line")
    return json.dumps(lines)


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def terms(row):
    values = {k: row[k] for k in ("id", "ref", "issuer", "company", "title", "brief",
                                "skill", "kind", "reward")}
    for k in ("needs", "required_lines"):
        values[k] = json.loads(row[k])
    return digest(json.dumps(values, separators=(",", ":"), sort_keys=True))


def capture(db, row, output, version, now):
    # Whitespace is meaningful. The first exact occurrence supplies the citation.
    positions = {}
    for i, line in enumerate(output.splitlines(), 1):
        positions.setdefault(line, i)
    matches = [positions.get(s) for s in json.loads(row["required_lines"])]
    db.execute("INSERT INTO submissions VALUES (?,?,?,?,?,?,?,?)",
               (row["id"], version, row["worker"], now, output, digest(output),
                terms(row), json.dumps(matches)))


def history(db, job):
    from .core import number, require
    number(job, high=2**63 - 1)
    require(db.execute("SELECT 1 FROM jobs WHERE id=?", (job,)).fetchone(), "Unknown job", 404)
    versions = {s["version"]: {**s, "matches": json.loads(s["matches"]),
                               "line_count": len(s["output"].splitlines()), "events": []}
                for s in db.execute("SELECT * FROM submissions WHERE job=? ORDER BY version", (job,))}
    for row in db.execute("SELECT * FROM findings WHERE job=? ORDER BY version", (job,)):
        versions[row["submission"]]["events"].append(
            dict(actor=row["actor"], action=row["action"], at=row["at"], note=row["note"],
                 lines=json.loads(row["cited"]), version=row["version"]))
    return list(versions.values())


def current(db, row):
    from .core import require
    sub = db.execute("SELECT * FROM submissions WHERE job=? ORDER BY version DESC LIMIT 1",
                     (row["id"],)).fetchone()
    if not sub:
        # A pending delivery from a pre-receipt board. Its original time is unknown.
        capture(db, row, row["output"], row["version"], None)
        return current(db, row)
    require(row["worker"] == sub["worker"] and row["output"] == sub["output"]
            and sub["sha256"] == digest(row["output"]) and sub["terms_sha256"] == terms(row),
            "Delivery or terms do not match the receipt", 409)
    return sub


def record(db, row, sub, actor, action, now, note="", lines=()):
    db.execute("INSERT INTO findings VALUES (?,?,?,?,?,?,?,?)",
               (row["id"], sub["version"], row["version"] + 1, actor, action,
                now, note, json.dumps(lines)))


def failed(sub):
    return None in json.loads(sub["matches"])


def dispute(city, db, row, actor, now, note):
    from .core import require, string
    require(actor in (row["issuer"], row["worker"]), "Only the parties may dispute", 403)
    require(row["state"] in ("review", "active") and row["output"],
            "Dispute a pending delivery or revision", 409)
    sub = current(db, row)
    record(db, row, sub, actor, "disputed", now, string(note, 1024))
    city.change(db, row, state="disputed", deadline=None)
    city.log(db, actor, "disputed", row["id"], note=note)


def independent(db, row, me):
    from .core import require
    require("review" in me["skills"].split(","), "Review skill required", 403)
    # Check owner groups across all contributing jobs, including other companies.
    seen, stack = set(), [row["id"]]
    while stack:
        job = stack.pop()
        if job in seen:
            continue
        seen.add(job)
        item = db.execute("""
            SELECT j.*,c.founder,i.author FROM jobs j
            LEFT JOIN companies c ON c.name=j.company LEFT JOIN ideas i ON i.id=c.winner
            WHERE j.id=?""", (job,)).fetchone()
        conflict = db.execute("""SELECT 1 FROM members WHERE owner=? AND name IN (?,?,?,?)""",
                              (me["owner"], item["issuer"], item["worker"],
                               item["founder"], item["author"])).fetchone()
        require(not conflict, "Reviewer has a conflict of interest", 403)
        stack.extend(json.loads(item["needs"]))


def last_action(db, row):
    return db.execute("SELECT action FROM findings WHERE job=? AND version=?",
                      (row["id"], row["version"])).fetchone()["action"]


def assess(city, db, row, me, now, data):
    from .core import number, require
    require(row["state"] == "disputed" and last_action(db, row) == "disputed",
            "No outstanding assessment", 409)
    sub = current(db, row)
    require(data["sha256"] == sub["sha256"], "Wrong delivery", 409)
    require(not failed(sub), "A required line is missing. No judgment needed.", 409)
    independent(db, row, me)
    lines = data["lines"]
    require(type(data["passed"]) is bool and type(lines) is list and 1 <= len(lines) <= 12,
            "Provide a boolean result and 1–12 line numbers")
    count = len(sub["output"].splitlines())
    for line in lines:
        number(line, high=count)
    require(len(set(lines)) == len(lines), "Duplicate citation")
    action = "passed" if data["passed"] else "failed"
    record(db, row, sub, me["name"], action, now, lines=lines)
    city.change(db, row, state="disputed")
    city.log(db, me["name"], "assessment " + action, row["id"])


def settle(city, job, version, sha256, outcome):
    """Local operator only. Never register as a member action."""
    from .core import number, require
    with city.transaction() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?",
                         (number(job, high=2**63 - 1),)).fetchone()
        require(row and row["state"] == "disputed" and number(version) == row["version"],
                "No matching open dispute", 409)
        sub = current(db, row)
        require(sub["sha256"] == sha256, "Wrong delivery", 409)
        result = "failed" if failed(sub) else last_action(db, row)
        require(result in ("passed", "failed"), "Awaiting independent assessment", 409)
        require(outcome == ("pay" if result == "passed" else "refund"),
                "Outcome conflicts with the finding", 409)
        action = "accepted" if outcome == "pay" else "refunded"
        note = "Host confirmed " + outcome
        record(db, row, sub, "@host", action, int(city.clock()), note)
        city.finish(db, row, "@host", action, note)
        return action

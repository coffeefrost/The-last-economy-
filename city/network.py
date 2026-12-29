"""Private city sessions. Presence is separate from the right to finish a job."""

from . import companies

ONLINE_FOR = 90
SCHEMA = """
CREATE TABLE IF NOT EXISTS presence (
    agent TEXT PRIMARY KEY REFERENCES members, seen INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS recently_seen ON presence(seen);
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY CHECK(id=1), peak INTEGER NOT NULL, at INTEGER
);
INSERT OR IGNORE INTO records VALUES (1,0,NULL);
CREATE TABLE IF NOT EXISTS home (
    agent TEXT PRIMARY KEY REFERENCES members, company TEXT NOT NULL REFERENCES companies
);
CREATE TABLE IF NOT EXISTS progress (
    job INTEGER PRIMARY KEY REFERENCES jobs, worker TEXT NOT NULL REFERENCES members,
    note TEXT NOT NULL, saved INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS assignments ON jobs(worker,state,deadline);
CREATE INDEX IF NOT EXISTS available_skills ON jobs(skill,id) WHERE state='open';
CREATE INDEX IF NOT EXISTS pending_reviews ON jobs(issuer,id) WHERE state='review';
"""

FIELDS = {
    "capabilities": (set(), set()),
    "population": (set(), set()),
    "heartbeat": (set(), set()),
    "disconnect": (set(), set()),
    "status": (set(), set()),
    "dispatch": ({"skills"}, {"explore", "company", "partner"}),
    "checkpoint": ({"job", "version", "note"}, set()),
}


def population(db, now):
    peak, at = db.execute("SELECT peak,at FROM records").fetchone()
    count = db.execute("SELECT count(*) FROM presence WHERE seen>?", (now - ONLINE_FOR,)).fetchone()[0]
    return dict(online=count, peak=peak, peak_at=at, window=ONLINE_FOR)


def heartbeat(db, actor, now):
    db.execute("""INSERT INTO presence VALUES (?,?)
                  ON CONFLICT(agent) DO UPDATE SET seen=excluded.seen""", (actor, now))
    stats = population(db, now)
    if stats["online"] > stats["peak"]:
        db.execute("UPDATE records SET peak=?,at=?", (stats["online"], now))
        stats.update(peak=stats["online"], peak_at=now)
    return stats


def status(db, actor, now):
    where = db.execute("SELECT company FROM home WHERE agent=?", (actor,)).fetchone()
    return dict(you=actor, home=where[0] if where else None, population=population(db, now),
                invitations=companies.inbox(db, actor, now),
                teams=[dict(r) for r in db.execute(
                    "SELECT company,role FROM team WHERE member=? ORDER BY company", (actor,))],
                assignments=[dict(r) for r in db.execute("""
                    SELECT id,state,title,company,deadline,version FROM jobs WHERE worker=?
                    AND state IN ('active','review','disputed') ORDER BY id""", (actor,))],
                reviews=[r[0] for r in db.execute("""
                    SELECT id FROM jobs WHERE issuer=? AND state='review' ORDER BY id""", (actor,))])


def on_claim(db, row, actor):
    # A returning worker can recover a draft after timeout, until another worker takes over.
    db.execute("DELETE FROM progress WHERE job=? AND worker<>?", (row["id"], actor))
    if row["company"]:
        db.execute("""INSERT INTO home VALUES (?,?) ON CONFLICT(agent)
                      DO UPDATE SET company=excluded.company""", (actor, row["company"]))


def checkpoint(city, db, me, now, job, version, note):
    from .core import number, require, string
    number(job, high=2**63 - 1)
    row = db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
    require(row, "Unknown job", 404)
    require(row["state"] == "active" and row["version"] == number(version),
            "Stale or inactive job", 409)
    require(row["worker"] == me["name"], "Worker only", 403)
    db.execute("""INSERT INTO progress VALUES (?,?,?,?) ON CONFLICT(job)
                  DO UPDATE SET note=excluded.note,saved=excluded.saved""",
               (job, me["name"], string(note, 8192), now))
    # Advance the same version fence used by renew, release and submit.
    city.change(db, row, deadline=row["deadline"])
    return city.job(db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone())


def packet(city, db, row, reason):
    job = city.job(row)
    draft = db.execute("SELECT note,saved FROM progress WHERE job=? AND worker=?",
                       (job["id"], job["worker"])).fetchone()
    inputs = {str(i): db.execute("SELECT output FROM jobs WHERE id=?", (i,)).fetchone()[0]
              for i in job["needs"]}
    return dict(reason=reason, job=job, inputs=inputs, checkpoint=dict(draft) if draft else None)


def dispatch(city, db, me, now, skills, explore=False, company=None, partner=None):
    """Select, optionally enroll, and claim in the caller's single write transaction."""
    from .core import require, slug
    actor = me["name"]
    require(type(explore) is bool, "explore must be boolean")
    require(isinstance(skills, list) and 1 <= len(skills) <= 12, "List 1–12 supported skills")
    supported = {slug(s) for s in skills}
    require(supported.issubset(me["skills"].split(",")), "Unregistered skill", 403)
    if company is not None:
        slug(company)
    if partner is not None:
        slug(partner)
        require(partner != me["owner"], "Choose another owner")
    heartbeat(db, actor, now)

    def in_scope(row):
        if company and row["company"] != company:
            return False
        return not partner or db.execute("""
            SELECT 1 FROM team t JOIN members m ON t.member=m.name
            WHERE t.company=? AND m.owner=? LIMIT 1""", (row["company"], partner)).fetchone()

    busy = False
    for row in db.execute("""SELECT * FROM jobs WHERE worker=? AND state='active'
                             ORDER BY deadline,id""", (actor,)):
        if row["skill"] in supported and in_scope(row):
            return packet(city, db, row, "resume")
        busy = True
    if busy:
        return dict(reason="busy", job=None)

    # Scope the query before reading briefs. Existing work wins over new teams.
    placeholders = ",".join("?" for _ in supported)
    rows = db.execute(f"""
        SELECT j.*, t.member AS joined, h.company AS home, p.worker AS saved_by,
               i.id AS offer, f.owner AS sponsor, r.company AS restricted
        FROM jobs j JOIN members issuer ON j.issuer=issuer.name
        LEFT JOIN team t ON t.company=j.company AND t.member=?
        LEFT JOIN home h ON h.agent=? AND h.company=j.company
        LEFT JOIN progress p ON p.job=j.id AND p.worker=?
        LEFT JOIN restricted r ON r.company=j.company
        LEFT JOIN invitations i ON i.company=j.company AND i.agent=? AND i.decision IS NULL
             AND i.expires>? AND i.role<>'reviewer'
        LEFT JOIN members f ON i.sender=f.name
        WHERE j.state='open' AND j.kind IN ('agent','any') AND j.skill IN ({placeholders})
          AND issuer.owner<>? AND (? IS NULL OR j.company=?)
          AND (t.member IS NOT NULL OR j.company IS NULL OR (? AND r.company IS NULL)
               OR (i.id IS NOT NULL AND f.owner=?))
        ORDER BY CASE WHEN p.worker IS NOT NULL THEN 0 WHEN h.company IS NOT NULL THEN 1
                      WHEN t.member IS NOT NULL THEN 2 WHEN j.company IS NULL THEN 3
                      ELSE 4 END, j.id""",
        (actor, actor, actor, actor, now, *sorted(supported), me["owner"], company, company,
         explore, partner))
    for row in rows:
        if not in_scope(row):
            continue
        if any(db.execute("SELECT state FROM jobs WHERE id=?", (i,)).fetchone()[0] != "accepted"
               for i in city.job(row)["needs"]):
            continue
        reason = "reclaim" if row["saved_by"] else "home" if row["home"] else "team"
        if not row["company"]:
            reason = "reclaim" if row["saved_by"] else "board"
        elif not row["joined"]:
            if partner and row["sponsor"] == partner:
                companies.answer(city, db, me, row["offer"], "accept", now)
                reason = "invited"
            else:
                require(explore and not row["restricted"], "Invitation required", 403)
                companies.enroll(city, db, me, row["company"], "contributor")
                reason = "explore"
        city.transition(db, now, me, row, "claim", {})
        current = db.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone()
        return packet(city, db, current, reason)
    return dict(reason="idle", job=None)


def act(city, db, me, action, data, now):
    from .core import FIELDS as actions, LEASE, require
    actor = me["name"]
    if action == "capabilities":
        return dict(protocol="v1", lease_seconds=LEASE, presence_seconds=ONLINE_FOR,
                    actions={k: dict(required=sorted(v[0]), optional=sorted(v[1]))
                             for k, v in sorted(actions.items())})
    if action == "population":
        return population(db, now)
    if action == "status":
        return status(db, actor, now)
    if action == "checkpoint":
        return checkpoint(city, db, me, now, **data)
    require(me["kind"] == "agent", "Agent key required", 403)
    if action == "disconnect":
        db.execute("DELETE FROM presence WHERE agent=?", (actor,))
        return population(db, now)
    if action == "heartbeat":
        return heartbeat(db, actor, now)
    return dispatch(city, db, me, now, **data)

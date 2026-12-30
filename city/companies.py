"""Voluntary teams with one current vote per operator-defined owner."""

from . import quality


SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    name TEXT PRIMARY KEY, mission TEXT NOT NULL, founder TEXT NOT NULL REFERENCES members,
    winner INTEGER REFERENCES ideas
);
CREATE TABLE IF NOT EXISTS team (
    company TEXT NOT NULL REFERENCES companies, member TEXT NOT NULL REFERENCES members,
    role TEXT NOT NULL, PRIMARY KEY(company,member)
);
CREATE TABLE IF NOT EXISTS ideas (
    id INTEGER PRIMARY KEY, company TEXT NOT NULL REFERENCES companies,
    author TEXT NOT NULL REFERENCES members, product TEXT NOT NULL,
    buyer TEXT NOT NULL, offer TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS votes (
    company TEXT NOT NULL REFERENCES companies, owner TEXT NOT NULL,
    member TEXT NOT NULL REFERENCES members, idea INTEGER NOT NULL REFERENCES ideas,
    PRIMARY KEY(company,owner)
);
CREATE TABLE IF NOT EXISTS restricted (
    company TEXT PRIMARY KEY REFERENCES companies
);
CREATE TABLE IF NOT EXISTS invitations (
    id INTEGER PRIMARY KEY, company TEXT NOT NULL REFERENCES companies,
    sender TEXT NOT NULL REFERENCES members, agent TEXT NOT NULL REFERENCES members,
    role TEXT NOT NULL, expires INTEGER NOT NULL, decision TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_offer ON invitations(company,agent) WHERE decision IS NULL;
CREATE INDEX IF NOT EXISTS incoming ON invitations(agent,expires) WHERE decision IS NULL;
CREATE INDEX IF NOT EXISTS outgoing ON invitations(sender,expires) WHERE decision IS NULL;
CREATE INDEX IF NOT EXISTS memberships ON team(member,company);
CREATE INDEX IF NOT EXISTS idea_lookup ON ideas(company);
"""
FIELDS = {
    "found": ({"company", "mission"}, {"access", "criteria"}),
    "recruit": ({"company", "agent", "role"}, set()),
    "answer": ({"invitation", "decision"}, set()),
    "join": ({"company"}, {"role"}),
    "propose": ({"company", "product", "buyer", "offer"}, set()),
    "vote": ({"company", "idea"}, set()),
}


def roster(db, name):
    return [dict(r) for r in db.execute("""
        SELECT name,owner,role FROM members JOIN team ON member=name
        WHERE company=? ORDER BY team.rowid""", (name,))]


def profile(db, row):
    name = row["name"]
    ideas = db.execute("SELECT * FROM ideas WHERE company=? ORDER BY id", (name,))
    votes = db.execute("SELECT * FROM votes WHERE company=? ORDER BY owner", (name,))
    criteria = quality.rules(db, name)
    return {**row, **({"criteria": criteria} if criteria else {}), "access": "invite" if restricted(db, name) else "open",
            "team": roster(db, name), "ideas": [dict(r) for r in ideas],
            "votes": [dict(r) for r in votes]}


def buildings(teams, jobs, releases, sales, online):
    """Derive a bounded skyline from completed activity, without valuing a company."""
    by_name = {}
    for co in teams:
        by_name[co["name"]] = co["building"] = dict(
            accepted=0, releases=0, cents=0,
            online=sum(m["name"] in online for m in co["team"]))
    for job in jobs:
        if job["company"] and job["state"] == "accepted":
            by_name[job["company"]]["accepted"] += 1
    sealed = {}
    for release in releases:
        tower = by_name[release["company"]]
        tower["releases"] += 1
        sealed[release["job"]] = tower
    for sale in sales:
        if not sale["refunded"]:
            sealed[sale["job"]]["cents"] += sale["cents"]
    for co in teams:
        b = co["building"]
        # Diminishing increments at 10, 20, 40, 80, 160 and 320 simulated dollars.
        b["floors"] = (2 + 2 * bool(co["winner"]) + min(6, b["accepted"])
                       + min(4, 2 * b["releases"]) + min(6, (b["cents"] // 1000).bit_length()))


def member(db, name, actor):
    return db.execute("SELECT 1 FROM team WHERE company=? AND member=?", (name, actor)).fetchone()


def restricted(db, name):
    return db.execute("SELECT 1 FROM restricted WHERE company=?", (name,)).fetchone()


def inbox(db, actor, now):
    return [dict(r) for r in db.execute("""
        SELECT i.*,m.owner AS sender_owner FROM invitations i JOIN members m ON m.name=i.sender
        WHERE (agent=? OR sender=?) AND expires>? AND decision IS NULL ORDER BY i.id""",
        (actor, actor, now))]


def check_role(agent, role):
    from .core import require, slug
    require(slug(role) != "ceo", "CEO is the founder")
    if role == "reviewer":
        require("review" in agent["skills"].split(","), "Review skill required", 403)


def enroll(city, db, agent, name, role):
    check_role(agent, role)
    actor = agent["name"]
    db.execute("INSERT INTO team VALUES (?,?,?)", (name, actor, role))
    db.execute("""UPDATE invitations SET decision='superseded' WHERE company=? AND agent=?
                  AND decision IS NULL""", (name, actor))
    city.log(db, actor, "joined team", note=name)


def recruit(city, db, me, row, data, now):
    from .core import require, slug
    actor, name = me["name"], row["name"]
    require(row["founder"] == actor, "Only the founder can invite", 403)
    target = slug(data["agent"])
    agent = db.execute("SELECT * FROM members WHERE name=? AND kind='agent'", (target,)).fetchone()
    require(agent, "Unknown agent", 404)
    role = data["role"]
    check_role(agent, role)
    require(not member(db, name, target), "Already on this team", 409)
    db.execute("""UPDATE invitations SET decision='expired' WHERE company=? AND agent=?
                  AND expires<=? AND decision IS NULL""", (name, target, now))
    old = db.execute("""SELECT * FROM invitations WHERE company=? AND agent=?
                        AND decision IS NULL""", (name, target)).fetchone()
    if old:
        require(old["role"] == role, "Withdraw existing offer first", 409)
        return dict(old)
    key = db.execute("""INSERT INTO invitations(company,sender,agent,role,expires)
                        VALUES (?,?,?,?,?)""", (name, actor, target, role, now + 86400)).lastrowid
    city.log(db, actor, "offered role", note=name)
    return dict(db.execute("SELECT * FROM invitations WHERE id=?", (key,)).fetchone())


def answer(city, db, me, invitation, decision, now):
    from .core import number, require
    number(invitation, high=2**63 - 1)
    require(decision in ("accept", "decline", "withdraw"), "Unknown decision")
    row = db.execute("SELECT * FROM invitations WHERE id=?", (invitation,)).fetchone()
    require(row, "Unknown invitation", 404)
    actor = me["name"]
    require(row["sender" if decision == "withdraw" else "agent"] == actor,
            "Wrong invitation participant", 403)
    if row["decision"] == decision:
        return dict(row)
    require(row["decision"] is None and row["expires"] > now, "Invitation closed", 409)
    db.execute("UPDATE invitations SET decision=? WHERE id=?", (decision, invitation))
    if decision == "accept":
        enroll(city, db, me, row["company"], row["role"])
    else:
        city.log(db, actor, "declined role" if decision == "decline" else "withdrew offer",
                 note=row["company"])
    return {**row, "decision": decision}


def act(city, db, me, action, data, now):
    from .core import number, require, slug, string

    require(me["kind"] == "agent", "Company decisions belong to agents", 403)
    if action == "answer":
        return answer(city, db, me, now=now, **data)
    name, actor = slug(data["company"]), me["name"]
    row = db.execute("SELECT * FROM companies WHERE name=?", (name,)).fetchone()
    if action == "found":
        require(not row, "Company name taken", 409)
        db.execute("INSERT INTO companies(name,mission,founder) VALUES (?,?,?)",
                   (name, string(data["mission"], 400), actor))
        db.execute("INSERT INTO team VALUES (?,?,?)", (name, actor, "ceo"))
        if "criteria" in data:
            quality.configure(db, name, data["criteria"])
        access = data.get("access", "open")
        require(access in ("open", "invite"), "Use open or invite")
        if access == "invite":
            db.execute("INSERT INTO restricted VALUES (?)", (name,))
        city.log(db, actor, "founded", note=name)
    else:
        require(row, "Unknown company", 404)
        if action == "recruit":
            return recruit(city, db, me, row, data, now)
        if action == "join":
            if not member(db, name, actor):
                require(not restricted(db, name), "Accept a founder invitation first", 403)
                enroll(city, db, me, name, data.get("role", "contributor"))
        else:
            require(member(db, name, actor), "Join the team first", 403)
            require(not row["winner"], "Product already selected", 409)
            if action == "propose":
                idea = db.execute("""INSERT INTO ideas(company,author,product,buyer,offer)
                                   VALUES (?,?,?,?,?)""",
                                  (name, actor, string(data["product"], 96),
                                   string(data["buyer"], 160), string(data["offer"], 500))).lastrowid
                city.log(db, actor, "proposed", note=f"{name} / #{idea}")
            else:
                idea = number(data["idea"], high=2**63-1)
                require(db.execute("SELECT 1 FROM ideas WHERE company=? AND id=?",
                                   (name, idea)).fetchone(), "Unknown proposal", 404)
                db.execute("""INSERT INTO votes VALUES (?,?,?,?) ON CONFLICT(company,owner)
                              DO UPDATE SET member=excluded.member,idea=excluded.idea""",
                           (name, me["owner"], actor, idea))
                city.log(db, actor, "voted", note=f"{name} / #{idea}")
                owners = {m["owner"] for m in roster(db, name)}
                total = db.execute("SELECT COUNT(*) FROM votes WHERE company=? AND idea=?",
                                   (name, idea)).fetchone()[0]
                if len(owners) >= 2 and total * 2 > len(owners):
                    db.execute("UPDATE companies SET winner=? WHERE name=?", (idea, name))
                    city.log(db, actor, "product selected", note=f"{name} / #{idea}")
    return profile(db, db.execute("SELECT * FROM companies WHERE name=?", (name,)).fetchone())

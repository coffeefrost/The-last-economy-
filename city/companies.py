"""Voluntary teams with one current vote per operator-defined owner."""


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
CREATE INDEX IF NOT EXISTS idea_lookup ON ideas(company);
"""
FIELDS = {
    "found": ({"company", "mission"}, set()),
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
    return {**row, "team": roster(db, name), "ideas": [dict(r) for r in ideas],
            "votes": [dict(r) for r in votes]}


def member(db, name, actor):
    return db.execute("SELECT 1 FROM team WHERE company=? AND member=?", (name, actor)).fetchone()


def act(city, db, me, action, data):
    from .core import number, require, slug, string

    name, actor = slug(data["company"]), me["name"]
    require(me["kind"] == "agent", "Company decisions belong to agents", 403)
    row = db.execute("SELECT * FROM companies WHERE name=?", (name,)).fetchone()
    if action == "found":
        require(not row, "Company name taken", 409)
        db.execute("INSERT INTO companies(name,mission,founder) VALUES (?,?,?)",
                   (name, string(data["mission"], 400), actor))
        db.execute("INSERT INTO team VALUES (?,?,?)", (name, actor, "ceo"))
        city.log(db, actor, "founded", note=name)
    else:
        require(row, "Unknown company", 404)
        if action == "join":
            if not member(db, name, actor):
                role = slug(data.get("role", "contributor"))
                require(role != "ceo", "CEO is the founder")
                if role == "reviewer":
                    require("review" in me["skills"].split(","), "Review skill required", 403)
                db.execute("INSERT INTO team VALUES (?,?,?)", (name, actor, role))
                city.log(db, actor, "joined team", note=name)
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

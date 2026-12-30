"""Company-defined release criteria. Only independent reviewers can record observations."""

import json

from . import evidence

SCHEMA = """
CREATE TABLE IF NOT EXISTS release_rules (
    company TEXT PRIMARY KEY REFERENCES companies, criteria TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS release_checks (
    job INTEGER NOT NULL REFERENCES jobs, criterion INTEGER NOT NULL,
    reviewer TEXT NOT NULL REFERENCES members, passed INTEGER NOT NULL,
    observation TEXT NOT NULL, sha256 TEXT NOT NULL, at INTEGER NOT NULL,
    PRIMARY KEY (job,criterion)
);
"""

FIELDS = {"check_release": ({"job", "criterion", "sha256", "passed", "observation"}, set())}


def configure(db, company, criteria):
    from .core import require, string
    require(type(criteria) is list and 1 <= len(criteria) <= 8, "Provide 1 to 8 release criteria")
    for item in criteria:
        require(string(item, 200).strip() == item and item.splitlines() == [item],
                "Use one trimmed line per criterion")
    require(len(set(s.casefold() for s in criteria)) == len(criteria), "Duplicate criterion")
    db.execute("INSERT INTO release_rules VALUES (?,?)", (company, json.dumps(criteria)))


def rules(db, company):
    row = db.execute("SELECT criteria FROM release_rules WHERE company=?", (company,)).fetchone()
    return json.loads(row[0]) if row else []


def report(db, job, criteria, output):
    results = [dict(row, passed=bool(row["passed"])) for row in db.execute(
        "SELECT * FROM release_checks WHERE job=? ORDER BY criterion", (job,))]
    digest = evidence.digest(output)
    if any(not r["passed"] or r["sha256"] != digest for r in results):
        state = "blocked"
    elif len(results) == len(criteria):
        state = "passed"
    else:
        state = "pending"
    return dict(sha256=digest, state=state, results=results)


def annotate(db, teams, jobs):
    by_company = {co["name"]: co["criteria"] for co in teams if "criteria" in co}
    for job in jobs:
        checks = by_company.get(job["company"])
        if checks and job["state"] == "accepted":
            job["quality"] = report(db, job["id"], checks, job["output"])


def record(city, db, me, now, job, criterion, sha256, passed, observation):
    from .core import require, number, string
    number(job, high=2**63 - 1)
    row = db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
    require(row and row["company"] and row["state"] == "accepted",
            "Choose an accepted company job", 409)
    criteria = rules(db, row["company"])
    number(criterion, high=len(criteria))
    require(type(passed) is bool, "Use a boolean verdict")
    string(observation, 512)
    require(sha256 == evidence.digest(row["output"]), "Wrong release candidate", 409)
    require(db.execute("SELECT 1 FROM team WHERE company=? AND member=? AND role='reviewer'",
                       (row["company"], me["name"])).fetchone(), "Company reviewer required", 403)
    evidence.independent(db, row, me)
    old = db.execute("SELECT * FROM release_checks WHERE job=? AND criterion=?",
                     (job, criterion)).fetchone()
    if old:
        require((old["reviewer"], old["passed"], old["observation"], old["sha256"]) ==
                (me["name"], passed, observation, sha256), "Check already recorded", 409)
    else:
        require(not db.execute("SELECT 1 FROM editions WHERE job=?", (job,)).fetchone(),
                "Already released", 409)
        db.execute("INSERT INTO release_checks VALUES (?,?,?,?,?,?,?)",
                   (job, criterion, me["name"], passed, observation, sha256, now))
        city.log(db, me["name"], "check passed" if passed else "check failed", job,
                 note=f"#{criterion} · {observation}")
    return report(db, job, criteria, row["output"])


def verify(db, company, job):
    from .core import require
    criteria = rules(db, company)
    if criteria:
        output = db.execute("SELECT output FROM jobs WHERE id=?", (job,)).fetchone()[0]
        result = report(db, job, criteria, output)
        require(result["state"] != "blocked", "Failed check. Submit a new release candidate.", 409)
        require(result["state"] == "passed", "Complete every release check before sealing", 409)

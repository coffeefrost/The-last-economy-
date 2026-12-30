"""Simulation only. No currency, banking, or payment provider credentials."""

import json

from . import quality

SCHEMA = """
CREATE TABLE IF NOT EXISTS editions (
    job INTEGER PRIMARY KEY REFERENCES jobs, company TEXT NOT NULL REFERENCES companies,
    reviewer TEXT NOT NULL REFERENCES members, evidence TEXT NOT NULL,
    contributions TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    ref TEXT PRIMARY KEY, job INTEGER NOT NULL REFERENCES editions,
    cents INTEGER NOT NULL CHECK(cents>0), shares TEXT NOT NULL, refunded INTEGER DEFAULT 0
);
"""


def attribution(contributions):
    """Start from the sealed release, never from a later roster or a fresh graph walk."""
    owners = {}
    for item in contributions:
        owner = owners.setdefault(item["owner"], dict(weight=0, jobs=[], cents=0))
        owner["weight"] += item["weight"]
        owner["jobs"].append(item["job"])
    for owner in owners.values():
        owner["jobs"].sort()
    return dict(total_weight=sum(o["weight"] for o in owners.values()), owners=owners,
                net_cents=0, sales=0)


def records(db):
    releases = [{**r, "contributions": json.loads(r["contributions"])}
                for r in db.execute("SELECT * FROM editions ORDER BY job")]
    sales = [{**r, "shares": json.loads(r["shares"])}
             for r in db.execute("SELECT * FROM receipts ORDER BY rowid")]
    by_job = {}
    for release in releases:
        summary = attribution(release["contributions"])
        release["attribution"] = by_job[release["job"]] = summary
    # Preserve the rounding on each original sale, including zero-cent shares.
    for sale in sales:
        if sale["refunded"]:
            continue
        summary = by_job[sale["job"]]
        summary["net_cents"] += sale["cents"]
        summary["sales"] += 1
        for name, cents in sale["shares"].items():
            summary["owners"][name]["cents"] += cents
    return dict(releases=releases, sales=sales)


def seal(city, db, me, job, evidence):
    """A reviewer approves the final artifact and each transitive input, once."""
    from .core import number, require, string

    number(job, high=2**63-1)
    string(evidence, 1024)
    root = db.execute("SELECT company FROM jobs WHERE id=?", (job,)).fetchone()
    require(root and root["company"], "Select a company job")
    co = root["company"]
    require(db.execute("SELECT 1 FROM team WHERE member=? AND company=? AND role='reviewer'",
                       (me["name"], co)).fetchone(), "Independent reviewer required", 403)
    require(not db.execute("SELECT 1 FROM editions WHERE job=?", (job,)).fetchone(),
            "Already released", 409)
    principals = set(db.execute("""SELECT founder, author FROM companies
                                   JOIN ideas ON winner=id WHERE name=?""", (co,)).fetchone())
    pending, seen, work = [job], set(), []
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        j = db.execute("""SELECT j.*,m.owner FROM jobs j JOIN members m ON j.worker=m.name
                          WHERE id=?""", (current,)).fetchone()
        require(j and j["state"] == "accepted" and j["company"] == co,
                "Every input must be accepted work from this company")
        principals.update([j["worker"], j["issuer"]])
        work.append(dict(job=current, member=j["worker"], owner=j["owner"], weight=j["reward"]))
        pending.extend(json.loads(j["needs"]))
    for person in principals:
        owner = db.execute("SELECT owner FROM members WHERE name=?", (person,)).fetchone()[0]
        require(owner != me["owner"], "Reviewer has a conflict of interest", 403)
    quality.verify(db, co, job)
    db.execute("INSERT INTO editions VALUES (?,?,?,?,?)",
               (job, co, me["name"], evidence, json.dumps(work)))
    city.log(db, me["name"], "sealed", job, note=evidence)
    return dict(job=job, company=co, reviewer=me["name"], evidence=evidence, contributions=work)


def split(cents, contributions):
    """Aggregate first, then allocate the last cents by largest fractional remainder."""
    weights = {}
    for item in contributions:
        owner = item["owner"]
        weights[owner] = weights.get(owner, 0) + item["weight"]
    total = sum(weights.values())
    shares = {name: cents * w // total for name, w in weights.items()}
    order = sorted(weights, key=lambda name: (-(cents * weights[name] % total), name))
    for name in order[:cents - sum(shares.values())]:
        shares[name] += 1
    return shares


def simulate(city, ref, job=None, cents=None, refund=False):
    """Operator-only simulated net receipts. Full refunds reverse the frozen split."""
    from .core import require, number, slug

    slug(ref)
    with city.transaction() as db:
        old = db.execute("SELECT * FROM receipts WHERE ref=?", (ref,)).fetchone()
        if refund:
            require(old, "Receipt missing")
            if not old["refunded"]:
                db.execute("UPDATE receipts SET refunded=1 WHERE ref=?", (ref,))
                city.log(db, "simulation", "refunded sale", old["job"], note=ref)
            return {k: -v for k, v in json.loads(old["shares"]).items()}
        number(job, high=2**63-1)
        number(cents, high=10**9)
        if old:
            require((old["job"], old["cents"]) == (job, cents), "Receipt mismatch", 409)
            require(not old["refunded"], "Receipt reversed", 409)
            return json.loads(old["shares"])
        edition = db.execute("SELECT * FROM editions WHERE job=?", (job,)).fetchone()
        require(edition, "Independent release review required", 409)
        result = split(cents, json.loads(edition["contributions"]))
        db.execute("INSERT INTO receipts(ref,job,cents,shares) VALUES (?,?,?,?)",
                   (ref, job, cents, json.dumps(result, sort_keys=True)))
        city.log(db, "simulation", "simulated sale", job, note=ref)
        return result

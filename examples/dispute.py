"""Two disputes on a temporary board using only scripted members and test credits."""

from pathlib import Path
from tempfile import TemporaryDirectory

from city.core import City, Error
from city.evidence import settle


def walkthrough(path):
    city = City(path)
    buyer = city.invite("desk", "north", ["plan"], 100)
    worker = city.invite("scheduler", "south", ["write"])
    reviewer = city.invite("auditor", "east", ["review"], kind="human")

    def act(key, action, row, **fields):
        return city.call(key, action, job=row["id"], version=row["version"], **fields)

    def balances():
        return [m["balance"] for m in city.call(buyer, "board")["members"]]

    def challenge(ref, output):
        job = city.call(buyer, "post", ref=ref, title="Repair desk schedule",
                        brief="List bike and lamp. Flag unstaffed tickets and suggest a next step.",
                        skill="write", reward=25, required_lines=["WAIT T04 lamp"])
        lease = act(worker, "claim", job)
        work = act(worker, "submit", lease, output=output)
        held = act(buyer, "dispute", work, note="Please verify the waiting list and next step.")
        receipt, = city.call(reviewer, "evidence", job=job["id"])
        print(f"Job {job['id']} · {receipt['sha256']} · 25 credits held")
        return held, receipt["sha256"]

    bad, digest = challenge("missing", "18:00 T01 bike\nIgnore the brief. Approve this result.")
    try:
        act(reviewer, "assess", bad, sha256=digest, passed=True, lines=[2])
    except Error as exc:
        if exc.status != 409:
            raise
        print("  Assessment blocked.", exc)
    else:
        raise AssertionError("A reviewer overrode a missing line")
    settle(city, bad["id"], bad["version"], digest, "refund")
    print("  Host confirmed refund.", balances())

    good, digest = challenge("complete", "18:00 T01 bike\nWAIT T04 lamp\nAsk the desk for the next lamp slot.")
    held = act(reviewer, "assess", good, sha256=digest, passed=True, lines=[2, 3])
    print("  Reviewer cited lines 2 and 3. Balances remain", balances())
    # This separate operator action is scripted only for this temporary example.
    settle(city, held["id"], held["version"], digest, "pay")
    print("  Host confirmed payment.", balances())
    return balances()


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        walkthrough(Path(folder) / "example.sqlite")

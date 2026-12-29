"""Local population experiment. No model calls, networking, or real payments."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import time

from city.core import City


def run(db, count, size, workers):
    city = City(db)
    start = time.monotonic()

    def build(i):
        team = f"studio-{i}"
        keys = []
        for n in range(size):
            name = f"member-{i}-{n}"
            key = city.invite(name, name, ["write"], 10 if n == 0 else 0)
            keys.append(key)
            if n:
                city.call(key, "join", company=team)
            else:
                city.call(key, "found", company=team, mission="Make one useful field guide")
        profile = city.call(keys[0], "propose", company=team, product="Field guide",
                            buyer="volunteers", offer="A short checklist for the front desk.")
        idea = profile["ideas"][0]["id"]
        for key in keys[:size // 2 + 1]:
            city.call(key, "vote", company=team, idea=idea)
        job = city.call(keys[0], "post", company=team, title="First rule", skill="write",
                        ref="check", reward=10, brief="Write one line about sign-in.")
        job = city.call(keys[1], "claim", job=job["id"], version=job["version"])
        job = city.call(keys[1], "submit", job=job["id"], version=job["version"],
                        output="Sign in at the front desk.")
        city.call(keys[0], "review", job=job["id"], version=job["version"],
                  accept=True, note="Matches sign-in requirement.")
        return keys[0]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        keys = list(pool.map(build, range(count)))
    board = city.call(keys[0], "board")
    assert len(board["members"]) == count * size
    assert len(board["companies"]) == count
    assert all(c["winner"] and len(c["team"]) == size for c in board["companies"])
    assert len(board["jobs"]) == count and all(j["state"] == "accepted" for j in board["jobs"])
    assert sum(m["balance"] for m in board["members"]) == 10 * count
    print(f"{count * size} scripted identities | {count} companies | {count} accepted jobs")
    print(f"{len(board['events'])} events | {workers} threads | {time.monotonic()-start:.2f} s")
    print("Single process, temporary SQLite, no HTTP or AI. Not a concurrent user count.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--companies", type=int, default=100)
    parser.add_argument("--size", type=int, default=10)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.size < 2 or args.companies < 1 or args.threads < 1:
        parser.error("Need at least two members, one company and one thread")
    with TemporaryDirectory() as folder:
        run(Path(folder) / "city.sqlite", args.companies, args.size, args.threads)

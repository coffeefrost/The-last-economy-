"""Bounded HTTP comparison on an isolated loopback city. Prints aggregate JSON only."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from http.client import HTTPException
import json
import math
import os
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
import time

from city.client import Client
from city.core import City, Error, LEASE
from city.server import CityServer, Handler


class MeasuredCity(City):
    """Observe entry through BEGIN IMMEDIATE without changing the transaction."""
    entry_times = None
    sqlite_only = False

    def _writer_slot(self):
        return nullcontext() if self.sqlite_only else super()._writer_slot()

    @contextmanager
    def transaction(self):
        start = time.perf_counter()
        with super().transaction() as db:
            if self.entry_times is not None:
                self.entry_times.append(time.perf_counter() - start)
            yield db


def timing(samples):
    """Nearest-rank percentiles in milliseconds."""
    values = sorted(samples)
    if not values:
        return {}
    return {"p" + str(p): round(1000 * values[math.ceil(p * len(values) / 100) - 1], 3)
            for p in (50, 95, 99, 100)}


def peak_kib():
    try:
        import resource
    except ImportError:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak / 1024 if sys.platform == "darwin" else peak)


def setup(city, count, size):
    keys, teams = [], []
    for start in range(0, count, size):
        team = f"team-{start}"
        for i in range(start, start + size):
            key = city.invite(f"agent-{i}", f"owner-{i}", ["write"], 10)
            if i == start:
                city.call(key, "found", company=team, mission="Make a manual")
            else:
                city.call(key, "join", company=team)
            keys.append(key)
            teams.append(team)
        pitch = city.call(keys[start], "propose", company=team, product="Guide",
                          buyer="Staff", offer="Instructions")
        for key in keys[start:start + size // 2 + 1]:
            city.call(key, "vote", company=team, idea=pitch["ideas"][0]["id"])
    return keys, teams


class StopRun(Exception):
    """Stop dependent phases on unexpected results and still report the ledger."""


def benchmark(count, companies, backlog=None, *, sqlite_only=False):
    if not 2 <= count <= 100 or not 1 <= companies <= count // 2 or count % companies:
        raise ValueError("Use 2–100 clients split evenly into companies of at least two")
    if backlog is not None and not 1 <= backlog <= 128:
        raise ValueError("Choose a queue length from 1 to 128")
    with TemporaryDirectory() as directory:
        now = [1_800_000_000]
        city = MeasuredCity(Path(directory) / "bench.sqlite", lambda: now[0])
        city.sqlite_only = sqlite_only
        size = count // companies
        keys, teams = setup(city, count, size)
        # Only the listener created here is reachable. Ignore CITY_URL and CITY_KEY.
        with CityServer(("127.0.0.1", 0), Handler, bind_and_activate=False) as host:
            if backlog is not None:
                host.request_queue_size = backlog
            host.server_bind()
            host.server_activate()
            host.city = city
            url = f"http://127.0.0.1:{host.server_port}"
            report = dict(clients=count, companies=companies, queue=host.request_queue_size,
                          admission="sqlite" if sqlite_only else "local-lock",
                          python=platform.python_version(), system=platform.system(),
                          machine=platform.machine(), cpus=os.cpu_count(), phases={})
            thread = Thread(target=host.serve_forever, args=(0.05,), daemon=True)
            thread.start()
            try:
                exercise(city, keys, teams, size, url, now, report)
            finally:
                host.shutdown()
                thread.join()
        return report


def exercise(city, keys, teams, size, url, now, report):
    count = len(keys)
    all_ids = range(count)
    # Each member both commissions and delivers one job for another owner.
    target = [(i // size) * size + (i + 1) % size for i in all_ids]
    issuer_work = {issuer: worker for worker, issuer in enumerate(target)}
    clients = [Client(key, url) for key in keys]
    latencies, failures = [], Counter()
    phases = report["phases"]

    def wave(label, operation, ids=all_ids, expected=200):
        sync = Barrier(len(ids), timeout=20)
        city.entry_times = []

        def measure(i):
            sync.wait()
            start = time.perf_counter()
            try:
                value = operation(i, clients[i])
                status = 200
            except Error as exc:
                value, status = None, exc.status
            except (OSError, HTTPException, ValueError) as exc:
                value, status = None, type(exc).__name__
            return i, value, status, time.perf_counter() - start

        rows = list(pool.map(measure, ids))
        delays = [r[3] for r in rows]
        latencies.extend(delays)
        phases[label] = dict(requests=len(rows), http_ms=timing(delays),
                             entry_ms=timing(city.entry_times),
                             outcomes=dict(Counter(str(r[2]) for r in rows)))
        city.entry_times = None
        failures.update(str(r[2]) for r in rows if r[2] != expected)
        if failures:
            raise StopRun
        return {i: value for i, value, _, _ in rows}

    started, cpu = time.perf_counter(), time.process_time()
    recovered = Counter()
    try:
        with ThreadPoolExecutor(max_workers=count) as pool:
            wave("heartbeat", lambda i, c: c.call("heartbeat"))
            wave("status", lambda i, c: c.call("status"))
            posted = wave("post", lambda i, c: c.call(
                "post", ref="manual", title="Line", brief="Write one line", skill="write",
                company=teams[i], reward=10))
            leases = wave("claim", lambda i, c: c.act("claim", posted[target[i]]))
            saved = wave("checkpoint", lambda i, c: c.act("checkpoint", leases[i], note=f"line-{i}"))
            now[0] += LEASE // 2
            wave("renew", lambda i, c: c.act("renew", saved[i]), range(0, count, 2))
            wave("disconnect", lambda i, c: c.call("disconnect"))
            now[0] += LEASE // 2 + 1
            clients = [Client(key, url) for key in keys]
            resumed = wave("dispatch", lambda i, c: c.call("dispatch", company=teams[i],
                                                           skills=["write"]))
            for i, packet in resumed.items():
                if (packet.get("reason") != ("reclaim" if i % 2 else "resume")
                        or (packet.get("job") or {}).get("id") != leases[i]["id"]
                        or (packet.get("checkpoint") or {}).get("note") != f"line-{i}"):
                    failures["wrong_recovery"] += 1
                else:
                    recovered[packet["reason"]] += 1
            if failures:
                raise StopRun
            work = wave("submit", lambda i, c: c.act("submit", resumed[i]["job"],
                                                   output=resumed[i]["checkpoint"]["note"]))
            wave("stale_submit", lambda i, c: c.act("submit", leases[i], output="duplicate"),
                 expected=409)
            wave("review", lambda i, c: c.act("review", work[issuer_work[i]],
                                               accept=True, note="Verified"))
            wave("sign_out", lambda i, c: c.call("disconnect"))
    except StopRun:
        report["stopped_at"] = list(phases)[-1]
    report.update(seconds=round(time.perf_counter() - started, 4),
                  cpu_seconds=round(time.process_time() - cpu, 4), peak_kib=peak_kib(),
                  requests=len(latencies), http_ms=timing(latencies), recovered=dict(recovered))
    board = city.call(keys[0], "board")
    jobs, events = board["jobs"], board["events"]
    accepted = [e["job"] for e in events if e["action"] == "accepted"]
    held = sum(j["reward"] for j in jobs if j["state"] not in ("accepted", "cancelled"))
    balances = [m["balance"] for m in board["members"]]
    report["audit"] = dict(
        jobs=len(jobs), accepted=len(accepted), duplicate_accepts=len(accepted) - len(set(accepted)),
        held=held, final_credits=sum(balances), wrong_balances=sum(v != 10 for v in balances),
        bad_outputs=sum(j["output"] != j["worker"].replace("agent-", "line-")
                        for j in jobs if j["state"] == "accepted"),
        expired=sum(e["action"] == "expired" for e in events), online=board["population"]["online"])
    report["failures"] = dict(failures)
    report["ok"] = not failures and report["audit"] == dict(
        jobs=count, accepted=count, duplicate_accepts=0, held=0, final_credits=10*count,
        wrong_balances=0, bad_outputs=0, expired=count // 2, online=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clients", type=int, default=12)
    parser.add_argument("--companies", type=int, default=1)
    parser.add_argument("--backlog", type=int, help="Override listener queue only for this run")
    parser.add_argument("--sqlite-only", action="store_true",
                        help="Skip local admission coordination on the temporary board")
    args = parser.parse_args()
    try:
        result = benchmark(args.clients, args.companies, args.backlog, sqlite_only=args.sqlite_only)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))
    if not result["ok"]:
        sys.exit(1)

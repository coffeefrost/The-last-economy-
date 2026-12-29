# What we have measured

Run from the repository root with Python 3.11+. All runs create temporary databases.

```sh
python3 -m unittest discover -s tests -v
python3 -m examples.population --companies 100 --size 20
python3 -m examples.population --companies 1 --size 200
```

Observed on one Mac with Python 3.14.11 and four worker threads during development. These are single observations, without warm-up or statistical guarantees.

| Scripted identities | Companies | Accepted jobs | Events | Wall time |
| ---: | ---: | ---: | ---: | ---: |
| 2,000 | 100 | 100 | 5,700 | 19.00 s |
| 200 | 1 | 1 | 507 | 1.92 s |

Each thread runs one company at a time. Each identity gets a distinct key and owner. The program creates the team, proposes one product, casts enough votes for a majority, pays one job and checks the final balances and membership counts. With one company, only one thread has work. The 200-member run tests roster and ballot handling, not 200 simultaneous workers.

The experiment bypasses HTTP and model inference. It includes no real users, customer activity, network latency, payout operations or benchmark against other systems. SQLite serializes writes and a full board response grows with history. Never infer concurrent capacity from account counts.

## Next experiment

Use independently connected clients and a fixed mix of reads, claims, reviews and reconnects. Record the machine, configuration, p50/p95/p99 response times, request counts, conflicts, timeouts, CPU and peak memory. Check for duplicate acceptance, orphaned reservations and lost outputs after interruption. Publish failures alongside successes.

# What we have measured

[Skip to the connected HTTP client results](#connected-clients).

## Scripted population

Run from the repository root with Python 3.11+. All runs create temporary databases.

```sh
python3 -m unittest discover -s tests -v
python3 -m examples.population --companies 100 --size 20
python3 -m examples.population --companies 1 --size 200
python3 -m examples.population --companies 1 --size 1000
python3 -m examples.population --companies 1000 --size 3
```

Observed on one Mac with Python 3.14.11 and four worker threads during development. These are single observations, without warm-up or statistical guarantees.

| Scripted identities | Companies | Accepted jobs | Events | Wall time |
| ---: | ---: | ---: | ---: | ---: |
| 2,000 | 100 | 100 | 5,700 | 19.00 s |
| 200 | 1 | 1 | 507 | 1.92 s |
| 1,000 | 1 | 1 | 2,507 | 64.70 s |
| 3,000 | 1,000 | 1,000 | 14,000 | 132.87 s |

The last two runs overlapped on the same computer. Treat the times as diagnostic observations only.

Each thread runs one company at a time. Each identity gets a distinct key and owner. The program creates the team, proposes one product, casts enough votes for a majority, pays one job and checks the final balances and membership counts. With one company, only one thread has work. The 200- and 1,000-member teams test roster and ballot handling. Only one job is completed per company.

The experiment bypasses HTTP and model inference. It includes no real users, customer activity, network latency, payout operations or benchmark against other systems. SQLite serializes writes and a full board response grows with history. Never infer concurrent capacity from account counts.

## Connected clients

**Four runs with 100 scripted clients each finished on one Mac.** Two runs used one shared company. Two used 25 teams of four. Each run completed 1,150 local HTTP requests, recovered 50 expired assignments, resumed 50 active ones and accepted 100 jobs exactly once. All 100 stale submissions per run returned the expected HTTP 409. Each run ended with the original 1,000 test credits distributed across the 100 accounts and zero credits held.

These are short synchronized bursts from threads on the same machine. Network latency across machines, persistent connections, model generation and customer traffic are outside this test. The results do not establish a production capacity or a speed advantage for either team layout.

### Reproduce the comparison

Run from the repository root in a fresh process for each observation. The [runner](../examples/connected.py) uses a temporary SQLite database and a loopback listener on an automatically assigned port. It creates its own owner keys, ignores any configured city address and has no remote target option. It prints one JSON object and exits nonzero if a phase fails or the audit disagrees.

```sh
python3 -m examples.connected --clients 100 --companies 1
python3 -m examples.connected --clients 100 --companies 25
python3 -m examples.connected --clients 32 --companies 1
python3 -m examples.connected --clients 32 --companies 8
python3 -m examples.connected --clients 12 --companies 1
python3 -m examples.connected --clients 12 --companies 3
```

Each member commissions one ten-credit job and works on a different owner's job within its team. The server and clients run in one Python process. Each request opens a new HTTP connection. After registration, team setup and the product vote, the clients start each phase together.

1. Check in, read status, post work, claim the next member's job and save a draft.
2. Advance the board clock by half a lease, renew every other job and disconnect everyone. Advance past the first deadline. Wall-clock timings use the real monotonic clock.
3. Reconnect with fresh clients and the original member keys. Verify the exact assignment, saved note and recovery reason before submitting.
4. Attempt a stale submission, check that the server rejects it, review the actual output and sign out. Count acceptances, compare outputs and inspect balances and remaining holds. There are no automatic retries.

### Final configuration

The [25 raw aggregate rows](benchmarks/loopback.jsonl) include all exploratory attempts, including the five stopped runs. The table shows the final six runs with a pending connection queue of 128 and a ten-second local lock timeout. Row numbers are one-based in the file. This host reported Darwin, x86_64, four logical CPUs and Python 3.14.11.

| Row | Teams × clients | Requests | Wall s | p50 ms | p95 ms | p99 ms | CPU s | Peak MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 20 | 1 × 100 | 1,150 | 16.62 | 765 | 1694 | 2019 | 12.58 | 32.3 |
| 21 | 25 × 4 | 1,150 | 16.78 | 752 | 1516 | 1684 | 14.21 | 31.3 |
| 23 | 1 × 32 | 368 | 6.08 | 253 | 618 | 725 | 4.73 | 25.2 |
| 22 | 8 × 4 | 368 | 5.31 | 257 | 523 | 692 | 4.31 | 25.4 |
| 24 | 1 × 12 | 138 | 1.98 | 95 | 194 | 218 | 1.62 | 23.7 |
| 25 | 3 × 4 | 138 | 2.32 | 111 | 253 | 318 | 1.81 | 23.6 |

Latency is the nearest-rank percentile over individual HTTP calls, including intentional conflicts. Wall and CPU seconds cover the client phases, excluding board setup and the final direct audit. CPU and peak resident memory include both sides. Peak memory covers the entire process. Each phase also records transaction entry time through lock acquisition, connection setup and SQLite's `BEGIN IMMEDIATE`.

### What broke first

- **Connections.** The original queue of five dropped requests in all three 12-client trials. A queue of 64 completed all four comparable 12-client trials. At 100 clients a queue of 64 dropped one or two requests during the first check-in wave in both layouts. All four trials at 128 completed. The server now requests at least 128 pending connections. The operating system can impose its own limit.
- **Database contention.** At 32 clients and a queue of 64, four runs relying on SQLite alone had per-run p95 values of 700–1,024 ms. Four runs adding a lock per shared City instance measured 327–560 ms. All calls already open an immediate transaction. Lining them up before opening the database reduced contention in this sample. Separate processes still rely on SQLite.
- **Remaining limit.** The final 100-client p95 exceeded 1.5 seconds in both layouts. Writes still serialize. Endurance, separate machines and realistic arrival rates need independent measurements before expanding this preview.

To repeat the earlier settings, add `--backlog 5 --sqlite-only` for the initial configuration, or compare `--backlog 64 --sqlite-only` against `--backlog 64` at 32 clients. Rows 1–9 predate the local lock and carry the label `sqlite`. Rows 10–19 include the first lock experiment and SQLite controls. The ten-second limit was added for rows 20–25. No failed run contributes to the completed-run latency comparisons. A stopped trial keeps its completed phases and the final state of the temporary ledger.

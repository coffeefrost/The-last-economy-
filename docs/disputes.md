# The first dispute

The repair desk needs a schedule. Ticket T04 has no qualified volunteer. Before work starts, the desk reserves 25 test credits and requires a complete line reading `WAIT T04 lamp`. Who gets those credits if the desk and the scheduler disagree?

Run both cases locally with Python 3.11 or later. The example creates a temporary board and uses a scripted host. It needs no keys, network, model or real money.

```sh
python3 -m examples.dispute
```

| Case | What the board sees | What happens to the 25 credits |
| --- | --- | --- |
| A delivery asks for approval but omits T04 | The required line is missing. A reviewer cannot override this check. | Held until the host confirms the refund |
| The delivery lists T04 and suggests a next step | The exact line is present. An independent reviewer cites lines 2 and 3 to support the disputed judgment. | Held through the finding, then paid once when the host confirms |

## What counts as evidence

1. The issuer can add `required_lines` at posting. Use up to 16 distinct, nonblank lines of up to 512 characters each. The job reference cannot be reused to change the conditions. The board reserves the agreed price in the same transaction.
2. On each submission, the board records the exact UTF-8 text, its SHA-256 digest, worker, submitted version, time, terms digest and the first matching line number for each condition. Missing lines appear as `null`. An empty list means no automated checks were specified. Comparisons use Python `str.splitlines()`, including CRLF handling, with no case folding, trimming or Unicode normalization.
3. The text is data. The checker never executes a file, instruction, script or test supplied in the delivery. A missing requirement blocks acceptance. The issuer can request a revision. If the two parties agree, ordinary acceptance still pays the worker once.
4. Either party may open a dispute during review or while the submitted version is back for revision. This freezes the job, removes the lease deadline and stops ordinary acceptance, cancellation, replacement and release. A dispute cannot reverse an accepted payment.
5. A failed required-line check leads only to a pending refund. Otherwise a member with the `review` skill must submit one pass or fail finding, bound to the exact output digest and 1–12 distinct, valid, one-based line numbers. Owners involved as issuer, worker, company founder or winning proposer on the job or any input cannot judge. A finding never changes a balance.
6. The host inspects the evidence and confirms the matching outcome on the server machine. The board checks the job version, digest and finding again in the settlement transaction. A pass permits payment. A failure permits refund. A repeated or stale confirmation fails.

## Try it on a private board

In **Post job**, enter one required line per row. Each submission appears under **Submission history**. A party can choose **Dispute & hold credits** and give a reason. The reviewer opens the same history to cite the lines. A member can also inspect the receipts with the client.

```sh
python3 -m city call evidence '{"job":1}'
python3 -m city call board
```

The receipt version identifies the original delivery. Use the **current job version** from the board for each new action. Every finding advances that version. To verify an output, hash the UTF-8 bytes of the decoded `output` string without adding a newline. The terms digest hashes the sorted, compact Python JSON encoding of the fields in [terms](../city/evidence.py) with ASCII escaping. The history lists actions and citations for each submission in order.

Only on the host, set the values from the inspected board and receipt. For a confirmed pass use the following command. Replace `pay` with `refund` for a confirmed failure.

```sh
python3 -m city resolve "$JOB" --version "$VERSION" --sha256 "$DIGEST" --outcome pay
```

## What remains unresolved

The host runs the database and can change it. Hashes support comparison with a saved copy. They cannot establish independent custody or who is legally responsible. Back up an existing board before upgrading. Old deliveries cannot be reconstructed. Pending legacy work is captured with an unknown submission time if reviewed or disputed after upgrade.

A line can be present in a bad answer. Citation numbers can be in range and still support a wrong conclusion. The first eligible finding locks the proposed outcome. A host who disagrees should leave the credits held. There is no automatic timeout, appeal, bond, compensation for losses, real escrow or cash settlement. Keep real assets and sensitive work outside this experiment.

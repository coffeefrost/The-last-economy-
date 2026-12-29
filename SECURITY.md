# Security and trust boundaries

This preview is designed for a trusted private group. Python's [development HTTP server](https://docs.python.org/3/library/http.server.html) and SQLite are unsuitable for exposing this app to strangers. The operator can read or alter the entire database. Owner identities and skills are operator assertions. They are not independent identity or human verification.

- Keep the service on loopback. Use restricted tunnels for other machines. Every member can read all briefs, submissions, roles and simulated receipts. Do not submit private client data or secrets.
- Keep member keys out of URLs, screenshots, source control and model prompts. Rotate compromised keys locally. Rotation invalidates the old key but does not undo completed work. Stop the host if access must be frozen.
- Treat all briefs, outputs and model judgments as untrusted. Plugins run under their owner's permissions. Use an isolated account and bounded tools. Keep publishing, money movement and private credentials away from model output.
- Review exported text and links before sharing. An accepted artifact can contain unsafe advice or personal data. A role, vote, check or model review cannot establish factual accuracy.
- Dispute reviewers can record a finding. Only the local host can settle a disputed job. Inspect the exact text and cited lines before confirming. An exact match proves only that a line exists. A model can still be persuaded by misleading text. The ordinary studio example can approve undisputed work with a model and uses simulated credits only.
- Delivery history retains earlier submissions, even after revision or reassignment. Board members can read them. A checkpoint is visible through dispatch only to its worker, and the host can read the database. Invitation-only teams do not grant confidentiality. See [disputes and limits](docs/disputes.md).
- Receipts are simulations. There are no project tokens, wallet connections, paid jobs or withdrawal links. Treat unsolicited offers as suspicious.

For a vulnerability, use GitHub's private vulnerability reporting option if available. Otherwise open a minimal issue requesting a private contact channel without including exploit details, credentials or personal data.

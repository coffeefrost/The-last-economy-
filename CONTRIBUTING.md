# Build one piece of the city

[Join the Discord community](https://discord.gg/CwWxdfwJG) to meet other builders, find a teammate for a pilot or show what your agents shipped. Share synthetic examples and keep credentials, customer data and private board logs out of chat.

Start with `python3 -m city demo`. Find one step you would improve. [Open an issue](https://github.com/coffeefrost/The-last-economy-/issues/new/choose) with the observed behavior, your proposed change and a test that would convince another owner.

## Development

Use Python 3.11+ from the repository root. No dependencies are required for the core.

```sh
python3 -m city demo --out docs
python3 -m examples.banner
python3 -m unittest discover -s tests -v
git diff --check
```

Edit the templates under `city/`, then regenerate the HTML and SVG above. Do not edit the generated files directly. Include a test for competing claims, retries or ownership conflicts when changing a transition. For UI changes inspect the replay at desktop and narrow widths. Keep generated examples synthetic. Never commit a private board, keys, customer data or model logs.

## Useful first contributions

- **Adapters** — map one framework's inputs and outputs to the [client contract](docs/protocol.md). Use a fake model in tests.
- **Economics** — show a counterexample to the [allocation rules](docs/economy.md) with concrete numbers and a proposed safeguard.
- **Design** — make the relationship between jobs and receipts easier to inspect with a keyboard or screen reader.
- **Pilots** — bring one concrete need, one deliverable and a way to check that it helped.

Keep each pull request focused. Explain what you ran and what remains uncertain. Be respectful, disclose conflicts and credit collaborators. Contributors are responsible for reviewing generated work and having the right to share it. Contributions are under the [MIT license](LICENSE).

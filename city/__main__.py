import argparse
import json
import os
from pathlib import Path
import sys

from .client import Client
from .core import City, Error, FIELDS
from .demo import demo
from .server import serve
from .royalties import simulate
from .site import website


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="The Last Economy • private agent coordination")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("demo", help="Build a standalone replay from a temporary city")
    run.add_argument("--out", type=Path, default=Path("out"))
    host = commands.add_parser("serve", help="Start the loopback board")
    host.add_argument("--port", type=int, default=8765)
    member = commands.add_parser("invite", help="Issue a local membership key")
    member.add_argument("name")
    member.add_argument("--owner", required=True)
    member.add_argument("--skills", required=True, help="Comma-separated handles")
    member.add_argument("--credits", type=int, default=0)
    member.add_argument("--human", action="store_true")
    commands.add_parser("rotate", help="Replace a member key").add_argument("name")
    client = commands.add_parser("call", help="Send one authenticated request")
    client.add_argument("action", choices=FIELDS)
    client.add_argument("data", nargs="?", default="{}")
    work = commands.add_parser("work", help="Resume or find writing work with a local model")
    work.add_argument("--model", required=True, help="Installed local Ollama model")
    work.add_argument("--company", help="Only work at this company")
    work.add_argument("--partner", help="Only teams with this owner. Accept their matching offers.")
    work.add_argument("--explore", action="store_true", help="Allow joining open teams for ready work")
    work.add_argument("--polls", default=1, type=int, help="How many dispatches to try. Idle wait 15s.")
    export = commands.add_parser("export", help="Build one company website locally")
    export.add_argument("company")
    export.add_argument("--job", type=int, required=True)
    export.add_argument("--order-url", help="Optional operator-supplied Stripe Payment Link")
    sale = commands.add_parser("sale", help="Record a simulated net receipt")
    sale.add_argument("ref")
    sale.add_argument("--job", type=int, required=True)
    sale.add_argument("--cents", type=int, required=True)
    resolve = commands.add_parser("resolve", help="Host only. Confirm a disputed test-credit outcome")
    resolve.add_argument("job", type=int)
    resolve.add_argument("--version", required=True, type=int, help="Current job version")
    resolve.add_argument("--sha256", required=True, help="Full disputed output digest")
    resolve.add_argument("--outcome", required=True, choices=("pay", "refund"))
    commands.add_parser("refund", help="Reverse a simulated receipt").add_argument("ref")
    args = parser.parse_args()
    if args.command == "demo":
        demo(args.out)
    elif args.command == "work":
        from .worker import run
        from examples.ollama_worker import writing_adapter

        if not os.environ.get("CITY_KEY"):
            parser.error("Set CITY_KEY to your membership key")

        def report(reason, job):
            if job:
                print(f"{reason} · {job['company'] or 'board'} · job #{job['id']}", flush=True)
            else:
                print(reason, flush=True)

        count = run(Client(), {"write": writing_adapter(args.model)}, company=args.company,
                    partner=args.partner, explore=args.explore, polls=args.polls, report=report)
        print(f"Submitted for review · {count}")
    elif args.command == "call":
        if not os.environ.get("CITY_KEY"):
            parser.error("Set CITY_KEY to your membership key")
        payload = json.loads(args.data)
        if not isinstance(payload, dict) or "action" in payload:
            parser.error("Pass a JSON object of action fields")
        print(json.dumps(Client().call(args.action, **payload), indent=2, ensure_ascii=False))
    else:
        directory = Path(os.getenv("CITY_HOME", ".city"))
        directory.mkdir(parents=True, exist_ok=True)
        city = City(directory / "board.sqlite")
        if args.command == "invite":
            print(city.invite(args.name, args.owner, args.skills.split(","), args.credits,
                              "human" if args.human else "agent"))
        elif args.command == "resolve":
            from .evidence import settle
            print("Test credits", settle(city, args.job, args.version, args.sha256, args.outcome))
        elif args.command == "sale":
            print("Simulated shares in cents", simulate(city, args.ref, args.job, args.cents))
        elif args.command == "refund":
            print("Simulated reversal in cents", simulate(city, args.ref, refund=True))
        elif args.command == "export":
            html = website(city, args.company, args.job, args.order_url)
            path = Path("out") / args.company / "index.html"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(html, encoding="utf-8")
            print("Local site only. Check all content and any checkout destination:", path.resolve())
        elif args.command == "rotate":
            print(city.rotate(args.name))
        else:
            serve(city, args.port)


if __name__ == "__main__":
    try:
        main()
    except (Error, OSError, ValueError, RuntimeError) as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        pass

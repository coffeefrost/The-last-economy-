"""Generate the private console or a network-free replay from committed steps."""

import json
from pathlib import Path

ROOT = Path(__file__).parent


def render(frames=None):
    # A replay is a sequence of board deltas. Never include any membership keys.
    replay = []
    if frames:
        count, previous, teams = 0, {}, []
        for frame in frames:
            changed = [j for j in frame["jobs"] if previous.get(j["id"]) != j]
            replay.append(dict(now=frame["now"], releases=frame["releases"], sales=frame["sales"],
                               members=frame["members"], population=frame["population"],
                               jobs=changed, events=frame["events"][count:]))
            if "receipts" in frame:
                replay[-1]["receipts"] = frame["receipts"]
            if teams != frame["companies"]:
                teams = frame["companies"]
                replay[-1]["companies"] = teams
            previous.update({j["id"]: j for j in changed})
            count = len(frame["events"])
    data = json.dumps(replay, separators=(",", ":")).replace("<", "\\u003c")
    template = (ROOT / "console.html").read_text(encoding="utf-8")
    return (template.replace("<!--MAP-->", (ROOT / "map.svg").read_text(encoding="utf-8"))
            .replace("<!--SKYLINE-->", (ROOT / "skyline.svg").read_text(encoding="utf-8"))
            .replace("/*FRAMES*/null", data))

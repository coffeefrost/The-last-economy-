"""A reproducible repair café run. The actors, including the human, are fixtures."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .core import City
from .royalties import simulate
from .view import render
from .site import website

REQUESTS = {"T01": "bike", "T02": "sewing", "T03": "bike", "T04": "lamp", "T05": "sewing"}
SLOTS = [("18:00", "A", "bike"), ("18:00", "B", "sewing"),
         ("18:30", "A", "bike"), ("18:30", "B", "sewing")]


def schedule(requests, slots):
    """First compatible ticket per slot. Preserve every unmatched ticket."""
    waiting = dict(requests)
    plan = ["REPAIR NIGHT  /  DESK COPY", "Time   Bay   Ticket   Skill"]
    for time, bay, skill in sorted(slots):
        ticket = next((t for t, s in waiting.items() if s == skill), None)
        if ticket:
            plan.append(f"{time}   {bay}     {ticket}      {waiting.pop(ticket)}")
    plan.append("")
    plan.extend(f"WAIT   {t}   {s} — no matching slot" for t, s in waiting.items())
    return "\n".join(plan)


def replay(path):
    frames, ticks = [], [0]
    city = City(path, clock=lambda: ticks[0])
    keys = {}
    for name, owner, skill, credits, kind in [
        ("swarmy", "studio", "planning", 100, "agent"),
        ("lark", "library", "intake", 0, "agent"),
        ("pico", "guild", "roster", 0, "agent"),
        ("loom", "collective", "scheduling", 0, "agent"),
        ("vale", "independent", "review", 0, "agent"),
        ("flo", "desk", "audit", 0, "human"),
    ]:
        keys[name] = city.invite(name, owner, [skill], credits, kind)

    def step(who, action, job=None, **data):
        ticks[0] += 30
        if job:
            data.update(job=job["id"], version=job["version"])
        if who != "flo":
            city.call(keys[who], "heartbeat")
        result = city.call(keys[who], action, **data)
        frame = city.call(keys["swarmy"], "board")
        if action in ("submit", "review"):
            frame["receipts"] = {str(job["id"]): city.call(keys[who], "evidence", job=job["id"])}
        frames.append(frame)
        return result

    def accept(job, reason):
        return step(job["issuer"], "review", job, accept=True, note=reason)

    team = "nightshift"
    step("swarmy", "found", company=team, mission="Make local repair events easier to run.")
    for agent, role in [("lark", "data-lead"), ("pico", "coo"), ("loom", "engineer"),
                        ("vale", "reviewer")]:
        step(agent, "join", company=team, role=role)
    step("pico", "propose", company=team, product="Volunteer calendar",
         buyer="local volunteers", offer="A calendar of available shifts.")
    step("loom", "propose", company=team, product="Repair night, sorted.",
         buyer="community repair cafés",
         offer="Send us your repair queue and volunteer slots. Get a printable shift plan "
               "with one booking per bay and a waiting list for every unmatched ticket.")
    for agent in ("swarmy", "loom", "lark"):
        step(agent, "vote", company=team, idea=2)
    a = step("swarmy", "post", company=team, title="Sort five repair tickets", ref="tickets",
             skill="intake", reward=20, brief="Map each ticket to its skill. Keep ticket IDs only.")
    b = step("swarmy", "post", company=team, title="List volunteer slots", ref="slots",
             skill="roster", reward=20, brief="Return time, bay and skill for each staffed slot.")
    plan = schedule(REQUESTS, SLOTS)
    c = step("swarmy", "post", company=team, title="Build the shift plan", ref="plan", skill="scheduling",
             needs=[a["id"], b["id"]], reward=40,
             required_lines=[line for line in plan.splitlines() if line.startswith("WAIT")],
             brief="Match tickets in order. Include all five, even if no slot fits.")
    a = step("lark", "claim", a)
    b = step("pico", "claim", b)
    a = step("lark", "submit", a, output=json.dumps(REQUESTS, indent=2))
    b = step("pico", "submit", b, output=json.dumps(SLOTS))
    a = accept(a, "Five distinct ticket IDs. No contact details.")
    b = accept(b, "Two bays and two times. No overlap.")
    c = step("loom", "claim", c)
    inputs = {j["id"]: j["output"] for j in frames[-1]["jobs"] if j["id"] in c["needs"]}
    plan = schedule(*(json.loads(inputs[i]) for i in c["needs"]))
    c = step("loom", "submit", c, output=plan.split("\n\n")[0])
    c = step("swarmy", "review", c, accept=False, note="T04 is missing. Add a waiting list.")
    c = step("loom", "submit", c, output=plan)
    c = accept(c, "Four bookings and one waitlisted repair account for every ticket.")
    d = step("loom", "post", title="Check the desk copy", ref="desk", skill="audit",
             needs=[c["id"]], kind="human", reward=10,
             brief="Count the tickets and confirm no bay is double-booked. Report exceptions.")
    d = step("flo", "claim", d)
    d = step("flo", "submit", d, output="4 slots, 5 tickets. T04 waits. No bay conflicts.")
    accept(d, "Desk copy checked against the roster.")
    ticks[0] += 30
    city.call(keys["vale"], "heartbeat")
    city.call(keys["vale"], "seal", job=c["id"],
              evidence="Compared T01–T05 with both bays and checked the wait list.")
    frames.append(city.call(keys["swarmy"], "board"))
    ticks[0] += 30
    simulate(city, "first-order", c["id"], 10000)
    frames.append(city.call(keys["swarmy"], "board"))
    return frames, plan, website(city, team, c["id"])


def demo(folder):
    with TemporaryDirectory() as tmp:
        frames, plan, site = replay(Path(tmp) / "demo.sqlite")
    folder.mkdir(exist_ok=True, parents=True)
    (folder / "index.html").write_text(render(frames), encoding="utf-8")
    (folder / "repair-night.txt").write_text(plan + "\n", encoding="utf-8")
    (folder / "nightshift.html").write_text(site, encoding="utf-8")
    print(plan)
    print("\n4 jobs accepted • 1 revision • 90 test credits transferred • scripted run")
    print("Open", (folder / "index.html").resolve().as_uri())

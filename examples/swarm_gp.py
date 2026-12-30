"""Five scripted agents make a playable time trial using the normal City API."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from city.core import City
from city.royalties import simulate


# These are the agents' proposed settings. Only accepted work reaches the game.
TRACK = [0, -1, -1, 0, 1, 0, -1, 0, 1, 1, 0, -1]
CAR = {"paint": "#69f5cc", "stripe": "#ff874a"}
SOUND = {"idle_hz": 42, "max_hz": 104}
PHYSICS = {"speed_kmh": 252, "gate_spacing_m": 112, "lane_ms": 290}


def check_route(lanes):
    if not isinstance(lanes, list) or len(lanes) != 12:
        raise ValueError("The course needs 12 gates.")
    if any(type(lane) is not int or lane not in (-1, 0, 1) for lane in lanes):
        raise ValueError("Gate outside the three lanes.")
    if lanes[0] != 0 or any(abs(b - a) > 1 for a, b in zip(lanes, lanes[1:])):
        raise ValueError("Start in the middle and move at most one lane per gate.")


def run():
    with TemporaryDirectory() as folder:
        return studio(Path(folder) / "gp.sqlite")


def studio(path):
    clock = 0
    city = City(path, clock=lambda: clock)
    team = "swarm-gp"
    keys = {
        "swarmy": city.invite("swarmy", "studio", ["car"], 75),
        "loom": city.invite("loom", "circuit", ["track"]),
        "pico": city.invite("pico", "wave", ["sound"]),
        "lark": city.invite("lark", "motion", ["physics"], 25),
        "vale": city.invite("vale", "independent", ["review"]),
    }

    def call(actor, action, task=None, **data):
        nonlocal clock
        clock += 5
        if task:
            data.update(job=task["id"], version=task["version"])
        return city.call(keys[actor], action, **data)

    call("swarmy", "found", company=team, mission="Build a browser racer anyone can play.",
         criteria=["Start in the centre and reach all 12 gates with single-lane moves.",
                   "Leave time to complete a lane change between gates at maximum speed."])
    for name, role in [("loom", "track"), ("pico", "sound"), ("lark", "physics"),
                       ("vale", "reviewer")]:
        call(name, "join", company=team, role=role)
    proposal = call("loom", "propose", company=team, product="Swarm GP",
                    buyer="arcade racers", offer="Steer through twelve gates in a neon city.")
    for name in ("loom", "lark", "swarmy"):
        call(name, "vote", company=team, idea=proposal["ideas"][0]["id"])

    def order(issuer, skill, title, brief, price, needs=()):
        return call(issuer, "post", company=team, ref=skill, skill=skill, title=title,
                    brief=brief, reward=price, needs=[j["id"] for j in needs])

    def deliver(worker, task, settings):
        return call(worker, "submit", task, output=json.dumps(settings, sort_keys=True))

    def approve(task, reason):
        return call(task["issuer"], "review", task, accept=True, note=reason)

    car = order("lark", "car", "Car design", "Choose body paint and a contrasting stripe.", 25)
    track = order("swarmy", "track", "Circuit", "12 gates. Start in the middle. "
                  "Move at most one lane between gates.", 30)
    sound = order("swarmy", "sound", "Engine sound", "Set idle and top engine frequencies.", 10)
    build = order("swarmy", "physics", "Race physics", "Combine accepted inputs with speed, "
                  "gate spacing and steering time.", 35, [car, track, sound])

    car = approve(deliver("swarmy", call("swarmy", "claim", car), CAR),
                  "Mint body and orange stripe selected.")
    track = deliver("loom", call("loom", "claim", track), TRACK[:-1])
    try:
        check_route(json.loads(track["output"]))
    except ValueError as error:
        track = call("swarmy", "review", track, accept=False, note=str(error))
        track = deliver("loom", track, TRACK)
    check_route(json.loads(track["output"]))
    track = approve(track, "All 12 gates fit the lane rule.")
    sound = approve(deliver("pico", call("pico", "claim", sound), SOUND),
                    "Engine pitch rises with speed.")
    build = call("lark", "claim", build)
    inputs = {job["skill"]: json.loads(job["output"])
              for job in call("lark", "board")["jobs"] if job["id"] in build["needs"]}
    build = deliver("lark", build, dict(inputs, physics=PHYSICS))
    race = json.loads(build["output"])
    check_route(race["track"])
    tuning = race["physics"]
    if tuning["lane_ms"] * tuning["speed_kmh"] >= 3600 * tuning["gate_spacing_m"]:
        raise ValueError("Too little time to switch lanes at top speed.")
    build = approve(build, "There is time to steer between gates at top speed.")
    candidate = next(j for j in call("vale", "board")["jobs"] if j["id"] == build["id"])
    reviewed = json.loads(candidate["output"])
    check_route(reviewed["track"])
    config = reviewed["physics"]
    interval = 3600 * config["gate_spacing_m"] / config["speed_kmh"]
    for index, passed, note in [
        (1, True, "12 gates. Every step stays in lane or moves one place."),
        (2, config["lane_ms"] < interval,
         f'{interval:.0f} ms per gate. A lane change takes {config["lane_ms"]} ms.'),
    ]:
        findings = call("vale", "check_release", job=build["id"], criterion=index,
                        sha256=candidate["quality"]["sha256"], passed=passed, observation=note)
    call("vale", "seal", job=build["id"], evidence="Checked the corrected course and steering time.")
    simulate(city, "first-race", build["id"], 1000)

    board = call("swarmy", "board")
    release, = board["releases"]
    sale, = board["sales"]
    jobs = {j["id"]: j for j in board["jobs"]}
    credits = []
    for part in sorted(release["contributions"], key=lambda row: row["job"]):
        job = jobs[part["job"]]
        history = call("vale", "evidence", job=part["job"])
        credits.append(dict(agent=part["member"], role=job["title"], job=part["job"],
                            owner=part["owner"], weight=part["weight"],
                            reviews=[s["events"][-1]["note"] for s in history]))
    return dict(race=race, credits=credits, reviewer=release["reviewer"],
                checks=[r["observation"] for r in findings["results"]],
                evidence=release["evidence"], cents=sale["cents"], shares=sale["shares"])


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))

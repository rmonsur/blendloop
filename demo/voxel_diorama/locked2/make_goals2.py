"""Generate and lock the pre-registered two-view (locked2) voxel goal variants.

Pure stdlib (no bpy). A fixed seed produces N placement-only goal variants of
the voxel diorama; each is written to goals/variant_XX.json, and goals/LOCK.json
records the SHA-256 of every variant, of this generator and of scene_spec.py,
plus the scoring rules. Commit goals/ BEFORE any run: the commit hash of
LOCK.json is the proof the goals were fixed before results were seen.

Usage:
    python make_goals.py            # writes goals/ (refuses if a lock exists)
    python make_goals.py --check    # verifies every file against LOCK.json
"""

import argparse
import hashlib
import json
import math
import os
import random
import sys
from datetime import datetime, timezone
from typing import Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO_DIR = os.path.dirname(HERE)
GOALS_DIR = os.path.join(HERE, "goals")
LOCK_PATH = os.path.join(GOALS_DIR, "LOCK.json")
sys.path.insert(0, DEMO_DIR)
sys.path.insert(0, HERE)
import framing2 as framing  # noqa: E402
from scene_spec import START_SPEC  # noqa: E402

SEED = 20261220
N_VARIANTS = 5
OBJECTS_MOVED_PER_VARIANT = 3
MOVE_MIN_M = 1.2
MOVE_MAX_M = 2.6
SNAP_M = 0.1
ISLAND_HALF_M = 5.5
EDGE_MARGIN_M = 0.3
CLEARANCE_M = 0.4
MAX_TRIES = 500
# Only objects whose rotation is visible get a yaw change. Trees, lamp posts and
# rocks are square stacks centred on their pivot, so a yaw change on them is
# (nearly) invisible in a render and would penalise the loop unfairly.
YAW_OBJECTS = ("House",)
YAW_CHOICES_DEG = (-30.0, -15.0, 15.0, 30.0)
# Footprint radius (m) of each movable object, from its widest block in scene_spec.
FOOTPRINT_RADIUS_M = {
    "House": 1.9, "Tree1": 0.95, "Tree2": 0.95, "LampPost1": 0.45,
    "LampPost2": 0.45, "Rock1": 0.5, "Rock2": 0.4,
}
MOVABLE = tuple(FOOTPRINT_RADIUS_M)
_START_XY = {name: tuple(START_SPEC["objects"][name]["location"][:2]) for name in MOVABLE}
# Objects the locked camera cannot see at the start are never moved: the loop
# could not find them in the start render.
ELIGIBLE = tuple(
    name for name in MOVABLE
    if all(
        not framing.hidden_by_house(name, _START_XY[name], _START_XY["House"], 0.0, camera)
        for camera in framing.CAMERAS.values()
    )
)

SCORING_RULES = {
    "scope": "placement only (set_transform on the 7 movable objects); lights unchanged; cameras fixed by framing2.py",
    "primary": "mean position error (m) over all 7 movable objects; ratio = final / start; success if ratio < 1",
    "secondary": [
        "objects within 0.5 m of their goal position (count out of 7)",
        "House yaw error (deg); counted as matched when within 10 deg",
        "objects the loop moved that should not have moved (count)",
    ],
    "reporting": "every variant is reported, including failures and variants not run",
}
HIT_RADIUS_M = 0.5
YAW_HIT_DEG = 10.0


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        digest.update(handle.read())
    return digest.hexdigest()


def _snap(value: float) -> float:
    return round(round(value / SNAP_M) * SNAP_M, 3)


def _inside_island(name: str, x: float, y: float) -> bool:
    limit = ISLAND_HALF_M - FOOTPRINT_RADIUS_M[name] - EDGE_MARGIN_M
    return abs(x) <= limit and abs(y) <= limit


def _clear_of_others(name: str, x: float, y: float, placed: Dict[str, Tuple[float, float]]) -> bool:
    for other, (ox, oy) in placed.items():
        if other == name:
            continue
        needed = FOOTPRINT_RADIUS_M[name] + FOOTPRINT_RADIUS_M[other] + CLEARANCE_M
        if math.dist((x, y), (ox, oy)) < needed:
            return False
    return True


def _visible_after_move(name, x, y, placed, house_yaw):
    """The moved object and every object visible at the start stay visible."""
    trial = dict(placed, **{name: (x, y)})
    keep = {n: xy for n, xy in trial.items() if n in ELIGIBLE or n == name}
    return framing.all_visible(dict(keep, House=trial["House"]), house_yaw)


def make_variant(rng: random.Random) -> Dict[str, Dict[str, List[float]]]:
    """Move OBJECTS_MOVED_PER_VARIANT visible objects to visible, non-overlapping spots."""
    start = {name: tuple(START_SPEC["objects"][name]["location"]) for name in MOVABLE}
    placed = {name: (loc[0], loc[1]) for name, loc in start.items()}
    chosen = rng.sample(ELIGIBLE, OBJECTS_MOVED_PER_VARIANT)
    chosen.sort(key=lambda n: n != "House")  # House first: it decides what is hidden
    goal = {name: {"location": list(start[name]), "rotation_euler_deg": [0.0, 0.0, 0.0]} for name in MOVABLE}
    house_yaw = 0.0
    for name in chosen:
        yaw = rng.choice(YAW_CHOICES_DEG) if name in YAW_OBJECTS else 0.0
        candidate_yaw = yaw if name == "House" else house_yaw
        for _ in range(MAX_TRIES):
            angle = rng.uniform(0.0, 2.0 * math.pi)
            distance = rng.uniform(MOVE_MIN_M, MOVE_MAX_M)
            x = _snap(start[name][0] + distance * math.cos(angle))
            y = _snap(start[name][1] + distance * math.sin(angle))
            if (_inside_island(name, x, y) and _clear_of_others(name, x, y, placed)
                    and _visible_after_move(name, x, y, placed, candidate_yaw)):
                placed[name] = (x, y)
                goal[name]["location"] = [x, y, start[name][2]]
                goal[name]["rotation_euler_deg"] = [0.0, 0.0, yaw]
                house_yaw = candidate_yaw
                break
        else:
            raise RuntimeError("no valid position for %s after %d tries" % (name, MAX_TRIES))
    return {"moved": sorted(chosen), "objects": goal}


def write_goals() -> int:
    if os.path.exists(LOCK_PATH):
        sys.stderr.write("LOCK.json already exists; goals are locked. Use --check.\n")
        return 1
    os.makedirs(GOALS_DIR, exist_ok=True)
    rng = random.Random(SEED)
    hashes = {}
    for index in range(1, N_VARIANTS + 1):
        variant_id = "variant_%02d" % index
        body = dict(make_variant(rng), variant_id=variant_id)
        path = os.path.join(GOALS_DIR, variant_id + ".json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(body, handle, indent=2, sort_keys=True)
            handle.write("\n")
        hashes[variant_id] = sha256_file(path)
    lock = {
        "seed": SEED,
        "set": "locked2-two-view",
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generator_sha256": sha256_file(os.path.abspath(__file__)),
        "scene_spec_sha256": sha256_file(os.path.join(DEMO_DIR, "scene_spec.py")),
        "framing_sha256": sha256_file(os.path.join(HERE, "framing2.py")),
        "cameras": {"Camera": list(framing.CAMERA_LOCATION), "Camera2": list(framing.CAMERA2_LOCATION), "lens_mm": framing.CAMERA_LENS_MM},
        "eligible_objects": list(ELIGIBLE),
        "variants": hashes,
        "scoring": SCORING_RULES,
        "hit_radius_m": HIT_RADIUS_M,
        "yaw_hit_deg": YAW_HIT_DEG,
    }
    with open(LOCK_PATH, "w", encoding="utf-8") as handle:
        json.dump(lock, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print("Wrote %d variants and LOCK.json to %s" % (N_VARIANTS, GOALS_DIR))
    print("Commit goals/ now, before any run.")
    return 0


def check_goals() -> int:
    with open(LOCK_PATH, encoding="utf-8") as handle:
        lock = json.load(handle)
    problems = []
    if sha256_file(os.path.join(DEMO_DIR, "scene_spec.py")) != lock["scene_spec_sha256"]:
        problems.append("scene_spec.py changed since lock")
    if sha256_file(os.path.join(HERE, "framing2.py")) != lock["framing_sha256"]:
        problems.append("framing2.py changed since lock")
    for variant_id, expected in lock["variants"].items():
        if sha256_file(os.path.join(GOALS_DIR, variant_id + ".json")) != expected:
            problems.append("%s changed since lock" % variant_id)
    for problem in problems:
        print("FAIL", problem)
    print("OK: all goal files match LOCK.json" if not problems else "LOCK CHECK FAILED")
    return 1 if problems else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="verify files against LOCK.json")
    args = parser.parse_args()
    return check_goals() if args.check else write_goals()


if __name__ == "__main__":
    sys.exit(main())

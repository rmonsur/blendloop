"""Hidden goal for the voxel diorama demo - never shown to the BlendLoop loop.

The goal is the same diorama as START_SPEC with five objects moved/rotated and
the lighting changed to a sunset mood (see scene_spec.GOAL_SPEC for the data):

  placement (goal vs start)
    Tree1      (-3.2, 1.8, 0) -> (-1.4, 2.6, 0), yaw 0 -> 90 deg
    Tree2      ( 3.4, 2.6, 0) -> ( 4.4, 1.6, 0), yaw 0 -> 45 deg
    House      ( 0.5,-2.2, 0) -> (-1.6,-3.0, 0), yaw 0 -> 15 deg
    LampPost2  ( 2.6,-3.4, 0) -> ( 4.2,-3.8, 0), yaw 0 -> -20 deg
    Rock1      ( 3.8,-1.0, 0) -> ( 2.2,-0.2, 0), yaw 0 -> 30 deg
  lighting
    KeyLight   (8,-7,9) 2600 W (1.0,0.95,0.9) -> (11,-5,5.5) 3600 W (1.0,0.52,0.26)
    LampLight1 140 W (1.0,0.8,0.55)           -> 220 W (1.0,0.72,0.4)
    LampLight2 140 W at (2.6,-3.4,2.8)        -> 90 W at (4.2,-3.8,2.8) (1.0,0.75,0.45)

Because we wrote the goal ourselves, 3D parameter error is measured exactly the
same way BlenderGym does (position error m, rotation error deg, light colour
RGB distance, energy relative % against the brightest goal light).
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scene_spec import GOAL_SPEC, START_SPEC, state_of  # noqa: E402


def goal_state():
    return state_of(GOAL_SPEC)


def start_state():
    return state_of(START_SPEC)


if __name__ == "__main__":
    print(json.dumps(goal_state(), indent=2, sort_keys=True))

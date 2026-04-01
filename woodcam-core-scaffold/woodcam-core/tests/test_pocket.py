"""
tests/test_pocket.py

Demonstrates pocket toolpath generation: parallel zigzag lines fill the
interior of a closed profile.

Run from the project root:
    python tests/test_pocket.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf
from core.recognition.contour_detector import detect_contours
from core.toolpath.pocket import (
    generate_pocket_toolpath,
    count_invalid_segments,
    _profile_to_polygon,
)

SAMPLE_FILE   = "samples/test.dxf"
TOOL_DIAMETER = 6.0   # mm
CUT_Z         = -6.0  # mm
STEP_DOWN     = 3.0   # mm


def print_commands(commands: list) -> None:
    for cmd in commands:
        op = cmd[0]
        if op == "rapid":
            print(f"  RAPID   X{cmd[1]:.4f} Y{cmd[2]:.4f}")
        elif op == "plunge":
            print(f"  PLUNGE  Z{cmd[1]:.4f}")
        elif op == "cut":
            print(f"  CUT     X{cmd[1]:.4f} Y{cmd[2]:.4f}")
        elif op == "retract":
            print(f"  RETRACT Z{cmd[1]:.4f}")


def main():
    if not os.path.exists(SAMPLE_FILE):
        print(f"Sample file not found: '{SAMPLE_FILE}'")
        print("Run  python samples/generate_sample.py  first.")
        sys.exit(1)

    entities = load_dxf(SAMPLE_FILE, debug=False)
    result   = detect_contours(entities)
    profiles = result["closed_profiles"]

    if not profiles:
        print("No closed profiles found in sample DXF.")
        sys.exit(0)

    step_over = TOOL_DIAMETER * 0.6
    print(f"tool_diameter={TOOL_DIAMETER} mm  step_over={step_over} mm")
    print(f"cut_z={CUT_Z} mm  step_down={STEP_DOWN} mm")

    profile  = profiles[0]
    polygon  = _profile_to_polygon(profile)

    commands = generate_pocket_toolpath(
        [profile],
        tool_diameter=TOOL_DIAMETER,
        cut_z=CUT_Z,
        step_down=STEP_DOWN,
    )

    cut_cmds   = [cmd for cmd in commands if cmd[0] == "cut"]
    plunges    = [cmd for cmd in commands if cmd[0] == "plunge"]
    rapids     = [cmd for cmd in commands if cmd[0] == "rapid"]
    layers     = len(plunges)
    clipped    = len(cut_cmds)          # segments that passed the polygon clip
    invalid    = count_invalid_segments(polygon, commands)

    print(f"\nTotal commands   : {len(commands)}")
    print(f"Clipped segments : {clipped}  (passed polygon boundary test)")
    print(f"Invalid segments : {invalid}  (should be zero)")
    print(f"Cutting layers   : {layers}")
    print(f"RAPID moves      : {len(rapids)}  (1 per layer expected for convex shape)")

    assert len(commands) > 0,  "No commands generated"
    assert clipped > 0,        "No cut moves generated"
    assert invalid == 0,       f"{invalid} cut move(s) went outside the contour!"
    assert len(rapids) == layers, \
        f"Expected {layers} RAPID(s) (one per layer), got {len(rapids)}"

    print("\n--- Commands ---")
    print_commands(commands)
    print("\nAll assertions passed.")


if __name__ == "__main__":
    main()

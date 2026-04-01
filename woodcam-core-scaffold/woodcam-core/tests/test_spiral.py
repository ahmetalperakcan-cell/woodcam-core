"""
tests/test_spiral.py

Demonstrates inward-spiral pocket toolpath generation.

Run from the project root:
    python tests/test_spiral.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf
from core.recognition.contour_detector import detect_contours
from core.toolpath.spiral_pocket import generate_spiral_toolpath, loop_count

SAMPLE_FILE   = "samples/test.dxf"
TOOL_DIAMETER = 6.0    # mm
CUT_Z         = -5.0   # mm
STEP_DOWN     = 2.5    # mm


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

    step_over  = TOOL_DIAMETER * 0.6
    loops      = loop_count(profiles[:1], TOOL_DIAMETER)

    print(f"tool_diameter={TOOL_DIAMETER} mm  step_over={step_over:.4f} mm")
    print(f"cut_z={CUT_Z} mm  step_down={STEP_DOWN} mm")
    print(f"Offset loops per depth layer : {loops}")

    commands = generate_spiral_toolpath(
        profiles[:1],
        tool_diameter=TOOL_DIAMETER,
        cut_z=CUT_Z,
        step_down=STEP_DOWN,
    )

    plunges = [c for c in commands if c[0] == "plunge"]
    cuts    = [c for c in commands if c[0] == "cut"]
    rapids  = [c for c in commands if c[0] == "rapid"]

    print(f"\nTotal commands : {len(commands)}")
    print(f"Depth layers   : {len(plunges)}")
    print(f"CUT moves      : {len(cuts)}")
    print(f"RAPID moves    : {len(rapids)}  (1 per depth layer)")

    assert loops > 0,        "No spiral loops generated"
    assert len(commands) > 0, "No commands generated"
    assert len(cuts) > 0,     "No cut moves generated"
    assert len(rapids) == len(plunges), \
        f"Expected {len(plunges)} RAPID(s), got {len(rapids)}"

    print("\n--- Commands ---")
    print_commands(commands)
    print("\nAll assertions passed.")


if __name__ == "__main__":
    main()

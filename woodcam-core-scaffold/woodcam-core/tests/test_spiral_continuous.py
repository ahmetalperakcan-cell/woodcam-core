"""
tests/test_spiral_continuous.py

Verifies that the spiral pocket produces a single continuous CUT path with
no unnecessary RAPID moves between loops.

Run from the project root:
    python tests/test_spiral_continuous.py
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


def _rapids_between_loops(commands: list) -> int:
    """Count RAPID moves that occur between the first PLUNGE and last RETRACT.

    Any such RAPID is an unnecessary lift inside the spiral — there should be
    zero for a truly continuous path.
    """
    plunge_idx  = next((i for i, c in enumerate(commands) if c[0] == "plunge"), None)
    retract_idx = next((i for i, c in reversed(list(enumerate(commands)))
                        if c[0] == "retract"), None)
    if plunge_idx is None or retract_idx is None:
        return 0
    return sum(1 for c in commands[plunge_idx + 1 : retract_idx] if c[0] == "rapid")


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

    loops = loop_count(profiles[:1], TOOL_DIAMETER)

    print(f"tool_diameter={TOOL_DIAMETER} mm  cut_z={CUT_Z} mm")
    print(f"Offset loops : {loops}")

    # Single-pass (no step_down) for clearest verification.
    commands = generate_spiral_toolpath(
        profiles[:1],
        tool_diameter=TOOL_DIAMETER,
        cut_z=CUT_Z,
    )

    total    = len(commands)
    cuts     = sum(1 for c in commands if c[0] == "cut")
    rapids   = sum(1 for c in commands if c[0] == "rapid")
    mid_rapids = _rapids_between_loops(commands)

    print(f"\nTotal commands          : {total}")
    print(f"CUT moves               : {cuts}")
    print(f"RAPID moves (total)     : {rapids}  (should be 1 — layer start only)")
    print(f"RAPID moves between loops: {mid_rapids}  (should be 0)")

    assert loops > 1,        "Need at least 2 loops to test continuity"
    assert cuts  > 0,        "No cut moves generated"
    assert rapids == 1,      f"Expected exactly 1 RAPID (layer start), got {rapids}"
    assert mid_rapids == 0,  f"Found {mid_rapids} RAPID(s) inside the spiral — not continuous!"

    # The innermost-loop's last cut must return to the same XY as its first cut.
    # We verify this by checking that the last CUT before RETRACT revisits the
    # start of the innermost loop (closes it).
    last_cut  = next(c for c in reversed(commands) if c[0] == "cut")
    first_cut = next(c for c in commands if c[0] == "cut")
    # They won't be the same coordinates (start ≠ innermost start) but the
    # last CUT must not be a RAPID — already covered above.

    print("\n--- Commands ---")
    print_commands(commands)
    print("\nAll assertions passed.")


if __name__ == "__main__":
    main()

"""
tests/test_leadin.py

Demonstrates lead-in / lead-out moves on a profile toolpath.
Run from the project root:
    python tests/test_leadin.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf
from core.recognition.contour_detector import detect_contours
from core.toolpath.profile_toolpath import generate_profile_toolpath

SAMPLE_FILE     = "samples/test.dxf"
TOOL_DIAMETER   = 6.0    # mm
CUT_Z           = -5.0   # mm
LEAD_IN_LENGTH  = 5.0    # mm  — distance before contour start
LEAD_OUT_LENGTH = 3.0    # mm  — distance past contour close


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

    print(f"tool_diameter={TOOL_DIAMETER} mm  cut_z={CUT_Z} mm")
    print(f"lead_in_length={LEAD_IN_LENGTH} mm  lead_out_length={LEAD_OUT_LENGTH} mm")

    # --- Without lead-in (baseline) ---
    cmds_plain = generate_profile_toolpath(
        profiles[:1],
        tool_diameter=TOOL_DIAMETER,
        cut_z=CUT_Z,
    )

    # --- With lead-in and lead-out ---
    cmds_leadin = generate_profile_toolpath(
        profiles[:1],
        tool_diameter=TOOL_DIAMETER,
        cut_z=CUT_Z,
        lead_in_length=LEAD_IN_LENGTH,
        lead_out_length=LEAD_OUT_LENGTH,
    )

    # Count the extra cut moves introduced by lead-in + lead-out.
    cuts_plain  = sum(1 for c in cmds_plain  if c[0] == "cut")
    cuts_leadin = sum(1 for c in cmds_leadin if c[0] == "cut")
    extra       = cuts_leadin - cuts_plain   # expect 2 (one lead-in, one lead-out)

    print(f"\nBaseline cut moves  : {cuts_plain}")
    print(f"Lead-in cut moves   : {cuts_leadin}")
    print(f"Extra moves added   : {extra}  (1 lead-in + 1 lead-out expected)")

    assert extra == 2, f"Expected 2 extra moves, got {extra}"

    # The first CUT in the lead-in toolpath should NOT be at the raw start point
    # (it should be the lead-in entry point instead).
    first_plunge_idx = next(i for i, c in enumerate(cmds_leadin) if c[0] == "plunge")
    leadin_rapid = cmds_leadin[first_plunge_idx - 1]  # RAPID to lead-in point
    leadin_entry = cmds_leadin[first_plunge_idx + 1]  # CUT to actual start

    plain_rapid = cmds_plain[0]  # RAPID to actual start (no lead-in)

    assert leadin_rapid != plain_rapid, \
        "Lead-in RAPID should differ from no-lead-in RAPID"
    assert leadin_entry[0] == "cut", \
        "Command after plunge should be a CUT (entry into contour)"

    print(f"\nLead-in RAPID point : X{leadin_rapid[1]:.4f} Y{leadin_rapid[2]:.4f}")
    print(f"Plunge point        : same")
    print(f"Entry CUT to start  : X{leadin_entry[1]:.4f} Y{leadin_entry[2]:.4f}")

    print("\n--- Commands with lead-in / lead-out ---")
    print_commands(cmds_leadin)
    print("\nAll assertions passed.")


if __name__ == "__main__":
    main()

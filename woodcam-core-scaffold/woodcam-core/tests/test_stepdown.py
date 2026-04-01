"""
tests/test_stepdown.py

Demonstrates step-down cutting: the contour is repeated at each incremental
depth until the final cut depth is reached.

Run from the project root:
    python tests/test_stepdown.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf
from core.recognition.contour_detector import detect_contours
from core.toolpath.profile_toolpath import generate_profile_toolpath, _layer_depths

SAMPLE_FILE = "samples/test.dxf"
CUT_Z       = -6.0   # final depth  (mm)
STEP_DOWN   =  2.0   # depth per pass (mm)


def print_commands(commands: list) -> None:
    for cmd in commands:
        op = cmd[0]
        if op == "rapid":
            print(f"  RAPID  X{cmd[1]:.4f} Y{cmd[2]:.4f}")
        elif op == "plunge":
            print(f"  PLUNGE Z{cmd[1]:.4f}")
        elif op == "cut":
            print(f"  CUT    X{cmd[1]:.4f} Y{cmd[2]:.4f}")
        elif op == "retract":
            print(f"  RETRACT Z{cmd[1]:.4f}")


def main():
    # --- Layer depth calculation (no DXF needed) ---
    depths = _layer_depths(cut_z=CUT_Z, step_down=STEP_DOWN)
    print(f"cut_z={CUT_Z}, step_down={STEP_DOWN}")
    print(f"Layer depths ({len(depths)} layers): {depths}")
    assert depths[-1] == CUT_Z, "Last layer must reach exact cut depth"

    # --- Toolpath with step-down from a real DXF ---
    if not os.path.exists(SAMPLE_FILE):
        print(f"\nSample file not found: '{SAMPLE_FILE}'")
        print("Run  python samples/generate_sample.py  first.")
        print("Skipping DXF-based test.")
        return

    entities = load_dxf(SAMPLE_FILE, debug=False)
    result   = detect_contours(entities)
    profiles = result["closed_profiles"]

    if not profiles:
        print("No closed profiles found in sample DXF.")
        return

    commands = generate_profile_toolpath(
        profiles[:1],        # use first profile only
        cut_z=CUT_Z,
        step_down=STEP_DOWN,
    )

    plunge_depths = [cmd[1] for cmd in commands if cmd[0] == "plunge"]
    layer_count   = len(plunge_depths)

    print(f"\nGenerated {len(commands)} commands, {layer_count} cutting layers")
    print(f"Plunge depths per layer: {plunge_depths}")
    assert layer_count == len(depths), \
        f"Expected {len(depths)} layers, got {layer_count}"
    assert plunge_depths[-1] == CUT_Z, "Last plunge must reach exact cut_z"

    print(f"\n--- Commands (profile 1, {layer_count} layers) ---")
    print_commands(commands)
    print("\nAll assertions passed.")


if __name__ == "__main__":
    main()

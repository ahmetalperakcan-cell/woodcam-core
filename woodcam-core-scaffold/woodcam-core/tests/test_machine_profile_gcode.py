"""
tests/test_machine_profile_gcode.py

End-to-end test: DXF → contours → toolpath → G-code using a machine profile.
Run from the project root:
    python tests/test_machine_profile_gcode.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf
from core.recognition.contour_detector import detect_contours
from core.toolpath.profile_toolpath import generate_profile_toolpath
from core.machine.load_machine_profile import load_machine_profile
from core.post.gcode_generator import generate_gcode

SAMPLE_FILE  = "samples/test.dxf"
PROFILE_FILE = "data/machine_profiles/default_wood_router.json"


def main():
    if not os.path.exists(SAMPLE_FILE):
        print(f"Error: sample file not found: '{SAMPLE_FILE}'")
        print("Run  python samples/generate_sample.py  first.")
        sys.exit(1)

    if not os.path.exists(PROFILE_FILE):
        print(f"Error: machine profile not found: '{PROFILE_FILE}'")
        sys.exit(1)

    entities = load_dxf(SAMPLE_FILE, debug=False)
    print(f"Imported entities : {len(entities)}")

    result = detect_contours(entities)
    print(f"Closed profiles   : {len(result['closed_profiles'])}")

    commands = generate_profile_toolpath(result["closed_profiles"])
    print(f"Toolpath commands : {len(commands)}")

    profile = load_machine_profile(PROFILE_FILE)
    print(f"Machine profile   : {profile['name']}")

    gcode = generate_gcode(commands, profile=profile)
    print(f"\n--- G-code output ({len(gcode)} lines) ---")
    print("\n".join(gcode))


if __name__ == "__main__":
    main()

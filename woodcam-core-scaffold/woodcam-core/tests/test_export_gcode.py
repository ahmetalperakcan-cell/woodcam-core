"""
tests/test_export_gcode.py

End-to-end test: DXF → contours → toolpath → G-code → exported .nc file.
Run from the project root:
    python tests/test_export_gcode.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf
from core.recognition.contour_detector import detect_contours
from core.toolpath.profile_toolpath import generate_profile_toolpath
from core.post.gcode_generator import generate_gcode
from core.post.export_gcode import export_gcode

SAMPLE_FILE = "samples/test.dxf"
OUTPUT_FILE = "samples/output/test_output.nc"


def main():
    if not os.path.exists(SAMPLE_FILE):
        print(f"Error: sample file not found: '{SAMPLE_FILE}'")
        print("Run  python samples/generate_sample.py  first.")
        sys.exit(1)

    entities = load_dxf(SAMPLE_FILE, debug=False)
    print(f"Imported entities : {len(entities)}")

    result = detect_contours(entities)
    print(f"Closed profiles   : {len(result['closed_profiles'])}")

    commands = generate_profile_toolpath(result["closed_profiles"])
    print(f"Toolpath commands : {len(commands)}")

    gcode = generate_gcode(commands)
    print(f"G-code lines      : {len(gcode)}")

    export_gcode(gcode, OUTPUT_FILE)
    print("Success.")


if __name__ == "__main__":
    main()

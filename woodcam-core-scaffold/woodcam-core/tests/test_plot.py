"""
tests/test_plot.py

Smoke test for the DXF geometry visualizer.
Run from the project root:
    python tests/test_plot.py

A matplotlib window will open.  Close it to exit.
"""

import os
import sys

# Ensure project root is importable regardless of working directory.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf
from core.recognition.contour_detector import detect_contours
from core.toolpath.profile_toolpath import generate_profile_toolpath
from core.visualization.plot_toolpath import plot_toolpath

SAMPLE_FILE = "samples/test.dxf"


def main():
    if not os.path.exists(SAMPLE_FILE):
        print(f"Error: sample file not found: '{SAMPLE_FILE}'")
        print("Run  python samples/generate_sample.py  first.")
        sys.exit(1)

    entities = load_dxf(SAMPLE_FILE, debug=False)
    print(f"Loaded {len(entities)} geometry object(s)")

    result = detect_contours(entities)
    print(f"Closed profiles: {len(result['closed_profiles'])}  "
          f"Open paths: {len(result['open_paths'])}")

    commands = generate_profile_toolpath(result["closed_profiles"])
    print(f"Toolpath commands: {len(commands)} — opening plot window…")

    plot_toolpath(entities, commands, title="woodcam-core — Geometry + Toolpath")


if __name__ == "__main__":
    main()

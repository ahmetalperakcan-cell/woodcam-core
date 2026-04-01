"""
tests/test_contours.py

Smoke test for the DXF importer + contour detector pipeline.
Run from the project root:
    python tests/test_contours.py
"""

import os
import sys

# Ensure project root (parent of tests/) is on the path so 'core' is importable
# regardless of the working directory the script is launched from.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf
from core.recognition.contour_detector import detect_contours

SAMPLE_FILE = "samples/test.dxf"


def main():
    entities = load_dxf(SAMPLE_FILE, debug=False)
    print(f"Imported entities : {len(entities)}")

    result = detect_contours(entities, debug=True)

    open_paths = result["open_paths"]
    closed_profiles = result["closed_profiles"]

    print(f"Open paths        : {len(open_paths)}")
    print(f"Closed profiles   : {len(closed_profiles)}")

    if closed_profiles:
        print("\n--- First 3 closed profiles ---")
        for i, profile in enumerate(closed_profiles[:3]):
            seg_count = len(profile.path.segments)
            print(f"  [{i}] {seg_count} segment(s)  is_clockwise={profile.is_clockwise}")

    if open_paths:
        print("\n--- First 3 open paths ---")
        for i, path in enumerate(open_paths[:3]):
            seg_count = len(path.segments)
            first = path.segments[0]
            print(f"  [{i}] {seg_count} segment(s)  starts at ({first.start.x:.4f}, {first.start.y:.4f})")


if __name__ == "__main__":
    main()

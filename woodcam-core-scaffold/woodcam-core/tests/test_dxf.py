"""
tests/test_dxf.py

Quick smoke test for the phase-1 DXF importer.
Run from the project root:
    python tests/test_dxf.py
"""

import os
import sys

# Ensure project root (parent of tests/) is on the path so 'core' is importable
# regardless of the working directory the script is launched from.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf

SAMPLE_FILE = "samples/test.dxf"


def main():
    if not os.path.exists(SAMPLE_FILE):
        print(f"Error: sample file not found: '{SAMPLE_FILE}'")
        print("Place a DXF file at that path and re-run.")
        sys.exit(1)

    geometries = load_dxf(SAMPLE_FILE, debug=True)

    print(f"\nTotal geometry objects: {len(geometries)}")
    print("First 10 geometries:")
    for item in geometries[:10]:
        print(" ", item)


if __name__ == "__main__":
    main()

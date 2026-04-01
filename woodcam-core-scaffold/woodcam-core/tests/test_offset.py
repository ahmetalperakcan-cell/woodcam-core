"""
tests/test_offset.py

Shows before/after segment vertices for a closed profile after tool offset.
Run from the project root:
    python tests/test_offset.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf
from core.recognition.contour_detector import detect_contours
from core.toolpath.offset import offset_polygon

SAMPLE_FILE  = "samples/test.dxf"
TOOL_DIAMETER = 6.0  # mm


def print_segments(label: str, segments: list) -> None:
    print(f"\n--- {label} ({len(segments)} segments) ---")
    for i, seg in enumerate(segments):
        print(f"  [{i}] ({seg.start.x:.4f}, {seg.start.y:.4f})"
              f" → ({seg.end.x:.4f}, {seg.end.y:.4f})")


def main():
    if not os.path.exists(SAMPLE_FILE):
        print(f"Error: sample file not found: '{SAMPLE_FILE}'")
        print("Run  python samples/generate_sample.py  first.")
        sys.exit(1)

    entities = load_dxf(SAMPLE_FILE, debug=False)
    result   = detect_contours(entities)

    profiles = result["closed_profiles"]
    if not profiles:
        print("No closed profiles found.")
        sys.exit(0)

    # Use the first closed profile (the square).
    profile  = profiles[0]
    original = profile.path.segments

    outside = offset_polygon(original, TOOL_DIAMETER, direction="outside")
    inside  = offset_polygon(original, TOOL_DIAMETER, direction="inside")

    print(f"Tool diameter: {TOOL_DIAMETER} mm  (offset = {TOOL_DIAMETER/2} mm)")
    print_segments("Original profile", original)
    print_segments(f"Outside offset (+{TOOL_DIAMETER/2} mm)", outside)
    print_segments(f"Inside  offset (-{TOOL_DIAMETER/2} mm)", inside)


if __name__ == "__main__":
    main()

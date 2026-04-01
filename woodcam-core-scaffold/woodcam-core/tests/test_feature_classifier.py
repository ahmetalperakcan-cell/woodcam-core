"""
tests/test_feature_classifier.py

Smoke test for the full DXF → contour detection → feature classification pipeline,
including CIRCLE entity hole detection.

Run from the project root:
    python tests/test_feature_classifier.py
"""

import os
import sys

# Ensure project root is on the path so 'core' is importable.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf
from core.recognition.contour_detector import detect_contours
from core.recognition.feature_classifier import classify_all_features

SAMPLE_FILE = "samples/test.dxf"


def _profile_summary(profile) -> str:
    """One-line description of a ClosedProfile."""
    segs = len(profile.path.segments)
    xs = [s.start.x for s in profile.path.segments] + [s.end.x for s in profile.path.segments]
    ys = [s.start.y for s in profile.path.segments] + [s.end.y for s in profile.path.segments]
    x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
    w, h = x2 - x1, y2 - y1
    return (
        f"{segs} segment(s)  "
        f"bbox=({x1:.3f},{y1:.3f})→({x2:.3f},{y2:.3f})  "
        f"size={w:.3f}×{h:.3f}"
    )


def _outer_bbox(outer_profiles: list):
    """Return (x_min, y_min) of the first outer profile, or (0, 0) if absent."""
    if not outer_profiles:
        return 0.0, 0.0
    segs = outer_profiles[0].path.segments
    xs = [s.start.x for s in segs] + [s.end.x for s in segs]
    ys = [s.start.y for s in segs] + [s.end.y for s in segs]
    return min(xs), min(ys)


def _hole_summary(hole: dict, outer_x_min: float, outer_y_min: float) -> str:
    """Multi-line description of a hole dict."""
    cx, cy = hole["center"]
    r = hole["radius"]
    local_x = cx - outer_x_min
    local_y = cy - outer_y_min
    return (
        f"  abs  center : ({cx:.3f}, {cy:.3f})\n"
        f"  local center : ({local_x:.3f}, {local_y:.3f})  "
        f"[relative to outer bbox min ({outer_x_min:.3f}, {outer_y_min:.3f})]\n"
        f"  radius       : {r:.3f}\n"
        f"  diameter     : {r * 2:.3f}"
    )


def main():
    # ── Load DXF ──────────────────────────────────────────────────────────────
    entities = load_dxf(SAMPLE_FILE, debug=False)
    print(f"Imported entities   : {len(entities)}")

    # ── Detect contours ───────────────────────────────────────────────────────
    contour_result = detect_contours(entities, debug=False)
    closed_profiles = contour_result["closed_profiles"]
    print(f"Closed profiles     : {len(closed_profiles)}")

    # ── Classify features (with CIRCLE hole detection) ────────────────────────
    features = classify_all_features(entities, closed_profiles)

    outer   = features["outer"]
    pockets = features["pockets"]
    holes   = features["holes"]

    print()
    print(f"Outer profile count : {len(outer)}")
    print(f"Pocket count        : {len(pockets)}")
    print(f"Hole count          : {len(holes)}")

    # ── First item from each non-empty category ───────────────────────────────
    if outer:
        print(f"\n--- First outer profile ---")
        print(f"  {_profile_summary(outer[0])}")

    if pockets:
        print(f"\n--- First pocket ---")
        print(f"  {_profile_summary(pockets[0])}")

    if holes:
        ox_min, oy_min = _outer_bbox(outer)
        print(f"\n--- Holes ({len(holes)}) ---")
        for i, hole in enumerate(holes):
            print(f"  [hole {i}]")
            print(_hole_summary(hole, ox_min, oy_min))


if __name__ == "__main__":
    main()

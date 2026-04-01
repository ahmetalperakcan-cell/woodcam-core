"""
core/recognition/feature_classifier.py

Classifies detected closed profiles into:
  - outer_profiles : the largest enclosing closed profile(s)
  - pockets        : closed profiles contained within an outer profile
  - holes          : small, near-circular profiles contained within an outer profile

Phase 1 uses bounding-box containment and aspect-ratio circularity only.
No heavy geometry libraries required.

INPUT:
    closed_profiles — list[ClosedProfile] from detect_contours()

RETURN:
    {
        "outer_profiles": list[ClosedProfile],
        "pockets":        list[ClosedProfile],
        "holes":          list[ClosedProfile],
    }
"""

import logging
from typing import Any, Dict, List, Tuple, Union

from core.contracts.geometry import Arc, ClosedProfile

logger = logging.getLogger(__name__)

# A bounding box is (x_min, y_min, x_max, y_max).
BBox = Tuple[float, float, float, float]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def classify_features(
    closed_profiles: List[ClosedProfile],
    circularity_threshold: float = 0.85,
) -> Dict[str, List[ClosedProfile]]:
    """Classify closed profiles into outer profiles, pockets, and holes.

    Rules
    -----
    1. The profile with the largest bounding-box area is the outer profile.
    2. Every other profile whose bounding box lies fully inside the outer
       profile's bounding box is a candidate for pocket or hole:
         - near-circular (aspect ratio >= ``circularity_threshold``) → hole
         - otherwise → pocket
    3. Profiles that fall outside the outer profile's bounding box are treated
       as additional outer profiles (multi-part layouts).

    Args:
        closed_profiles:       All closed profiles from contour detection.
        circularity_threshold: Min aspect ratio (min_dim / max_dim) to
                               consider a profile near-circular (hole).

    Returns:
        Dict with keys "outer_profiles", "pockets", "holes".
    """
    empty: Dict[str, List[ClosedProfile]] = {
        "outer_profiles": [],
        "pockets": [],
        "holes": [],
    }

    if not closed_profiles:
        return empty

    bboxes = [_bbox(p) for p in closed_profiles]
    areas = [_bbox_area(b) for b in bboxes]

    # Largest bounding-box area → outer profile
    largest_idx = areas.index(max(areas))
    outer_profile = closed_profiles[largest_idx]
    outer_bbox = bboxes[largest_idx]

    outer_profiles: List[ClosedProfile] = [outer_profile]
    pockets: List[ClosedProfile] = []
    holes: List[ClosedProfile] = []

    for i, profile in enumerate(closed_profiles):
        if i == largest_idx:
            continue

        bbox = bboxes[i]

        if _bbox_contains(outer_bbox, bbox):
            if _is_near_circular(bbox, circularity_threshold):
                holes.append(profile)
            else:
                pockets.append(profile)
        else:
            # Outside the primary outer profile → treat as another outer profile
            outer_profiles.append(profile)

    logger.info(
        "classify_features: outer=%d  pockets=%d  holes=%d",
        len(outer_profiles),
        len(pockets),
        len(holes),
    )

    return {
        "outer_profiles": outer_profiles,
        "pockets": pockets,
        "holes": holes,
    }


def classify_all_features(
    entities: list,
    closed_profiles: List[ClosedProfile],
    circularity_threshold: float = 0.85,
) -> Dict[str, list]:
    """Extended classifier that also detects DXF CIRCLE entities as holes.

    Calls the existing ``classify_features`` for closed-profile logic
    (outer profiles, pockets, near-circular polyline holes) unchanged, then
    additionally scans *entities* for full-circle ``Arc`` objects and promotes
    them to the holes list when they lie inside the outer profile bounding box.

    Near-circular ``ClosedProfile`` holes produced by ``classify_features`` are
    also converted to the ``{center, radius}`` dict format.

    Args:
        entities:              Raw geometry list from the DXF importer.
        closed_profiles:       Closed profiles from ``detect_contours``.
        circularity_threshold: Passed through to ``classify_features``.

    Returns:
        {
            "outer":   list[ClosedProfile],
            "pockets": list[ClosedProfile],
            "holes":   list[dict]  — each dict: {"center": [x, y], "radius": r}
        }
    """
    base = classify_features(closed_profiles, circularity_threshold)

    outer_profiles: List[ClosedProfile] = base["outer_profiles"]
    pockets: List[ClosedProfile] = base["pockets"]

    # Convert near-circular ClosedProfile holes → {center, radius} dicts.
    holes: List[Dict[str, Any]] = [
        _profile_to_hole_dict(p) for p in base["holes"]
    ]

    # Determine the outer bounding box (used to filter contained-only circles).
    outer_bbox: Tuple[float, float, float, float] | None = (
        _bbox(outer_profiles[0]) if outer_profiles else None
    )

    # Scan raw entities for full-circle Arcs (DXF CIRCLE).
    for entity in entities:
        if _is_full_circle_arc(entity):
            hole_dict = {
                "center": [entity.center.x, entity.center.y],
                "radius": entity.radius,
            }
            # Only add if it fits inside the outer profile.
            if outer_bbox is None or _point_in_bbox(
                entity.center.x, entity.center.y, outer_bbox
            ):
                holes.append(hole_dict)

    logger.info(
        "classify_all_features: outer=%d  pockets=%d  holes=%d",
        len(outer_profiles),
        len(pockets),
        len(holes),
    )

    return {
        "outer": outer_profiles,
        "pockets": pockets,
        "holes": holes,
    }


# ---------------------------------------------------------------------------
# Geometry helpers  (pure functions, no external dependencies)
# ---------------------------------------------------------------------------

def _bbox(profile: ClosedProfile) -> BBox:
    """Return the axis-aligned bounding box of a closed profile."""
    xs: List[float] = []
    ys: List[float] = []
    for seg in profile.path.segments:
        xs.append(seg.start.x)
        xs.append(seg.end.x)
        ys.append(seg.start.y)
        ys.append(seg.end.y)
    return min(xs), min(ys), max(xs), max(ys)


def _bbox_area(bbox: BBox) -> float:
    """Return width × height of a bounding box."""
    x1, y1, x2, y2 = bbox
    return (x2 - x1) * (y2 - y1)


def _bbox_contains(outer: BBox, inner: BBox) -> bool:
    """Return True if *inner* bbox lies fully inside *outer* bbox."""
    ox1, oy1, ox2, oy2 = outer
    ix1, iy1, ix2, iy2 = inner
    return ox1 <= ix1 and oy1 <= iy1 and ix2 <= ox2 and iy2 <= oy2


def _is_near_circular(bbox: BBox, threshold: float) -> bool:
    """Return True when the bbox aspect ratio suggests a near-circular shape.

    Aspect ratio = min(width, height) / max(width, height).
    A perfect circle/square gives 1.0; very elongated shapes give values near 0.
    """
    x1, y1, x2, y2 = bbox
    w = x2 - x1
    h = y2 - y1
    if w <= 0 or h <= 0:
        return False
    return min(w, h) / max(w, h) >= threshold


def _is_full_circle_arc(entity: object) -> bool:
    """Return True if *entity* is an Arc that represents a full 360° circle."""
    if not isinstance(entity, Arc):
        return False
    return (
        abs(entity.start_angle - 0.0) < 1e-6
        and abs(entity.end_angle - 360.0) < 1e-6
    )


def _point_in_bbox(x: float, y: float, bbox: BBox) -> bool:
    """Return True if the point (x, y) is inside *bbox*."""
    x1, y1, x2, y2 = bbox
    return x1 <= x <= x2 and y1 <= y <= y2


def _profile_to_hole_dict(profile: ClosedProfile) -> Dict[str, Any]:
    """Convert a near-circular ClosedProfile to a {center, radius} dict.

    Center is estimated as the bounding-box midpoint; radius as half the
    larger dimension — a good approximation for near-circular polylines.
    """
    x1, y1, x2, y2 = _bbox(profile)
    cx = (x1 + x2) / 2.0
    cy = (y1 + y2) / 2.0
    radius = max(x2 - x1, y2 - y1) / 2.0
    return {"center": [cx, cy], "radius": radius}

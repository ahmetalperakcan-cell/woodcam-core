"""
core/toolpath/rest.py

Rest machining — cut only the material left by a previous (larger) tool.

Concept
-------
A large tool clears the bulk of a pocket but cannot reach tight corners: its
corner radius equals its own radius.  A smaller finishing tool then targets
only those uncut "rest" regions.

Algorithm (v1)
--------------
1.  Compute **prev_inset_polygon**: the original boundary shrunk inward by
    ``previous_tool_radius`` — this is the region the large tool's *centre*
    could travel.
2.  A point in the pocket is **cleared** by the large tool if its distance to
    the ``prev_inset_polygon area`` is ≤ ``previous_tool_radius``.
    - If the point is *inside* the inset polygon its distance is 0 (cleared).
    - If it is *outside* the inset polygon its distance is the shortest
      distance to any polygon edge; it is cleared iff that distance ≤ radius.
3.  A point is in the **rest zone** if it is:
    - Inside the original pocket polygon, AND
    - NOT cleared by the large tool (distance to prev_inset_polygon > prev_r).
4.  Scan lines spaced by ``step_over = current_tool_diameter * 0.5`` are
    clipped to the rest zone using point sampling at a resolution of
    ``current_tool_diameter * 0.1``.  Consecutive "rest" samples are grouped
    into spans and emitted as cut moves.

When the large tool is too big to enter the pocket (prev_inset_polygon is
invalid), the entire pocket is treated as rest material and the full pocket
area is returned.

Output command format
---------------------
    ("rapid",   x, y)
    ("plunge",  z)
    ("cut",     x, y)
    ("retract", z)

Notes
-----
- Only ``Segment`` edges are supported (phase-1 limitation).
- Profiles are normalised to CCW before processing.
- The small tool also gets a wall-clearance inset (shrunk by
  ``current_tool_radius``) so it does not gouge the finished profile wall.
"""

import math
from dataclasses import dataclass
from typing import List, Optional, Tuple

from core.contracts.geometry import ClosedProfile, Point, Segment
from core.toolpath.offset import _offset_vertices
from core.toolpath.profile_toolpath import SAFE_Z, CUT_Z, _layer_depths

Command = Tuple


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class RestRegion:
    """A single rest-material span on one scan line."""
    y: float
    x_start: float
    x_end: float

    @property
    def length(self) -> float:
        return self.x_end - self.x_start


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compute_rest_regions(
    profile: ClosedProfile,
    previous_tool_diameter: float,
    current_tool_diameter: float,
) -> List[RestRegion]:
    """Return all rest-material spans for a single profile.

    Args:
        profile:                 The pocket boundary.
        previous_tool_diameter:  Diameter of the tool that ran first (large).
        current_tool_diameter:   Diameter of the finishing tool (small).

    Returns:
        List of :class:`RestRegion` objects ordered bottom-to-top, left-to-right.
        Empty if no rest material exists (e.g. large tool already finished the
        pocket) or the profile is too small for the current tool.
    """
    prev_r = previous_tool_diameter / 2.0
    curr_r = current_tool_diameter / 2.0
    step_over = current_tool_diameter * 0.5
    sample_pitch = current_tool_diameter * 0.1

    vertices = _normalise_ccw(_profile_to_vertices(profile))
    if len(vertices) < 3:
        return []

    prev_inset = _shrink(vertices, prev_r)
    prev_inset_valid = _polygon_valid(prev_inset)

    regions: List[RestRegion] = []

    min_x = min(p.x for p in vertices)
    max_x = max(p.x for p in vertices)
    min_y = min(p.y for p in vertices)
    max_y = max(p.y for p in vertices)

    y = min_y + step_over / 2.0
    while y < max_y:
        x = min_x
        span_start: Optional[float] = None

        while x <= max_x + sample_pitch:
            pt = Point(x, y)
            in_pocket = _point_in_polygon(vertices, pt)
            if in_pocket:
                if prev_inset_valid:
                    cleared = _point_is_cleared(pt, prev_inset, prev_r)
                else:
                    # Large tool never touched the pocket → all rest material.
                    cleared = False
                in_rest = not cleared
            else:
                in_rest = False

            if in_rest:
                if span_start is None:
                    span_start = x
            else:
                if span_start is not None:
                    # Clamp span end slightly inside to avoid over-cut.
                    x_end = x - sample_pitch
                    if x_end > span_start:
                        regions.append(RestRegion(y, span_start, x_end))
                    span_start = None

            x += sample_pitch

        # Close any open span at the right boundary.
        if span_start is not None:
            regions.append(RestRegion(y, span_start, max_x))

        y += step_over

    return regions


def generate_rest_toolpath(
    profiles: List[ClosedProfile],
    previous_tool_diameter: float,
    current_tool_diameter: float,
    cut_z: float = CUT_Z,
    step_down: Optional[float] = None,
) -> List[Command]:
    """Generate a toolpath that cuts only the rest material in each profile.

    Args:
        profiles:                Pocket boundaries.
        previous_tool_diameter:  Diameter of the tool that ran first (large).
        current_tool_diameter:   Diameter of the finishing tool (small).
        cut_z:                   Final cutting depth (negative, e.g. ``-6``).
        step_down:               Axial depth per layer (positive).
                                 ``None`` = single full-depth pass.

    Returns:
        Flat list of command tuples.  Empty if no rest material was found.
    """
    if previous_tool_diameter <= current_tool_diameter:
        raise ValueError(
            "previous_tool_diameter must be larger than current_tool_diameter "
            "for rest machining to make sense"
        )

    depths = _layer_depths(cut_z, step_down) if step_down is not None else [cut_z]
    commands: List[Command] = []

    for profile in profiles:
        regions = compute_rest_regions(
            profile, previous_tool_diameter, current_tool_diameter
        )
        if not regions:
            continue

        # Group regions by Y row for efficient emission.
        rows: dict = {}
        for r in regions:
            rows.setdefault(r.y, []).append(r)

        sorted_ys = sorted(rows.keys())

        for layer_z in depths:
            _emit_layer(sorted_ys, rows, layer_z, commands)

    return commands


def rest_stats(
    regions: List[RestRegion],
    commands: List[Command],
) -> dict:
    """Summarise a rest machining result.

    Args:
        regions:  Output of :func:`compute_rest_regions`.
        commands: Output of :func:`generate_rest_toolpath`.

    Returns:
        Dictionary::

            {
              "region_count":       int,
              "total_rest_length_mm": float,
              "cut_command_count":  int,
              "rapid_command_count": int,
            }
    """
    return {
        "region_count":         len(regions),
        "total_rest_length_mm": round(sum(r.length for r in regions), 3),
        "cut_command_count":    sum(1 for c in commands if c[0] == "cut"),
        "rapid_command_count":  sum(1 for c in commands if c[0] == "rapid"),
    }


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

def _profile_to_vertices(profile: ClosedProfile) -> List[Point]:
    return [s.start for s in profile.path.segments if isinstance(s, Segment)]


def _normalise_ccw(vertices: List[Point]) -> List[Point]:
    if _signed_area(vertices) < 0:
        return list(reversed(vertices))
    return vertices


def _shrink(vertices: List[Point], distance: float) -> List[Point]:
    return _offset_vertices(vertices, -distance)


def _polygon_valid(vertices: List[Point]) -> bool:
    return len(vertices) >= 3 and _signed_area(vertices) > 0.0


def _signed_area(vertices: List[Point]) -> float:
    n = len(vertices)
    area = 0.0
    for i in range(n):
        j = (i + 1) % n
        area += vertices[i].x * vertices[j].y
        area -= vertices[j].x * vertices[i].y
    return area / 2.0


def _point_in_polygon(polygon: List[Point], pt: Point) -> bool:
    """Even-odd ray-casting in-polygon test."""
    n = len(polygon)
    inside = False
    x, y = pt.x, pt.y
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i].x, polygon[i].y
        xj, yj = polygon[j].x, polygon[j].y
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    return inside


def _dist_point_to_segment(pt: Point, a: Point, b: Point) -> float:
    """Shortest distance from ``pt`` to the line segment a→b."""
    dx, dy = b.x - a.x, b.y - a.y
    len_sq = dx * dx + dy * dy
    if len_sq == 0:
        return math.hypot(pt.x - a.x, pt.y - a.y)
    t = max(0.0, min(1.0, ((pt.x - a.x) * dx + (pt.y - a.y) * dy) / len_sq))
    cx = a.x + t * dx
    cy = a.y + t * dy
    return math.hypot(pt.x - cx, pt.y - cy)


def _dist_to_polygon_boundary(pt: Point, polygon: List[Point]) -> float:
    """Minimum distance from ``pt`` to any edge of ``polygon``."""
    n = len(polygon)
    min_d = float("inf")
    for i in range(n):
        d = _dist_point_to_segment(pt, polygon[i], polygon[(i + 1) % n])
        if d < min_d:
            min_d = d
    return min_d


def _point_is_cleared(pt: Point, inset_polygon: List[Point], radius: float) -> bool:
    """Return True if ``pt`` was cleared by a tool whose centre moved within
    ``inset_polygon`` and whose cutting radius is ``radius``.

    A point is cleared when it lies inside OR within ``radius`` of the inset
    polygon area.
    """
    if _point_in_polygon(inset_polygon, pt):
        return True
    return _dist_to_polygon_boundary(pt, inset_polygon) <= radius


# ---------------------------------------------------------------------------
# Toolpath emission
# ---------------------------------------------------------------------------

def _emit_layer(
    sorted_ys: List[float],
    rows: dict,
    layer_z: float,
    commands: List[Command],
) -> None:
    """Emit one depth layer of rest machining moves (zigzag across rows)."""
    first_cut = True

    for row_idx, y in enumerate(sorted_ys):
        spans = sorted(rows[y], key=lambda r: r.x_start)
        # Alternate direction each row.
        if row_idx % 2 != 0:
            spans = [RestRegion(r.y, r.x_start, r.x_end) for r in reversed(spans)]
            spans = [RestRegion(r.y, r.x_end, r.x_start) for r in spans]

        for span in spans:
            x_start, x_end = span.x_start, span.x_end

            if first_cut:
                commands.append(("rapid", x_start, y))
                commands.append(("plunge", layer_z))
                first_cut = False
            else:
                commands.append(("rapid", x_start, y))

            commands.append(("cut", x_end, y))

    if not first_cut:
        commands.append(("retract", SAFE_Z))


# ---------------------------------------------------------------------------
# Tool-library integration
# ---------------------------------------------------------------------------

def generate_rest_from_tool(
    profiles: List[ClosedProfile],
    current_tool: "core.tools.tool_library.Tool",  # type: ignore[name-defined]
    previous_tool: "core.tools.tool_library.Tool",  # type: ignore[name-defined]
    cut_z: float,
) -> List[Command]:
    """Convenience wrapper — drive :func:`generate_rest_toolpath` from
    :class:`~core.tools.tool_library.Tool` objects.

    Example::

        from core.tools import DEFAULT_LIBRARY
        rough  = DEFAULT_LIBRARY.get("rough_12")
        detail = DEFAULT_LIBRARY.get("detail_4")
        cmds   = generate_rest_from_tool(profiles, detail, rough, cut_z=-6)
    """
    return generate_rest_toolpath(
        profiles,
        **current_tool.rest_kwargs(previous_tool=previous_tool, cut_z=cut_z),
    )

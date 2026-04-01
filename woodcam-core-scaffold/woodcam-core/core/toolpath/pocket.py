"""
core/toolpath/pocket.py

Generates a pocket (area-clearing) toolpath for a closed profile.

Strategy:
  - Compute the axis-aligned bounding box of the profile.
  - Sweep parallel horizontal lines spaced `step_over` apart.
  - For each scan line, clip it against the closed polygon (Sutherland-Hodgman
    x-intersection approach on a horizontal ray).
  - Alternate sweep direction each row (zigzag) to keep retracts minimal.
  - Output the same command tuples used by the rest of the toolpath layer.

Output commands:
    ("rapid",   x, y)
    ("plunge",  z)
    ("cut",     x, y)
    ("retract", z)

Only straight Segment edges are supported.  Arc edges are treated as straight
lines between their endpoints (phase-1 approximation).
"""

import math
from typing import List, Optional, Tuple

from core.contracts.geometry import Arc, ClosedProfile, Point, Segment
from core.toolpath.profile_toolpath import SAFE_Z, CUT_Z, _layer_depths

Command = Tuple


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_pocket_toolpath(
    profiles: List[ClosedProfile],
    tool_diameter: float,
    cut_z: float = CUT_Z,
    step_down: Optional[float] = None,
) -> List[Command]:
    """Generate a zigzag pocket toolpath for each closed profile.

    Args:
        profiles:      List of ClosedProfile objects to pocket.
        tool_diameter: Diameter of the cutting tool (mm).
        cut_z:         Final cutting depth (negative, e.g. -6).
        step_down:     Depth per pass (positive).  None = single pass.

    Returns:
        Flat list of command tuples.
    """
    step_over = tool_diameter * 0.6
    depths = _layer_depths(cut_z, step_down) if step_down is not None else [cut_z]
    commands: List[Command] = []

    for profile in profiles:
        polygon = _profile_to_polygon(profile)
        if len(polygon) < 3:
            continue

        scan_lines = _build_scan_lines(polygon, step_over)
        if not scan_lines:
            continue

        for layer_z in depths:
            _emit_layer(scan_lines, layer_z, commands)

    return commands


# ---------------------------------------------------------------------------
# Polygon helpers
# ---------------------------------------------------------------------------

def _profile_to_polygon(profile: ClosedProfile) -> List[Point]:
    """Extract an ordered list of vertices from a profile (Segment or Arc)."""
    pts: List[Point] = []
    for seg in profile.path.segments:
        if isinstance(seg, Segment):
            pts.append(seg.start)
        else:  # Arc — use the start point endpoint approximation
            pts.append(_arc_start(seg))
    return pts


def _arc_start(arc: Arc) -> Point:
    rad = math.radians(arc.start_angle)
    return Point(
        x=arc.center.x + arc.radius * math.cos(rad),
        y=arc.center.y + arc.radius * math.sin(rad),
    )


def _emit_layer(
    scan_lines: List[Tuple[float, List[Tuple[float, float]]]],
    layer_z: float,
    commands: List[Command],
) -> None:
    """Append commands for one depth layer, minimising RAPID moves.

    A RAPID is only emitted:
      - Once at the very start of the layer (to position + plunge).
      - When the end X of the previous segment doesn't match the start X of
        the next segment (gap in the zigzag, e.g. non-convex shape).

    In the common case (convex polygon, single span per row), adjacent rows
    share an X boundary, so the tool travels directly from one row to the next
    with a vertical CUT instead of a RAPID.
    """
    _TOL = 1e-9
    cur_x: Optional[float] = None
    at_depth = False

    for i, (y, segs) in enumerate(scan_lines):
        if not segs:
            continue
        # Alternate direction each row (zigzag).
        row = segs if i % 2 == 0 else [(x2, x1) for x1, x2 in reversed(segs)]

        for x_start, x_end in row:
            if not at_depth:
                # First cut of this layer: rapid in XY, then plunge.
                commands.append(("rapid", x_start, y))
                commands.append(("plunge", layer_z))
                at_depth = True
            elif cur_x is not None and abs(cur_x - x_start) <= _TOL:
                # X already aligned: cut vertically to next row start.
                commands.append(("cut", x_start, y))
            else:
                # X gap: must rapid to new start position.
                commands.append(("rapid", x_start, y))

            commands.append(("cut", x_end, y))
            cur_x = x_end

    commands.append(("retract", SAFE_Z))


def _bounding_box(polygon: List[Point]) -> Tuple[float, float, float, float]:
    """Return (min_x, min_y, max_x, max_y)."""
    xs = [p.x for p in polygon]
    ys = [p.y for p in polygon]
    return min(xs), min(ys), max(xs), max(ys)


# ---------------------------------------------------------------------------
# Scan-line clipping
# ---------------------------------------------------------------------------

def _build_scan_lines(
    polygon: List[Point],
    step_over: float,
) -> List[Tuple[float, List[Tuple[float, float]]]]:
    """Build clipped horizontal scan lines strictly inside the polygon.

    For each Y row:
      1. Find all polygon-edge crossings at that Y.
      2. Pair sorted crossings to form candidate inside spans.
      3. Discard degenerate spans (zero width).
      4. Discard any span whose midpoint fails the even-odd in-polygon test.

    Returns a list of (y, [(x_start, x_end), ...]) rows ordered bottom-to-top.
    """
    _, min_y, _, max_y = _bounding_box(polygon)
    rows = []
    y = min_y + step_over / 2.0
    while y < max_y:
        pairs = _clip_scan_line(polygon, y)
        rows.append((y, pairs))
        y += step_over
    return rows


def _clip_scan_line(
    polygon: List[Point],
    y: float,
    tol: float = 1e-9,
) -> List[Tuple[float, float]]:
    """Return inside (x_start, x_end) spans for a horizontal line at `y`.

    Steps:
      - Collect polygon-edge X crossings at Y.
      - Sort and pair them (even-odd winding rule).
      - Drop degenerate pairs (width <= tol).
      - Drop any pair whose midpoint is outside the polygon.
    """
    xs = _intersect_y(polygon, y)
    xs.sort()
    pairs: List[Tuple[float, float]] = []
    for i in range(0, len(xs) - 1, 2):
        x1, x2 = xs[i], xs[i + 1]
        if (x2 - x1) <= tol:
            continue
        mid = Point((x1 + x2) / 2.0, y)
        if not _point_in_polygon(polygon, mid):
            continue
        pairs.append((x1, x2))
    return pairs


def _intersect_y(polygon: List[Point], y: float) -> List[float]:
    """Return x-coordinates where horizontal line at `y` crosses the polygon."""
    n = len(polygon)
    xs: List[float] = []
    for i in range(n):
        p1 = polygon[i]
        p2 = polygon[(i + 1) % n]
        y1, y2 = p1.y, p2.y
        # Edge must straddle the scan line (use half-open interval to avoid
        # double-counting shared vertices).
        if (y1 <= y < y2) or (y2 <= y < y1):
            t = (y - y1) / (y2 - y1)
            xs.append(p1.x + t * (p2.x - p1.x))
    return xs


def _point_in_polygon(polygon: List[Point], pt: Point) -> bool:
    """Even-odd ray casting: return True if pt is strictly inside the polygon."""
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


def _point_on_polygon_edge(polygon: List[Point], pt: Point, tol: float = 1e-6) -> bool:
    """Return True if pt lies on any edge of the polygon within tolerance.

    Used to allow cuts that run along the polygon boundary (e.g. the vertical
    connecting moves in the zigzag that terminate exactly at the contour edge).
    """
    n = len(polygon)
    for i in range(n):
        p1 = polygon[i]
        p2 = polygon[(i + 1) % n]
        length = math.sqrt((p2.x - p1.x) ** 2 + (p2.y - p1.y) ** 2)
        if length < tol:
            continue
        # Perpendicular distance from pt to the infinite line through p1→p2.
        cross = abs((p2.x - p1.x) * (pt.y - p1.y) - (p2.y - p1.y) * (pt.x - p1.x))
        if cross / length > tol:
            continue
        # Within the bounding box of the segment.
        if (min(p1.x, p2.x) - tol <= pt.x <= max(p1.x, p2.x) + tol and
                min(p1.y, p2.y) - tol <= pt.y <= max(p1.y, p2.y) + tol):
            return True
    return False


def count_invalid_segments(
    polygon: List[Point],
    commands: List[Command],
) -> int:
    """Return the number of CUT moves whose midpoint falls outside the polygon.

    A midpoint that is strictly inside the polygon OR lies on a polygon edge
    is considered valid — the latter covers the vertical connecting cuts in the
    optimised zigzag that travel exactly along the contour boundary.
    """
    invalid = 0
    prev_x: Optional[float] = None
    prev_y: Optional[float] = None
    for cmd in commands:
        if cmd[0] == "rapid":
            prev_x, prev_y = cmd[1], cmd[2]
        elif cmd[0] == "cut":
            cx, cy = cmd[1], cmd[2]
            if prev_x is not None and prev_y is not None:
                mid = Point((prev_x + cx) / 2.0, (prev_y + cy) / 2.0)
                if not _point_in_polygon(polygon, mid) and \
                        not _point_on_polygon_edge(polygon, mid):
                    invalid += 1
            prev_x, prev_y = cx, cy
        else:
            prev_x = prev_y = None
    return invalid


# ---------------------------------------------------------------------------
# Tool-library integration
# ---------------------------------------------------------------------------

def generate_pocket_from_tool(
    profiles: List[ClosedProfile],
    tool: "core.tools.tool_library.Tool",  # type: ignore[name-defined]
    cut_z: float,
) -> List[Command]:
    """Convenience wrapper — drive :func:`generate_pocket_toolpath` from a
    :class:`~core.tools.tool_library.Tool` object.

    Example::

        from core.tools import DEFAULT_LIBRARY
        finish = DEFAULT_LIBRARY.get("finish_6")
        cmds   = generate_pocket_from_tool(profiles, finish, cut_z=-6)
    """
    return generate_pocket_toolpath(profiles, **tool.pocket_kwargs(cut_z=cut_z))

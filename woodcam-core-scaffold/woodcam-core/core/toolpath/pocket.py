"""
core/toolpath/pocket.py

Generates a pocket (area-clearing) toolpath for a closed profile.

Strategy — concentric offset pocket (like Fusion 360 "2D Pocket Offset"):
  1. Offset the profile polygon inward by tool_radius so the cutter edge
     never exceeds the original boundary.
  2. Repeatedly offset that contour inward by (tool_diameter × stepover_ratio)
     to produce concentric rings from outside-in.
  3. For each ring: rapid → plunge → cut the full closed loop → retract.
  4. Repeat for each depth layer when step_down is specified.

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

from shapely.geometry import Polygon as ShapelyPolygon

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
    """Generate a concentric-offset pocket toolpath for each closed profile.

    Args:
        profiles:      List of ClosedProfile objects to pocket.
        tool_diameter: Diameter of the cutting tool (mm).
        cut_z:         Final cutting depth (negative, e.g. -6).
        step_down:     Depth per pass (positive).  None = single pass.

    Returns:
        Flat list of command tuples.
    """
    stepover_ratio = 0.6
    step_over = tool_diameter * stepover_ratio
    tool_radius = tool_diameter / 2.0
    depths = _layer_depths(cut_z, step_down) if step_down is not None else [cut_z]
    commands: List[Command] = []

    for profile in profiles:
        polygon = _profile_to_polygon(profile)
        if len(polygon) < 3:
            continue

        # Build concentric offset contours (outside-in).
        contours = _build_offset_contours(polygon, tool_radius, step_over)
        if not contours:
            continue

        for layer_z in depths:
            _emit_offset_layer(contours, layer_z, commands)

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


def _build_offset_contours(
    polygon: List[Point],
    tool_radius: float,
    step_over: float,
) -> List[List[Tuple[float, float]]]:
    """Produce concentric inward-offset contour rings for pocket clearing.

    The first contour is the polygon offset inward by tool_radius (cutter
    compensation).  Each subsequent contour is offset by a further step_over.
    Continues until the offset collapses to nothing.

    Returns a list of closed coordinate rings (each a list of (x, y) tuples).
    Multi-polygon results from non-convex shapes are flattened so every
    disconnected island gets its own contour.
    """
    coords = [(p.x, p.y) for p in polygon]
    if coords[0] != coords[-1]:
        coords.append(coords[0])

    shp = ShapelyPolygon(coords)
    if not shp.is_valid:
        shp = shp.buffer(0)

    contours: List[List[Tuple[float, float]]] = []
    cumulative = tool_radius  # first offset = tool_radius

    while True:
        offset_geom = shp.buffer(-cumulative, resolution=16)
        if offset_geom.is_empty:
            break

        # Collect all polygon rings (handles MultiPolygon from non-convex pockets).
        rings = _extract_rings(offset_geom)
        if not rings:
            break

        contours.extend(rings)
        cumulative += step_over

    return contours


def _extract_rings(geom) -> List[List[Tuple[float, float]]]:
    """Extract closed coordinate rings from a Shapely geometry."""
    from shapely.geometry import Polygon as _Poly
    rings: List[List[Tuple[float, float]]] = []

    if hasattr(geom, "geoms"):
        polys = [g for g in geom.geoms if isinstance(g, _Poly) and not g.is_empty]
    elif hasattr(geom, "exterior"):
        polys = [geom]
    else:
        return rings

    for poly in polys:
        coords = list(poly.exterior.coords)
        if len(coords) >= 3:
            rings.append(coords)  # already closed by Shapely

    return rings


def _emit_offset_layer(
    contours: List[List[Tuple[float, float]]],
    layer_z: float,
    commands: List[Command],
) -> None:
    """Append commands for one depth layer using concentric contours.

    For each contour ring: rapid to start → plunge → cut full loop → retract.
    """
    for ring in contours:
        if len(ring) < 2:
            continue

        # Rapid to the first point of the contour.
        x0, y0 = ring[0]
        commands.append(("rapid", x0, y0))
        commands.append(("plunge", layer_z))

        # Cut along every vertex of the ring.
        for x, y in ring[1:]:
            commands.append(("cut", x, y))

        # Close the loop: cut back to the start if Shapely didn't close it.
        xn, yn = ring[-1]
        if abs(xn - x0) > 1e-9 or abs(yn - y0) > 1e-9:
            commands.append(("cut", x0, y0))

        commands.append(("retract", SAFE_Z))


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

"""
core/toolpath/offset.py

Offsets a closed polygon (list of Segments) inward or outward by a given
distance.  Only straight segments are supported in phase 1.

Algorithm:
  For each edge, compute the inward/outward unit normal.  Shift every edge
  along that normal by `distance`.  Intersect adjacent shifted edges to find
  the new vertices.

Convention:
  The profile is assumed to be CCW.
  direction="outside"  →  positive offset (tool outside the profile)
  direction="inside"   →  negative offset (tool inside the profile)
"""

import math
from typing import List, Tuple

from core.contracts.geometry import Point, Segment


def offset_polygon(
    segments: List[Segment],
    tool_diameter: float,
    direction: str = "outside",
) -> List[Segment]:
    """Offset a closed polygon by half the tool diameter.

    Args:
        segments:      Ordered, closed list of Segment objects.
        tool_diameter: Diameter of the cutting tool (offset = diameter / 2).
        direction:     "outside" (expand) or "inside" (shrink).

    Returns:
        New list of Segment objects forming the offset polygon.
        Returns the original segments unchanged if offset cannot be applied.
    """
    if len(segments) < 3:
        return segments

    distance = tool_diameter / 2.0
    if direction == "inside":
        distance = -distance

    # Extract ordered vertices from the closed segment chain.
    vertices = [seg.start for seg in segments]

    offset_verts = _offset_vertices(vertices, distance)

    # Rebuild segments from the offset vertices (closed loop).
    result = []
    n = len(offset_verts)
    for i in range(n):
        result.append(Segment(
            start=offset_verts[i],
            end=offset_verts[(i + 1) % n],
        ))
    return result


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _offset_vertices(vertices: List[Point], distance: float) -> List[Point]:
    """Compute offset vertices for an ordered CCW polygon."""
    n = len(vertices)
    # Compute one outward-shifted line per edge.
    shifted_edges = []
    for i in range(n):
        p1 = vertices[i]
        p2 = vertices[(i + 1) % n]
        shifted_edges.append(_shift_edge(p1, p2, distance))

    # Intersect consecutive shifted edges to find new corners.
    offset_verts = []
    for i in range(n):
        edge_a = shifted_edges[i]
        edge_b = shifted_edges[(i + 1) % n]
        pt = _line_intersect(edge_a, edge_b)
        offset_verts.append(pt)

    return offset_verts


def _shift_edge(
    p1: Point, p2: Point, distance: float
) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Return a shifted edge as two (x, y) tuples.

    The edge is moved perpendicular to its direction by `distance`.
    For a CCW polygon, positive distance shifts outward (left-hand normal).
    """
    dx = p2.x - p1.x
    dy = p2.y - p1.y
    length = math.hypot(dx, dy)
    if length == 0:
        return (p1.x, p1.y), (p2.x, p2.y)

    # Right-hand unit normal — outward for a CCW polygon.
    nx =  dy / length
    ny = -dx / length

    return (
        (p1.x + nx * distance, p1.y + ny * distance),
        (p2.x + nx * distance, p2.y + ny * distance),
    )


def _line_intersect(
    edge_a: Tuple[Tuple[float, float], Tuple[float, float]],
    edge_b: Tuple[Tuple[float, float], Tuple[float, float]],
) -> Point:
    """Intersect two infinite lines defined by point pairs.

    Falls back to the midpoint of the two start-points when the lines are
    parallel (collinear edges — degenerate case).
    """
    (x1, y1), (x2, y2) = edge_a
    (x3, y3), (x4, y4) = edge_b

    denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(denom) < 1e-10:
        # Parallel lines — return midpoint as fallback.
        return Point(x=(x1 + x3) / 2.0, y=(y1 + y3) / 2.0)

    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
    xi = x1 + t * (x2 - x1)
    yi = y1 + t * (y2 - y1)
    return Point(x=xi, y=yi)

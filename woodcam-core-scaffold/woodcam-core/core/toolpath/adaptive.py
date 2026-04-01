"""
core/toolpath/adaptive.py

Adaptive 2D clearing toolpath — constant tool load strategy (v1).

Strategy
--------
1.  Shrink the boundary inward by half the tool diameter (wall clearance so
    the tool does not gouge the finished profile wall).
2.  Generate concentric inward offset rings spaced by ``step_over`` until the
    geometry collapses (area reaches zero).
3.  Visit rings inside → outside (gentle entry, even chip load throughout).
4.  Link consecutive rings with a clockwise arc so the tool rolls into fresh
    material rather than slamming into a full-width engagement corner.
5.  Report engagement statistics via :func:`engagement_stats`.

Output command format (same as pocket.py / profile_toolpath.py)
---------------------------------------------------------------
    ("rapid",   x, y)
    ("plunge",  z)
    ("cut",     x, y)
    ("arc_cw",  x, y, cx, cy)   — CW arc to (x,y), centre at (cx,cy)
    ("retract", z)

Engagement control
------------------
    step_over = tool_diameter * max_engagement_ratio

The theoretical engagement angle (degrees of cutter contact) is

    θ = 2 · arccos(1 − step_over / tool_radius)

Lower ``max_engagement_ratio`` → lighter cut, more rings, longer path.

Notes
-----
- Only ``Segment`` edges are used; ``Arc`` boundary edges are silently ignored
  (phase-1 limitation, consistent with offset.py).
- Input profiles may be CW or CCW; the code normalises to CCW before
  processing.
- Self-intersecting offsets (thin walls, re-entrant corners) will cause the
  polygon-validity check to fail and stop ring generation gracefully rather
  than producing bad toolpaths.
"""

import math
from typing import List, Optional, Tuple

from core.contracts.geometry import ClosedProfile, Point, Segment
from core.toolpath.offset import _offset_vertices
from core.toolpath.profile_toolpath import SAFE_Z, CUT_Z, _layer_depths
from core.toolpath.helix_entry import generate_helix_entry

Command = Tuple


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_adaptive_toolpath(
    profiles: List[ClosedProfile],
    tool_diameter: float,
    cut_z: float = CUT_Z,
    step_down: Optional[float] = None,
    max_engagement_ratio: float = 0.5,
    use_helix_entry: bool = True,
) -> List[Command]:
    """Generate adaptive 2D clearing toolpath for a list of closed profiles.

    Args:
        profiles:              Closed profiles to clear.
        tool_diameter:         Cutting tool diameter (mm).
        cut_z:                 Final cutting depth (negative, e.g. ``-6``).
        step_down:             Axial depth per layer (positive).
                               ``None`` = single full-depth pass.
        max_engagement_ratio:  Radial step expressed as a fraction of the tool
                               diameter (0 < ratio ≤ 1).  Default 0.5 = 50 %
                               step-over, keeping the engagement angle well
                               below 180 °.
        use_helix_entry:       When ``True`` (default), replace the vertical
                               plunge with a smooth circular helix ramp.

    Returns:
        Flat list of command tuples ready for a G-code post-processor.
    """
    if tool_diameter <= 0:
        raise ValueError("tool_diameter must be positive")
    if not (0 < max_engagement_ratio <= 1):
        raise ValueError("max_engagement_ratio must be in (0, 1]")

    step_over = tool_diameter * max_engagement_ratio
    depths = _layer_depths(cut_z, step_down) if step_down is not None else [cut_z]
    commands: List[Command] = []

    for profile in profiles:
        segs = [s for s in profile.path.segments if isinstance(s, Segment)]
        if len(segs) < 3:
            continue

        rings = _build_rings(segs, tool_diameter, step_over)
        if not rings:
            continue

        for layer_z in depths:
            _emit_layer(rings, layer_z, commands,
                        use_helix_entry=use_helix_entry,
                        tool_diameter=tool_diameter,
                        step_down=step_down)

    return commands


def engagement_stats(
    commands: List[Command],
    tool_diameter: float,
    step_over: float,
) -> dict:
    """Return engagement statistics for an adaptive toolpath.

    Args:
        commands:      Output of :func:`generate_adaptive_toolpath`.
        tool_diameter: Tool diameter (mm) used when generating the toolpath.
        step_over:     Radial step (mm) used when generating the toolpath.
                       Equals ``tool_diameter * max_engagement_ratio``.

    Returns:
        Dictionary::

            {
              "engagement_angle_deg": float,   # theoretical contact arc (°)
              "engagement_pct":       float,   # contact arc as % of 360 °
              "cut_command_count":    int,
              "arc_command_count":    int,
              "path_length_mm":       float,
            }
    """
    tool_radius = tool_diameter / 2.0
    # Clamp ratio to valid domain of arccos.
    ratio = min(max(step_over / tool_diameter, 1e-6), 1.0)
    engagement_angle = math.degrees(2.0 * math.acos(1.0 - ratio))

    cut_count = sum(1 for c in commands if c[0] == "cut")
    arc_count = sum(1 for c in commands if c[0] == "arc_cw")

    return {
        "engagement_angle_deg": round(engagement_angle, 2),
        "engagement_pct":       round(engagement_angle / 360.0 * 100.0, 2),
        "cut_command_count":    cut_count,
        "arc_command_count":    arc_count,
        "path_length_mm":       round(_path_length(commands), 3),
    }


# ---------------------------------------------------------------------------
# Ring building
# ---------------------------------------------------------------------------

def _build_rings(
    segs: List[Segment],
    tool_diameter: float,
    step_over: float,
) -> List[List[Point]]:
    """Return concentric rings ordered [innermost, …, outermost].

    The outermost ring is the boundary inset by one tool radius (wall
    clearance).  Subsequent rings shrink by ``step_over`` until the polygon
    area reaches zero or a self-intersection is detected.
    """
    vertices = [s.start for s in segs]

    # Normalise to CCW so the inward-offset sign is consistent.
    if _signed_area(vertices) < 0:
        vertices = list(reversed(vertices))

    rings: List[List[Point]] = []

    # Outermost usable ring: inset by tool radius from the boundary wall.
    wall_ring = _shrink(vertices, tool_diameter / 2.0)
    if not _polygon_valid(wall_ring):
        return rings  # Profile too small for the tool.

    # A physically meaningful ring must be larger than the tool footprint.
    # An inverted (over-shrunk) polygon still has positive shoelace area, so
    # checking area > tool_min_area is the reliable filter.
    tool_min_area = math.pi * (tool_diameter / 2.0) ** 2
    if _signed_area(wall_ring) < tool_min_area:
        return rings  # Pocket too narrow for this tool.

    rings.append(wall_ring)
    current = wall_ring
    prev_area = _signed_area(wall_ring)
    # Minimum ring area: the ring must still be bigger than the tool footprint.
    min_area = tool_min_area
    # Hard ceiling to guard against degenerate geometry causing endless oscillation.
    _MAX_RINGS = 500

    for _ in range(_MAX_RINGS):
        next_ring = _shrink(current, step_over)
        if not _polygon_valid(next_ring):
            break
        next_area = _signed_area(next_ring)
        # Stop when the area stops monotonically shrinking — the polygon has
        # inverted (collapsed past its own centre) and is growing outward again.
        if next_area >= prev_area:
            break
        # Stop when the remaining pocket is too small to be worth a separate pass.
        if next_area < min_area:
            break
        rings.append(next_ring)
        current = next_ring
        prev_area = next_area

    # Reverse so index 0 = innermost ring (inside-out traversal).
    rings.reverse()
    return rings


def _shrink(vertices: List[Point], distance: float) -> List[Point]:
    """Shrink a CCW polygon inward by ``distance``."""
    return _offset_vertices(vertices, -distance)


def _polygon_valid(vertices: List[Point]) -> bool:
    """Return True if the polygon has ≥ 3 points and positive (CCW) area."""
    if len(vertices) < 3:
        return False
    return _signed_area(vertices) > 0.0


def _signed_area(vertices: List[Point]) -> float:
    """Shoelace formula.  Positive = CCW, negative = CW."""
    n = len(vertices)
    area = 0.0
    for i in range(n):
        j = (i + 1) % n
        area += vertices[i].x * vertices[j].y
        area -= vertices[j].x * vertices[i].y
    return area / 2.0


# ---------------------------------------------------------------------------
# Toolpath emission
# ---------------------------------------------------------------------------

def _emit_layer(
    rings: List[List[Point]],
    layer_z: float,
    commands: List[Command],
    use_helix_entry: bool = False,
    tool_diameter: float = 0.0,
    step_down: Optional[float] = None,
) -> None:
    """Emit one Z-layer of adaptive moves (inside-out)."""
    innermost = rings[0]
    if use_helix_entry and tool_diameter > 0:
        # Use the centroid of the innermost ring as the helix orbit centre.
        cx = sum(p.x for p in innermost) / len(innermost)
        cy = sum(p.y for p in innermost) / len(innermost)
        commands.extend(generate_helix_entry(
            cx, cy, layer_z, tool_diameter, step_down=step_down
        ))
    else:
        start = innermost[0]
        commands.append(("rapid", start.x, start.y))
        commands.append(("plunge", layer_z))

    prev_end: Optional[Point] = None

    for idx, ring in enumerate(rings):
        if prev_end is not None:
            # Smooth arc transition from the previous (inner) ring to this one.
            _emit_link_arc(prev_end, ring[0], commands)

        # Cut around the ring, then close back to the start point.
        for pt in ring[1:]:
            commands.append(("cut", pt.x, pt.y))
        commands.append(("cut", ring[0].x, ring[0].y))

        prev_end = ring[0]

    commands.append(("retract", SAFE_Z))


def _emit_link_arc(
    a: Point,
    b: Point,
    commands: List[Command],
) -> None:
    """Emit a CW arc from *a* to *b*, centered at the midpoint of AB.

    Using the midpoint as centre produces a semicircle that smoothly sweeps
    the tool from the end of one ring into the start of the next, preventing
    a full-width corner engagement.
    """
    cx = (a.x + b.x) / 2.0
    cy = (a.y + b.y) / 2.0
    commands.append(("arc_cw", b.x, b.y, cx, cy))


# ---------------------------------------------------------------------------
# Tool-library integration
# ---------------------------------------------------------------------------

def generate_adaptive_from_tool(
    profiles: List[ClosedProfile],
    tool: "core.tools.tool_library.Tool",  # type: ignore[name-defined]
    cut_z: float,
    use_helix_entry: bool = True,
) -> List[Command]:
    """Convenience wrapper — drive :func:`generate_adaptive_toolpath` from a
    :class:`~core.tools.tool_library.Tool` object.

    Example::

        from core.tools import DEFAULT_LIBRARY
        rough = DEFAULT_LIBRARY.get("rough_12")
        cmds  = generate_adaptive_from_tool(profiles, rough, cut_z=-18)
    """
    return generate_adaptive_toolpath(
        profiles,
        **tool.adaptive_kwargs(cut_z=cut_z, use_helix_entry=use_helix_entry),
    )


# ---------------------------------------------------------------------------
# Path-length helper
# ---------------------------------------------------------------------------

def _path_length(commands: List[Command]) -> float:
    """Compute total XY travel for cut and arc moves (mm)."""
    total = 0.0
    prev_x: Optional[float] = None
    prev_y: Optional[float] = None

    for cmd in commands:
        op = cmd[0]
        if op in ("rapid", "cut"):
            x, y = cmd[1], cmd[2]
            if prev_x is not None:
                total += math.hypot(x - prev_x, y - prev_y)
            prev_x, prev_y = x, y
        elif op == "arc_cw":
            x, y, cx, cy = cmd[1], cmd[2], cmd[3], cmd[4]
            if prev_x is not None:
                # Arc length = r * |sweep_angle|.  For CW the sweep goes from
                # the start angle down (decreasing) to the end angle.
                r = math.hypot(cx - x, cy - y)
                if r > 0:
                    a1 = math.atan2(prev_y - cy, prev_x - cx)
                    a2 = math.atan2(y - cy, x - cx)
                    sweep = (a1 - a2) % (2 * math.pi)  # CW → positive sweep
                    if sweep == 0:
                        sweep = 2 * math.pi  # full circle fallback
                    total += r * sweep
            prev_x, prev_y = x, y

    return total

"""
core/toolpath/profile_toolpath.py

Generates a simple CNC toolpath from closed contour profiles.
No machine logic, no G-code, no post-processing.

Output is a list of plain tuples that downstream post-processors can consume:
    ("rapid",   x, y)
    ("plunge",  z)
    ("cut",     x, y)
    ("retract", z)
"""

import math
from typing import List, Optional, Tuple, Union
from core.contracts.geometry import Arc, ClosedProfile, Path, Segment
from core.toolpath.offset import offset_polygon

# Fixed Z levels for phase 1.
SAFE_Z = 5.0
CUT_Z  = -5.0

Command = Tuple  # ("op", *args)


def _layer_depths(cut_z: float, step_down: float) -> List[float]:
    """Return the Z depth for each cutting layer.

    Each layer steps down by `step_down` from 0 toward `cut_z`.
    The last layer is always exactly `cut_z`.

    Args:
        cut_z:     Final cutting depth (negative, e.g. -6).
        step_down: Positive depth increment per pass (e.g. 2).

    Returns:
        List of Z values, e.g. [-2.0, -4.0, -6.0] for cut_z=-6, step_down=2.
    """
    if step_down <= 0:
        raise ValueError("step_down must be positive")
    if cut_z >= 0:
        raise ValueError("cut_z must be negative")

    depths: List[float] = []
    z = -step_down
    while z > cut_z:
        depths.append(round(z, 10))
        z -= step_down
    depths.append(cut_z)
    return depths


def generate_profile_toolpath(
    profiles: List[ClosedProfile],
    tool_diameter: Optional[float] = None,
    cut_direction: str = "outside",
    cut_z: float = CUT_Z,
    step_down: Optional[float] = None,
    lead_in_length: float = 0.0,
    lead_out_length: float = 0.0,
) -> List[Command]:
    """Generate a flat toolpath command list from a list of closed profiles.

    When `tool_diameter` is provided, each profile is offset by half the
    diameter (outward for "outside", inward for "inside") before the toolpath
    moves are generated.

    When `step_down` is provided, the contour is repeated at each incremental
    depth until `cut_z` is reached.  The last pass lands exactly on `cut_z`.

    Lead-in / lead-out (optional):
      When `lead_in_length` > 0, the tool rapids to a point offset backward
      along the first segment's direction, plunges there, then cuts into the
      actual start of the contour before following the profile.  This avoids
      a vertical plunge directly on the finished surface.

      When `lead_out_length` > 0, after the closing move the tool cuts a short
      distance past the start point in the first-segment direction before
      retracting.

    Arc segments are approximated as straight cuts to their endpoint in phase 1.

    Args:
        profiles:         Ordered list of ClosedProfile objects.
        tool_diameter:    Diameter of the cutting tool for offset compensation.
                          Pass None (default) to skip offsetting.
        cut_direction:    "outside" or "inside" — passed to offset_polygon.
        cut_z:            Final cutting depth (negative).  Defaults to CUT_Z.
        step_down:        Depth increment per pass (positive).  When None the
                          contour is cut in a single pass at `cut_z`.
        lead_in_length:   Distance of the straight lead-in move (mm, >= 0).
                          0 disables lead-in (default).
        lead_out_length:  Distance of the straight lead-out move (mm, >= 0).
                          0 disables lead-out (default).

    Returns:
        Flat list of command tuples.
    """
    commands: List[Command] = []

    depths = _layer_depths(cut_z, step_down) if step_down is not None else [cut_z]

    for profile in profiles:
        segments = profile.path.segments
        if not segments:
            continue

        # Apply tool radius offset when a diameter is supplied.
        if tool_diameter is not None and tool_diameter > 0:
            segments = offset_polygon(segments, tool_diameter, cut_direction)

        start = _start_point(segments[0])
        first_end = _end_point(segments[0])

        for layer_z in depths:
            if lead_in_length > 0:
                li = _lead_in_point(start, first_end, lead_in_length)
                # 1a. Rapid to lead-in point at safe height.
                commands.append(("rapid", li.x, li.y))
                # 1b. Plunge at lead-in point.
                commands.append(("plunge", layer_z))
                # 1c. Cut into the actual start of the contour.
                commands.append(("cut", start.x, start.y))
            else:
                # 1. Rapid to start position at safe height.
                commands.append(("rapid", start.x, start.y))
                # 2. Plunge to current layer depth.
                commands.append(("plunge", layer_z))

            # 3. Cut along each segment.
            for seg in segments:
                end = _end_point(seg)
                commands.append(("cut", end.x, end.y))

            # 4. Explicit safety close back to start.
            commands.append(("cut", start.x, start.y))

            # 4b. Optional lead-out: cut a short distance past the start.
            if lead_out_length > 0:
                lo = _lead_out_point(start, first_end, lead_out_length)
                commands.append(("cut", lo.x, lo.y))

            # 5. Retract to safe height.
            commands.append(("retract", SAFE_Z))

    return commands


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _lead_in_point(start, first_end, length: float):
    """Return a point `length` mm behind `start`, opposite the first segment.

    The lead-in move goes from this point to `start`, so the tool enters the
    material travelling in the same direction as the first cutting segment.
    """
    from core.contracts.geometry import Point
    dx = first_end.x - start.x
    dy = first_end.y - start.y
    dist = math.sqrt(dx * dx + dy * dy)
    if dist < 1e-9:
        return start  # degenerate segment — no lead-in possible
    ux, uy = dx / dist, dy / dist  # unit vector along first segment
    return Point(x=start.x - ux * length, y=start.y - uy * length)


def _lead_out_point(start, first_end, length: float):
    """Return a point `length` mm past `start` in the first-segment direction.

    The lead-out move continues slightly beyond the closing point so the tool
    exits the material smoothly rather than stopping abruptly.
    """
    from core.contracts.geometry import Point
    dx = first_end.x - start.x
    dy = first_end.y - start.y
    dist = math.sqrt(dx * dx + dy * dy)
    if dist < 1e-9:
        return start
    ux, uy = dx / dist, dy / dist
    return Point(x=start.x + ux * length, y=start.y + uy * length)


def _start_point(seg: Union[Segment, Arc]):
    """Return the start point of a segment or arc."""
    if isinstance(seg, Segment):
        return seg.start
    # Arc: compute endpoint from center + radius + start_angle.
    return _arc_point(seg, seg.start_angle)


def _end_point(seg: Union[Segment, Arc]):
    """Return the end point of a segment or arc."""
    if isinstance(seg, Segment):
        return seg.end
    # Arc: approximate to end-angle endpoint (straight line to arc end).
    return _arc_point(seg, seg.end_angle)


def _arc_point(arc: Arc, angle_deg: float):
    """Compute a cartesian point on an arc at the given angle (degrees)."""
    import math
    rad = math.radians(angle_deg)
    from core.contracts.geometry import Point
    return Point(
        x=arc.center.x + arc.radius * math.cos(rad),
        y=arc.center.y + arc.radius * math.sin(rad),
    )

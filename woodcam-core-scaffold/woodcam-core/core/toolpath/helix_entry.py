"""
core/toolpath/helix_entry.py

Helical ramp entry — replaces a vertical plunge with a smooth circular helix
so the tool descends gradually while orbiting around the entry centre.

Strategy
--------
1.  Rapid to the helix start point in XY (cx + radius, cy) — the tool is
    still at safe height from the previous retract.
2.  Emit ``segs_per_turn`` evenly-spaced ``("helix", x, y, z)`` commands per
    full revolution, spiralling CW (clockwise from above) from Z = 0.0 (top
    of material) down to ``cut_z``.
3.  Caller continues with the first cutting move at ``cut_z``; no extra
    plunge is needed.

Command format additions (on top of the shared toolpath vocabulary)
-------------------------------------------------------------------
    ("helix",  x, y, z)   — linear XYZ interpolated arc segment (CW descent)

Parameters
----------
    radius = tool_diameter * 0.4   — keeps the helix well within the pocket
    pitch  = step_down             — 1 full turn per axial step-down distance
                                     (if step_down is None → 1 turn for the
                                      full depth, still gentle entry)

Notes
-----
- The approximation uses straight line XYZ segments rather than true arc
  commands; a downstream G-code post can convert sequential helix points to
  G2/G3 with Z if desired.
- CW rotation matches the "arc_cw" convention used by the rest of the
  toolpath layer (G2 in ISO G-code).
- Z = 0.0 is assumed to be the material surface.
"""

import math
from typing import List, Optional, Tuple

Command = Tuple

# Fraction of tool diameter used as helix orbit radius.
_HELIX_RADIUS_RATIO = 0.4

# Number of straight-line segments used to approximate one full revolution.
_DEFAULT_SEGS_PER_TURN = 24


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_helix_entry(
    cx: float,
    cy: float,
    cut_z: float,
    tool_diameter: float,
    step_down: Optional[float] = None,
    segs_per_turn: int = _DEFAULT_SEGS_PER_TURN,
) -> List[Command]:
    """Generate a helical ramp-entry command sequence.

    Args:
        cx, cy:        Centre of the helical orbit (typically the pocket centroid).
        cut_z:         Final cutting depth (negative, e.g. ``-6.0``).
        tool_diameter: Cutting tool diameter (mm).
        step_down:     Axial pitch — the tool descends this much per full turn.
                       ``None`` → single turn for the full depth.
        segs_per_turn: Number of straight XYZ segments per full revolution.
                       Higher values are smoother; 24 is a good default.

    Returns:
        List of command tuples::

            [("rapid",  start_x, start_y),
             ("helix",  x, y, z),   # repeating …
             …]

        The last helix command lands exactly at ``cut_z``.
    """
    if tool_diameter <= 0:
        raise ValueError("tool_diameter must be positive")
    if cut_z >= 0:
        raise ValueError("cut_z must be negative")
    if segs_per_turn < 4:
        raise ValueError("segs_per_turn must be at least 4")

    radius = tool_diameter * _HELIX_RADIUS_RATIO
    total_z = abs(cut_z)  # positive magnitude of descent

    # Pitch defaults to the full depth (1 turn) when step_down is not given.
    pitch = step_down if (step_down is not None and step_down > 0) else total_z

    # Total number of full turns (may be fractional).
    n_turns = total_z / pitch
    total_segs = max(1, round(n_turns * segs_per_turn))

    # Helix start position: rightmost point of the orbit, at material surface.
    start_x = cx + radius
    start_y = cy

    commands: List[Command] = [("rapid", start_x, start_y)]

    for i in range(1, total_segs + 1):
        frac = i / total_segs
        # CW rotation viewed from above → angle decreases.
        angle = -frac * n_turns * 2.0 * math.pi
        x = cx + radius * math.cos(angle)
        y = cy + radius * math.sin(angle)
        # Z descends linearly from 0 to cut_z.
        z = round(-frac * total_z, 10)
        commands.append(("helix", x, y, z))

    return commands


def helix_stats(commands: List[Command]) -> dict:
    """Summarise a helix entry command sequence.

    Args:
        commands: Output of :func:`generate_helix_entry`.

    Returns:
        Dictionary::

            {
              "helix_command_count": int,
              "plunge_command_count": int,   # should be 0 when helix replaces plunge
              "entry_depth_mm": float,       # |cut_z| reached by the helix
              "helix_path_length_mm": float, # 3D arc length along the helix
              "orbit_radius_mm": float,
            }
    """
    helix_cmds = [c for c in commands if c[0] == "helix"]
    plunge_cmds = [c for c in commands if c[0] == "plunge"]

    path_len = _helix_3d_length(helix_cmds, commands)
    entry_depth = abs(helix_cmds[-1][3]) if helix_cmds else 0.0

    # Infer orbit radius from the first helix command and the previous rapid.
    rapid_cmds = [c for c in commands if c[0] == "rapid"]
    orbit_radius = 0.0
    if helix_cmds and rapid_cmds:
        # The rapid lands at (cx+r, cy); the first helix point is at angle -dθ.
        # Reconstruct cx, cy from the second helix point's X/Y average is
        # approximate; instead use the rapid X relative to first helix X below.
        # For reporting purposes, estimate r as distance from rapid start to
        # helix point 1 in XY (both orbit around the same centre).
        rx, ry = rapid_cmds[-1][1], rapid_cmds[-1][2]
        hx, hy = helix_cmds[0][1], helix_cmds[0][2]
        # Not the radius directly; just report path-based approximation.
        # Compute it properly: r = distance from centre to rapid point.
        # Centre = average of diametrically opposite helix points (approx).
        # Simpler: find the bounding circle radius of all helix XY points.
        xs = [c[1] for c in helix_cmds]
        ys = [c[2] for c in helix_cmds]
        cx_approx = (max(xs) + min(xs)) / 2.0
        cy_approx = (max(ys) + min(ys)) / 2.0
        orbit_radius = round(
            sum(math.hypot(c[1] - cx_approx, c[2] - cy_approx)
                for c in helix_cmds) / len(helix_cmds),
            4,
        )

    return {
        "helix_command_count":  len(helix_cmds),
        "plunge_command_count": len(plunge_cmds),
        "entry_depth_mm":       round(entry_depth, 4),
        "helix_path_length_mm": round(path_len, 3),
        "orbit_radius_mm":      orbit_radius,
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _helix_3d_length(
    helix_cmds: List[Command],
    all_commands: List[Command],
) -> float:
    """Return the total 3-D path length of helix segments."""
    if not helix_cmds:
        return 0.0

    total = 0.0
    # Find the rapid that precedes the helix to get the initial XY position.
    prev_x = prev_y = prev_z = None
    for cmd in all_commands:
        if cmd[0] == "rapid":
            prev_x, prev_y = cmd[1], cmd[2]
            prev_z = 0.0  # material surface
        elif cmd[0] == "helix":
            if prev_x is not None:
                total += math.sqrt(
                    (cmd[1] - prev_x) ** 2
                    + (cmd[2] - prev_y) ** 2
                    + (cmd[3] - prev_z) ** 2
                )
            prev_x, prev_y, prev_z = cmd[1], cmd[2], cmd[3]

    return total


# ---------------------------------------------------------------------------
# Tool-library integration
# ---------------------------------------------------------------------------

def generate_helix_from_tool(
    cx: float,
    cy: float,
    tool: "core.tools.tool_library.Tool",  # type: ignore[name-defined]
    cut_z: float,
) -> List[Command]:
    """Convenience wrapper — drive :func:`generate_helix_entry` from a
    :class:`~core.tools.tool_library.Tool` object.

    Example::

        from core.tools import DEFAULT_LIBRARY
        finish = DEFAULT_LIBRARY.get("finish_6")
        cmds   = generate_helix_from_tool(50.0, 50.0, finish, cut_z=-6)
    """
    return generate_helix_entry(
        cx, cy,
        **tool.helix_kwargs(cut_z=cut_z),
    )

"""
core/visualization/plot_toolpath.py

Toolpath visualiser using matplotlib.

Colour scheme
-------------
  rapid   → dashed gray     (positioning move, no cutting)
  cut     → blue            (straight cutting move)
  helix   → green           (helical ramp entry — drawn as XY projection)
  arc_cw  → orange          (CW arc link between rings)
  plunge / retract → Z-only moves, not drawn in top-down 2-D view

Entry points
------------
  plot_commands(commands, ...)
      Standalone — only the toolpath command list, no DXF background.

  plot_toolpath(entities, commands, ...)
      Overlay — draws DXF geometry in light gray first, then the toolpath.
"""

import math
from typing import List, Optional, Tuple, Union

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.collections import PatchCollection
import numpy as np

from core.contracts.geometry import Arc, Segment

GeometryEntity = Union[Segment, Arc]
Command = Tuple


def plot_commands(
    commands: List[Command],
    title: str = "Toolpath",
    show: bool = True,
    tool_diameter: Optional[float] = None,
) -> plt.Figure:
    """Plot a toolpath command list with no background geometry.

    Args:
        commands:      Toolpath command list.
        title:         Figure title.
        show:          If True, call plt.show() blocking until the window is closed.
        tool_diameter: When given, draw semi-transparent circles (light blue,
                       alpha=0.1) along every cutting move to show the material
                       removal footprint.

    Returns:
        The matplotlib Figure.
    """
    fig, ax = plt.subplots(figsize=(8, 8))
    ax.set_aspect("equal")
    ax.set_title(title)
    ax.grid(True, linestyle="--", alpha=0.3)

    if tool_diameter is not None:
        _draw_tool_footprint(ax, commands, tool_diameter)
    _draw_toolpath(ax, commands)
    _add_legend(ax, commands, tool_diameter=tool_diameter)

    plt.tight_layout()
    if show:
        plt.show()

    return fig


def plot_toolpath(
    entities: List[GeometryEntity],
    commands: List[Command],
    title: str = "Toolpath",
    show: bool = True,
    tool_diameter: Optional[float] = None,
) -> plt.Figure:
    """Plot DXF geometry (light gray) with a toolpath overlaid.

    Args:
        entities:      Flat list of Segment / Arc objects from the DXF importer.
        commands:      Toolpath command list.
        title:         Figure title.
        show:          If True, call plt.show() blocking until the window is closed.
        tool_diameter: When given, draw semi-transparent circles (light blue,
                       alpha=0.1) along every cutting move to show the material
                       removal footprint.

    Returns:
        The matplotlib Figure.
    """
    fig, ax = plt.subplots(figsize=(8, 8))
    ax.set_aspect("equal")
    ax.set_title(title)
    ax.grid(True, linestyle="--", alpha=0.3)

    # Background: raw geometry in light gray
    for entity in entities:
        if isinstance(entity, Segment):
            ax.plot(
                [entity.start.x, entity.end.x],
                [entity.start.y, entity.end.y],
                color="lightgray", linewidth=1.0, zorder=1,
            )
        elif isinstance(entity, Arc):
            start = entity.start_angle
            end = entity.end_angle
            if end <= start:
                end += 360.0
            angles = np.radians(np.linspace(start, end, max(64, int(abs(end - start) * 2))))
            xs = entity.center.x + entity.radius * np.cos(angles)
            ys = entity.center.y + entity.radius * np.sin(angles)
            ax.plot(xs, ys, color="lightgray", linewidth=1.0, zorder=1)

    if tool_diameter is not None:
        _draw_tool_footprint(ax, commands, tool_diameter)
    _draw_toolpath(ax, commands)
    _add_legend(ax, commands, include_geometry=bool(entities), tool_diameter=tool_diameter)

    plt.tight_layout()
    if show:
        plt.show()

    return fig


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _draw_toolpath(ax: plt.Axes, commands: List[Command]) -> None:
    """Walk command list and draw all 2-D moves."""
    cur_x: float = 0.0
    cur_y: float = 0.0

    for cmd in commands:
        op = cmd[0]

        if op == "rapid":
            _, nx, ny = cmd
            ax.plot(
                [cur_x, nx], [cur_y, ny],
                color="gray", linewidth=0.8, linestyle="--", zorder=2,
            )
            cur_x, cur_y = nx, ny

        elif op == "cut":
            _, nx, ny = cmd
            ax.plot(
                [cur_x, nx], [cur_y, ny],
                color="blue", linewidth=1.6, linestyle="-", zorder=3,
            )
            cur_x, cur_y = nx, ny

        elif op == "helix":
            # ("helix", x, y, z) — draw XY projection
            _, nx, ny, _nz = cmd
            ax.plot(
                [cur_x, nx], [cur_y, ny],
                color="green", linewidth=1.4, linestyle="-", zorder=3,
            )
            cur_x, cur_y = nx, ny

        elif op == "arc_cw":
            # ("arc_cw", x, y, cx, cy) — CW arc from current pos to (x,y)
            _, nx, ny, cx, cy = cmd
            _draw_arc_cw(ax, cur_x, cur_y, nx, ny, cx, cy)
            cur_x, cur_y = nx, ny

        elif op in ("plunge", "retract"):
            # Z-only moves — nothing to draw in top-down 2-D view.
            pass


def _draw_arc_cw(
    ax: plt.Axes,
    x0: float, y0: float,
    x1: float, y1: float,
    cx: float, cy: float,
) -> None:
    """Draw a clockwise arc from (x0, y0) to (x1, y1) with centre (cx, cy)."""
    r = math.hypot(x0 - cx, y0 - cy)
    a0 = math.degrees(math.atan2(y0 - cy, x0 - cx))
    a1 = math.degrees(math.atan2(y1 - cy, x1 - cx))
    # CW sweep -> decreasing angle; ensure a1 < a0
    if a1 >= a0:
        a1 -= 360.0
    n_pts = max(16, int(abs(a1 - a0) * 2))
    angles = np.radians(np.linspace(a0, a1, n_pts))
    xs = cx + r * np.cos(angles)
    ys = cy + r * np.sin(angles)
    ax.plot(xs, ys, color="orange", linewidth=1.6, linestyle="-", zorder=3)


def _arc_cw_sample_points(
    x0: float, y0: float,
    x1: float, y1: float,
    cx: float, cy: float,
    n_pts: int,
) -> List[Tuple[float, float]]:
    """Return ``n_pts`` XY positions evenly distributed along a CW arc."""
    r = math.hypot(x0 - cx, y0 - cy)
    a0 = math.degrees(math.atan2(y0 - cy, x0 - cx))
    a1 = math.degrees(math.atan2(y1 - cy, x1 - cx))
    if a1 >= a0:
        a1 -= 360.0
    angles = np.radians(np.linspace(a0, a1, max(n_pts, 2)))
    return list(zip(cx + r * np.cos(angles), cy + r * np.sin(angles)))


def _draw_tool_footprint(
    ax: plt.Axes,
    commands: List[Command],
    tool_diameter: float,
) -> None:
    """Stamp semi-transparent light-blue circles along all cutting moves.

    Circles are placed at evenly spaced positions: one every ``step`` mm along
    each cut/helix/arc_cw segment, where ``step = tool_diameter / 4`` so the
    discs overlap and form a continuous swept envelope.

    All circles are drawn as a single PatchCollection for efficiency.

    Args:
        ax:            Target axes.
        commands:      Toolpath command list.
        tool_diameter: Tool diameter in mm; circle radius = tool_diameter / 2.
    """
    radius = tool_diameter / 2.0
    step   = max(tool_diameter / 4.0, 0.1)   # sample spacing along path
    circles = []

    cur_x: float = 0.0
    cur_y: float = 0.0

    for cmd in commands:
        op = cmd[0]

        if op in ("cut", "helix"):
            nx, ny = cmd[1], cmd[2]
            seg_len = math.hypot(nx - cur_x, ny - cur_y)
            n_circles = max(1, int(seg_len / step))
            ts = np.linspace(0.0, 1.0, n_circles + 1)
            for t in ts:
                circles.append(mpatches.Circle(
                    (cur_x + t * (nx - cur_x), cur_y + t * (ny - cur_y)),
                    radius=radius,
                ))
            cur_x, cur_y = nx, ny

        elif op == "arc_cw":
            _, nx, ny, cx, cy = cmd
            arc_len = math.hypot(nx - cur_x, ny - cur_y)  # chord as lower bound
            n_circles = max(1, int(arc_len / step))
            for px, py in _arc_cw_sample_points(cur_x, cur_y, nx, ny, cx, cy, n_circles + 1):
                circles.append(mpatches.Circle((px, py), radius=radius))
            cur_x, cur_y = nx, ny

        elif op == "rapid":
            cur_x, cur_y = cmd[1], cmd[2]

        # plunge / retract — position unchanged in XY

    if not circles:
        return

    col = PatchCollection(
        circles,
        facecolor="lightblue",
        edgecolor="none",
        alpha=0.10,
        zorder=0,            # behind all other geometry
    )
    ax.add_collection(col)


def _add_legend(
    ax: plt.Axes,
    commands: List[Command],
    include_geometry: bool = False,
    tool_diameter: Optional[float] = None,
) -> None:
    """Build a legend showing only the move types present in commands."""
    ops = {cmd[0] for cmd in commands}
    handles = []
    if include_geometry:
        handles.append(mpatches.Patch(color="lightgray", label="Geometry"))
    if tool_diameter is not None:
        handles.append(mpatches.Patch(
            facecolor="lightblue", edgecolor="none", alpha=0.5,
            label=f"Material removal (dia {tool_diameter:.1f} mm)",
        ))
    if "cut" in ops:
        handles.append(mpatches.Patch(color="blue",   label="Cut"))
    if "helix" in ops:
        handles.append(mpatches.Patch(color="green",  label="Helix entry"))
    if "arc_cw" in ops:
        handles.append(mpatches.Patch(color="orange", label="Arc link"))
    if "rapid" in ops:
        handles.append(mpatches.Patch(color="gray",   label="Rapid"))
    if handles:
        ax.legend(handles=handles, loc="upper right", fontsize=8)

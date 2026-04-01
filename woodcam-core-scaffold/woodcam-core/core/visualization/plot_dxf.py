"""
core/visualization/plot_dxf.py

Simple geometry visualizer using matplotlib.
No machine logic, no CAM logic.

- Segment objects are drawn in blue.
- Arc objects are drawn in green.
"""

import math
from typing import List, Union

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np

from core.contracts.geometry import Arc, Segment

GeometryEntity = Union[Segment, Arc]


def plot_geometries(
    entities: List[GeometryEntity],
    title: str = "DXF Geometry",
    show: bool = True,
) -> plt.Figure:
    """Plot a list of Segment and Arc objects.

    Args:
        entities: Flat list of geometry objects returned by the DXF importer.
        title:    Window / figure title.
        show:     If True, call plt.show() blocking until the window is closed.

    Returns:
        The matplotlib Figure so callers can save or further customize it.
    """
    fig, ax = plt.subplots()
    ax.set_aspect("equal")
    ax.set_title(title)
    ax.grid(True, linestyle="--", alpha=0.4)

    for entity in entities:
        if isinstance(entity, Segment):
            _draw_segment(ax, entity)
        elif isinstance(entity, Arc):
            _draw_arc(ax, entity)

    # Legend
    legend_handles = [
        mpatches.Patch(color="blue",  label="Segment (LINE)"),
        mpatches.Patch(color="green", label="Arc / Circle"),
    ]
    ax.legend(handles=legend_handles, loc="upper right", fontsize=8)

    if show:
        plt.show()

    return fig


# ---------------------------------------------------------------------------
# Drawing helpers
# ---------------------------------------------------------------------------

def _draw_segment(ax: plt.Axes, seg: Segment) -> None:
    """Draw a Segment as a blue line."""
    ax.plot(
        [seg.start.x, seg.end.x],
        [seg.start.y, seg.end.y],
        color="blue",
        linewidth=1.2,
    )


def _draw_arc(ax: plt.Axes, arc: Arc) -> None:
    """Draw an Arc as a green arc patch.

    A full circle (start_angle == 0, end_angle == 360) is drawn as a complete
    circle.  Partial arcs are drawn using a sampled polyline.
    """
    start = arc.start_angle
    end   = arc.end_angle

    # Normalise to a forward sweep (DXF arcs are CCW).
    if end <= start:
        end += 360.0

    # Sample enough points for a smooth curve.
    num_points = max(64, int(abs(end - start) * 2))
    angles_deg = np.linspace(start, end, num_points)
    angles_rad = np.radians(angles_deg)

    xs = arc.center.x + arc.radius * np.cos(angles_rad)
    ys = arc.center.y + arc.radius * np.sin(angles_rad)

    ax.plot(xs, ys, color="green", linewidth=1.2)

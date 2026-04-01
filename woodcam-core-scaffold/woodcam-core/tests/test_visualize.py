"""
tests/test_visualize.py

Visualiser tests for adaptive, helix-entry, and rest toolpaths.

Run from the project root:
    python tests/test_visualize.py

What it tests
-------------
* plot_commands() returns a Figure for each toolpath type.
* All four move colours (rapid/cut/helix/arc_cw) are handled without error.
* A combined 3-panel figure is built and shown at the end (main() only).

Colour reference
----------------
  rapid   → dashed gray
  cut     → blue
  helix   → green
  arc_cw  → orange
"""

import os
import sys

# Set non-interactive backend BEFORE importing pyplot so no display is needed
# during the unit-test portion.  main() switches to an interactive backend for
# the final combined-plot window.
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.contracts.geometry import ClosedProfile, Path, Point, Segment
from core.toolpath.adaptive import generate_adaptive_toolpath
from core.toolpath.helix_entry import generate_helix_entry
from core.toolpath.rest import generate_rest_toolpath
from core.visualization.plot_toolpath import plot_commands


# ---------------------------------------------------------------------------
# Profile helpers (shared with test_adaptive / test_rest)
# ---------------------------------------------------------------------------

def _square_profile(size: float) -> ClosedProfile:
    pts = [Point(0.0, 0.0), Point(size, 0.0), Point(size, size), Point(0.0, size)]
    segs = [Segment(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    return ClosedProfile(path=Path(segments=segs), is_clockwise=False)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def _sep(label: str) -> None:
    width = 60
    print("\n" + "=" * width)
    print(f"  {label}")
    print("=" * width)


def test_adaptive_plot():
    _sep("TEST 1 — adaptive toolpath (100×100, Ø12, helix ON)")

    profile = _square_profile(100.0)
    cmds = generate_adaptive_toolpath(
        profiles=[profile],
        tool_diameter=12.0,
        cut_z=-6.0,
        step_down=6.0,
        max_engagement_ratio=0.5,
        use_helix_entry=True,
    )

    op_counts = {op: sum(1 for c in cmds if c[0] == op)
                 for op in ("rapid", "cut", "helix", "arc_cw", "plunge", "retract")}

    print(f"  Total commands : {len(cmds)}")
    for op, n in op_counts.items():
        if n:
            print(f"    {op:<10}: {n}")

    fig = plot_commands(cmds, title="Adaptive — Ø12 tool, 100×100 pocket",
                        show=False, tool_diameter=12.0)

    assert isinstance(fig, plt.Figure),  "Expected a Figure"
    assert op_counts["cut"]   > 0,       "Should have cut moves"
    assert op_counts["helix"] > 0,       "Should have helix moves"
    assert op_counts["arc_cw"] > 0,      "Should have arc_cw moves"
    assert op_counts["rapid"] > 0,       "Should have rapid moves"
    assert op_counts["plunge"] == 0,     "Helix ON — no plunge expected"

    # Footprint circles land in zorder=0 (PatchCollection)
    from matplotlib.collections import PatchCollection
    footprint_cols = [c for c in fig.axes[0].collections
                      if isinstance(c, PatchCollection)]
    assert footprint_cols, "Expected footprint PatchCollection in axes"
    print(f"  Footprint circles : {len(footprint_cols[0].get_paths())} discs")

    plt.close(fig)
    print("  PASS")
    return cmds


def test_helix_plot():
    _sep("TEST 2 — standalone helix entry (Ø6, depth 9 mm, 3 turns)")

    cmds = generate_helix_entry(
        cx=50.0, cy=50.0,
        cut_z=-9.0,
        tool_diameter=6.0,
        step_down=3.0,
    )

    h_count = sum(1 for c in cmds if c[0] == "helix")
    print(f"  Total commands : {len(cmds)}")
    print(f"  Helix points   : {h_count}  (3 turns × 24 = 72 expected)")

    fig = plot_commands(cmds, title="Helix entry — Ø6, 3 turns, depth 9 mm",
                        show=False, tool_diameter=6.0)

    assert isinstance(fig, plt.Figure), "Expected a Figure"
    assert h_count == 72,               f"Expected 72 helix pts, got {h_count}"

    plt.close(fig)
    print("  PASS")
    return cmds


def test_rest_plot():
    _sep("TEST 3 — rest machining (O12 -> O6, 100x100)")

    profile = _square_profile(100.0)
    cmds = generate_rest_toolpath(
        profiles=[profile],
        previous_tool_diameter=12.0,
        current_tool_diameter=6.0,
        cut_z=-6.0,
        step_down=6.0,
    )

    cut_count   = sum(1 for c in cmds if c[0] == "cut")
    rapid_count = sum(1 for c in cmds if c[0] == "rapid")
    print(f"  Total commands : {len(cmds)}")
    print(f"  Cut commands   : {cut_count}")
    print(f"  Rapid commands : {rapid_count}")

    fig = plot_commands(cmds, title="Rest machining — O12 -> O6, 100x100 pocket",
                        show=False, tool_diameter=6.0)

    assert isinstance(fig, plt.Figure), "Expected a Figure"
    assert cut_count > 0,               "Should have cut moves"

    plt.close(fig)
    print("  PASS")
    return cmds


def test_combined_figure():
    _sep("TEST 4 — combined 3-panel figure (no show)")

    profile = _square_profile(100.0)

    adaptive_cmds = generate_adaptive_toolpath(
        [profile], tool_diameter=12.0, cut_z=-6.0, step_down=6.0,
    )
    helix_cmds = generate_helix_entry(
        cx=50.0, cy=50.0, cut_z=-9.0, tool_diameter=6.0, step_down=3.0,
    )
    rest_cmds = generate_rest_toolpath(
        [profile], previous_tool_diameter=12.0, current_tool_diameter=6.0,
        cut_z=-6.0, step_down=6.0,
    )

    fig = _make_combined_figure(adaptive_cmds, helix_cmds, rest_cmds, show=False)

    assert isinstance(fig, plt.Figure), "Expected a Figure"
    assert len(fig.axes) == 3,          "Expected 3 subplots"

    plt.close(fig)
    print("  Combined figure: 3 panels OK")
    print("  PASS")
    return fig


# ---------------------------------------------------------------------------
# Combined figure builder (reused in main)
# ---------------------------------------------------------------------------

def _make_combined_figure(adaptive_cmds, helix_cmds, rest_cmds, show: bool = True):
    """Build a 1x3 matplotlib figure showing all three toolpath types."""
    from core.visualization.plot_toolpath import _draw_toolpath, _add_legend, _draw_tool_footprint
    import matplotlib.patches as mpatches

    fig, axes = plt.subplots(1, 3, figsize=(18, 7))
    fig.suptitle("woodcam-core — Toolpath Visualiser", fontsize=13, fontweight="bold")

    panels = [
        (axes[0], adaptive_cmds, "Adaptive clearing\n(O12, helix + arc links)",  12.0),
        (axes[1], helix_cmds,    "Helix entry\n(O6, 3 turns, depth 9 mm)",        6.0),
        (axes[2], rest_cmds,     "Rest machining\n(O12 -> O6, corners)",           6.0),
    ]

    for ax, cmds, title, dia in panels:
        ax.set_aspect("equal")
        ax.set_title(title, fontsize=10)
        ax.grid(True, linestyle="--", alpha=0.3)
        _draw_tool_footprint(ax, cmds, dia)
        _draw_toolpath(ax, cmds)
        _add_legend(ax, cmds, tool_diameter=dia)

    plt.tight_layout()
    if show:
        plt.show()

    return fig


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Unit tests — Agg backend already active (set at module top, no windows).
    adaptive_cmds = test_adaptive_plot()
    helix_cmds    = test_helix_plot()
    rest_cmds     = test_rest_plot()
    test_combined_figure()

    print("\n" + "=" * 60)
    print("  All visualiser tests passed.")
    print("=" * 60)

    # Show the interactive combined plot.
    # Falls back to saving a PNG when no display is available.
    print("\n  Opening combined plot window…  (close to exit)")
    try:
        plt.switch_backend("TkAgg")
        _make_combined_figure(adaptive_cmds, helix_cmds, rest_cmds, show=True)
    except Exception:
        outpath = os.path.join(os.path.dirname(__file__), "toolpath_visualizer.png")
        plt.switch_backend("Agg")
        fig = _make_combined_figure(adaptive_cmds, helix_cmds, rest_cmds, show=False)
        fig.savefig(outpath, dpi=150, bbox_inches="tight")
        print(f"  No display available — saved to {outpath}")
        plt.close(fig)

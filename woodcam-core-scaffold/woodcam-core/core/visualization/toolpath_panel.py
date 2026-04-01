"""
core/visualization/toolpath_panel.py

Interactive 2-D toolpath control panel.

Layout
------
  Left panel  : widgets — tool selector, cut-direction, strategy, depth
                parameters, Generate button.
  Right panel : live sim-preview refreshed on every Generate click.

Usage
-----
  from core.visualization.toolpath_panel import ToolpathPanel
  ToolpathPanel("samples/test.dxf")          # blocks until window closed

  # Or: show=False to embed in a larger app
  panel = ToolpathPanel("samples/test.dxf", show=False)
  panel.fig.savefig("preview.png")
"""

import math
from typing import Any, Dict, List, Optional, Tuple

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
from matplotlib.widgets import Button, RadioButtons, TextBox

from core.contracts.geometry import ClosedProfile
from core.tools.tool_library import DEFAULT_LIBRARY
from core.toolpath.profile_toolpath import generate_profile_toolpath
from core.visualization.sim_preview import draw_toolpath_to_ax

# Tool names ordered largest → smallest (matches DEFAULT_LIBRARY.all_tools()).
_TOOL_NAMES: List[str] = [t.name for t in DEFAULT_LIBRARY.all_tools()]

# Colours shared with sim_preview colour scheme.
_COL_ACCENT  = "#2266cc"
_COL_BG_LEFT = "#f5f5f5"
_COL_SEP     = "#bbbbbb"
_COL_OK      = "#2a7a2a"
_COL_ERR     = "#bb2222"
_COL_NEUTRAL = "#555555"


# ---------------------------------------------------------------------------
# Panel
# ---------------------------------------------------------------------------

class ToolpathPanel:
    """Interactive matplotlib toolpath control panel.

    Parameters
    ----------
    dxf_path:
        Path to a ``.dxf`` file.  Profiles and holes are loaded once at
        construction and reused on every Generate click.
    show:
        If ``True`` (default) call ``plt.show()`` after building the panel,
        which blocks until the window is closed.
    """

    def __init__(self, dxf_path: str, show: bool = True, on_generate=None) -> None:
        self.dxf_path = dxf_path

        # Geometry (loaded once)
        self._profile: Optional[ClosedProfile] = None
        self._holes:   List[Dict[str, Any]]    = []
        self._origin:  Tuple[float, float]     = (0.0, 0.0)

        # Optional callback invoked when the user clicks Generate.
        # Signature: on_generate(params: dict) where params has keys:
        #   tool_name, cut_direction, climb, start_z, cut_z, step_down
        self._on_generate_cb = on_generate

        # Current widget state (defaults)
        self._tool_name:     str   = _TOOL_NAMES[0]
        self._cut_direction: str   = "outside"
        self._climb:         bool  = True      # True = climb, False = conventional
        self._start_z:       float = 0.0       # informational; generators always start from 0
        self._cut_z:         float = -5.0
        self._step_down:     float = 2.0

        self._load_geometry()
        self._build_figure()
        self._build_widgets()
        self._set_status("Ready — press Generate.", _COL_NEUTRAL)
        self._generate(None)           # initial render

        if show:
            plt.show()

    # -----------------------------------------------------------------------
    # Geometry loading
    # -----------------------------------------------------------------------

    def _load_geometry(self) -> None:
        from core.importers.dxf_importer import load_dxf
        from core.recognition.contour_detector import detect_contours
        from core.recognition.feature_classifier import classify_all_features

        entities = load_dxf(self.dxf_path, debug=False)
        detection = detect_contours(entities)
        closed_profiles = detection.get("closed_profiles", [])
        if not closed_profiles:
            return

        self._profile = closed_profiles[0]
        features = classify_all_features(entities, closed_profiles)
        self._holes = features.get("holes", [])

        segs  = self._profile.path.segments
        all_x = [s.start.x for s in segs] + [s.end.x for s in segs]
        all_y = [s.start.y for s in segs] + [s.end.y for s in segs]
        self._origin = (min(all_x), min(all_y))

    # -----------------------------------------------------------------------
    # Figure layout
    # -----------------------------------------------------------------------

    def _build_figure(self) -> None:
        self.fig = plt.figure("Toolpath Control Panel", figsize=(14, 8))
        self.fig.patch.set_facecolor(_COL_BG_LEFT)

        # Preview axes — fills the right ~68 % of the figure.
        self.preview_ax = self.fig.add_axes([0.32, 0.06, 0.66, 0.88])
        self.preview_ax.set_facecolor("white")

        # Thin vertical separator
        self.fig.add_artist(
            plt.Line2D(
                [0.307, 0.307], [0.02, 0.98],
                transform=self.fig.transFigure,
                color=_COL_SEP, linewidth=1.0,
            )
        )

        # Left-panel background rectangle
        self.fig.add_artist(
            mpatches.FancyBboxPatch(
                (0.005, 0.01), 0.295, 0.98,
                boxstyle="round,pad=0.005",
                transform=self.fig.transFigure,
                facecolor=_COL_BG_LEFT, edgecolor=_COL_SEP,
                linewidth=0.8, zorder=0,
            )
        )

        # Panel heading
        self.fig.text(
            0.152, 0.955, "Toolpath Settings",
            ha="center", va="center",
            fontsize=11, fontweight="bold", color="#222222",
        )

        # Status bar — updated after each Generate click
        self._status_obj = self.fig.text(
            0.152, 0.033, "",
            ha="center", va="center",
            fontsize=7, color=_COL_NEUTRAL,
            style="italic",
        )

    # -----------------------------------------------------------------------
    # Widgets
    # -----------------------------------------------------------------------

    def _build_widgets(self) -> None:
        fig = self.fig

        # ---- Tool ----
        fig.text(0.022, 0.900, "Tool", fontsize=8, fontweight="bold", color="#333333")
        ax_tool = fig.add_axes([0.018, 0.690, 0.278, 0.200], facecolor="white")
        ax_tool.set_title("")
        self.radio_tool = RadioButtons(
            ax_tool, _TOOL_NAMES, active=0, activecolor=_COL_ACCENT,
        )
        self.radio_tool.on_clicked(self._on_tool)
        _style_radio(self.radio_tool)

        # ---- Cut direction ----
        fig.text(0.022, 0.670, "Cut direction", fontsize=8, fontweight="bold", color="#333333")
        ax_dir = fig.add_axes([0.018, 0.555, 0.278, 0.110], facecolor="white")
        self.radio_dir = RadioButtons(
            ax_dir, ["outside", "inside", "on-line"],
            active=0, activecolor=_COL_ACCENT,
        )
        self.radio_dir.on_clicked(self._on_dir)
        _style_radio(self.radio_dir)

        # ---- Machining strategy ----
        fig.text(0.022, 0.535, "Strategy", fontsize=8, fontweight="bold", color="#333333")
        ax_strat = fig.add_axes([0.018, 0.440, 0.278, 0.090], facecolor="white")
        self.radio_strat = RadioButtons(
            ax_strat, ["climb", "conventional"],
            active=0, activecolor=_COL_ACCENT,
        )
        self.radio_strat.on_clicked(self._on_strat)
        _style_radio(self.radio_strat)

        # ---- Depth parameters ----
        fig.text(0.022, 0.415, "Depths (mm)", fontsize=8, fontweight="bold", color="#333333")

        # Start Z (informational — displayed in title; generators start from Z=0)
        fig.text(0.025, 0.372, "Start Z :", fontsize=8, color="#666666")
        ax_sz = fig.add_axes([0.168, 0.355, 0.118, 0.042], facecolor="white")
        self.tb_start_z = TextBox(ax_sz, "", initial=str(self._start_z))
        self.tb_start_z.on_submit(self._on_start_z)

        # Cut Z
        fig.text(0.025, 0.305, "Cut Z   :", fontsize=8, color="#333333")
        ax_cz = fig.add_axes([0.168, 0.288, 0.118, 0.042], facecolor="white")
        self.tb_cut_z = TextBox(ax_cz, "", initial=str(self._cut_z))
        self.tb_cut_z.on_submit(self._on_cut_z)

        # Step-down
        fig.text(0.025, 0.238, "Step-down:", fontsize=8, color="#333333")
        ax_sd = fig.add_axes([0.168, 0.221, 0.118, 0.042], facecolor="white")
        self.tb_step_down = TextBox(ax_sd, "", initial=str(self._step_down))
        self.tb_step_down.on_submit(self._on_step_down)

        # Small note for start Z
        fig.text(
            0.152, 0.196,
            "(Start Z is informational;\ncurrent generators always begin at Z=0)",
            fontsize=6, color="#999999", ha="center", va="top",
        )

        # ---- Generate button ----
        ax_btn = fig.add_axes([0.030, 0.100, 0.240, 0.075])
        self.btn = Button(ax_btn, "Generate", color=_COL_ACCENT, hovercolor="#3377dd")
        self.btn.label.set_color("white")
        self.btn.label.set_fontsize(10)
        self.btn.label.set_fontweight("bold")
        self.btn.on_clicked(self._generate)

    # -----------------------------------------------------------------------
    # Widget callbacks
    # -----------------------------------------------------------------------

    def _on_tool(self, label: str) -> None:
        self._tool_name = label

    def _on_dir(self, label: str) -> None:
        # Normalise "on-line" → internal key "on"
        self._cut_direction = "on" if label == "on-line" else label

    def _on_strat(self, label: str) -> None:
        self._climb = label == "climb"

    def _on_start_z(self, text: str) -> None:
        try:
            self._start_z = float(text)
            self._set_status("Start Z updated.", _COL_NEUTRAL)
        except ValueError:
            self._set_status("Start Z: enter a number (e.g. 0.0).", _COL_ERR)

    def _on_cut_z(self, text: str) -> None:
        try:
            v = float(text)
            if v < 0:
                self._cut_z = v
                self._set_status("Cut Z updated.", _COL_NEUTRAL)
            else:
                self._set_status("Cut Z must be negative (e.g. -5.0).", _COL_ERR)
        except ValueError:
            self._set_status("Cut Z: enter a negative number (e.g. -5.0).", _COL_ERR)

    def _on_step_down(self, text: str) -> None:
        try:
            v = float(text)
            if v > 0:
                self._step_down = v
                self._set_status("Step-down updated.", _COL_NEUTRAL)
            else:
                self._set_status("Step-down must be > 0 (e.g. 2.0).", _COL_ERR)
        except ValueError:
            self._set_status("Step-down: enter a positive number (e.g. 2.0).", _COL_ERR)

    # -----------------------------------------------------------------------
    # Generate & render
    # -----------------------------------------------------------------------

    def _generate(self, _event: Any) -> None:
        """Run the toolpath generator with the current widget values and refresh the preview."""
        if self._profile is None:
            self._set_status("No profile loaded — check DXF path.", _COL_ERR)
            return

        try:
            tool = DEFAULT_LIBRARY.get(self._tool_name)
        except KeyError:
            tool = None

        # "on-line" means no radial offset → pass tool_diameter=None.
        if self._cut_direction == "on" or tool is None:
            tool_diameter = None
            cut_direction = "outside"   # irrelevant when no offset
        else:
            tool_diameter = tool.diameter
            cut_direction = self._cut_direction

        step_down = self._step_down if self._step_down > 0 else None

        try:
            commands = generate_profile_toolpath(
                profiles=[self._profile],
                tool_diameter=tool_diameter,
                cut_direction=cut_direction,
                cut_z=self._cut_z,
                step_down=step_down,
            )
        except Exception as exc:  # surface generator errors without crashing
            self._set_status(f"Generator error: {exc}", _COL_ERR)
            return

        result: Dict[str, Any] = {
            "toolpath_commands": commands,
            "stages": [
                {
                    "name":          "finish",
                    "tool":          self._tool_name,
                    "command_count": len(commands),
                }
            ],
        }

        try:
            draw_toolpath_to_ax(
                self.preview_ax,
                result,
                self._profile,
                self._holes,
                self._origin,
                title=self._make_title(),
            )
        except Exception as exc:
            self._set_status(f"Preview error: {exc}", _COL_ERR)
            return

        cut_count = sum(1 for c in commands if c[0] == "cut")
        rapid_count = sum(1 for c in commands if c[0] == "rapid")
        self._set_status(
            f"Generated: {len(commands)} commands  ({cut_count} cuts, {rapid_count} rapids)",
            _COL_OK,
        )
        self.fig.canvas.draw_idle()

        # Notify external caller (e.g. cam.py) on real button clicks only.
        if _event is not None and self._on_generate_cb is not None:
            self._on_generate_cb({
                "tool_name":     self._tool_name,
                "cut_direction": self._cut_direction,
                "climb":         self._climb,
                "start_z":       self._start_z,
                "cut_z":         self._cut_z,
                "step_down":     self._step_down,
            })

    def _make_title(self) -> str:
        dir_label  = "on-line" if self._cut_direction == "on" else self._cut_direction
        strat      = "climb" if self._climb else "conventional"
        step_label = f"step-down {self._step_down} mm" if self._step_down else "single pass"
        return (
            f"{self._tool_name}  ·  {dir_label}  ·  {strat}  ·  "
            f"cut Z {self._cut_z} mm  ·  {step_label}"
        )


    # -----------------------------------------------------------------------
    # Status helpers
    # -----------------------------------------------------------------------

    def _set_status(self, message: str, color: str = _COL_NEUTRAL) -> None:
        """Update the status bar text and colour, then request a canvas redraw."""
        self._status_obj.set_text(message)
        self._status_obj.set_color(color)
        self.fig.canvas.draw_idle()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _style_radio(rb: RadioButtons) -> None:
    """Reduce RadioButtons label font size for the compact left panel.

    Uses hasattr guards so the function is safe across matplotlib versions
    whose RadioButtons internals differ (e.g. 'circles' was removed in 3.7+).
    """
    if hasattr(rb, "labels"):
        for label in rb.labels:
            label.set_fontsize(8)
    if hasattr(rb, "circles"):
        for circle in rb.circles:
            circle.set_radius(0.07)

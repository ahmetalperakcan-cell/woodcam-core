"""
core/visualization/sim_preview.py

2-D top-down toolpath simulation preview.

Colour scheme
-------------
  outer contour   → gray  (solid, 1.5 pt)
  drill points    → red   (filled semi-transparent circle + cross)
  rough/rest cuts → blue  (linewidth ∝ tool diameter, thicker)
  finish cuts     → green (linewidth ∝ tool diameter, thin)
  rapid moves     → very light gray (#e8e8e8) thin dashed
  start marker    → green directional triangle pointing along first move
  end marker      → red filled square at last position

Annotations
-----------
  Direction arrows on cut segments every _ARROW_STRIDE commands.
  Each independent pass is labelled with a sequential integer.
  Each stage is labelled (DRILL / ROUGH / REST / FINISH) at its centroid.

Usage
-----
  from core.visualization.sim_preview import preview_toolpath
  preview_toolpath(result, dxf_path="samples/test.dxf")
"""

import math
from typing import Any, Dict, List, Optional, Tuple

import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np

from core.contracts.geometry import Arc, ClosedProfile, Segment
from core.tools.tool_library import DEFAULT_LIBRARY

# Linewidth scale: tool_diameter (mm) × this factor → matplotlib points.
_LW_SCALE    = 0.3
_LW_MIN      = 0.5
# Draw a direction arrow every N cut commands.
_ARROW_STRIDE = 10


def _tool_lw(diameter: Optional[float]) -> float:
    """Return a linewidth (pts) proportional to the given tool diameter."""
    if diameter is None:
        return 1.0
    return max(_LW_MIN, diameter * _LW_SCALE)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def draw_toolpath_to_ax(
    ax: plt.Axes,
    result: Dict[str, Any],
    profile: Optional[ClosedProfile],
    holes: List[Dict[str, Any]],
    origin: Tuple[float, float],
    title: str = "",
) -> None:
    """Draw a complete toolpath preview onto an existing matplotlib axes.

    The axes is cleared before drawing so it can be re-used on every
    Generate call without leaking old artists.

    Args:
        ax:      Target axes (will be cleared and fully configured).
        result:  Dict with ``toolpath_commands`` and ``stages`` — matches the
                 return value of ``generate_cam_job()`` and the slim dicts
                 produced by :class:`~core.visualization.toolpath_panel.ToolpathPanel`.
        profile: Outer ``ClosedProfile`` drawn in gray, or ``None``.
        holes:   List of hole dicts ``{"center": [x, y], "radius": r}``.
        origin:  ``(ox, oy)`` subtracted from every coordinate so the plot is
                 in local part space (matches ``generate_cam_job`` convention).
        title:   Axes title string.
    """
    ox, oy = origin

    commands: List = result.get("toolpath_commands", [])
    stages: List[Dict[str, Any]] = result.get("stages", [])
    stage_slices = _split_by_stage(commands, stages)

    ax.cla()
    ax.set_aspect("equal")
    ax.set_title(title)
    ax.grid(True, linestyle="--", alpha=0.3)

    # 1. Outer contour in gray
    if profile is not None:
        _draw_profile(ax, profile, ox, oy)

    # 2. Drill holes — filled semi-transparent circle + outline + cross
    for hole in holes:
        cx_l = hole["center"][0] - ox
        cy_l = hole["center"][1] - oy
        r = hole["radius"]
        ax.add_patch(
            mpatches.Circle(
                (cx_l, cy_l), r,
                facecolor="red", edgecolor="red",
                alpha=0.25, linewidth=1.5, zorder=2,
            )
        )
        ax.add_patch(
            mpatches.Circle(
                (cx_l, cy_l), r,
                fill=False, edgecolor="red", linewidth=1.5, zorder=3,
            )
        )
        ax.plot(cx_l, cy_l, "r+", markersize=8, markeredgewidth=1.5, zorder=4)

    # Drill operation label at centroid of all holes
    if holes:
        cx_mean = sum(h["center"][0] - ox for h in holes) / len(holes)
        cy_mean = sum(h["center"][1] - oy for h in holes) / len(holes)
        ax.text(
            cx_mean, cy_mean, "DRILL",
            fontsize=7, fontweight="bold", color="white",
            ha="center", va="center",
            bbox=dict(boxstyle="round,pad=0.25", facecolor="red",
                      edgecolor="none", alpha=0.85),
            zorder=10,
        )

    # 3. Toolpath moves split by stage
    global_start_point: Optional[Tuple[float, float]] = None
    global_first_dir:   Optional[Tuple[float, float]] = None
    global_end_point:   Optional[Tuple[float, float]] = None
    seg_counter: List[int] = [0]
    stage_labels: List[Tuple[str, float, float, str]] = []

    for stage_name, tool_name, stage_cmds in stage_slices:
        cut_color = "green" if stage_name == "finish" else "blue"
        try:
            tool_dia = DEFAULT_LIBRARY.get(tool_name).diameter
        except (KeyError, AttributeError):
            tool_dia = None

        info = _draw_stage_commands(
            ax, stage_cmds, ox, oy, cut_color, tool_dia, seg_counter,
        )

        if global_start_point is None and info["start"] is not None:
            global_start_point = info["start"]
        if global_first_dir is None and info["first_dir"] is not None:
            global_first_dir = info["first_dir"]
        if info["end"] is not None:
            global_end_point = info["end"]
        if info["label_xy"] is not None:
            stage_labels.append(
                (stage_name.upper(), info["label_xy"][0], info["label_xy"][1], cut_color)
            )

    # 4. Stage operation labels (ROUGH / REST / FINISH at centroid of stage cuts)
    for label_text, lx, ly, color in stage_labels:
        ax.text(
            lx, ly, label_text,
            fontsize=7, fontweight="bold", color="white",
            ha="center", va="center",
            bbox=dict(boxstyle="round,pad=0.25", facecolor=color,
                      edgecolor="none", alpha=0.80),
            zorder=10,
        )

    # 5. Start arrow — green directional triangle pointing along first move
    if global_start_point is not None:
        sx, sy = global_start_point
        if global_first_dir is not None:
            ddx, ddy = global_first_dir
            angle_deg = math.degrees(math.atan2(ddy, ddx)) - 90
        else:
            angle_deg = 0.0
        ax.plot(
            sx, sy,
            marker=(3, 0, angle_deg), markersize=14,
            color="limegreen", markeredgecolor="darkgreen",
            markeredgewidth=1.2, zorder=9, linestyle="None",
        )

    # 6. End marker — red filled square at last position
    if global_end_point is not None:
        ax.plot(
            global_end_point[0], global_end_point[1],
            "s", markersize=9,
            color="crimson", markeredgecolor="darkred",
            markeredgewidth=1.2, zorder=9,
        )

    _add_legend(ax, has_profile=profile is not None, has_holes=bool(holes))

    ax.set_xlabel("X (mm)")
    ax.set_ylabel("Y (mm)")
    ax.autoscale_view()
    xl, xr = ax.get_xlim()
    yb, yt = ax.get_ylim()
    ax.set_xlim(min(xl, 0), xr)
    ax.set_ylim(min(yb, 0), yt)


def preview_toolpath(
    result: Dict[str, Any],
    dxf_path: Optional[str] = None,
    title: str = "Toolpath Simulation Preview",
    show: bool = True,
) -> plt.Figure:
    """Render a 2-D top-down toolpath simulation preview.

    Args:
        result:   Return value of ``generate_cam_job()``.
        dxf_path: Path to the source DXF file.  When supplied the outer contour
                  is drawn in gray and drill centres are marked in red.  When
                  omitted toolpath moves are drawn in absolute coordinates.
        title:    Figure title.
        show:     If True call ``plt.show()`` (blocks until the window is closed).

    Returns:
        The matplotlib Figure.
    """
    profile: Optional[ClosedProfile] = None
    holes: List[Dict[str, Any]] = []
    origin: Tuple[float, float] = (0.0, 0.0)

    if dxf_path is not None:
        profile, holes, origin = _detect_from_dxf(dxf_path)

    fig, ax = plt.subplots(figsize=(10, 8))
    draw_toolpath_to_ax(ax, result, profile, holes, origin, title=title)
    plt.tight_layout()

    if show:
        plt.show()

    return fig


# ---------------------------------------------------------------------------
# Drawing helpers
# ---------------------------------------------------------------------------

def _draw_profile(
    ax: plt.Axes, profile: ClosedProfile, ox: float, oy: float
) -> None:
    """Draw the outer contour in gray."""
    for seg in profile.path.segments:
        if isinstance(seg, Segment):
            ax.plot(
                [seg.start.x - ox, seg.end.x - ox],
                [seg.start.y - oy, seg.end.y - oy],
                color="gray", linewidth=1.5, solid_capstyle="round", zorder=1,
            )
        elif isinstance(seg, Arc):
            _draw_arc(ax, seg, ox, oy, color="gray", linewidth=1.5, zorder=1)


def _draw_arc(
    ax: plt.Axes, arc: Arc, ox: float, oy: float, **kwargs
) -> None:
    """Approximate an arc as a polyline and draw it, respecting winding direction."""
    a0 = math.radians(arc.start_angle)
    a1 = math.radians(arc.end_angle)

    if arc.clockwise:
        if a1 >= a0:
            a1 -= 2.0 * math.pi
        n_pts = max(32, int(abs(a0 - a1) / math.radians(5)) + 1)
        angles = np.linspace(a0, a1, n_pts)
    else:
        if a1 <= a0:
            a1 += 2.0 * math.pi
        n_pts = max(32, int(abs(a1 - a0) / math.radians(5)) + 1)
        angles = np.linspace(a0, a1, n_pts)

    xs = arc.center.x + arc.radius * np.cos(angles) - ox
    ys = arc.center.y + arc.radius * np.sin(angles) - oy
    ax.plot(xs, ys, **kwargs)


def _draw_direction_arrow(
    ax: plt.Axes,
    x1: float, y1: float,
    x2: float, y2: float,
    color: str,
    mutation_scale: float = 7.0,
) -> None:
    """Draw a filled arrowhead at the midpoint of segment (x1,y1)→(x2,y2).

    The segment line itself is already drawn; only the head is added (lw=0).
    Skips degenerate segments (length < 1e-6).
    """
    length = math.hypot(x2 - x1, y2 - y1)
    if length < 1e-6:
        return
    mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    eps = min(length * 0.15, 1.5)
    ax.annotate(
        "",
        xy=(mx + ux * eps, my + uy * eps),
        xytext=(mx - ux * eps, my - uy * eps),
        arrowprops=dict(
            arrowstyle="-|>",
            color=color,
            lw=0.0,
            mutation_scale=mutation_scale,
        ),
        zorder=5,
    )


def _draw_stage_commands(
    ax: plt.Axes,
    commands: List,
    ox: float,
    oy: float,
    cut_color: str,
    tool_diameter: Optional[float],
    seg_counter: List[int],
) -> Dict[str, Any]:
    """Draw one stage's commands.

    Returns a dict with keys:
        start     — first XY position reached (for the global start arrow)
        end       — last XY position (for the end marker)
        label_xy  — centroid of all cut XY positions (for the stage label)
        first_dir — (dx, dy) direction vector of the first cut segment
    """
    lw_cut   = _tool_lw(tool_diameter)

    cur_x: Optional[float] = None
    cur_y: Optional[float] = None
    start_point: Optional[Tuple[float, float]] = None
    first_dir:   Optional[Tuple[float, float]] = None
    pending_label: bool = False
    at_depth: bool = False  # True only between plunge and retract
    cut_positions: List[Tuple[float, float]] = []
    arrow_tick: int = 0

    for cmd in commands:
        op = cmd[0]

        if op == "rapid":
            _, tx, ty = cmd
            lx, ly = tx - ox, ty - oy
            if cur_x is not None:
                ax.plot(
                    [cur_x, lx], [cur_y, ly],
                    color="#e8e8e8", linewidth=0.6,
                    linestyle=(0, (5, 5)), alpha=0.85, zorder=3,
                )
            cur_x, cur_y = lx, ly
            if start_point is None:
                start_point = (lx, ly)

        elif op == "plunge":
            at_depth = True
            pending_label = True

        elif op == "retract":
            at_depth = False  # tool above workpiece — no cut lines until next plunge

        elif op in ("cut", "helix", "arc_cw"):
            if op == "cut":
                _, tx, ty = cmd
            elif op == "helix":
                _, tx, ty, _tz = cmd
            else:  # arc_cw
                _, tx, ty, _cx, _cy = cmd

            lx, ly = tx - ox, ty - oy

            # Only draw cut geometry when the tool is actually at cutting depth.
            if at_depth and cur_x is not None:
                ax.plot(
                    [cur_x, lx], [cur_y, ly],
                    color=cut_color, linewidth=lw_cut, alpha=0.85,
                    solid_capstyle="round", zorder=4,
                )
                if start_point is None:
                    start_point = (cur_x, cur_y)

                # Direction arrow every _ARROW_STRIDE cut commands.
                arrow_tick += 1
                if arrow_tick % _ARROW_STRIDE == 0:
                    _draw_direction_arrow(
                        ax, cur_x, cur_y, lx, ly,
                        color=cut_color, mutation_scale=6.0,
                    )

                # Capture first cut direction for the global start arrow.
                if first_dir is None:
                    first_dir = (lx - cur_x, ly - cur_y)

            # Pass-number label right after the plunge.
            if pending_label and at_depth and cur_x is not None:
                seg_counter[0] += 1
                ax.annotate(
                    str(seg_counter[0]),
                    xy=(cur_x, cur_y),
                    fontsize=7,
                    color=cut_color,
                    ha="center", va="center",
                    bbox=dict(
                        boxstyle="circle,pad=0.15",
                        facecolor="white",
                        edgecolor=cut_color,
                        linewidth=0.8,
                        alpha=0.85,
                    ),
                    zorder=8,
                )
            pending_label = False

            if at_depth:
                cut_positions.append((lx, ly))
            cur_x, cur_y = lx, ly

    label_xy: Optional[Tuple[float, float]] = None
    if cut_positions:
        label_xy = (
            sum(p[0] for p in cut_positions) / len(cut_positions),
            sum(p[1] for p in cut_positions) / len(cut_positions),
        )

    end_point = (cur_x, cur_y) if cur_x is not None else None

    return {
        "start":     start_point,
        "end":       end_point,
        "label_xy":  label_xy,
        "first_dir": first_dir,
    }


# ---------------------------------------------------------------------------
# Stage splitting
# ---------------------------------------------------------------------------

def _split_by_stage(
    commands: List,
    stages: List[Dict[str, Any]],
) -> List[Tuple[str, str, List]]:
    """Split the flat command list back into per-stage slices.

    Returns tuples of (stage_name, tool_name, commands).
    Drill stages are excluded — their output is emitted directly as G-code
    strings and is not present in ``toolpath_commands``.
    """
    slices: List[Tuple[str, str, List]] = []
    idx = 0
    for stage in stages:
        if stage["name"] == "drill":
            continue
        count = stage["command_count"]
        slices.append((stage["name"], stage["tool"], commands[idx: idx + count]))
        idx += count
    return slices


# ---------------------------------------------------------------------------
# Legend
# ---------------------------------------------------------------------------

def _add_legend(
    ax: plt.Axes, has_profile: bool, has_holes: bool
) -> None:
    handles = []
    if has_profile:
        handles.append(mpatches.Patch(color="gray", label="Outer contour"))
    if has_holes:
        handles.append(
            mpatches.Patch(
                facecolor="red", edgecolor="red", alpha=0.4,
                label="Drill hole",
            )
        )
    handles += [
        plt.Line2D([0], [0], color="blue",  linewidth=3.0, label="Rough / rest cut"),
        plt.Line2D([0], [0], color="green", linewidth=1.2, label="Finish cut"),
        plt.Line2D(
            [0], [0], color="#e8e8e8", linewidth=0.8, linestyle="--",
            label="Rapid move",
        ),
        # Direction arrow
        plt.Line2D(
            [0], [0], color="steelblue", marker=r"$\rightarrow$",
            linestyle="None", markersize=10, label="Cut direction",
        ),
        # Start arrow
        plt.Line2D(
            [0], [0], color="limegreen", marker=(3, 0, 0),
            linestyle="None", markersize=10, markeredgecolor="darkgreen",
            label="Start",
        ),
        # End marker
        plt.Line2D(
            [0], [0], color="crimson", marker="s",
            linestyle="None", markersize=9, markeredgecolor="darkred",
            label="End",
        ),
        # Pass number
        plt.Line2D(
            [0], [0], color="blue", marker="$1$", linestyle="None",
            markersize=10, label="Pass number",
        ),
    ]
    ax.legend(handles=handles, loc="upper right", fontsize=8)


# ---------------------------------------------------------------------------
# DXF detection helper
# ---------------------------------------------------------------------------

def _detect_from_dxf(
    dxf_path: str,
) -> Tuple[Optional[ClosedProfile], List[Dict[str, Any]], Tuple[float, float]]:
    """Load a DXF and return (outer_profile, holes, (ox, oy)).

    The origin (ox, oy) matches the convention used by ``generate_cam_job``:
    the (x_min, y_min) corner of the outer profile's bounding box, so all
    coordinates displayed are in local part space.
    """
    from core.importers.dxf_importer import load_dxf
    from core.recognition.contour_detector import detect_contours
    from core.recognition.feature_classifier import classify_all_features

    entities = load_dxf(dxf_path, debug=False)
    detection = detect_contours(entities)
    closed_profiles = detection.get("closed_profiles", [])

    if not closed_profiles:
        return None, [], (0.0, 0.0)

    profile = closed_profiles[0]
    features = classify_all_features(entities, closed_profiles)
    holes: List[Dict[str, Any]] = features.get("holes", [])

    segs = profile.path.segments
    all_x = [s.start.x for s in segs] + [s.end.x for s in segs]
    all_y = [s.start.y for s in segs] + [s.end.y for s in segs]
    ox, oy = min(all_x), min(all_y)

    return profile, holes, (ox, oy)


# ---------------------------------------------------------------------------
# Animated toolpath playback
# ---------------------------------------------------------------------------

def animate_toolpath(
    result: Dict[str, Any],
    dxf_path: Optional[str] = None,
    title: str = "Toolpath Animation",
    show: bool = True,
    interval_ms: int = 20,
) -> plt.Figure:
    """Step-by-step animated toolpath playback.

    Controls
    --------
    Play / Pause  — start or pause the animation.
    Reset         — stop and return to the beginning.
    Slower / Faster — adjust animation speed (steps per timer tick).

    The plot follows drill → rough → rest → finish order, matching the actual
    machined sequence.  Already-machined segments are drawn in full colour;
    the remaining path is shown as a very faint ghost.

    Args:
        result:      Return value of ``generate_cam_job()``.
        dxf_path:    Path to the source DXF file.  When supplied the outer
                     contour and drill circles are drawn as background.
        title:       Window / axes title string.
        interval_ms: Milliseconds between animation timer ticks (default 20).
        show:        If True call ``plt.show()`` (blocks until closed).

    Returns:
        The matplotlib Figure.
    """
    from matplotlib.widgets import Button as _Btn

    profile: Optional[ClosedProfile] = None
    holes: List[Dict[str, Any]] = []
    origin: Tuple[float, float] = (0.0, 0.0)
    if dxf_path is not None:
        profile, holes, origin = _detect_from_dxf(dxf_path)

    steps = _build_anim_steps(result, holes, origin)
    total = len(steps)

    # ---- Figure (all positions are normalised figure coordinates) ----------
    fig = plt.figure(figsize=(10, 9))

    # Main animation axes
    ax = fig.add_axes([0.07, 0.17, 0.88, 0.79])
    _draw_anim_background(ax, profile, holes, origin, steps)
    ax.set_title(title, fontsize=10, pad=6)

    # Gold tool-position cursor
    tool_dot, = ax.plot(
        [], [], "o",
        color="gold", markersize=11,
        markeredgecolor="darkorange", markeredgewidth=1.5,
        zorder=20,
    )

    # Info strip: three rows of text between the axes and the buttons
    status_txt = fig.text(
        0.10, 0.130, "Status: Ready",
        ha="left", va="center", fontsize=9, fontweight="bold", color="#333333",
    )
    step_txt = fig.text(
        0.50, 0.130, f"Step: 0 / {total}",
        ha="center", va="center", fontsize=9, color="#444444",
    )
    speed_txt = fig.text(
        0.90, 0.130, "Speed: 1.0x",
        ha="right", va="center", fontsize=9, color="#444444",
    )
    op_txt = fig.text(
        0.50, 0.105, "Operation: —",
        ha="center", va="center", fontsize=8, color="#666666",
    )

    # Button axes: Play | Pause | Reset     Slower | Faster
    ax_play   = fig.add_axes([0.03, 0.015, 0.13, 0.07])
    ax_pause  = fig.add_axes([0.18, 0.015, 0.13, 0.07])
    ax_reset  = fig.add_axes([0.33, 0.015, 0.13, 0.07])
    ax_slower = fig.add_axes([0.55, 0.015, 0.13, 0.07])
    ax_faster = fig.add_axes([0.70, 0.015, 0.13, 0.07])
    btn_play   = _Btn(ax_play,   "Play")
    btn_pause  = _Btn(ax_pause,  "Pause")
    btn_reset  = _Btn(ax_reset,  "Reset")
    btn_slower = _Btn(ax_slower, "Slower")
    btn_faster = _Btn(ax_faster, "Faster")
    for b in (btn_play, btn_pause, btn_reset, btn_slower, btn_faster):
        b.label.set_fontsize(9)

    # ---- Vector stock removal (Shapely) ------------------------------------
    # Rendering stack (back to front):
    #   0   – machined_bg : dark gray cavity floor (static, always behind stock)
    #   1   – rough_band  : darker stepover bands (below stock; visible only in cleared pocket)
    #   2   – stock_patch : opaque wood surface — primary visual (dynamic)
    #   4   – ghost paths : faint planning hint (static background)
    #   4.5 – finish_band : machined finish zone (above stock and rough; clearly visible)
    #   5   – rapid lines : dashed travel moves
    #   6   – cut lines   : thin toolpath (secondary)
    #   7   – drill ring  : hole outline
    #  10   – tool dot    : current tool position
    from shapely.geometry import box as _shp_box, Polygon as _ShpPoly
    _xl, _xr = ax.get_xlim()
    _yb, _yt = ax.get_ylim()
    _stock_poly_init = _shp_box(_xl, _yb, _xr, _yt)
    _stock_poly      = _stock_poly_init
    # Layer 0 – machined cavity floor (dark gray, always full bbox, never changes)
    ax.add_patch(mpatches.Rectangle(
        (_xl, _yb), _xr - _xl, _yt - _yb,
        facecolor="#a8a8a8", edgecolor="none", zorder=0,
    ))
    # Layer 2 – raw unmachined stock (opaque; disappears segment by segment)
    _stock_patch = _shapely_to_mpl_patch(
        _stock_poly,
        facecolor="#b8732e", edgecolor="#5c2e08",
        linewidth=1.5, alpha=1.0, zorder=2,
    )
    ax.add_patch(_stock_patch)
    # Layer 1 – rough/rest stepover band union (below stock; visible only in machined areas)
    _rough_band_poly  = _ShpPoly()
    _rough_band_patch = _shapely_to_mpl_patch(
        _rough_band_poly,
        facecolor="#6b3510", edgecolor="none",
        alpha=0.75, zorder=1,
    )
    ax.add_patch(_rough_band_patch)
    # Layer 4.5 – finish pass zone (above stock and rough; clearly visible machined surface)
    _finish_poly  = None
    _finish_patch = _shapely_to_mpl_patch(
        None,
        facecolor="#e8c060", edgecolor="#a07820",
        linewidth=0.8, alpha=1.0, zorder=4.5,
    )
    ax.add_patch(_finish_patch)

    # ---- Mutable animation state -------------------------------------------
    # Fixed timer tick = 100 ms.  Speed is controlled via skip_mod / steps_per_tick:
    #   0.25x → 1 step every 8 ticks  →  ~800 ms/step  (slow, very clear)
    #   0.5x  → 1 step every 4 ticks  →  ~400 ms/step  (clear)
    #   1.0x  → 1 step every tick     →  ~100 ms/step  (readable)
    #   2.0x  → 2 steps every tick    →   ~50 ms/step  (fast, still trackable)
    _SPEED_LABELS     = ["0.25x", "0.5x", "1.0x", "2.0x"]
    _STEPS_PER_TICK   = [1,       1,      1,       2]
    _SKIP_MOD         = [8,       4,      1,       1]   # advance only every Nth tick
    _TICK_INTERVAL_MS = 100
    _state: Dict[str, Any] = {
        "step":         0,
        "playing":      False,
        "done":         False,
        "artists":      [],     # artists added during playback (removable on Reset)
        "interval_idx": 0,     # default: 0.25x  (~800 ms/step)
        "tick_count":   0,     # counts raw timer ticks for the skip logic
        "cur_x":        0.0,
        "cur_y":        0.0,
        "timer":        None,
        # vector stock removal fields
        "stock_poly":       _stock_poly,
        "stock_patch":      _stock_patch,
        "rough_band_poly":  _rough_band_poly,
        "rough_band_patch": _rough_band_patch,
        "finish_poly":      _finish_poly,
        "finish_patch":     _finish_patch,
        "stock_bounds":     _stock_poly_init,  # used to clip finish_poly
    }

    # ---- Visual state helper -----------------------------------------------
    _COL_AVAILABLE = "#c8e6c9"  # soft green  — action you can take right now
    _COL_DIMMED    = "#eeeeee"  # light gray  — not applicable in current state

    def _update_btn_states() -> None:
        playing = _state["playing"]
        done    = _state["done"]
        # Play: green when paused/stopped and not done; gray otherwise
        btn_play.ax.set_facecolor(_COL_DIMMED if (playing or done) else _COL_AVAILABLE)
        # Pause: green only while playing
        btn_pause.ax.set_facecolor(_COL_AVAILABLE if playing else _COL_DIMMED)
        # Speed label
        speed_txt.set_text(f"Speed: {_SPEED_LABELS[_state['interval_idx']]}")
        # Status label with colour coding
        if done:
            status_txt.set_text("Status: Done")
            status_txt.set_color("#bb2222")
        elif playing:
            status_txt.set_text("Status: Playing")
            status_txt.set_color("#2a7a2a")
        elif _state["step"] == 0:
            status_txt.set_text("Status: Ready")
            status_txt.set_color("#333333")
        else:
            status_txt.set_text("Status: Paused")
            status_txt.set_color("#c07000")
        fig.canvas.draw_idle()

    # ---- Timer callback ----------------------------------------------------
    def _tick(_arg=None) -> None:
        if not _state["playing"]:
            return
        # 0.5x: only advance on every other tick
        _state["tick_count"] += 1
        idx = _state["interval_idx"]
        if _state["tick_count"] % _SKIP_MOD[idx] != 0:
            return
        for _ in range(_STEPS_PER_TICK[idx]):
            if _state["step"] >= total:
                _state["playing"] = False
                _state["done"]    = True
                _state["timer"].stop()
                step_txt.set_text(f"Step: {total} / {total}")
                op_txt.set_text("Operation: Done")
                _update_btn_states()
                return
            _draw_anim_step(ax, steps[_state["step"]], _state)
            _state["step"] += 1

        # Update tool cursor position
        tool_dot.set_data([_state["cur_x"]], [_state["cur_y"]])

        # Update step counter and current operation
        n = _state["step"]
        stage = steps[n - 1]["stage"] if n > 0 else ""
        step_txt.set_text(f"Step: {n} / {total}")
        op_txt.set_text(f"Operation: {stage}")
        fig.canvas.draw_idle()

    # ---- Timer factory (fixed interval; speed is stepped via logic above) -
    def _make_timer():
        t = fig.canvas.new_timer(interval=_TICK_INTERVAL_MS)
        t.add_callback(_tick)
        return t

    _state["timer"] = _make_timer()
    _update_btn_states()   # set initial button colours and labels

    # ---- Button callbacks --------------------------------------------------
    def _on_play(_event) -> None:
        if _state["playing"] or _state["done"]:
            return
        _state["playing"] = True
        _state["timer"].start()
        _update_btn_states()

    def _on_pause(_event) -> None:
        if not _state["playing"]:
            return
        _state["playing"] = False
        _state["timer"].stop()
        _update_btn_states()

    def _on_reset(_event) -> None:
        _state["timer"].stop()
        _state["playing"] = False
        _state["done"]    = False
        _state["step"]    = 0
        _state["cur_x"]   = 0.0
        _state["cur_y"]   = 0.0
        for artist in _state["artists"]:
            try:
                artist.remove()
            except Exception:
                pass
        _state["artists"].clear()
        tool_dot.set_data([], [])
        # restore vector stock to unmachined state
        _state["stock_patch"].remove()
        _state["stock_poly"]  = _stock_poly_init
        _state["stock_patch"] = _shapely_to_mpl_patch(
            _stock_poly_init,
            facecolor="#b8732e", edgecolor="#5c2e08",
            linewidth=1.5, alpha=1.0, zorder=2,
        )
        ax.add_patch(_state["stock_patch"])
        # restore rough band to empty
        _state["rough_band_patch"].remove()
        _state["rough_band_poly"]  = _ShpPoly()
        _state["rough_band_patch"] = _shapely_to_mpl_patch(
            _ShpPoly(),
            facecolor="#6b3510", edgecolor="none",
            alpha=0.75, zorder=1,
        )
        ax.add_patch(_state["rough_band_patch"])
        # restore finish layer to empty
        _state["finish_patch"].remove()
        _state["finish_poly"]  = None
        _state["finish_patch"] = _shapely_to_mpl_patch(
            None,
            facecolor="#e8c060", edgecolor="#a07820",
            linewidth=0.8, alpha=1.0, zorder=4.5,
        )
        ax.add_patch(_state["finish_patch"])
        step_txt.set_text(f"Step: 0 / {total}")
        op_txt.set_text("Operation: —")
        _update_btn_states()

    def _on_slower(_event) -> None:
        _state["interval_idx"] = max(0, _state["interval_idx"] - 1)
        _state["tick_count"]   = 0   # reset skip counter so change is immediate
        _update_btn_states()

    def _on_faster(_event) -> None:
        _state["interval_idx"] = min(len(_SPEED_LABELS) - 1, _state["interval_idx"] + 1)
        _state["tick_count"]   = 0   # reset skip counter so change is immediate
        _update_btn_states()

    btn_play.on_clicked(_on_play)
    btn_pause.on_clicked(_on_pause)
    btn_reset.on_clicked(_on_reset)
    btn_slower.on_clicked(_on_slower)
    btn_faster.on_clicked(_on_faster)

    if show:
        plt.show()

    return fig


def _build_anim_steps(
    result: Dict[str, Any],
    holes: List[Dict[str, Any]],
    origin: Tuple[float, float],
) -> List[Dict[str, Any]]:
    """Flatten toolpath commands + drill holes into a linear list of animation steps.

    Step dict keys
    --------------
    kind    - "drill" | "cut" | "rapid" | "move"
    ex, ey  - end XY in local part coordinates (always present)
    sx, sy  - start XY (present for "cut" and "rapid")
    r       - hole radius (present for "drill")
    color   - matplotlib colour string (present for "cut")
    lw      - line width in pts (present for "cut")
    stage   - "DRILL" | "ROUGH" | "REST" | "FINISH"
    """
    ox, oy = origin
    steps: List[Dict[str, Any]] = []

    # 1. Drill holes first (matches actual machined sequence)
    for hole in holes:
        cx = hole["center"][0] - ox
        cy = hole["center"][1] - oy
        steps.append({
            "kind": "drill",
            "ex": cx, "ey": cy,
            "r": hole["radius"],
            "stage": "DRILL",
        })

    # 2. Machining stages: rough → rest → finish
    commands: List = result.get("toolpath_commands", [])
    stages_meta: List[Dict[str, Any]] = result.get("stages", [])

    for stage_name, tool_name, stage_cmds in _split_by_stage(commands, stages_meta):
        cut_color = "green" if stage_name == "finish" else "blue"
        try:
            tool_dia = DEFAULT_LIBRARY.get(tool_name).diameter
        except (KeyError, AttributeError):
            tool_dia = None
        lw = _tool_lw(tool_dia)
        label = stage_name.upper()

        cur_x: Optional[float] = None
        cur_y: Optional[float] = None
        at_depth: bool = False  # True only between plunge and retract

        for cmd in stage_cmds:
            op = cmd[0]

            if op == "rapid":
                _, tx, ty = cmd
                lx, ly = tx - ox, ty - oy
                if cur_x is not None:
                    steps.append({
                        "kind": "rapid",
                        "sx": cur_x, "sy": cur_y,
                        "ex": lx,    "ey": ly,
                        "stage": label,
                    })
                else:
                    steps.append({"kind": "move", "ex": lx, "ey": ly, "stage": label})
                cur_x, cur_y = lx, ly

            elif op == "plunge":
                at_depth = True  # tool enters workpiece

            elif op == "retract":
                at_depth = False  # tool clears workpiece — subsequent moves are in air

            elif op in ("cut", "helix", "arc_cw"):
                if op == "cut":
                    _, tx, ty = cmd
                elif op == "helix":
                    _, tx, ty, _tz = cmd
                else:  # arc_cw
                    _, tx, ty, _cx2, _cy2 = cmd
                lx, ly = tx - ox, ty - oy
                # Only classify as a cut step when the tool is actually at depth.
                # If at_depth is False the command is treated as a positioning move
                # so it never appears as blue cut geometry in the animation.
                if cur_x is not None and at_depth:
                    steps.append({
                        "kind": "cut",
                        "sx": cur_x, "sy": cur_y,
                        "ex": lx,    "ey": ly,
                        "color": cut_color,
                        "lw": lw,
                        "tool_dia": tool_dia,
                        "stage": label,
                    })
                else:
                    steps.append({"kind": "move", "ex": lx, "ey": ly, "stage": label})
                cur_x, cur_y = lx, ly

    return steps


def _draw_anim_background(
    ax: plt.Axes,
    profile: Optional[Any],
    holes: List[Dict[str, Any]],
    origin: Tuple[float, float],
    steps: List[Dict[str, Any]],
) -> None:
    """Draw the static background layer: contour + faint ghost of all paths.

    The axes auto-scale is locked afterward so the view stays stable during
    playback.
    """
    ox, oy = origin

    if profile is not None:
        _draw_profile(ax, profile, ox, oy)

    # Faint ghost drill circles
    for hole in holes:
        cx = hole["center"][0] - ox
        cy = hole["center"][1] - oy
        ax.add_patch(mpatches.Circle(
            (cx, cy), hole["radius"],
            facecolor="red", edgecolor="red",
            alpha=0.08, linewidth=1.0, zorder=1,
        ))

    # Faint ghost cut segments (behind stock patches, planning hint only)
    for step in steps:
        if step["kind"] == "cut":
            ax.plot(
                [step["sx"], step["ex"]],
                [step["sy"], step["ey"]],
                color="#4488cc",
                linewidth=0.4,
                alpha=0.08,
                solid_capstyle="round",
                zorder=4,
            )

    ax.set_aspect("equal")
    ax.grid(True, linestyle="--", alpha=0.3)
    ax.set_xlabel("X (mm)")
    ax.set_ylabel("Y (mm)")
    ax.autoscale_view()
    xl, xr = ax.get_xlim()
    yb, yt = ax.get_ylim()
    ax.set_xlim(min(xl, 0), xr)
    ax.set_ylim(min(yb, 0), yt)
    ax.autoscale(False)  # lock limits so animation never resizes the view


def _draw_anim_step(
    ax: plt.Axes,
    step: Dict[str, Any],
    state: Dict[str, Any],
) -> None:
    """Render one animation step: add the corresponding artist to *ax*."""
    artists: List = state["artists"]
    kind = step["kind"]

    if kind == "drill":
        cx, cy, r = step["ex"], step["ey"], step["r"]
        # Drill hole: show as a dark outline ring, not a filled red blob
        hole_ring = mpatches.Circle(
            (cx, cy), r,
            facecolor="#b8b8b8", edgecolor="#404040",
            alpha=1.0, linewidth=1.2, zorder=7,
        )
        ax.add_patch(hole_ring)
        artists.append(hole_ring)
        state["cur_x"] = cx
        state["cur_y"] = cy
        if "stock_poly" in state:
            from shapely.geometry import Point as _sP
            _tool_geom = None
            try:
                _tool_geom = _sP(cx, cy).buffer(r + 0.5, resolution=16)
            except Exception:
                pass
            if _tool_geom is not None and not _tool_geom.is_empty:
                # ---------- drill sweep band (persists as dark disk) -------
                try:
                    _drill_band = _shapely_to_mpl_patch(
                        _tool_geom,
                        facecolor="#7a4520", edgecolor="none",
                        alpha=0.70, zorder=0.3,
                    )
                    ax.add_patch(_drill_band)
                    artists.append(_drill_band)
                except Exception:
                    pass
                # ---------- subtract from stock ----------------------------
                try:
                    _spoly = state["stock_poly"]
                    if not _spoly.is_valid:
                        _spoly = _spoly.buffer(0)
                    state["stock_poly"] = _spoly.difference(_tool_geom)
                    state["stock_patch"].remove()
                    state["stock_patch"] = _shapely_to_mpl_patch(
                        state["stock_poly"],
                        facecolor="#b8732e", edgecolor="#5c2e08",
                        linewidth=1.5, alpha=1.0, zorder=2,
                    )
                    ax.add_patch(state["stock_patch"])
                except Exception:
                    pass

    elif kind == "cut":
        ln, = ax.plot(
            [step["sx"], step["ex"]],
            [step["sy"], step["ey"]],
            color="#3366aa",
            linewidth=0.7,
            alpha=0.75,
            solid_capstyle="round",
            zorder=6,
        )
        artists.append(ln)
        state["cur_x"] = step["ex"]
        state["cur_y"] = step["ey"]
        if "stock_poly" in state:
            from shapely.geometry import LineString as _sLS
            _td  = step.get("tool_dia") or 3.0
            _stg = step.get("stage", "ROUGH")

            # Build ribbon geometry for this segment
            _ribbon = None
            try:
                _seg = _sLS([
                    (step["sx"], step["sy"]),
                    (step["ex"], step["ey"]),
                ])
                _tool_radius = _td * 0.5 * 0.9
                _ribbon = _seg.buffer(_tool_radius, cap_style=2, join_style=2)
                if _ribbon.is_empty:
                    _ribbon = None
            except Exception:
                pass

            if _ribbon is not None:
                # ------ subtract ribbon from stock (isolated try) ----------
                try:
                    _spoly = state["stock_poly"]
                    if not _spoly.is_valid:
                        _spoly = _spoly.buffer(0)
                    state["stock_poly"] = _spoly.difference(_ribbon)
                    state["stock_patch"].remove()
                    state["stock_patch"] = _shapely_to_mpl_patch(
                        state["stock_poly"],
                        facecolor="#b8732e", edgecolor="#5c2e08",
                        linewidth=1.5, alpha=1.0, zorder=2,
                    )
                    ax.add_patch(state["stock_patch"])
                except Exception:
                    pass

                # ------ grow band union (isolated try, never blocks stock) -
                try:
                    if _stg == "FINISH" and "finish_poly" in state:
                        _fp = state["finish_poly"]
                        if _fp is None:
                            state["finish_poly"] = _ribbon
                        else:
                            if not _fp.is_valid:
                                _fp = _fp.buffer(0)
                            state["finish_poly"] = _fp.union(_ribbon)
                        state["finish_patch"].remove()
                        state["finish_patch"] = _shapely_to_mpl_patch(
                            state["finish_poly"],
                            facecolor="#e8c060", edgecolor="#a07820",
                            linewidth=0.8, alpha=1.0, zorder=4.5,
                        )
                        ax.add_patch(state["finish_patch"])
                    elif "rough_band_poly" in state:
                        _rp = state["rough_band_poly"]
                        if not _rp.is_valid:
                            _rp = _rp.buffer(0)
                        state["rough_band_poly"] = _rp.union(_ribbon)
                        state["rough_band_patch"].remove()
                        state["rough_band_patch"] = _shapely_to_mpl_patch(
                            state["rough_band_poly"],
                            facecolor="#6b3510", edgecolor="none",
                            alpha=0.75, zorder=1,
                        )
                        ax.add_patch(state["rough_band_patch"])
                except Exception:
                    pass

    elif kind == "rapid":
        ln, = ax.plot(
            [step["sx"], step["ex"]],
            [step["sy"], step["ey"]],
            color="#c8c8c8", linewidth=0.6,
            linestyle=(0, (5, 5)), alpha=0.85, zorder=5,
        )
        artists.append(ln)
        state["cur_x"] = step["ex"]
        state["cur_y"] = step["ey"]

    elif kind == "move":
        state["cur_x"] = step["ex"]
        state["cur_y"] = step["ey"]


# ---------------------------------------------------------------------------
# Vector stock-removal helper
# ---------------------------------------------------------------------------

def _shapely_to_mpl_patch(geometry, **kwargs) -> "mpatches.PathPatch":
    """Convert a Shapely Polygon or MultiPolygon to a matplotlib PathPatch.

    Compatible with Shapely >= 1.7 and Shapely 2.x.  Empty / None geometries
    return an invisible empty patch so callers never need to guard against None.
    """
    from matplotlib.path import Path
    try:
        from shapely.geometry import MultiPolygon, Polygon
    except ImportError:
        return mpatches.PathPatch(Path(np.zeros((0, 2)), []), **kwargs)

    def _ring(coords):
        xy = np.asarray(coords, dtype=float)
        n = len(xy)
        if n < 2:
            return xy, np.full(n, Path.LINETO, dtype=np.uint8)
        codes = np.full(n, Path.LINETO, dtype=np.uint8)
        codes[0]  = Path.MOVETO
        codes[-1] = Path.CLOSEPOLY
        return xy, codes

    if geometry is None or (hasattr(geometry, "is_empty") and geometry.is_empty):
        return mpatches.PathPatch(Path(np.zeros((0, 2)), []), **kwargs)

    if hasattr(geometry, "geoms"):
        polys = [g for g in geometry.geoms
                 if isinstance(g, Polygon) and not g.is_empty]
    elif isinstance(geometry, Polygon):
        polys = [geometry]
    else:
        polys = []

    all_verts: List = []
    all_codes: List = []
    for poly in polys:
        verts, codes = _ring(poly.exterior.coords)
        all_verts.append(verts)
        all_codes.append(codes)
        for hole in poly.interiors:
            verts, codes = _ring(hole.coords)
            all_verts.append(verts)
            all_codes.append(codes)

    if not all_verts:
        return mpatches.PathPatch(Path(np.zeros((0, 2)), []), **kwargs)

    return mpatches.PathPatch(
        Path(np.concatenate(all_verts), np.concatenate(all_codes)),
        **kwargs,
    )

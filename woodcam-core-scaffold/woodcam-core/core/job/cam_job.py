"""
core/job/cam_job.py

End-to-end CAM job pipeline.

Pipeline
--------
1.  Load DXF  →  raw geometry entities
2.  Detect contours  →  closed profiles
3.  Select the first closed profile as the working boundary
4.  Rough:   adaptive clearing with tools[0]  (largest tool)
5.  Rest:    remove corner material left by each previous tool (tools[1..n-1])
6.  Finish:  contour profile pass with tools[-1]  (smallest / last tool)
7.  Merge all command lists into a single toolpath
8.  Emit G-code using the default wood-router machine profile

Return value
------------
    {
        "profile_count":         int,
        "selected_profile_index": int,
        "stages": [
            {"name": "rough",  "tool": "rough_12", "command_count": ...},
            {"name": "rest",   "tool": "finish_6", "command_count": ...},
            {"name": "rest",   "tool": "detail_4", "command_count": ...},
            {"name": "finish", "tool": "detail_4", "command_count": ...},
            {"name": "drill",  "tool": "(drill)",  "command_count": ...},
        ],
        "toolpath_commands": [...],
        "gcode_lines":       [...],
    }

Usage
-----
    from core.job.cam_job import generate_cam_job

    result = generate_cam_job(
        "samples/test.dxf",
        ["rough_12", "finish_6", "detail_4"],
    )
    print("\\n".join(result["gcode_lines"][:20]))
"""

import os
from typing import Any, Dict, List, Optional

from core.importers.dxf_importer import load_dxf
from core.recognition.contour_detector import detect_contours
from core.recognition.feature_classifier import classify_all_features
from core.tools.tool_library import DEFAULT_LIBRARY
from core.toolpath.adaptive import generate_adaptive_toolpath
from core.toolpath.rest import generate_rest_toolpath
from core.toolpath.profile_toolpath import generate_profile_toolpath
from core.machine.load_machine_profile import load_machine_profile
from core.post.gcode_generator import _DEFAULTS as _GCODE_DEFAULTS

# ---------------------------------------------------------------------------
# Tool-change tables (generic NC only)
# ---------------------------------------------------------------------------

# Maps tool name → T number used in the generic NC output.
_TOOL_NUMBER: Dict[str, int] = {
    "rough_12": 12,
    "finish_6":  6,
    "detail_4":  4,
}

# Maps tool name → spindle RPM for the generic NC output.
_TOOL_RPM: Dict[str, int] = {
    "rough_12": 12000,
    "finish_6": 18000,
    "detail_4": 18000,
}

_DRILL_TOOL_NUMBER: int = 1
_DRILL_RPM:         int = 8000

# Built-in machine profile resolved relative to this file so the pipeline
# works regardless of the working directory the caller uses.
_DEFAULT_PROFILE_PATH = os.path.normpath(
    os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..", "..", "data", "machine_profiles", "default_wood_router.json",
    )
)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_cam_job(
    dxf_path: str,
    tool_names: List[str],
    cut_z: float = -5.0,
    machine_profile_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Run a full CAM job for the first closed profile found in a DXF file.

    Args:
        dxf_path:             Path to the input DXF file.
        tool_names:           Ordered list of tool names from DEFAULT_LIBRARY,
                              largest first (e.g. ["rough_12", "finish_6", "detail_4"]).
        cut_z:                Final cutting depth (negative, mm).  Default -5.0.
        machine_profile_path: Path to a machine profile JSON.  When omitted the
                              built-in default_wood_router.json is used.

    Returns:
        Dict with keys: profile_count, selected_profile_index, stages,
        toolpath_commands, gcode_lines.

    Raises:
        ValueError: if no closed profiles are found, or fewer than 2 tools given.
        KeyError:   if a tool name is not in DEFAULT_LIBRARY.
    """
    if len(tool_names) < 2:
        raise ValueError(
            "generate_cam_job requires at least 2 tools (rough + finish)."
        )

    # --- 1. Load DXF ---
    entities = load_dxf(dxf_path, debug=False)

    # --- 2. Detect contours ---
    detection = detect_contours(entities)
    closed_profiles = detection["closed_profiles"]
    if not closed_profiles:
        raise ValueError(f"No closed profiles found in '{dxf_path}'.")

    # --- 2b. Classify features (holes from CIRCLE entities) ---
    features = classify_all_features(entities, closed_profiles)
    holes = _nearest_next_holes(features["holes"])

    # --- 3. Select first closed profile ---
    profile = closed_profiles[0]

    # --- 3b. Compute local coordinate origin and part dimensions from outer profile bbox ---
    ox_min, oy_min, ox_max, oy_max = _profile_bbox(profile)
    part_w = ox_max - ox_min
    part_h = oy_max - oy_min

    # --- 4. Resolve tools (validated by ToolLibrary.get) ---
    tools = [DEFAULT_LIBRARY.get(name) for name in tool_names]

    # --- 5. Build stages ---
    stages: List[Dict[str, Any]] = []
    all_commands: List = []

    # 5a. Roughing pass — adaptive clearing with the largest tool.
    rough_tool = tools[0]
    rough_cmds = _nearest_next_paths(generate_adaptive_toolpath(
        profiles=[profile],
        **rough_tool.adaptive_kwargs(cut_z=cut_z),
    ))
    stages.append({
        "name":          "rough",
        "tool":          rough_tool.name,
        "command_count": len(rough_cmds),
    })
    all_commands.extend(rough_cmds)

    # 5b. Rest machining — each subsequent tool cleans up after the previous one.
    for i, tool in enumerate(tools[1:], start=1):
        prev_tool = tools[i - 1]
        rest_cmds = _nearest_next_paths(generate_rest_toolpath(
            profiles=[profile],
            **tool.rest_kwargs(prev_tool, cut_z=cut_z),
        ))
        stages.append({
            "name":          "rest",
            "tool":          tool.name,
            "command_count": len(rest_cmds),
        })
        all_commands.extend(rest_cmds)

    # 5c. Finish pass — contour profile with the last (smallest) tool.
    finish_tool = tools[-1]
    finish_cmds = generate_profile_toolpath(
        [profile],
        tool_diameter=finish_tool.diameter,
        cut_direction="inside",
        cut_z=cut_z,
        step_down=finish_tool.step_down,
        lead_in_length=2.0,
        lead_out_length=2.0,
    )
    stages.append({
        "name":          "finish",
        "tool":          finish_tool.name,
        "command_count": len(finish_cmds),
    })
    all_commands.extend(finish_cmds)

    # --- 6. Load machine profile ---
    profile_path = machine_profile_path or _DEFAULT_PROFILE_PATH
    machine_profile = load_machine_profile(profile_path)

    # --- 7. Generate G-code (extended to handle all command types) ---
    gcode_lines = _generate_gcode(
        all_commands, machine_profile,
        origin=(ox_min, oy_min),
        part_size=(part_w, part_h),
        stages=stages,
    )

    # --- 8. Append drill operations after contour body (before program-end footer) ---
    if holes:
        _mp = machine_profile or {}
        safe_z    = _mp.get("safe_z",    _GCODE_DEFAULTS["safe_z"])
        feed_word = _mp.get("feed_word", "F")
        drill_lines = _drill_lines(
            holes, safe_z=safe_z,
            origin_x=ox_min, origin_y=oy_min,
            feed_word=feed_word,
        )
        # For generic NC, prepend tool-change + spindle-on before the drill block.
        if feed_word == "F":
            drill_lines = [
                "",
                f"T{_DRILL_TOOL_NUMBER} M6",
                f"M3 S{_DRILL_RPM}",
            ] + drill_lines
        # gcode_lines layout: [header×3] + [body…] + [footer×1]
        gcode_lines = gcode_lines[:-1] + drill_lines + [gcode_lines[-1]]
        stages.append({
            "name":          "drill",
            "tool":          "(drill)",
            "command_count": len(holes),
        })

    return {
        "profile_count":          len(closed_profiles),
        "selected_profile_index": 0,
        "stages":                 stages,
        "toolpath_commands":      all_commands,
        "gcode_lines":            gcode_lines,
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _generate_gcode(
    commands: List,
    machine_profile: Optional[Dict[str, Any]] = None,
    origin: tuple = (0.0, 0.0),
    part_size: tuple = (0.0, 0.0),
    stages: Optional[List] = None,
) -> List[str]:
    """Extended G-code emitter that handles all woodcam-core command types.

    Extends the standard ``generate_gcode`` to support:
      - ``("helix",  x, y, z)``    → G1 X Y Z (3-axis linear, plunge feed)
      - ``("arc_cw", x, y, cx, cy)`` → G1 X Y   (linear approximation, cut feed)

    All other ops delegate to the same logic as the standard generator.

    Args:
        origin:    (ox, oy) subtracted from every XY coordinate so output is
                   in part-local coordinates.  Default (0, 0) = no shift.
        part_size: (width, height) of the outer profile bounding box, made
                   available to metric_code format templates (e.g. Xilog header).
    """
    p = {**_GCODE_DEFAULTS, **(machine_profile or {})}
    feed_plunge = p["plunge_feed"]
    feed_cut    = p["cut_feed"]
    safe_z      = p["safe_z"]
    feed_word   = p.get("feed_word", "F")
    ox, oy      = origin
    dx, dy      = part_size

    # metric_code may contain {dx}/{dy} placeholders (e.g. Xilog "H DX={dx:.0f} …").
    metric_line = p["metric_code"].format(dx=dx, dy=dy)

    lines: List[str] = [
        f"{metric_line} ; metric",
        f"{p['absolute_code']} ; absolute positioning",
        f"G0 Z{safe_z} ; move to safe height",
    ]

    # Generic NC mode: emit tool-change + spindle commands per stage.
    # Guarded by feed_word == "F" so Morbidelli Xilog output is never affected.
    use_tool_changes = stages is not None and feed_word == "F"

    if use_tool_changes:
        idx = 0
        last_tool: Optional[str] = None
        for stage in stages:
            if stage["name"] == "drill":
                continue  # drill block is injected separately after this function
            tool_name = stage["tool"]
            count     = stage["command_count"]
            stage_cmds = commands[idx: idx + count]
            idx += count

            tool_num = _TOOL_NUMBER.get(tool_name, 99)
            rpm      = _TOOL_RPM.get(tool_name, 12000)

            lines.append("")
            if tool_name != last_tool:
                lines.append(f"T{tool_num} M6")
                lines.append(f"M3 S{rpm}")
                last_tool = tool_name
            lines.append(f"( {stage['name'].upper()} )")

            for cmd in stage_cmds:
                op = cmd[0]
                if op == "rapid":
                    _, x, y = cmd
                    lines.append(f"G0 X{x - ox:.4f} Y{y - oy:.4f}")
                elif op == "plunge":
                    _, z = cmd
                    lines.append(f"G1 Z{z:.4f} {feed_word}{feed_plunge}")
                elif op == "cut":
                    _, x, y = cmd
                    lines.append(f"G1 X{x - ox:.4f} Y{y - oy:.4f} {feed_word}{feed_cut}")
                elif op == "retract":
                    _, z = cmd
                    lines.append(f"G0 Z{z:.4f}")
                elif op == "helix":
                    _, x, y, z = cmd
                    lines.append(f"G1 X{x - ox:.4f} Y{y - oy:.4f} Z{z:.4f} {feed_word}{feed_plunge}")
                elif op == "arc_cw":
                    _, x, y, _cx, _cy = cmd
                    lines.append(f"G1 X{x - ox:.4f} Y{y - oy:.4f} {feed_word}{feed_cut}")

        lines.append("")
        lines.append("M5")
        lines.append(f"G0 Z{safe_z}")

    else:
        for cmd in commands:
            op = cmd[0]

            if op == "rapid":
                _, x, y = cmd
                lines.append(f"G0 X{x - ox:.4f} Y{y - oy:.4f}")

            elif op == "plunge":
                _, z = cmd
                lines.append(f"G1 Z{z:.4f} {feed_word}{feed_plunge}")

            elif op == "cut":
                _, x, y = cmd
                lines.append(f"G1 X{x - ox:.4f} Y{y - oy:.4f} {feed_word}{feed_cut}")

            elif op == "retract":
                _, z = cmd
                lines.append(f"G0 Z{z:.4f}")

            elif op == "helix":
                # Simultaneous 3-axis linear interpolation (best safe approximation
                # of helical motion without requiring G2/G3 helical interpolation).
                _, x, y, z = cmd
                lines.append(f"G1 X{x - ox:.4f} Y{y - oy:.4f} Z{z:.4f} {feed_word}{feed_plunge}")

            elif op == "arc_cw":
                # Linear move to endpoint — preserves correct final position while
                # keeping the G-code universally compatible (no I/J tracking needed).
                _, x, y, _cx, _cy = cmd
                lines.append(f"G1 X{x - ox:.4f} Y{y - oy:.4f} {feed_word}{feed_cut}")

            # Unknown ops are deliberately skipped (future extensibility).

    lines.append(f"{p['program_end_code']} ; program end")

    return lines


def _profile_bbox(profile) -> tuple:
    """Return (x_min, y_min, x_max, y_max) of a ClosedProfile's bounding box."""
    segs = profile.path.segments
    xs = [s.start.x for s in segs] + [s.end.x for s in segs]
    ys = [s.start.y for s in segs] + [s.end.y for s in segs]
    return min(xs), min(ys), max(xs), max(ys)


def _profile_origin(profile) -> tuple:
    """Return (x_min, y_min) of a ClosedProfile's bounding box."""
    x_min, y_min, _, _ = _profile_bbox(profile)
    return x_min, y_min


def _drill_lines(
    holes: List[Dict[str, Any]],
    safe_z: float = 5.0,
    drill_depth: float = -10.0,
    drill_feed: int = 200,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    feed_word: str = "F",
) -> List[str]:
    """Return G-code lines for a simple drill cycle (no canned cycles).

    Sequence per hole:
        G0 X{cx} Y{cy}        ; rapid to hole center (local coords)
        G0 Z{safe_z}          ; ensure at safe height
        G1 Z{drill_depth} {fw}{feed}  ; feed down
        G0 Z{safe_z}          ; retract

    Args:
        holes:       List of hole dicts with keys "center" ([x, y]) and "radius".
        safe_z:      Safe retract height (from machine profile).
        drill_depth: Drilling depth (negative mm).  Default -10.
        drill_feed:  Feed rate for the plunge move.  Default 200 mm/min.
        origin_x:    X offset subtracted from hole centers (outer bbox min X).
        origin_y:    Y offset subtracted from hole centers (outer bbox min Y).
        feed_word:   Feed-rate keyword letter ("F" for standard, "V" for Xilog).
    """
    lines: List[str] = ["( DRILL HOLES )"]
    for hole in holes:
        cx, cy = hole["center"]
        lx = cx - origin_x
        ly = cy - origin_y
        lines.append(f"G0 X{lx:.4f} Y{ly:.4f}")
        lines.append(f"G0 Z{safe_z:.4f}")
        lines.append(f"G1 Z{drill_depth:.4f} {feed_word}{drill_feed}")
        lines.append(f"G0 Z{safe_z:.4f}")
        lines.append("")  # blank line between holes for readability
    return lines


# ---------------------------------------------------------------------------
# Travel optimisation helpers
# ---------------------------------------------------------------------------

def _nearest_next_paths(commands: List) -> List:
    """Reorder independent path segments within *commands* by nearest-next XY.

    A segment is defined as the block of commands between two consecutive
    ``retract`` operations (inclusive of their trailing retract).  The start
    position used for nearest-next comparison is the XY of the first ``rapid``
    in each segment.
    Only the order of segments is changed; the commands inside each segment
    are left completely untouched.
    """
    if not commands:
        return commands

    # Split into segments that each end with a "retract".
    segments: List[List] = []
    current: List = []
    for cmd in commands:
        current.append(cmd)
        if cmd[0] == "retract":
            segments.append(current)
            current = []
    # Trailing commands without a retract are appended to the last segment.
    if current:
        if segments:
            segments[-1].extend(current)
        else:
            segments = [current]

    if len(segments) <= 1:
        return commands

    def _seg_start_xy(seg: List):
        for c in seg:
            if c[0] == "rapid":
                return (float(c[1]), float(c[2]))
        return (0.0, 0.0)

    def _seg_end_xy(seg: List):
        for c in reversed(seg):
            if c[0] in ("cut", "rapid"):
                return (float(c[1]), float(c[2]))
        return (0.0, 0.0)

    # Greedy nearest-next from (0, 0).
    remaining = list(range(len(segments)))
    result: List[List] = []
    cx, cy = 0.0, 0.0
    while remaining:
        best = min(
            remaining,
            key=lambda i: (
                (_seg_start_xy(segments[i])[0] - cx) ** 2
                + (_seg_start_xy(segments[i])[1] - cy) ** 2
            ),
        )
        result.append(segments[best])
        cx, cy = _seg_end_xy(segments[best])
        remaining.remove(best)

    return [cmd for seg in result for cmd in seg]


def _nearest_next_holes(holes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Reorder *holes* by nearest-next from the origin (0, 0).

    Only the traversal order is changed; the individual hole dicts are
    not modified.
    """
    if len(holes) <= 1:
        return list(holes)

    remaining = list(holes)
    result: List[Dict[str, Any]] = []
    cx, cy = 0.0, 0.0
    while remaining:
        best = min(
            remaining,
            key=lambda h: (
                (h["center"][0] - cx) ** 2 + (h["center"][1] - cy) ** 2
            ),
        )
        result.append(best)
        cx, cy = best["center"]
        remaining.remove(best)
    return result

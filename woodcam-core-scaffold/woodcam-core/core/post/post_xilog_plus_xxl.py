"""
core/post/post_xilog_plus_xxl.py

Morbidelli Author 427 KB — Xilog Plus XXL Arcs (mm) post processor.

Converts a toolpath command list into Xilog Plus XXL format.

Command types consumed:
    ("rapid",   x, y)
    ("plunge",  z)
    ("cut",     x, y)
    ("retract", z)
    ("helix",   x, y, z)
    ("arc_cw",  x, y, cx, cy)

Output format rules:
    - Millimetres, Z negative for cutting
    - Feed word is V (no F)
    - Arcs use I J centre-offset format (G2 CW, G3 CCW)
    - Tool numbers T101 / T102 / T103
    - No G21, G90, M3, M5
"""

from typing import Any, Dict, List, Optional, Tuple

Command = Tuple

_TOOL_MAP: Dict[str, int] = {
    "rough_12": 101,
    "finish_6": 102,
    "detail_4": 103,
}

_DEFAULTS: Dict[str, Any] = {
    "safe_z":      20.0,
    "stock_x":     700.0,
    "stock_y":     400.0,
    "stock_z":      18.0,
    "plunge_feed": 2000,
    "cut_feed":    6000,
}


def generate_xilog_xxl(
    commands: List[Command],
    *,
    origin: Tuple[float, float] = (0.0, 0.0),
    stock_size: Tuple[float, float, float] = (700.0, 400.0, 18.0),
    safe_z: float = 20.0,
    plunge_feed: int = 2000,
    cut_feed: int = 6000,
    stages: Optional[List[Dict[str, Any]]] = None,
) -> List[str]:
    """Convert toolpath commands to Xilog Plus XXL lines.

    Args:
        commands:    Flat list of toolpath command tuples.
        origin:      (ox, oy) subtracted from every XY coordinate.
        stock_size:  (dx, dy, dz) stock dimensions in mm.
        safe_z:      Safe retract height (positive, mm).
        plunge_feed: Plunge feed rate (mm/min).
        cut_feed:    Cut feed rate (mm/min).
        stages:      Stage metadata list from generate_cam_job().
                     Used to emit per-stage tool calls.

    Returns:
        Ordered list of XXL output strings.
    """
    ox, oy = origin
    sx, sy, sz = stock_size

    lines: List[str] = []

    # --- Header ---
    lines.append(f'H DX={sx:.0f} DY={sy:.0f} DZ={sz:.0f} -AD *MM /"DEF"')
    lines.append("SY=1")

    # --- Body ---
    cur_x: float = 0.0
    cur_y: float = 0.0

    if stages is not None:
        idx = 0
        for stage in stages:
            if stage["name"] == "drill":
                continue
            tool_name = stage["tool"]
            count = stage["command_count"]
            stage_cmds = commands[idx: idx + count]
            idx += count

            tool_num = _TOOL_MAP.get(tool_name, 101)

            _emit_commands(
                lines, stage_cmds, ox, oy,
                safe_z, plunge_feed, cut_feed, tool_num,
                emit_tool_on_first_rapid=True,
            )
    else:
        _emit_commands(
            lines, commands, ox, oy,
            safe_z, plunge_feed, cut_feed, 101,
            emit_tool_on_first_rapid=True,
        )

    # --- Footer ---
    lines.append(f"G0 Z{safe_z:.0f}")
    lines.append("M30")

    return lines


def _emit_commands(
    lines: List[str],
    commands: List[Command],
    ox: float,
    oy: float,
    safe_z: float,
    plunge_feed: int,
    cut_feed: int,
    tool_num: int,
    emit_tool_on_first_rapid: bool = True,
) -> None:
    """Append XXL lines for a sequence of commands."""
    tool_emitted = False
    cur_x: float = 0.0
    cur_y: float = 0.0

    for cmd in commands:
        op = cmd[0]

        if op == "rapid":
            _, x, y = cmd
            lx = x - ox
            ly = y - oy
            if emit_tool_on_first_rapid and not tool_emitted:
                lines.append(f"G0 X{lx:.4f} Y{ly:.4f} Z{safe_z:.0f} T{tool_num}")
                tool_emitted = True
            else:
                lines.append(f"G0 X{lx:.4f} Y{ly:.4f}")
            cur_x, cur_y = lx, ly

        elif op == "plunge":
            _, z = cmd
            lines.append(f"G1 Z{z:.4f} V{plunge_feed}")

        elif op == "cut":
            _, x, y = cmd
            lx = x - ox
            ly = y - oy
            lines.append(f"G1 X{lx:.4f} Y{ly:.4f} V{cut_feed}")
            cur_x, cur_y = lx, ly

        elif op == "retract":
            _, z = cmd
            lines.append(f"G0 Z{z:.4f}")

        elif op == "helix":
            _, x, y, z = cmd
            lx = x - ox
            ly = y - oy
            lines.append(f"G1 X{lx:.4f} Y{ly:.4f} Z{z:.4f} V{plunge_feed}")
            cur_x, cur_y = lx, ly

        elif op == "arc_cw":
            _, x, y, cx, cy = cmd
            lx = x - ox
            ly = y - oy
            i = cx - (cur_x + ox)
            j = cy - (cur_y + oy)
            lines.append(f"G2 X{lx:.4f} Y{ly:.4f} I{i:.4f} J{j:.4f} V{cut_feed}")
            cur_x, cur_y = lx, ly

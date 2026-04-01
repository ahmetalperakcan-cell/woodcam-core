"""
core/post/gcode_generator.py

Converts a toolpath command list into G-code lines.
Accepts an optional machine profile dict; falls back to hardcoded defaults
so existing call sites continue to work unchanged.

Input commands:
    ("rapid",   x, y)
    ("plunge",  z)
    ("cut",     x, y)
    ("retract", z)

Output:
    List of G-code strings (one line per entry, no newlines).
"""

from typing import Any, Dict, List, Optional, Tuple

Command = Tuple

# Hardcoded fallback defaults (matches default_wood_router.json)
_DEFAULTS: Dict[str, Any] = {
    "metric_code":    "G21",
    "absolute_code":  "G90",
    "safe_z":         5.0,
    "plunge_feed":    100,
    "cut_feed":       300,
    "program_end_code": "M30",
}


def generate_gcode(
    commands: List[Command],
    profile: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Convert a toolpath command list to G-code lines.

    Args:
        commands: Output of generate_profile_toolpath().
        profile:  Optional machine profile dict (from load_machine_profile).
                  When omitted, hardcoded defaults are used.

    Returns:
        Ordered list of G-code strings ready to be joined with newlines.
    """
    p = {**_DEFAULTS, **(profile or {})}

    feed_plunge = p["plunge_feed"]
    feed_cut    = p["cut_feed"]
    safe_z      = p["safe_z"]

    lines: List[str] = []

    # --- Header ---
    lines.append(f"{p['metric_code']} ; metric")
    lines.append(f"{p['absolute_code']} ; absolute positioning")
    lines.append(f"G0 Z{safe_z} ; move to safe height")

    # --- Body ---
    for cmd in commands:
        op = cmd[0]

        if op == "rapid":
            _, x, y = cmd
            lines.append(f"G0 X{x:.4f} Y{y:.4f}")

        elif op == "plunge":
            _, z = cmd
            lines.append(f"G1 Z{z:.4f} F{feed_plunge}")

        elif op == "cut":
            _, x, y = cmd
            lines.append(f"G1 X{x:.4f} Y{y:.4f} F{feed_cut}")

        elif op == "retract":
            _, z = cmd
            lines.append(f"G0 Z{z:.4f}")

    # --- Footer ---
    lines.append(f"{p['program_end_code']} ; program end")

    return lines


    # --- Footer ---
    lines.append("M30 ; program end")

    return lines

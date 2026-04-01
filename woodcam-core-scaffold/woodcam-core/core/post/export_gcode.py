"""
core/post/export_gcode.py

Writes a G-code line list to a .nc file.
No machine logic, no post-processing — pure file I/O.
"""

import os
from typing import List


def export_gcode(lines: List[str], output_path: str) -> None:
    """Write G-code lines to a file, creating parent directories as needed.

    Args:
        lines:       Ordered list of G-code strings (as returned by generate_gcode).
        output_path: Destination file path, e.g. "samples/output/test_output.nc".
    """
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        for line in lines:
            f.write(line + "\n")

    print(f"G-code exported: {output_path}")

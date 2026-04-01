"""cam.py — woodcam-core CLI entry point

Usage:
    python cam.py <input.dxf> [--machine <profile_name>]

Examples:
    python cam.py samples/test.dxf
    python cam.py samples/test.dxf --machine morbidelli_xilog_xxl

Machine profiles are loaded from:
    data/machine_profiles/<profile_name>.json

Pipeline (fixed tool sequence):
    rough_12  →  finish_6  →  detail_4

Output:
    Same directory and base name as the input file.
    Extension defaults to .nc; overridden by profile's output_extension field.
"""

import os
import sys

# Ensure the project root is importable when running from any directory.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core.job.cam_job import generate_cam_job
from core.machine.load_machine_profile import load_machine_profile
from core.post.export_gcode import export_gcode
from core.visualization.sim_preview import animate_toolpath
from core.visualization.toolpath_panel import ToolpathPanel
import matplotlib.pyplot as plt

TOOLS = ["rough_12", "finish_6", "detail_4"]

_PROFILES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "machine_profiles")


def _resolve_profile(profile_name: str) -> str:
    """Return the absolute path for a named machine profile, or exit with error."""
    path = os.path.join(_PROFILES_DIR, profile_name + ".json")
    if not os.path.isfile(path):
        available = [
            os.path.splitext(f)[0]
            for f in os.listdir(_PROFILES_DIR)
            if f.endswith(".json")
        ]
        print(f"Error: machine profile '{profile_name}' not found.")
        print(f"       Expected: {path}")
        print(f"       Available profiles: {', '.join(sorted(available))}")
        sys.exit(1)
    return path


def main(dxf_path: str, machine_profile_path: str = None) -> None:
    dxf_path = os.path.normpath(dxf_path)

    if not os.path.isfile(dxf_path):
        print(f"Error: file not found: '{dxf_path}'")
        sys.exit(1)

    # Determine output extension from profile (if one is selected).
    output_ext = ".nc"
    if machine_profile_path:
        profile_data = load_machine_profile(machine_profile_path)
        output_ext = profile_data.get("output_extension", ".nc")
    else:
        profile_data = None

    output_path = os.path.splitext(dxf_path)[0] + output_ext

    machine_label = (
        profile_data["name"] if profile_data else "default_wood_router"
    )
    print(f"Input   : {dxf_path}")
    print(f"Machine : {machine_label}")
    print(f"Tools   : {', '.join(TOOLS)}")
    print()

    # --- Toolpath Control Panel ---
    # Show the interactive panel so the operator can review/adjust cut
    # parameters before committing to the full generation run.
    # Clicking Generate in the panel fires the callback which stores the
    # chosen values and closes the panel window, returning control here.
    _panel_params: dict = {"cut_z": -5.0}   # fallback if panel is dismissed without Generate

    def _on_panel_generate(params: dict) -> None:
        _panel_params.update(params)
        plt.close(panel.fig)  # close panel → plt.show() below will return

    panel = ToolpathPanel(dxf_path, show=False, on_generate=_on_panel_generate)
    plt.show()   # blocks until the panel window is closed

    result = generate_cam_job(
        dxf_path, TOOLS,
        cut_z=_panel_params["cut_z"],
        machine_profile_path=machine_profile_path,
    )

    print(f"Profiles found   : {result['profile_count']}")
    print(f"Working profile  : #{result['selected_profile_index']}")
    print()

    total_commands = 0
    for stage in result["stages"]:
        print(f"  [{stage['name']:6s}]  tool={stage['tool']:12s}  commands={stage['command_count']}")
        total_commands += stage["command_count"]

    print()
    print(f"Total commands   : {total_commands}")
    print(f"Total G-code lines: {len(result['gcode_lines'])}")
    print()

    export_gcode(result["gcode_lines"], output_path)
    print(f"Output  : {output_path}")

    animate_toolpath(result, dxf_path=dxf_path)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        prog="cam.py",
        description="woodcam-core CLI — DXF to G-code",
    )
    parser.add_argument("input", help="Path to input .dxf file")
    parser.add_argument(
        "--machine",
        metavar="PROFILE_NAME",
        default=None,
        help="Machine profile name (without .json) from data/machine_profiles/",
    )

    args = parser.parse_args()

    profile_path = _resolve_profile(args.machine) if args.machine else None
    main(args.input, machine_profile_path=profile_path)

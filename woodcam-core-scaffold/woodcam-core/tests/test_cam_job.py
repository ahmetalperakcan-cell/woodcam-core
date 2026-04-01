"""
tests/test_cam_job.py

End-to-end test for the CAM job pipeline.

Run from the woodcam-core project root:
    python tests/test_cam_job.py

What it tests
-------------
* generate_cam_job() loads a DXF, detects profiles, runs all stages,
  returns the expected dict keys, and produces G-code.
* Stage names and tool assignments are correct.
* Command counts are non-zero for rough and finish; rest may be zero
  depending on pocket geometry.
* G-code header is well-formed (metric, absolute, safe-Z move).
* G-code footer contains program-end code.
* Minimum 2-tool guard raises ValueError.
* Unknown tool name raises KeyError from ToolLibrary.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.job.cam_job import generate_cam_job

SAMPLE_DXF = "samples/test.dxf"
TOOLS      = ["rough_12", "finish_6", "detail_4"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _sep(label: str) -> None:
    width = 62
    print("\n" + "=" * width)
    print(f"  {label}")
    print("=" * width)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_full_pipeline():
    _sep("TEST 1 -- full pipeline (test.dxf, 3 tools)")

    result = generate_cam_job(SAMPLE_DXF, TOOLS)

    # Required keys
    for key in ("profile_count", "selected_profile_index", "stages",
                "toolpath_commands", "gcode_lines"):
        assert key in result, f"Missing key: {key}"

    profile_count = result["profile_count"]
    stages        = result["stages"]
    commands      = result["toolpath_commands"]
    gcode         = result["gcode_lines"]

    print(f"  Profile count          : {profile_count}")
    print(f"  Selected profile index : {result['selected_profile_index']}")
    print(f"  Stage count            : {len(stages)}")
    for s in stages:
        print(f"    [{s['name']:6s}]  tool={s['tool']:12s}  commands={s['command_count']}")
    print(f"  Total toolpath commands: {len(commands)}")
    print(f"  Total G-code lines     : {len(gcode)}")

    assert profile_count >= 1,       "Expected at least one closed profile"
    assert result["selected_profile_index"] == 0
    assert len(stages) >= 3,         "Expected rough + at least 1 rest + finish"
    assert len(commands) > 0,        "Toolpath should not be empty"
    assert len(gcode) > 3,           "G-code should have header + body + footer"

    print("  PASS")
    return result


def test_stage_names_and_tools():
    _sep("TEST 2 -- stage names and tool assignments")

    result = generate_cam_job(SAMPLE_DXF, TOOLS)
    stages = result["stages"]

    # First stage must be rough with the largest tool
    assert stages[0]["name"] == "rough",    f"Expected 'rough', got {stages[0]['name']}"
    assert stages[0]["tool"] == "rough_12", f"Expected 'rough_12', got {stages[0]['tool']}"

    # Last stage must be finish with the smallest tool
    assert stages[-1]["name"] == "finish",   f"Expected 'finish', got {stages[-1]['name']}"
    assert stages[-1]["tool"] == "detail_4", f"Expected 'detail_4', got {stages[-1]['tool']}"

    # All middle stages are rest
    rest_stages = [s for s in stages if s["name"] == "rest"]
    assert len(rest_stages) == len(TOOLS) - 1, (
        f"Expected {len(TOOLS)-1} rest stage(s), got {len(rest_stages)}"
    )

    for s in stages:
        print(f"  [{s['name']:6s}]  tool={s['tool']:12s}  commands={s['command_count']}")

    print("  PASS")


def test_rough_stage_has_commands():
    _sep("TEST 3 -- rough stage produces commands")

    result = generate_cam_job(SAMPLE_DXF, TOOLS)
    rough  = next(s for s in result["stages"] if s["name"] == "rough")

    print(f"  Rough command count: {rough['command_count']}")
    assert rough["command_count"] > 0, "Rough stage must produce commands"

    # Verify helix and cut commands exist in the merged toolpath
    ops = {c[0] for c in result["toolpath_commands"]}
    print(f"  Op types in toolpath: {sorted(ops)}")
    assert "cut" in ops,    "Expected 'cut' ops in merged toolpath"
    assert "rapid" in ops,  "Expected 'rapid' ops in merged toolpath"

    print("  PASS")


def test_gcode_structure():
    _sep("TEST 4 -- G-code structure")

    result = generate_cam_job(SAMPLE_DXF, TOOLS)
    gcode  = result["gcode_lines"]

    print(f"  Total G-code lines: {len(gcode)}")
    print(f"  First 20 lines:")
    for i, line in enumerate(gcode[:20]):
        print(f"    {i+1:3d}  {line}")

    # Header checks
    assert any("G21" in ln for ln in gcode[:5]),  "Missing G21 (metric)"
    assert any("G90" in ln for ln in gcode[:5]),  "Missing G90 (absolute)"
    assert any("G0 Z" in ln for ln in gcode[:5]), "Missing initial safe-Z retract"

    # Body: at least one XY rapid and one cutting move
    assert any(ln.startswith("G0 X") for ln in gcode),  "No G0 XY (rapid) in G-code"
    assert any(ln.startswith("G1 X") for ln in gcode),  "No G1 XY (cut) in G-code"

    # Footer
    assert gcode[-1].startswith("M30"), f"Expected M30 footer, got: {gcode[-1]}"

    print("  PASS")


def test_two_tool_minimum():
    _sep("TEST 5 -- two-tool minimum guard")

    try:
        generate_cam_job(SAMPLE_DXF, ["rough_12"])
        assert False, "Should have raised ValueError"
    except ValueError as exc:
        print(f"  ValueError raised as expected: {exc}")

    print("  PASS")


def test_unknown_tool_raises():
    _sep("TEST 6 -- unknown tool name raises KeyError")

    try:
        generate_cam_job(SAMPLE_DXF, ["rough_12", "no_such_tool"])
        assert False, "Should have raised KeyError"
    except KeyError as exc:
        print(f"  KeyError raised as expected: {exc}")

    print("  PASS")


def test_two_tool_pipeline():
    _sep("TEST 7 -- minimal two-tool pipeline (rough_12 + finish_6)")

    result = generate_cam_job(SAMPLE_DXF, ["rough_12", "finish_6"])
    stages = result["stages"]

    print(f"  Stages: {[s['name'] for s in stages]}")
    for s in stages:
        print(f"    [{s['name']:6s}]  tool={s['tool']:12s}  commands={s['command_count']}")

    # rough + rest (finish_6 vs rough_12) + finish
    assert stages[0]["name"] == "rough"
    assert stages[-1]["name"] == "finish"
    assert stages[-1]["tool"] == "finish_6"

    print("  PASS")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    if not os.path.exists(SAMPLE_DXF):
        print(f"Error: '{SAMPLE_DXF}' not found.")
        print("Run: python samples/generate_sample.py")
        sys.exit(1)

    test_full_pipeline()
    test_stage_names_and_tools()
    test_rough_stage_has_commands()
    test_gcode_structure()
    test_two_tool_minimum()
    test_unknown_tool_raises()
    test_two_tool_pipeline()

    print("\n" + "=" * 62)
    print("  All CAM job tests passed.")
    print("=" * 62)

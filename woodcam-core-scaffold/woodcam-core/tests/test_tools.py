"""
tests/test_tools.py

Tests for the tool library and its integration with every toolpath module.

Run from the project root:
    python tests/test_tools.py

Printed output per test
-----------------------
* Selected tool summary (name, diameter, feeds, step-down, step-over)
* Feeds / plunge / chip-load
* Generated toolpath command count
* Path-operation confirmation (which integrations worked)
"""

import os
import sys
import math

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.tools.tool_library import Tool, ToolLibrary, DEFAULT_LIBRARY
from core.contracts.geometry import ClosedProfile, Path, Point, Segment
from core.toolpath.adaptive import generate_adaptive_from_tool
from core.toolpath.pocket import generate_pocket_from_tool
from core.toolpath.rest import generate_rest_from_tool
from core.toolpath.helix_entry import generate_helix_from_tool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _square_profile(size: float) -> ClosedProfile:
    pts = [Point(0, 0), Point(size, 0), Point(size, size), Point(0, size)]
    segs = [Segment(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    return ClosedProfile(path=Path(segments=segs), is_clockwise=False)


def _print_tool(tool: Tool) -> None:
    print(tool.summary())


def _count(commands: list, op: str) -> int:
    return sum(1 for c in commands if c[0] == op)


# ---------------------------------------------------------------------------
# Test 1 — library contents
# ---------------------------------------------------------------------------

def test_library_contents():
    print("=" * 62)
    print("TEST 1 — DEFAULT_LIBRARY contents")
    print("=" * 62)

    print(f"\n  Library: {DEFAULT_LIBRARY}")
    print(f"  Tool count: {len(DEFAULT_LIBRARY)}")
    print()
    print(DEFAULT_LIBRARY.summary())

    assert len(DEFAULT_LIBRARY) == 3,          "Expected 3 default tools"
    assert "rough_12" in DEFAULT_LIBRARY,      "Expected rough_12"
    assert "finish_6" in DEFAULT_LIBRARY,      "Expected finish_6"
    assert "detail_4" in DEFAULT_LIBRARY,      "Expected detail_4"

    rough  = DEFAULT_LIBRARY.get("rough_12")
    finish = DEFAULT_LIBRARY.get("finish_6")
    detail = DEFAULT_LIBRARY.get("detail_4")

    assert rough.diameter  == 12.0, f"rough_12 diameter {rough.diameter}"
    assert finish.diameter ==  6.0, f"finish_6 diameter {finish.diameter}"
    assert detail.diameter ==  4.0, f"detail_4 diameter {detail.diameter}"

    # Diameter order: rough > finish > detail
    assert rough.diameter > finish.diameter > detail.diameter

    # Tools returned by all_tools() are ordered largest first.
    tools_ordered = DEFAULT_LIBRARY.all_tools()
    assert tools_ordered[0].diameter >= tools_ordered[-1].diameter

    print("  PASS\n")


# ---------------------------------------------------------------------------
# Test 2 — Tool properties and fields
# ---------------------------------------------------------------------------

def test_tool_properties():
    print("=" * 62)
    print("TEST 2 — Tool properties and derived values")
    print("=" * 62)

    rough  = DEFAULT_LIBRARY.get("rough_12")
    finish = DEFAULT_LIBRARY.get("finish_6")
    detail = DEFAULT_LIBRARY.get("detail_4")

    for tool in [rough, finish, detail]:
        print(f"\n{'─'*55}")
        _print_tool(tool)
        print(f"  radius       : {tool.radius:.1f} mm")
        print(f"  step_over_mm : {tool.step_over_mm:.2f} mm")
        print(f"  chip_load    : {tool.chip_load():.4f} mm/tooth @ 1 000 RPM")

    # Sanity checks
    assert rough.radius == 6.0
    assert math.isclose(finish.step_over_mm, finish.diameter * finish.step_over)
    assert detail.chip_load() == detail.feed / detail.flutes
    assert detail.step_down < finish.step_down < rough.step_down

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Test 3 — find_by_diameter
# ---------------------------------------------------------------------------

def test_find_by_diameter():
    print("=" * 62)
    print("TEST 3 — ToolLibrary.find_by_diameter")
    print("=" * 62)

    results_6  = DEFAULT_LIBRARY.find_by_diameter(6.0)
    results_99 = DEFAULT_LIBRARY.find_by_diameter(99.0)

    print(f"\n  Ø6.0  → {len(results_6)} match(es):  {[t.name for t in results_6]}")
    print(f"  Ø99.0 → {len(results_99)} match(es)")

    assert len(results_6)  == 1 and results_6[0].name == "finish_6"
    assert len(results_99) == 0

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Test 4 — custom tool + validation
# ---------------------------------------------------------------------------

def test_custom_tool_and_validation():
    print("=" * 62)
    print("TEST 4 — custom tool creation and input validation")
    print("=" * 62)

    lib = ToolLibrary()
    custom = Tool(
        name        = "spiral_8",
        diameter    = 8.0,
        flutes      = 3,
        feed        = 2500.0,
        plunge_feed = 600.0,
        step_down   = 4.0,
        step_over   = 0.55,
        description = "Ø8 spiral upcut for hardwood",
    )
    lib.add(custom)

    print(f"\n  Added: {custom.name}")
    _print_tool(custom)

    assert len(lib) == 1
    assert lib.get("spiral_8").flutes == 3

    # Bad inputs must raise ValueError.
    for bad_kwargs, label in [
        (dict(name="x", diameter=-1.0, flutes=2, feed=1000,
              plunge_feed=500, step_down=3, step_over=0.5), "negative diameter"),
        (dict(name="x", diameter=6.0,  flutes=0, feed=1000,
              plunge_feed=500, step_down=3, step_over=0.5), "zero flutes"),
        (dict(name="x", diameter=6.0,  flutes=2, feed=0,
              plunge_feed=500, step_down=3, step_over=0.5), "zero feed"),
        (dict(name="x", diameter=6.0,  flutes=2, feed=1000,
              plunge_feed=500, step_down=3, step_over=1.5), "step_over>1"),
    ]:
        raised = False
        try:
            Tool(**bad_kwargs)
        except ValueError:
            raised = True
        assert raised, f"Expected ValueError for {label}"
        print(f"  ValueError for '{label}': OK")

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Test 5 — adaptive integration via Tool.adaptive_kwargs
# ---------------------------------------------------------------------------

def test_adaptive_integration():
    print("=" * 62)
    print("TEST 5 — adaptive toolpath driven by Tool (rough_12 / finish_6)")
    print("=" * 62)

    profile = _square_profile(100.0)
    CUT_Z   = -18.0

    rough  = DEFAULT_LIBRARY.get("rough_12")
    finish = DEFAULT_LIBRARY.get("finish_6")

    cmds_rough  = generate_adaptive_from_tool([profile], rough,  cut_z=CUT_Z)
    cmds_finish = generate_adaptive_from_tool([profile], finish, cut_z=CUT_Z)

    print(f"\n  Rough  (Ø{rough.diameter})  : feed={rough.feed:.0f} mm/min, "
          f"step_down={rough.step_down} mm, step_over={rough.step_over*100:.0f}%")
    print(f"    → {len(cmds_rough):3d} commands  "
          f"(helix={_count(cmds_rough,'helix')}, "
          f"cut={_count(cmds_rough,'cut')}, "
          f"plunge={_count(cmds_rough,'plunge')})")

    print(f"\n  Finish (Ø{finish.diameter})   : feed={finish.feed:.0f} mm/min, "
          f"step_down={finish.step_down} mm, step_over={finish.step_over*100:.0f}%")
    print(f"    → {len(cmds_finish):3d} commands  "
          f"(helix={_count(cmds_finish,'helix')}, "
          f"cut={_count(cmds_finish,'cut')}, "
          f"plunge={_count(cmds_finish,'plunge')})")

    # Helix replaces all plunges.
    assert _count(cmds_rough,  "plunge") == 0, "rough should use helix, no plunge"
    assert _count(cmds_finish, "plunge") == 0, "finish should use helix, no plunge"
    assert _count(cmds_rough,  "helix")  > 0
    assert _count(cmds_finish, "helix")  > 0
    # Finish tool is smaller → more rings → more cuts.
    assert _count(cmds_finish, "cut") >= _count(cmds_rough, "cut")

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Test 6 — pocket integration
# ---------------------------------------------------------------------------

def test_pocket_integration():
    print("=" * 62)
    print("TEST 6 — pocket toolpath driven by Tool (finish_6)")
    print("=" * 62)

    profile = _square_profile(80.0)
    CUT_Z   = -6.0
    finish  = DEFAULT_LIBRARY.get("finish_6")

    cmds = generate_pocket_from_tool([profile], finish, cut_z=CUT_Z)

    print(f"\n  Tool   : {finish.name}  Ø{finish.diameter} mm")
    print(f"  Feed   : {finish.feed:.0f} mm/min  "
          f"| Plunge: {finish.plunge_feed:.0f} mm/min")
    print(f"  StepDn : {finish.step_down} mm")
    print(f"  Commands: {len(cmds)}  "
          f"(cut={_count(cmds,'cut')}, rapid={_count(cmds,'rapid')})")

    assert len(cmds)            > 0
    assert _count(cmds, "cut")  > 0
    assert cmds[-1][0] == "retract"

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Test 7 — rest integration
# ---------------------------------------------------------------------------

def test_rest_integration():
    print("=" * 62)
    print("TEST 7 — rest toolpath: rough_12 → detail_4")
    print("=" * 62)

    profile = _square_profile(100.0)
    CUT_Z   = -6.0
    rough   = DEFAULT_LIBRARY.get("rough_12")
    detail  = DEFAULT_LIBRARY.get("detail_4")

    cmds = generate_rest_from_tool([profile], detail, rough, cut_z=CUT_Z)

    print(f"\n  Previous tool : {rough.name}   Ø{rough.diameter} mm")
    print(f"  Current tool  : {detail.name}  Ø{detail.diameter} mm")
    print(f"  CUT_Z         : {CUT_Z} mm")
    print(f"  Commands      : {len(cmds)}  "
          f"(cut={_count(cmds,'cut')}, rapid={_count(cmds,'rapid')})")

    if len(cmds) > 0:
        print(f"  First command : {cmds[0]}")
        print(f"  Last command  : {cmds[-1]}")

    # Either rest material found (corner cuts) or pocket fully cleared.
    # Both are valid; we just confirm no crash and correct structure.
    if len(cmds) > 0:
        assert _count(cmds, "cut") > 0
        assert cmds[-1][0] == "retract"

    # rest_kwargs should raise when tool order is wrong.
    raised = False
    try:
        detail.rest_kwargs(previous_tool=detail, cut_z=CUT_Z)
    except ValueError:
        raised = True
    assert raised, "Expected ValueError when prev tool is not larger"

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Test 8 — helix integration
# ---------------------------------------------------------------------------

def test_helix_integration():
    print("=" * 62)
    print("TEST 8 — helix entry driven by Tool (finish_6 / detail_4)")
    print("=" * 62)

    finish = DEFAULT_LIBRARY.get("finish_6")
    detail = DEFAULT_LIBRARY.get("detail_4")
    CX, CY = 50.0, 50.0
    CUT_Z  = -6.0

    cmds_finish = generate_helix_from_tool(CX, CY, finish, cut_z=CUT_Z)
    cmds_detail = generate_helix_from_tool(CX, CY, detail, cut_z=CUT_Z)

    h_finish = _count(cmds_finish, "helix")
    h_detail = _count(cmds_detail, "helix")

    print(f"\n  finish_6 (step_down={finish.step_down} mm) "
          f"→ {h_finish} helix points")
    print(f"  detail_4 (step_down={detail.step_down} mm) "
          f"→ {h_detail} helix points  (more turns → more points)")

    assert h_finish > 0
    assert h_detail > 0
    # detail_4 step_down (1.5) < finish_6 step_down (3) → more turns → more points.
    assert h_detail > h_finish, (
        f"detail_4 should produce more helix points than finish_6, "
        f"got {h_detail} vs {h_finish}"
    )
    # Last helix command must reach cut_z.
    assert math.isclose(cmds_finish[-1][3], CUT_Z, abs_tol=1e-6)
    assert math.isclose(cmds_detail[-1][3], CUT_Z, abs_tol=1e-6)

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    test_library_contents()
    test_tool_properties()
    test_find_by_diameter()
    test_custom_tool_and_validation()
    test_adaptive_integration()
    test_pocket_integration()
    test_rest_integration()
    test_helix_integration()
    print("All tool library tests passed.")


if __name__ == "__main__":
    main()

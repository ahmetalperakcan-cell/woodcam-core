"""
tests/test_helix_entry.py

Tests for the helical ramp entry module and its integration with the
adaptive clearing toolpath.

Run from the project root:
    python tests/test_helix_entry.py

What is printed
---------------
* Helix command count
* Confirmation that "plunge" is absent when helix is active
* Entry depth reached
* 3-D helix path length
* Orbit radius
* First 15 commands for visual inspection
"""

import os
import sys
import math

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.contracts.geometry import ClosedProfile, Path, Point, Segment
from core.toolpath.helix_entry import generate_helix_entry, helix_stats
from core.toolpath.adaptive import generate_adaptive_toolpath


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _square_profile(size: float) -> ClosedProfile:
    pts = [Point(0, 0), Point(size, 0), Point(size, size), Point(0, size)]
    segs = [Segment(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    return ClosedProfile(path=Path(segments=segs), is_clockwise=False)


def _print_commands(commands: list, limit: int = 15) -> None:
    for cmd in commands[:limit]:
        op = cmd[0]
        if op == "rapid":
            print(f"  RAPID    X{cmd[1]:8.3f}  Y{cmd[2]:8.3f}")
        elif op == "plunge":
            print(f"  PLUNGE   Z{cmd[1]:8.3f}")
        elif op == "helix":
            print(f"  HELIX    X{cmd[1]:8.3f}  Y{cmd[2]:8.3f}  Z{cmd[3]:8.3f}")
        elif op == "cut":
            print(f"  CUT      X{cmd[1]:8.3f}  Y{cmd[2]:8.3f}")
        elif op == "arc_cw":
            print(f"  ARC_CW   X{cmd[1]:8.3f}  Y{cmd[2]:8.3f}"
                  f"  CX{cmd[3]:8.3f}  CY{cmd[4]:8.3f}")
        elif op == "retract":
            print(f"  RETRACT  Z{cmd[1]:8.3f}")
    if len(commands) > limit:
        print(f"  … ({len(commands) - limit} more commands)")


# ---------------------------------------------------------------------------
# Test 1 — standalone helix entry (1 turn, depth=6 mm)
# ---------------------------------------------------------------------------

def test_standalone_helix():
    print("=" * 60)
    print("TEST 1 — standalone helix entry, Ø6 tool, 1 turn, depth 6 mm")
    print("=" * 60)

    TOOL_D = 6.0
    CUT_Z  = -6.0
    CX, CY = 50.0, 50.0

    commands = generate_helix_entry(CX, CY, CUT_Z, TOOL_D)
    stats = helix_stats(commands)

    expected_radius = TOOL_D * 0.4

    print(f"\n  Helix commands  : {stats['helix_command_count']}")
    print(f"  Plunge commands : {stats['plunge_command_count']}  (should be 0)")
    print(f"  Entry depth     : {stats['entry_depth_mm']:.3f} mm  "
          f"(should be {abs(CUT_Z):.1f} mm)")
    print(f"  Helix path len  : {stats['helix_path_length_mm']:.2f} mm")
    print(f"  Orbit radius    : {stats['orbit_radius_mm']:.3f} mm  "
          f"(expected ≈ {expected_radius:.3f} mm)")

    print("\n  All helix commands:")
    _print_commands(commands, limit=len(commands))

    assert stats["helix_command_count"] > 0,     "Expected helix commands"
    assert stats["plunge_command_count"] == 0,    "No plunge expected in helix output"
    assert math.isclose(stats["entry_depth_mm"], abs(CUT_Z), abs_tol=1e-6), (
        f"Entry depth {stats['entry_depth_mm']} != {abs(CUT_Z)}"
    )
    assert stats["helix_path_length_mm"] > 0,    "Expected non-zero 3D path length"
    # First command must be rapid
    assert commands[0][0] == "rapid",             "First command must be rapid"
    # Last command lands at cut_z
    assert math.isclose(commands[-1][3], CUT_Z, abs_tol=1e-6), (
        f"Last helix Z {commands[-1][3]} != cut_z {CUT_Z}"
    )

    print("\n  PASS\n")
    return stats


# ---------------------------------------------------------------------------
# Test 2 — helix with step_down (multi-turn pitch)
# ---------------------------------------------------------------------------

def test_helix_step_down():
    print("=" * 60)
    print("TEST 2 — helix entry, step_down=3 mm → 2 turns for depth 6 mm")
    print("=" * 60)

    TOOL_D    = 8.0
    CUT_Z     = -6.0
    STEP_DOWN = 3.0
    CX, CY    = 0.0, 0.0

    cmds_single = generate_helix_entry(CX, CY, CUT_Z, TOOL_D)
    cmds_multi  = generate_helix_entry(CX, CY, CUT_Z, TOOL_D, step_down=STEP_DOWN)

    s_single = helix_stats(cmds_single)
    s_multi  = helix_stats(cmds_multi)

    print(f"\n  1-turn helix  → {s_single['helix_command_count']:3d} points, "
          f"{s_single['helix_path_length_mm']:.1f} mm  (1 turn × full depth)")
    print(f"  2-turn helix  → {s_multi['helix_command_count']:3d} points, "
          f"{s_multi['helix_path_length_mm']:.1f} mm  (2 turns × {STEP_DOWN} mm pitch)")

    expected_turns = abs(CUT_Z) / STEP_DOWN   # = 2.0
    ratio = s_multi["helix_command_count"] / s_single["helix_command_count"]

    assert math.isclose(ratio, expected_turns, rel_tol=0.05), (
        f"2-turn helix should have ~{expected_turns}x more commands than 1-turn, "
        f"got ratio {ratio:.2f}"
    )
    assert s_multi["helix_path_length_mm"] > s_single["helix_path_length_mm"], (
        "2-turn helix should have a longer 3D path than 1-turn"
    )

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Test 3 — adaptive toolpath with helix entry (use_helix_entry=True)
# ---------------------------------------------------------------------------

def test_adaptive_with_helix():
    print("=" * 60)
    print("TEST 3 — adaptive toolpath, helix ON  vs  helix OFF")
    print("=" * 60)

    TOOL_D = 6.0
    CUT_Z  = -6.0
    profile = _square_profile(80.0)

    cmds_helix = generate_adaptive_toolpath(
        [profile], TOOL_D, cut_z=CUT_Z, use_helix_entry=True
    )
    cmds_plain = generate_adaptive_toolpath(
        [profile], TOOL_D, cut_z=CUT_Z, use_helix_entry=False
    )

    helix_count  = sum(1 for c in cmds_helix if c[0] == "helix")
    plunge_helix = sum(1 for c in cmds_helix if c[0] == "plunge")
    plunge_plain = sum(1 for c in cmds_plain if c[0] == "plunge")

    print(f"\n  Helix ON  → total {len(cmds_helix):3d} cmds, "
          f"helix={helix_count}, plunge={plunge_helix}")
    print(f"  Helix OFF → total {len(cmds_plain):3d} cmds, "
          f"helix=0,           plunge={plunge_plain}")

    print("\n  First 15 commands (helix ON):")
    _print_commands(cmds_helix, limit=15)

    assert helix_count > 0,      "Expected helix commands when use_helix_entry=True"
    assert plunge_helix == 0,    "No plunge expected when helix entry is active"
    assert plunge_plain > 0,     "Expected plunge commands when helix entry is OFF"
    assert len(cmds_helix) > len(cmds_plain), (
        "Helix path should have more commands than plain plunge path"
    )

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Test 4 — step_down layers with helix entry each layer
# ---------------------------------------------------------------------------

def test_adaptive_helix_multilayer():
    print("=" * 60)
    print("TEST 4 — adaptive + helix + step_down=3 mm (3 layers)")
    print("=" * 60)

    TOOL_D    = 6.0
    CUT_Z     = -9.0
    STEP_DOWN = 3.0
    profile   = _square_profile(80.0)

    commands = generate_adaptive_toolpath(
        [profile], TOOL_D, cut_z=CUT_Z, step_down=STEP_DOWN,
        use_helix_entry=True,
    )

    helix_cmds  = [c for c in commands if c[0] == "helix"]
    plunge_cmds = [c for c in commands if c[0] == "plunge"]
    retract_cmds = [c for c in commands if c[0] == "retract"]

    # Unique Z depths reached by helix descents.
    layer_depths = sorted(set(
        round(c[3], 6) for c in helix_cmds
        if math.isclose(c[3], round(c[3]), abs_tol=1e-3)
    ))

    print(f"\n  Total commands   : {len(commands)}")
    print(f"  Helix commands   : {len(helix_cmds)}")
    print(f"  Plunge commands  : {len(plunge_cmds)}  (should be 0)")
    print(f"  Layer count      : {len(retract_cmds)}  (retract per layer)")
    print(f"  Helix end depths : {[round(d, 4) for d in sorted(set(c[3] for c in helix_cmds if c == helix_cmds[-1] or True))[-3:]]}")

    # Confirm no vertical plunges.
    assert len(plunge_cmds) == 0, f"Expected 0 plunges, got {len(plunge_cmds)}"
    assert len(helix_cmds)  > 0,  "Expected helix commands"
    assert len(retract_cmds) == 3, (
        f"Expected 3 retracts (one per layer), got {len(retract_cmds)}"
    )

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    test_standalone_helix()
    test_helix_step_down()
    test_adaptive_with_helix()
    test_adaptive_helix_multilayer()
    print("All helix entry tests passed.")


if __name__ == "__main__":
    main()

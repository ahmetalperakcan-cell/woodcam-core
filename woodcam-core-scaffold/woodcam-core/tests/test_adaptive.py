"""
tests/test_adaptive.py

Smoke-test and diagnostics for the adaptive 2D clearing toolpath.

Run from the project root:
    python tests/test_adaptive.py

What it checks
--------------
* A square pocket (100 × 100 mm) produces the expected ring count.
* A narrow pocket (smaller than the tool) gracefully returns zero commands.
* A rectangular pocket with step_down generates multi-layer output.

Printed output
--------------
* Command count (total, cut, arc)
* Path length (mm)
* Engagement angle (degrees and percent)
* First 20 commands for visual inspection
"""

import os
import sys
import math

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.contracts.geometry import ClosedProfile, Path, Point, Segment
from core.toolpath.adaptive import generate_adaptive_toolpath, engagement_stats
from core.toolpath.profile_toolpath import SAFE_Z


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _square_profile(size: float) -> ClosedProfile:
    """Return a CCW closed square profile with side ``size`` (mm)."""
    pts = [
        Point(0.0,   0.0),
        Point(size,  0.0),
        Point(size,  size),
        Point(0.0,   size),
    ]
    segs = [Segment(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    return ClosedProfile(path=Path(segments=segs), is_clockwise=False)


def _rect_profile(w: float, h: float) -> ClosedProfile:
    """Return a CCW closed rectangular profile (w × h mm)."""
    pts = [
        Point(0.0, 0.0),
        Point(w,   0.0),
        Point(w,   h),
        Point(0.0, h),
    ]
    segs = [Segment(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    return ClosedProfile(path=Path(segments=segs), is_clockwise=False)


def _print_commands(commands: list, limit: int = 20) -> None:
    shown = commands[:limit]
    for cmd in shown:
        op = cmd[0]
        if op == "rapid":
            print(f"  RAPID    X{cmd[1]:8.3f}  Y{cmd[2]:8.3f}")
        elif op == "plunge":
            print(f"  PLUNGE   Z{cmd[1]:8.3f}")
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
# Test 1 — 100 × 100 mm square, Ø6 tool, 50 % engagement
# ---------------------------------------------------------------------------

def test_square_pocket():
    print("=" * 60)
    print("TEST 1 — 100×100 mm square pocket, Ø6 tool, 50 % engagement")
    print("=" * 60)

    TOOL_D  = 6.0
    CUT_Z   = -6.0
    MAX_ENG = 0.5          # 50 % step-over → engagement ~120 °

    profile  = _square_profile(100.0)
    commands = generate_adaptive_toolpath(
        profiles=[profile],
        tool_diameter=TOOL_D,
        cut_z=CUT_Z,
        max_engagement_ratio=MAX_ENG,
    )

    step_over = TOOL_D * MAX_ENG
    stats = engagement_stats(commands, TOOL_D, step_over)

    print(f"\n  Total commands  : {len(commands)}")
    print(f"  CUT commands    : {stats['cut_command_count']}")
    print(f"  ARC_CW commands : {stats['arc_command_count']}")
    print(f"  Path length     : {stats['path_length_mm']:.1f} mm")
    print(f"  Engagement angle: {stats['engagement_angle_deg']:.1f} ° "
          f"({stats['engagement_pct']:.1f} % of full circle)")

    print("\n  First 20 commands:")
    _print_commands(commands, limit=20)

    # Sanity assertions.
    assert len(commands) > 0,            "Expected commands for a 100 mm pocket"
    assert stats["cut_command_count"] > 0, "Expected at least one CUT command"
    assert stats["arc_command_count"] > 0, "Expected at least one ARC_CW command"
    assert stats["path_length_mm"] > 0,    "Expected non-zero path length"
    assert 100 < stats["engagement_angle_deg"] < 180, (
        f"Engagement angle out of expected range: "
        f"{stats['engagement_angle_deg']:.1f} °"
    )

    # Verify final command is a retract above zero.
    last = commands[-1]
    assert last[0] == "retract",    f"Last command should be retract, got {last[0]}"
    assert last[1] >= 0,            f"Retract Z should be ≥ 0, got {last[1]}"

    print("\n  PASS\n")
    return stats


# ---------------------------------------------------------------------------
# Test 2 — too small for the tool (graceful empty result)
# ---------------------------------------------------------------------------

def test_too_small():
    print("=" * 60)
    print("TEST 2 — 4×4 mm square (smaller than Ø6 tool) — expect 0 cmds")
    print("=" * 60)

    commands = generate_adaptive_toolpath(
        profiles=[_square_profile(4.0)],
        tool_diameter=6.0,
        cut_z=-3.0,
    )

    print(f"\n  Total commands: {len(commands)}")
    assert len(commands) == 0, f"Expected 0 commands, got {len(commands)}"
    print("  PASS\n")


# ---------------------------------------------------------------------------
# Test 3 — step_down layers
# ---------------------------------------------------------------------------

def test_step_down():
    print("=" * 60)
    print("TEST 3 — 80×60 mm rect, Ø8 tool, 40 % eng, step_down=3 mm")
    print("=" * 60)

    TOOL_D    = 8.0
    CUT_Z     = -9.0   # 3 layers of 3 mm
    STEP_DOWN = 3.0
    MAX_ENG   = 0.4

    profile  = _rect_profile(80.0, 60.0)
    commands = generate_adaptive_toolpath(
        profiles=[profile],
        tool_diameter=TOOL_D,
        cut_z=CUT_Z,
        step_down=STEP_DOWN,
        max_engagement_ratio=MAX_ENG,
    )

    step_over = TOOL_D * MAX_ENG
    stats = engagement_stats(commands, TOOL_D, step_over)

    plunge_depths = [c[1] for c in commands if c[0] == "plunge"]
    # When helix entry is active plunge_depths is empty; collect from helix
    # terminal Z values instead (last helix point before each retract).
    if not plunge_depths:
        last_entry_z = None
        for c in commands:
            if c[0] == "helix":
                last_entry_z = c[3]
            elif c[0] == "retract" and last_entry_z is not None:
                plunge_depths.append(last_entry_z)
                last_entry_z = None
    layer_depths  = sorted(set(plunge_depths))

    print(f"\n  Total commands  : {len(commands)}")
    print(f"  CUT commands    : {stats['cut_command_count']}")
    print(f"  ARC_CW commands : {stats['arc_command_count']}")
    print(f"  Path length     : {stats['path_length_mm']:.1f} mm")
    print(f"  Engagement angle: {stats['engagement_angle_deg']:.1f} ° "
          f"({stats['engagement_pct']:.1f} % of full circle)")
    print(f"  Z layers        : {layer_depths}")

    assert len(layer_depths) == 3, (
        f"Expected 3 Z layers, got {len(layer_depths)}: {layer_depths}"
    )
    assert math.isclose(layer_depths[0], CUT_Z, abs_tol=1e-9), (
        f"Deepest layer should reach cut_z={CUT_Z}, got {layer_depths[0]}"
    )

    print("\n  PASS\n")
    return stats


# ---------------------------------------------------------------------------
# Test 4 — low engagement (25 %) → more rings, longer path
# ---------------------------------------------------------------------------

def test_low_engagement():
    print("=" * 60)
    print("TEST 4 — 100×100 mm square, Ø6 tool — compare 25 % vs 50 % eng")
    print("=" * 60)

    profile = _square_profile(100.0)
    TOOL_D  = 6.0

    cmds_50 = generate_adaptive_toolpath(
        [profile], TOOL_D, cut_z=-5.0, max_engagement_ratio=0.5
    )
    cmds_25 = generate_adaptive_toolpath(
        [profile], TOOL_D, cut_z=-5.0, max_engagement_ratio=0.25
    )

    stats_50 = engagement_stats(cmds_50, TOOL_D, TOOL_D * 0.50)
    stats_25 = engagement_stats(cmds_25, TOOL_D, TOOL_D * 0.25)

    print(f"\n  50 % engagement → {len(cmds_50):4d} commands, "
          f"{stats_50['path_length_mm']:7.1f} mm, "
          f"{stats_50['engagement_angle_deg']:.1f} °")
    print(f"  25 % engagement → {len(cmds_25):4d} commands, "
          f"{stats_25['path_length_mm']:7.1f} mm, "
          f"{stats_25['engagement_angle_deg']:.1f} °")

    assert len(cmds_25) > len(cmds_50), (
        "25 % step-over should produce more commands than 50 %"
    )
    assert stats_25["path_length_mm"] > stats_50["path_length_mm"], (
        "25 % step-over should produce a longer path"
    )
    assert stats_25["engagement_angle_deg"] < stats_50["engagement_angle_deg"], (
        "25 % engagement angle should be smaller than 50 %"
    )

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    test_square_pocket()
    test_too_small()
    test_step_down()
    test_low_engagement()
    print("All adaptive toolpath tests passed.")


if __name__ == "__main__":
    main()

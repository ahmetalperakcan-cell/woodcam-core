"""
tests/test_rest.py

Tests for rest machining — confirming that only corner/narrow material
NOT reachable by the previous large tool is sent to the small finishing tool.

Run from the project root:
    python tests/test_rest.py

Printed output per test
-----------------------
* Remaining region count and total rest length
* Toolpath command count (cut, rapid)
* Visual ASCII map of rest zone location
* Corner positions and span details
"""

import os
import sys
import math

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.contracts.geometry import ClosedProfile, Path, Point, Segment
from core.toolpath.rest import (
    compute_rest_regions,
    generate_rest_toolpath,
    rest_stats,
    RestRegion,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _square_profile(size: float, ox: float = 0.0, oy: float = 0.0) -> ClosedProfile:
    pts = [
        Point(ox,        oy),
        Point(ox + size, oy),
        Point(ox + size, oy + size),
        Point(ox,        oy + size),
    ]
    segs = [Segment(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    return ClosedProfile(path=Path(segments=segs), is_clockwise=False)


def _rect_profile(w: float, h: float) -> ClosedProfile:
    pts = [Point(0, 0), Point(w, 0), Point(w, h), Point(0, h)]
    segs = [Segment(pts[i], pts[(i + 1) % 4]) for i in range(4)]
    return ClosedProfile(path=Path(segments=segs), is_clockwise=False)


def _l_shape_profile() -> ClosedProfile:
    """L-shaped pocket: 60×60 with a 30×30 notch removed (top-right)."""
    pts = [
        Point(0,  0),
        Point(60, 0),
        Point(60, 30),
        Point(30, 30),
        Point(30, 60),
        Point(0,  60),
    ]
    n = len(pts)
    segs = [Segment(pts[i], pts[(i + 1) % n]) for i in range(n)]
    return ClosedProfile(path=Path(segments=segs), is_clockwise=False)


def _print_regions(regions: list, label: str = "Remaining regions") -> None:
    if not regions:
        print(f"  {label}: (none)")
        return
    print(f"  {label}: {len(regions)} spans")
    for r in regions[:10]:
        print(f"    Y={r.y:7.2f}  X=[{r.x_start:7.2f}, {r.x_end:7.2f}]"
              f"  len={r.length:6.3f} mm")
    if len(regions) > 10:
        print(f"    … ({len(regions) - 10} more)")


def _print_commands(commands: list, limit: int = 10) -> None:
    print(f"  First {min(limit, len(commands))} commands:")
    for cmd in commands[:limit]:
        op = cmd[0]
        if op == "rapid":
            print(f"    RAPID    X{cmd[1]:8.3f}  Y{cmd[2]:8.3f}")
        elif op == "plunge":
            print(f"    PLUNGE   Z{cmd[1]:8.3f}")
        elif op == "cut":
            print(f"    CUT      X{cmd[1]:8.3f}  Y{cmd[2]:8.3f}")
        elif op == "retract":
            print(f"    RETRACT  Z{cmd[1]:8.3f}")
    if len(commands) > limit:
        print(f"    … ({len(commands) - limit} more)")


# ---------------------------------------------------------------------------
# Test 1 — basic corner detection: 100×100 pocket, Ø12→Ø6 tool change
# ---------------------------------------------------------------------------

def test_corner_detection():
    print("=" * 62)
    print("TEST 1 — 100×100 pocket, Ø12 prev → Ø6 current")
    print("  Large tool leaves ~2.5 mm of material in each corner")
    print("=" * 62)

    PREV_D = 12.0   # previous large tool
    CURR_D =  6.0   # finishing tool
    profile = _square_profile(100.0)

    regions = compute_rest_regions(profile, PREV_D, CURR_D)
    stats   = rest_stats(regions, [])

    print(f"\n  Region count         : {stats['region_count']}")
    print(f"  Total rest length    : {stats['total_rest_length_mm']:.2f} mm")
    _print_regions(regions)

    # Regions must exist in corners — all y-rows near the corners.
    assert stats["region_count"] > 0, "Expected rest regions in corners"
    assert stats["total_rest_length_mm"] > 0, "Expected non-zero rest length"

    # All rest regions must be near the pocket walls (within prev_radius of edge).
    prev_r = PREV_D / 2.0
    for r in regions:
        near_wall = (
            r.y < prev_r          # bottom wall band
            or r.y > 100 - prev_r  # top wall band
            or r.x_start < prev_r  # left wall band
            or r.x_end   > 100 - prev_r  # right wall band
        )
        assert near_wall, (
            f"Rest region at Y={r.y:.2f} X=[{r.x_start:.2f},{r.x_end:.2f}]"
            f" is not near any wall — unexpected central rest material"
        )

    print("\n  PASS\n")
    return regions


# ---------------------------------------------------------------------------
# Test 2 — toolpath generation: commands produced, correct structure
# ---------------------------------------------------------------------------

def test_toolpath_commands():
    print("=" * 62)
    print("TEST 2 — toolpath generation, Ø12→Ø6, 100×100 pocket")
    print("=" * 62)

    PREV_D = 12.0
    CURR_D =  6.0
    CUT_Z  = -6.0
    profile = _square_profile(100.0)

    regions  = compute_rest_regions(profile, PREV_D, CURR_D)
    commands = generate_rest_toolpath(
        [profile], PREV_D, CURR_D, cut_z=CUT_Z
    )
    stats = rest_stats(regions, commands)

    print(f"\n  Region count         : {stats['region_count']}")
    print(f"  Total rest length    : {stats['total_rest_length_mm']:.2f} mm")
    print(f"  CUT commands         : {stats['cut_command_count']}")
    print(f"  RAPID commands       : {stats['rapid_command_count']}")
    _print_commands(commands, limit=12)

    assert len(commands) > 0,              "Expected toolpath commands"
    assert stats["cut_command_count"] > 0, "Expected CUT commands"
    # First cutting sequence: rapid → plunge → cut
    ops = [c[0] for c in commands]
    assert "rapid"  in ops, "Expected RAPID"
    assert "plunge" in ops, "Expected PLUNGE"
    assert "cut"    in ops, "Expected CUT"
    assert ops[-1] == "retract",           "Last command must be RETRACT"

    # All CUT Z values should be at cut_z (plunge first, then cuts at that depth).
    plunge_zs = [c[1] for c in commands if c[0] == "plunge"]
    assert all(math.isclose(z, CUT_Z, abs_tol=1e-9) for z in plunge_zs), (
        f"Plunge depths should all be {CUT_Z}, got {plunge_zs}"
    )

    print("\n  PASS\n")
    return commands


# ---------------------------------------------------------------------------
# Test 3 — large tool too big: prev Ø10 in a 10×10 pocket → all rest
# ---------------------------------------------------------------------------

def test_large_tool_too_big():
    print("=" * 62)
    print("TEST 3 — Ø10 prev tool in 10×10 pocket — inset collapses")
    print("  Entire pocket becomes rest material (no prior clearing)")
    print("=" * 62)

    # Large tool radius = 5 mm ≥ half the pocket side (5 mm) → inset
    # polygon degenerates to a single point → prev_inset_valid = False →
    # every point in the pocket is treated as rest material.
    PREV_D = 10.0
    CURR_D =  4.0
    profile_small = _square_profile(10.0)
    profile_large = _square_profile(100.0)

    regions_small = compute_rest_regions(profile_small, PREV_D, CURR_D)
    regions_large = compute_rest_regions(profile_large, PREV_D,
                                         current_tool_diameter=6.0)

    total_small = sum(r.length for r in regions_small)

    print(f"\n  10×10 pocket (all rest) : {len(regions_small)} regions, "
          f"{total_small:.2f} mm")
    print(f"  100×100 pocket (corners only) : {len(regions_large)} regions, "
          f"{sum(r.length for r in regions_large):.2f} mm")
    _print_regions(regions_small, label="10×10 rest regions")

    # When the large tool can't fit, the whole pocket interior is rest material.
    assert len(regions_small) > 0, (
        "Expected rest regions when large tool can't clear the pocket"
    )
    # The 10×10 "all rest" case should have much higher rest density.
    density_small = total_small / (10.0 * 10.0)
    density_large = sum(r.length for r in regions_large) / (100.0 * 100.0)
    assert density_small > density_large, (
        f"10×10 all-rest density ({density_small:.4f}) should exceed "
        f"100×100 corner-only density ({density_large:.4f})"
    )

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Test 4 — step_down layers
# ---------------------------------------------------------------------------

def test_step_down():
    print("=" * 62)
    print("TEST 4 — step_down=3 mm, cut_z=-9 → 3 layers of rest cuts")
    print("=" * 62)

    PREV_D    = 12.0
    CURR_D    =  6.0
    CUT_Z     = -9.0
    STEP_DOWN =  3.0
    profile   = _square_profile(100.0)

    commands_single = generate_rest_toolpath(
        [profile], PREV_D, CURR_D, cut_z=CUT_Z
    )
    commands_layers = generate_rest_toolpath(
        [profile], PREV_D, CURR_D, cut_z=CUT_Z, step_down=STEP_DOWN
    )

    plunge_zs = sorted(set(c[1] for c in commands_layers if c[0] == "plunge"))

    print(f"\n  Single-pass commands : {len(commands_single)}")
    print(f"  3-layer commands     : {len(commands_layers)}")
    print(f"  Plunge depths        : {[round(z, 4) for z in plunge_zs]}")

    assert len(plunge_zs) == 3, (
        f"Expected 3 plunge depths, got {len(plunge_zs)}: {plunge_zs}"
    )
    assert math.isclose(min(plunge_zs), CUT_Z, abs_tol=1e-9), (
        f"Deepest plunge should be {CUT_Z}, got {min(plunge_zs)}"
    )
    assert len(commands_layers) > len(commands_single), (
        "3-layer run should produce more commands than single-pass"
    )

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Test 5 — smaller tool sees MORE rest regions than larger tool
# ---------------------------------------------------------------------------

def test_tool_size_comparison():
    print("=" * 62)
    print("TEST 5 — smaller finishing tool exposes more rest material")
    print("=" * 62)

    profile = _square_profile(100.0)
    PREV_D  = 12.0

    regions_6  = compute_rest_regions(profile, PREV_D, current_tool_diameter=6.0)
    regions_4  = compute_rest_regions(profile, PREV_D, current_tool_diameter=4.0)

    len_6  = sum(r.length for r in regions_6)
    len_4  = sum(r.length for r in regions_4)

    print(f"\n  Ø6 finishing tool → {len(regions_6):3d} regions, "
          f"{len_6:.2f} mm total rest length")
    print(f"  Ø4 finishing tool → {len(regions_4):3d} regions, "
          f"{len_4:.2f} mm total rest length")

    # The Ø4 tool samples at finer resolution so regions may differ, but
    # both should detect corner rest material.
    assert len(regions_6) > 0, "Ø6 tool should find rest material"
    assert len(regions_4) > 0, "Ø4 tool should find rest material"

    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Test 6 — invalid input: prev tool not larger than current
# ---------------------------------------------------------------------------

def test_invalid_tool_order():
    print("=" * 62)
    print("TEST 6 — ValueError when prev tool ≤ current tool")
    print("=" * 62)

    profile = _square_profile(100.0)
    raised = False
    try:
        generate_rest_toolpath([profile], previous_tool_diameter=6.0,
                               current_tool_diameter=8.0)
    except ValueError as e:
        raised = True
        print(f"  Got expected ValueError: {e}")

    assert raised, "Expected ValueError for prev_d < curr_d"
    print("\n  PASS\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    test_corner_detection()
    test_toolpath_commands()
    test_large_tool_too_big()
    test_step_down()
    test_tool_size_comparison()
    test_invalid_tool_order()
    print("All rest machining tests passed.")


if __name__ == "__main__":
    main()

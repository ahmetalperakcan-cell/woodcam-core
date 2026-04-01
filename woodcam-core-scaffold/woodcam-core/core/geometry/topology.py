"""
core/geometry/topology.py

Pure geometry utilities for building connected chains from unordered segments.
No machine logic, no CAM logic, no G-code.

Phase 1: Segment-based chaining only.
Arc support is deferred to phase 2.
"""

from typing import List
from core.contracts.geometry import Point, Segment


# ---------------------------------------------------------------------------
# Point comparison
# ---------------------------------------------------------------------------

def points_equal(p1: Point, p2: Point, tol: float = 1e-4) -> bool:
    """Return True if two points are within tolerance of each other."""
    return abs(p1.x - p2.x) <= tol and abs(p1.y - p2.y) <= tol


# ---------------------------------------------------------------------------
# Segment accessors
# ---------------------------------------------------------------------------

def segment_start(segment: Segment) -> Point:
    """Return the start point of a segment."""
    return segment.start


def segment_end(segment: Segment) -> Point:
    """Return the end point of a segment."""
    return segment.end


def reverse_segment(segment: Segment) -> Segment:
    """Return a new Segment with start and end swapped."""
    return Segment(start=segment.end, end=segment.start)


# ---------------------------------------------------------------------------
# Chain building
# ---------------------------------------------------------------------------

def chain_segments(segments: List[Segment], tol: float = 1e-4) -> List[List[Segment]]:
    """Group unordered segments into connected, ordered chains.

    Each chain is a list of Segment objects where the end point of one segment
    connects (within tolerance) to the start point of the next.  Segments are
    reversed when necessary to maintain continuity.

    Isolated segments (no neighbors at either endpoint) appear as single-item
    chains in the result.

    Args:
        segments: Flat, unordered list of Segment objects.
        tol:      Maximum distance between two points to be considered equal.

    Returns:
        List of chains.  Each chain is an ordered list of Segment objects.
    """
    if not segments:
        return []

    remaining = list(segments)  # working copy; items are removed as consumed
    chains: List[List[Segment]] = []

    while remaining:
        # Seed a new chain with the first unconsumed segment.
        chain = [remaining.pop(0)]

        # Grow the chain at the front (end point of last segment).
        chain = _grow_chain(chain, remaining, tol)

        chains.append(chain)

    return chains


def is_chain_closed(chain: List[Segment], tol: float = 1e-4) -> bool:
    """Return True if the chain forms a closed loop.

    A chain is closed when the end point of its last segment coincides (within
    tolerance) with the start point of its first segment.
    """
    if not chain:
        return False
    return points_equal(segment_start(chain[0]), segment_end(chain[-1]), tol)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _grow_chain(
    chain: List[Segment],
    remaining: List[Segment],
    tol: float,
) -> List[Segment]:
    """Extend a chain by repeatedly appending connecting segments.

    Searches `remaining` for a segment whose start or end matches the current
    chain's frontier (end of last segment).  Removes the match from `remaining`
    and appends it (reversing if required).  Repeats until no match is found or
    the chain closes back onto its own start point.
    """
    while True:
        frontier = segment_end(chain[-1])

        match, flipped = _find_next(frontier, remaining, tol)

        if match is None:
            break  # no continuation found

        remaining.remove(match)
        next_seg = reverse_segment(match) if flipped else match
        chain.append(next_seg)

        # Stop if the chain has closed on itself.
        if points_equal(segment_start(chain[0]), segment_end(chain[-1]), tol):
            break

    return chain


def _find_next(
    frontier: Point,
    candidates: List[Segment],
    tol: float,
) -> tuple:
    """Find a candidate segment whose start or end matches `frontier`.

    Returns:
        (segment, flipped): the matching segment and whether it needs to be
        reversed.  Returns (None, False) when no match is found.
    """
    for seg in candidates:
        if points_equal(frontier, segment_start(seg), tol):
            return seg, False  # natural orientation
        if points_equal(frontier, segment_end(seg), tol):
            return seg, True   # needs reversal
    return None, False

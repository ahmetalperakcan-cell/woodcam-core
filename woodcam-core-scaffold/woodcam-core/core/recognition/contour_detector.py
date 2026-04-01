"""
core/recognition/contour_detector.py

Detects open chains and closed contours from imported geometry entities.
No machine logic, no CAM logic, no G-code, no layer logic.

Phase 1: Segment-based detection only.
Non-Segment entities are silently ignored.
"""

import logging
from typing import Dict, List, Union

from core.contracts.geometry import Arc, ClosedProfile, Path, Segment
from core.geometry.topology import chain_segments, is_chain_closed

logger = logging.getLogger(__name__)


def detect_contours(
    entities: List[Union[Segment, Arc]],
    tol: float = 1e-4,
    debug: bool = False,
) -> Dict[str, list]:
    """Detect open paths and closed contours from a flat list of geometry entities.

    Non-Segment entities are skipped in phase 1.

    Args:
        entities: Flat list of geometry objects (Segment, Arc, …).
        tol:      Endpoint-matching tolerance passed to the chaining algorithm.
        debug:    If True, print a summary line per detected chain.

    Returns:
        {
            "open_paths":      list[Path],
            "closed_profiles": list[ClosedProfile],
        }
    """
    segments = _filter_segments(entities, debug)

    chains = chain_segments(segments, tol)

    open_paths: List[Path] = []
    closed_profiles: List[ClosedProfile] = []

    for chain in chains:
        if is_chain_closed(chain, tol):
            profile = _chain_to_closed_profile(chain)
            closed_profiles.append(profile)
            if debug:
                print(
                    f"[contour_detector] Closed profile — {len(chain)} segment(s)"
                )
        else:
            path = _chain_to_path(chain)
            open_paths.append(path)
            if debug:
                print(
                    f"[contour_detector] Open path — {len(chain)} segment(s)"
                )

    logger.info(
        "detect_contours: %d closed profile(s), %d open path(s)",
        len(closed_profiles),
        len(open_paths),
    )

    return {
        "open_paths": open_paths,
        "closed_profiles": closed_profiles,
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _filter_segments(entities: list, debug: bool) -> List[Segment]:
    """Return only Segment instances; log a count of skipped entities."""
    segments = [e for e in entities if isinstance(e, Segment)]
    skipped = len(entities) - len(segments)
    if skipped:
        logger.debug("Skipped %d non-Segment entity(ies) in phase 1.", skipped)
        if debug:
            print(f"[contour_detector] Skipped {skipped} non-Segment entity(ies).")
    return segments


def _chain_to_path(chain: List[Segment]) -> Path:
    """Wrap an ordered segment chain in a Path contract."""
    return Path(segments=chain)


def _chain_to_closed_profile(chain: List[Segment]) -> ClosedProfile:
    """Wrap a closed segment chain in a ClosedProfile contract.

    Winding direction is not yet computed; is_clockwise defaults to False.
    Phase 2 will add shoelace-formula winding detection.
    """
    return ClosedProfile(path=Path(segments=chain), is_clockwise=False)

"""
core/recognition/layer_ops.py

Detects machining intent from DXF layer names attached to geometry entities.
No machine logic, no G-code logic, no CAM planning.

Supported layer names (case-insensitive):
    CUT     → cut_entities
    POCKET  → pocket_entities
    DRILL   → drill_entities
    IGNORE  → ignored_entities
    <other> → unknown_entities

Entities without layer metadata (empty string) are placed in unknown_entities.
"""

import logging
from typing import Dict, List, Union

from core.contracts.geometry import Arc, Segment

logger = logging.getLogger(__name__)

GeometryEntity = Union[Segment, Arc]

_LAYER_BUCKETS = {
    "cut": "cut_entities",
    "pocket": "pocket_entities",
    "drill": "drill_entities",
    "ignore": "ignored_entities",
}


def detect_layer_operations(
    entities: List[GeometryEntity],
) -> Dict[str, List[GeometryEntity]]:
    """Classify geometry entities by their DXF layer name.

    Args:
        entities: Flat list of Segment and/or Arc objects, each optionally
                  carrying a ``layer`` attribute set by the DXF importer.

    Returns:
        {
            "cut_entities":     [...],
            "pocket_entities":  [...],
            "drill_entities":   [...],
            "ignored_entities": [...],
            "unknown_entities": [...],
        }
    """
    result: Dict[str, List[GeometryEntity]] = {
        "cut_entities": [],
        "pocket_entities": [],
        "drill_entities": [],
        "ignored_entities": [],
        "unknown_entities": [],
    }

    for entity in entities:
        layer = getattr(entity, "layer", "") or ""
        bucket = _LAYER_BUCKETS.get(layer.strip().lower())
        if bucket is None:
            result["unknown_entities"].append(entity)
        else:
            result[bucket].append(entity)

    logger.info(
        "detect_layer_operations: cut=%d  pocket=%d  drill=%d  "
        "ignored=%d  unknown=%d",
        len(result["cut_entities"]),
        len(result["pocket_entities"]),
        len(result["drill_entities"]),
        len(result["ignored_entities"]),
        len(result["unknown_entities"]),
    )

    return result

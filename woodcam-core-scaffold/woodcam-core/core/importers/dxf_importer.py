"""
core/importers/dxf_importer.py

Phase 1 DXF importer.
Parses a DXF file and converts supported entities into geometry contracts.
No machine logic, no G-code logic, no CAM planning.

Supported entities (Phase 1):
    LINE        → Segment
    ARC         → Arc
    CIRCLE      → Arc (full 360°)
    LWPOLYLINE  → list[Segment]
"""

import logging
from typing import List, Union

import ezdxf
from ezdxf.document import Drawing

from core.contracts.geometry import Arc, Point, Segment

logger = logging.getLogger(__name__)

# Public type alias for what this importer returns.
GeometryEntity = Union[Segment, Arc]

# Entity types handled in phase 1.
_SUPPORTED = {"LINE", "ARC", "CIRCLE", "LWPOLYLINE"}


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def load_dxf(filepath: str, debug: bool = False) -> List[GeometryEntity]:
    """Parse a DXF file and return a flat list of geometry contract objects.

    Unsupported entity types are skipped safely and logged.

    Args:
        filepath: Path to the .dxf file.
        debug:    If True, emit a print statement for every entity processed
                  (intended for interactive/REPL use; prefer the logger in
                  production).

    Returns:
        Flat list of Segment and Arc instances.
    """
    doc = _open_dxf(filepath)
    msp = doc.modelspace()

    results: List[GeometryEntity] = []

    for entity in msp:
        dtype = entity.dxftype()

        if dtype == "LINE":
            results.append(_convert_line(entity, debug))

        elif dtype == "ARC":
            results.append(_convert_arc(entity, debug))

        elif dtype == "CIRCLE":
            results.append(_convert_circle(entity, debug))

        elif dtype == "LWPOLYLINE":
            segments = _convert_lwpolyline(entity, debug)
            results.extend(segments)

        else:
            # Unknown or unsupported — skip without raising.
            logger.debug("Skipped unsupported entity: %s", dtype)
            if debug:
                print(f"[dxf_importer] Skipped unsupported entity: {dtype}")

    logger.info(
        "Loaded %d geometry object(s) from '%s'", len(results), filepath
    )
    return results


# ---------------------------------------------------------------------------
# File I/O
# ---------------------------------------------------------------------------

def _open_dxf(filepath: str) -> Drawing:
    """Open and parse a DXF file.

    Raises:
        ImportError: if the file cannot be read or has an invalid structure.
    """
    try:
        doc = ezdxf.readfile(filepath)
    except IOError as exc:
        raise ImportError(f"Cannot read DXF file: {filepath}") from exc
    except ezdxf.DXFStructureError as exc:
        raise ImportError(f"Invalid DXF structure in: {filepath}") from exc

    logger.debug("Opened DXF file: %s  (version: %s)", filepath, doc.dxfversion)
    return doc


# ---------------------------------------------------------------------------
# Entity converters
# ---------------------------------------------------------------------------

def _convert_line(entity, debug: bool) -> Segment:
    """Convert a DXF LINE entity to a Segment."""
    start = _to_point(entity.dxf.start)
    end = _to_point(entity.dxf.end)
    layer = entity.dxf.layer

    logger.debug("LINE → Segment  start=%s  end=%s  layer='%s'", start, end, layer)
    if debug:
        print(f"[dxf_importer] LINE → Segment({start}, {end})  layer='{layer}'")

    return Segment(start=start, end=end, layer=layer)


def _convert_arc(entity, debug: bool) -> Arc:
    """Convert a DXF ARC entity to an Arc.

    DXF arcs are always drawn counter-clockwise, so clockwise is set to False.
    """
    center = _to_point(entity.dxf.center)
    radius = float(entity.dxf.radius)
    start_angle = float(entity.dxf.start_angle)
    end_angle = float(entity.dxf.end_angle)
    layer = entity.dxf.layer

    logger.debug(
        "ARC → Arc  center=%s  radius=%s  %s°→%s°  layer='%s'",
        center, radius, start_angle, end_angle, layer,
    )
    if debug:
        print(
            f"[dxf_importer] ARC → Arc("
            f"center={center}, r={radius}, {start_angle}°→{end_angle}°)  layer='{layer}'"
        )

    return Arc(
        center=center,
        radius=radius,
        start_angle=start_angle,
        end_angle=end_angle,
        clockwise=False,  # DXF circles/arcs are always CCW
        layer=layer,
    )


def _convert_circle(entity, debug: bool) -> Arc:
    """Convert a DXF CIRCLE entity to a full 360° Arc."""
    center = _to_point(entity.dxf.center)
    radius = float(entity.dxf.radius)
    layer = entity.dxf.layer

    logger.debug(
        "CIRCLE → Arc  center=%s  radius=%s  (full circle)  layer='%s'",
        center, radius, layer,
    )
    if debug:
        print(f"[dxf_importer] CIRCLE → Arc(center={center}, r={radius}, 0°→360°)  layer='{layer}'")

    return Arc(
        center=center,
        radius=radius,
        start_angle=0.0,
        end_angle=360.0,
        clockwise=False,
        layer=layer,
    )


def _convert_lwpolyline(entity, debug: bool) -> List[Segment]:
    """Convert a DXF LWPOLYLINE entity to a list of consecutive Segments.

    Phase 1 note: bulge values (curved segments) are ignored; every edge is
    treated as a straight line.  A warning is logged when non-zero bulges are
    detected so the caller is aware of the approximation.
    """
    # get_points("xy") yields (x, y) tuples, discarding width and bulge.
    raw_points = list(entity.get_points("xyb"))  # x, y, bulge

    if len(raw_points) < 2:
        logger.warning(
            "LWPOLYLINE has fewer than 2 vertices on layer '%s' — skipped.",
            entity.dxf.layer,
        )
        return []

    # Warn once if any bulge is non-zero (curves are approximated as lines).
    if any(b != 0.0 for _, _, b in raw_points):
        logger.warning(
            "LWPOLYLINE on layer '%s' contains bulge arcs — "
            "approximated as straight segments in phase 1.",
            entity.dxf.layer,
        )

    layer = entity.dxf.layer
    points = [Point(x=float(x), y=float(y)) for x, y, _ in raw_points]
    segments = _points_to_segments(points, closed=entity.is_closed, layer=layer)

    logger.debug(
        "LWPOLYLINE → %d segment(s)  closed=%s  layer='%s'",
        len(segments), entity.is_closed, entity.dxf.layer,
    )
    if debug:
        print(
            f"[dxf_importer] LWPOLYLINE → {len(segments)} Segment(s) "
            f"(closed={entity.is_closed})"
        )

    return segments


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

def _to_point(vertex) -> Point:
    """Extract x/y from any ezdxf vertex or Vec3, ignoring Z."""
    return Point(x=float(vertex[0]), y=float(vertex[1]))


def _points_to_segments(points: List[Point], closed: bool, layer: str = "") -> List[Segment]:
    """Build consecutive Segment objects from an ordered list of Points.

    If `closed` is True, a final segment is appended from the last point back
    to the first, forming a closed loop.
    """
    segments = [
        Segment(start=points[i], end=points[i + 1], layer=layer)
        for i in range(len(points) - 1)
    ]
    if closed:
        segments.append(Segment(start=points[-1], end=points[0], layer=layer))
    return segments

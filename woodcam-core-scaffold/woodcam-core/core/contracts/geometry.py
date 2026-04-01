from dataclasses import dataclass
from typing import List, Union


@dataclass
class Point:
    x: float
    y: float


@dataclass
class Segment:
    start: Point
    end: Point
    layer: str = ""


@dataclass
class Arc:
    center: Point
    radius: float
    start_angle: float
    end_angle: float
    clockwise: bool
    layer: str = ""


PathEntity = Union[Segment, Arc]


@dataclass
class Path:
    segments: List[PathEntity]


@dataclass
class ClosedProfile:
    path: Path
    is_clockwise: bool

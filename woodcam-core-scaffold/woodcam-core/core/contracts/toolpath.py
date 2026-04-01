from dataclasses import dataclass
from typing import List


@dataclass
class Move:
    type: str  # rapid, line, arc_cw, arc_ccw
    x: float
    y: float
    z: float
    i: float = 0.0
    j: float = 0.0


@dataclass
class Toolpath:
    moves: List[Move]

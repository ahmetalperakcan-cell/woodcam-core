from dataclasses import dataclass
from typing import Optional


@dataclass
class Feature:
    id: str
    type: str  # "profile", "hole", "pocket", "engrave"
    depth: float
    geometry_ref: str
    layer: Optional[str] = None

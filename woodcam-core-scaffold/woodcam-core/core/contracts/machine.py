from dataclasses import dataclass
from typing import List


@dataclass
class MachineProfile:
    name: str
    units: str  # mm/inch
    absolute_mode: bool
    supports_arcs: bool

    rapid_code: str
    linear_code: str
    cw_arc_code: str
    ccw_arc_code: str

    spindle_on: str
    spindle_off: str
    program_end: str

    safe_z: float

    forbidden_codes: List[str]

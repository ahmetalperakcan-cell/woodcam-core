from dataclasses import dataclass


@dataclass
class Tool:
    id: str
    name: str
    diameter: float
    feed_rate: float
    plunge_rate: float
    spindle_rpm: int
    step_down: float
    step_over: float

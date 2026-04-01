"""
core/planning/profile_operation.py

Simple profile cutting operation data structure.
No machine logic, no G-code, no geometry offset, no tool compensation.
"""

from dataclasses import dataclass, field

from core.contracts.geometry import ClosedProfile
from core.contracts.tool import Tool


@dataclass
class ProfileOperation:
    profile: ClosedProfile
    depth: float
    tool: Tool
    cut_type: str = field(default="outside")  # "inside" or "outside"


def create_profile_operation(
    profile: ClosedProfile,
    tool: Tool,
    depth: float,
    cut_type: str = "outside",
) -> ProfileOperation:
    """Create a ProfileOperation from a closed profile and tool.

    Args:
        profile:  The closed contour to cut.
        tool:     Tool to use for the operation.
        depth:    Cutting depth (positive value, in drawing units).
        cut_type: "outside" (default) or "inside".

    Returns:
        A ProfileOperation ready for downstream planning.
    """
    if cut_type not in ("inside", "outside"):
        raise ValueError(f"cut_type must be 'inside' or 'outside', got: {cut_type!r}")

    return ProfileOperation(
        profile=profile,
        depth=depth,
        tool=tool,
        cut_type=cut_type,
    )

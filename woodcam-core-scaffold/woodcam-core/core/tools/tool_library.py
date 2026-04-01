"""
core/tools/tool_library.py

Tool definition and library management.

A ``Tool`` holds all cutting parameters for one end mill.  A ``ToolLibrary``
is a simple named collection you can query by name or diameter.

Default library
---------------
Three ready-to-use tools ship with the library:

    Ø12 rough    — aggressive step-over, high feed, for bulk material removal
    Ø6 finish    — medium step-over, moderate feed, for contour finishing
    Ø4 detail    — fine step-over, low feed, for tight corners / rest cuts

All feeds are in mm/min, depths in mm.  They are tuned for softwood on a
typical 3-axis wood router — adjust for your machine via :meth:`ToolLibrary.add`.

Integration helpers
-------------------
``Tool.adaptive_kwargs`` / ``Tool.pocket_kwargs`` / ``Tool.rest_kwargs``
return keyword-argument dicts you can unpack directly into the corresponding
toolpath generator functions, keeping call sites clean::

    from core.tools import DEFAULT_LIBRARY
    rough = DEFAULT_LIBRARY.get("rough_12")
    cmds  = generate_adaptive_toolpath(profiles, **rough.adaptive_kwargs(cut_z=-18))
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


# ---------------------------------------------------------------------------
# Tool dataclass
# ---------------------------------------------------------------------------

@dataclass
class Tool:
    """All cutting parameters for a single end mill.

    Attributes:
        name:          Unique identifier (used as library key).
        diameter:      Cutter diameter (mm).
        flutes:        Number of cutting flutes.
        feed:          XY feed rate (mm/min).
        plunge_feed:   Z plunge feed rate (mm/min).
        step_down:     Axial depth of cut per pass (mm, positive).
        step_over:     Radial step-over as a fraction of diameter (0 < value ≤ 1).
        description:   Optional human-readable label.
    """
    name:        str
    diameter:    float
    flutes:      int
    feed:        float          # mm/min
    plunge_feed: float          # mm/min
    step_down:   float          # mm  (positive)
    step_over:   float          # fraction of diameter, e.g. 0.5
    description: str = ""

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------

    def __post_init__(self) -> None:
        if self.diameter <= 0:
            raise ValueError(f"Tool '{self.name}': diameter must be positive")
        if self.flutes < 1:
            raise ValueError(f"Tool '{self.name}': flutes must be ≥ 1")
        if self.feed <= 0:
            raise ValueError(f"Tool '{self.name}': feed must be positive")
        if self.plunge_feed <= 0:
            raise ValueError(f"Tool '{self.name}': plunge_feed must be positive")
        if self.step_down <= 0:
            raise ValueError(f"Tool '{self.name}': step_down must be positive")
        if not (0 < self.step_over <= 1):
            raise ValueError(f"Tool '{self.name}': step_over must be in (0, 1]")

    # ------------------------------------------------------------------
    # Derived properties
    # ------------------------------------------------------------------

    @property
    def radius(self) -> float:
        """Tool radius (mm)."""
        return self.diameter / 2.0

    @property
    def step_over_mm(self) -> float:
        """Absolute radial step-over (mm)."""
        return self.diameter * self.step_over

    def chip_load(self) -> float:
        """Theoretical chip load per tooth (mm/tooth), feed / (flutes × RPM).

        Returns the feed-per-tooth value *relative to the feed rate* — useful
        for scaling feeds when RPM is known.  At 1000 RPM::

            chip_load_actual = chip_load() / 1000
        """
        return self.feed / self.flutes

    # ------------------------------------------------------------------
    # Integration helpers — unpack directly into toolpath generators
    # ------------------------------------------------------------------

    def adaptive_kwargs(
        self,
        cut_z: float,
        use_helix_entry: bool = True,
    ) -> dict:
        """Kwargs for :func:`core.toolpath.adaptive.generate_adaptive_toolpath`.

        Example::

            cmds = generate_adaptive_toolpath(profiles,
                                              **tool.adaptive_kwargs(cut_z=-18))
        """
        return {
            "tool_diameter":         self.diameter,
            "cut_z":                 cut_z,
            "step_down":             self.step_down,
            "max_engagement_ratio":  self.step_over,
            "use_helix_entry":       use_helix_entry,
        }

    def pocket_kwargs(self, cut_z: float) -> dict:
        """Kwargs for :func:`core.toolpath.pocket.generate_pocket_toolpath`."""
        return {
            "tool_diameter": self.diameter,
            "cut_z":         cut_z,
            "step_down":     self.step_down,
        }

    def helix_kwargs(self, cut_z: float) -> dict:
        """Kwargs for :func:`core.toolpath.helix_entry.generate_helix_entry`."""
        return {
            "tool_diameter": self.diameter,
            "cut_z":         cut_z,
            "step_down":     self.step_down,
        }

    def rest_kwargs(
        self,
        previous_tool: "Tool",
        cut_z: float,
    ) -> dict:
        """Kwargs for :func:`core.toolpath.rest.generate_rest_toolpath`.

        Args:
            previous_tool: The larger tool that ran the bulk clearing pass.
            cut_z:         Final cutting depth.
        """
        if previous_tool.diameter <= self.diameter:
            raise ValueError(
                f"previous_tool '{previous_tool.name}' (Ø{previous_tool.diameter})"
                f" must be larger than current tool '{self.name}' (Ø{self.diameter})"
            )
        return {
            "previous_tool_diameter": previous_tool.diameter,
            "current_tool_diameter":  self.diameter,
            "cut_z":                  cut_z,
            "step_down":              self.step_down,
        }

    # ------------------------------------------------------------------
    # Display
    # ------------------------------------------------------------------

    def summary(self) -> str:
        lines = [
            f"  Tool         : {self.name}",
        ]
        if self.description:
            lines.append(f"  Description  : {self.description}")
        lines += [
            f"  Diameter     : Ø{self.diameter} mm  ({self.flutes} flutes)",
            f"  Feed / Plunge: {self.feed:.0f} / {self.plunge_feed:.0f} mm/min",
            f"  Step-down    : {self.step_down} mm",
            f"  Step-over    : {self.step_over * 100:.0f} %  "
            f"({self.step_over_mm:.2f} mm)",
            f"  Chip load    : {self.chip_load():.4f} mm/tooth @ 1 000 RPM",
        ]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# ToolLibrary
# ---------------------------------------------------------------------------

class ToolLibrary:
    """Named collection of :class:`Tool` objects.

    Keys are the ``tool.name`` strings; a library can also be searched by
    diameter via :meth:`find_by_diameter`.
    """

    def __init__(self) -> None:
        self._tools: Dict[str, Tool] = {}

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def add(self, tool: Tool) -> "ToolLibrary":
        """Add *tool* to the library.  Returns ``self`` for chaining."""
        self._tools[tool.name] = tool
        return self

    def remove(self, name: str) -> None:
        """Remove the tool with the given *name*.  Raises ``KeyError`` if absent."""
        del self._tools[name]

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    def get(self, name: str) -> Tool:
        """Return the tool named *name*.  Raises ``KeyError`` if not found."""
        try:
            return self._tools[name]
        except KeyError:
            raise KeyError(
                f"Tool '{name}' not in library.  "
                f"Available: {list(self._tools)}"
            )

    def find_by_diameter(self, diameter: float, tol: float = 0.01) -> List[Tool]:
        """Return all tools whose diameter matches *diameter* within *tol* mm."""
        return [t for t in self._tools.values()
                if abs(t.diameter - diameter) <= tol]

    def all_tools(self) -> List[Tool]:
        """Return a list of all tools, ordered by diameter descending."""
        return sorted(self._tools.values(), key=lambda t: t.diameter, reverse=True)

    def __len__(self) -> int:
        return len(self._tools)

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def __repr__(self) -> str:
        names = ", ".join(self._tools)
        return f"ToolLibrary([{names}])"

    # ------------------------------------------------------------------
    # Display
    # ------------------------------------------------------------------

    def summary(self) -> str:
        lines = [f"ToolLibrary — {len(self)} tool(s):", ""]
        for tool in self.all_tools():
            lines.append(tool.summary())
            lines.append("")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Default library
# ---------------------------------------------------------------------------

def _build_default_library() -> ToolLibrary:
    lib = ToolLibrary()
    lib.add(Tool(
        name        = "rough_12",
        diameter    = 12.0,
        flutes      = 2,
        feed        = 3000.0,
        plunge_feed = 800.0,
        step_down   = 6.0,
        step_over   = 0.6,
        description = "Ø12 roughing — bulk material removal",
    ))
    lib.add(Tool(
        name        = "finish_6",
        diameter    = 6.0,
        flutes      = 2,
        feed        = 2000.0,
        plunge_feed = 500.0,
        step_down   = 3.0,
        step_over   = 0.45,
        description = "Ø6 finishing — contour and pocket walls",
    ))
    lib.add(Tool(
        name        = "detail_4",
        diameter    = 4.0,
        flutes      = 2,
        feed        = 1200.0,
        plunge_feed = 300.0,
        step_down   = 1.5,
        step_over   = 0.3,
        description = "Ø4 detail — tight corners and rest cuts",
    ))
    return lib


#: Ready-to-use library with the three default tools.
DEFAULT_LIBRARY: ToolLibrary = _build_default_library()

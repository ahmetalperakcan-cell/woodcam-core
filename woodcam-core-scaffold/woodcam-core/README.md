# woodcam-core

Scaffold for a DXF-based 2.5D wood CNC CAM engine with a learnable post system.

## Principles
- Geometry is machine-independent.
- Toolpath is machine-independent.
- Post is machine-dependent.
- Machine profile defines behavior.
- Learning layer suggests profiles; it does not directly generate final machine code.
- Verification is mandatory before output.

## Structure
- `core/contracts` shared domain contracts
- `core/geometry` geometry operations
- `core/importers` CAD input adapters
- `core/recognition` manufacturing feature recognition
- `core/planning` operation planning
- `core/toolpath` generic motion generation
- `core/machine` machine abstraction
- `core/post` machine-specific NC generation
- `core/learning` profile inference helpers
- `core/verification` safety and syntax checks
- `data` machine profiles and tool libraries
- `samples` sample input/output files
- `tests` automated tests

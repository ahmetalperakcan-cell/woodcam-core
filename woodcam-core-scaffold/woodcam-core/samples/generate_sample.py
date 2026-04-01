"""
samples/generate_sample.py

Generates a minimal test DXF file for woodcam-core smoke tests.
Run from the project root:
    python samples/generate_sample.py

Creates:
    samples/test.dxf
"""

import os
import ezdxf

OUTPUT_PATH = "samples/test.dxf"

os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)

doc = ezdxf.new()
msp = doc.modelspace()

# Square: (0,0) → (100,0) → (100,100) → (0,100) → closed
msp.add_line((0, 0),   (100, 0))
msp.add_line((100, 0), (100, 100))
msp.add_line((100, 100), (0, 100))
msp.add_line((0, 100), (0, 0))

# Circle: center (50, 50), radius 20
msp.add_circle((50, 50), radius=20)

# Open line: (120, 0) → (180, 50)
msp.add_line((120, 0), (180, 50))

doc.saveas(OUTPUT_PATH)
print(f"DXF sample created: {OUTPUT_PATH}")

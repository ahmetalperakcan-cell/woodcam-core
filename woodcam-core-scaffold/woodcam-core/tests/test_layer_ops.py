"""
tests/test_layer_ops.py

Smoke test for DXF layer-based operation detection.
Loads samples/test.dxf, classifies entities by layer name,
and prints counts and a sample of layer names found.

Run from the project root:
    python tests/test_layer_ops.py
"""

import os
import sys

# Ensure project root is on sys.path so 'core' is importable.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.importers.dxf_importer import load_dxf
from core.recognition.layer_ops import detect_layer_operations

SAMPLE_FILE = "samples/test.dxf"


def main():
    if not os.path.exists(SAMPLE_FILE):
        print(f"Error: sample file not found: '{SAMPLE_FILE}'")
        print("Place a DXF file at that path and re-run.")
        sys.exit(1)

    entities = load_dxf(SAMPLE_FILE)
    print(f"Total entities loaded: {len(entities)}")

    # --- Show first few layer names encountered ---
    layer_names = [getattr(e, "layer", "") for e in entities]
    unique_layers = list(dict.fromkeys(layer_names))  # ordered, deduplicated
    print(f"\nUnique layer names found ({len(unique_layers)}):")
    for name in unique_layers[:10]:
        display = repr(name) if name else "(empty)"
        print(f"  {display}")

    # --- Classify ---
    ops = detect_layer_operations(entities)

    print("\nOperation bucket counts:")
    print(f"  cut_entities:     {len(ops['cut_entities'])}")
    print(f"  pocket_entities:  {len(ops['pocket_entities'])}")
    print(f"  drill_entities:   {len(ops['drill_entities'])}")
    print(f"  ignored_entities: {len(ops['ignored_entities'])}")
    print(f"  unknown_entities: {len(ops['unknown_entities'])}")

    # --- Spot-check first item from each non-empty bucket ---
    print("\nFirst entity per non-empty bucket:")
    for bucket, items in ops.items():
        if items:
            print(f"  [{bucket}] {items[0]}")


if __name__ == "__main__":
    main()

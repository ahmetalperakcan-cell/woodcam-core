"""
core/machine/load_machine_profile.py

Loads a machine profile from a JSON file.
No machine logic, no G-code generation — pure data loading.
"""

import json
from typing import Dict, Any


def load_machine_profile(path: str) -> Dict[str, Any]:
    """Load a machine profile JSON file and return it as a dict.

    Args:
        path: Path to the .json machine profile file.

    Returns:
        Dict containing all profile fields.

    Raises:
        FileNotFoundError: if the file does not exist.
        ValueError: if the file is not valid JSON.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in machine profile: {path}") from exc

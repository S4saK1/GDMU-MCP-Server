"""
Step 2.1: Loader — JSON → TrainingProgram[]

Pure read. No SQLite, no validation, no repository.
Reads compiled JSON files from a root directory.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import Optional


def load_training_programs(
    root: str | Path,
    glob_pattern: str = "**/*.json",
) -> list[dict]:
    """Load all TrainingProgram JSON files from a directory tree.

    Args:
        root: Root directory for compiled training programs
        glob_pattern: Glob pattern to find JSON files

    Returns:
        List of parsed TrainingProgram dicts
    """
    programs: list[dict] = []
    root_path = Path(root)

    for json_file in sorted(root_path.glob(glob_pattern)):
        try:
            data = json.loads(json_file.read_text(encoding="utf-8"))
            # Validate minimal structure
            if "school" in data and "major" in data and "grade" in data:
                programs.append(data)
        except (json.JSONDecodeError, KeyError):
            continue

    return programs


def load_one(path: str | Path) -> Optional[dict]:
    """Load a single TrainingProgram JSON file."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, FileNotFoundError):
        return None

"""
Knowledge DB Build CLI - ADE Stage 4.8

Provides the ``ade knowledge`` command family:

    ade knowledge build [--json-root DIR] [--db PATH] [--compiler-version VER]
    ade knowledge info  [--db PATH]

The build pipeline reuses the existing knowledge layer exclusively:

    loader  ->  mapper  ->  writer  ->  builder

Constraints (ADR-0015 / ADR-0023):
    - No direct sqlite access from this module.
    - KnowledgeRepository is the only read entry point.
    - The Compiler / Rule Engine / Decision Engine are not touched.
"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path


# Path resolution
# knowledge/cli.py is at packages/ade/knowledge/cli.py
_CLI_FILE = Path(__file__).resolve()
_ADE_ROOT = _CLI_FILE.parent.parent          # packages/ade
_PROJECT_ROOT = _ADE_ROOT.parent.parent      # academic-copilot-framework

for p in [str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)


DEFAULT_JSON_ROOT = _ADE_ROOT / "data" / "plans"
DEFAULT_DB_PATH = _PROJECT_ROOT / "data" / "ade.sqlite"


def _resolve_db(db_arg: str | Path) -> Path:
    """Resolve a DB path argument.

    Absolute paths are used as-is. Relative paths are resolved against the
    current directory first, then the framework project root.
    """
    p = Path(db_arg)
    if p.is_absolute():
        return p
    if p.exists():
        return p
    project_candidate = _PROJECT_ROOT / p
    if project_candidate.exists():
        return project_candidate
    return p


def add_subcommands(subparsers) -> None:
    """Register the ``knowledge`` subcommand tree on an existing parser."""
    knowledge_parser = subparsers.add_parser(
        "knowledge",
        help="Knowledge DB commands (build, info)",
        description="Build and inspect the ADE knowledge database.",
    )
    knowledge_sub = knowledge_parser.add_subparsers(
        dest="knowledge_command",
        help="Knowledge commands",
    )

    # --- knowledge build ---
    build_parser = knowledge_sub.add_parser(
        "build",
        help="Build SQLite knowledge projection from compiled TrainingProgram JSON",
        description=(
            "Pipeline: loader -> mapper -> writer -> builder. "
            "No direct sqlite access."
        ),
    )
    build_parser.add_argument(
        "--json-root",
        type=str,
        default=str(DEFAULT_JSON_ROOT),
        help="Root directory containing compiled TrainingProgram JSON files",
    )
    build_parser.add_argument(
        "--db",
        "--db-path",
        dest="db",
        type=str,
        default=str(DEFAULT_DB_PATH),
        help="Path to the SQLite knowledge database",
    )
    build_parser.add_argument(
        "--compiler-version",
        type=str,
        default="0.1.0",
        help="Compiler version tag recorded in the projection",
    )
    build_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Load and map only; do not write the database",
    )
    build_parser.add_argument(
        "--verify",
        action="store_true",
        help="Read back the built database through KnowledgeRepository",
    )

    # --- knowledge info ---
    info_parser = knowledge_sub.add_parser(
        "info",
        help="Show knowledge repository summary (read-only)",
    )
    info_parser.add_argument(
        "--db",
        "--db-path",
        dest="db",
        type=str,
        default=str(DEFAULT_DB_PATH),
        help="Path to the SQLite knowledge database",
    )


def cmd_build(args) -> int:
    """Run the full knowledge build pipeline."""
    # Step 1: loader — JSON -> TrainingProgram[]
    from .loader import load_training_programs
    # Step 2: mapper — TrainingProgram -> rows
    from .mapper import map_all
    # Step 3/4: writer + builder — rows -> SQLite projection
    from .builder import build_projection

    json_root = Path(args.json_root)
    if not json_root.is_dir():
        print(f"ERROR: JSON root not found: {json_root}")
        return 1

    programs = load_training_programs(json_root)
    print(f"[1/4] loader   : {len(programs)} TrainingProgram(s) from {json_root}")
    if not programs:
        print("ERROR: no TrainingProgram JSON found "
              "(files must contain school/major/grade keys)")
        return 1

    mapped = map_all(programs, compiler_version=args.compiler_version)
    print(
        f"[2/4] mapper   : {len(mapped.identities)} identities, "
        f"{len(mapped.artifacts)} artifacts, "
        f"{len(mapped.programs)} program rows"
    )

    if args.dry_run:
        print("[3/4] writer   : skipped (--dry-run)")
        print("[4/4] builder  : skipped (--dry-run)")
        return 0

    db_path = _resolve_db(args.db)
    stats = build_projection(
        json_root,
        db_path=str(db_path),
        compiler_version=args.compiler_version,
    )
    print(f"[3/4] writer   : projection written to {db_path}")
    print(
        f"[4/4] builder  : programs={stats['programs']} "
        f"identities={stats['identities']} artifacts={stats['artifacts']}"
    )
    print(f"       db_hash : {stats['hash'][:16]}...")

    if args.verify:
        return _verify_repository(db_path)
    return 0


def cmd_info(args) -> int:
    """Show a read-only summary of the knowledge repository."""
    from .repository import KnowledgeRepository

    db_path = _resolve_db(args.db)
    if not db_path.exists():
        print(f"ERROR: knowledge database not found: {db_path}")
        return 1

    repo = KnowledgeRepository(str(db_path))
    programs = repo.list_programs()
    ready = repo.list_ready_programs()

    print(f"Knowledge DB : {db_path}")
    print(f"Programs     : {len(programs)}")
    print(f"Ready        : {len(ready)}")
    for p in programs:
        print(
            f"  - {p.major_name} ({p.grade}) "
            f"id={p.program_id} credits={p.total_credits} "
            f"courses={p.course_count} status={p.quality_status or 'PENDING'}"
        )
    return 0


def _verify_repository(db_path: Path) -> int:
    """Read the built database through KnowledgeRepository (single entry point)."""
    from .repository import KnowledgeRepository

    repo = KnowledgeRepository(str(db_path))
    programs = repo.list_programs()
    print(f"[verify] KnowledgeRepository read {len(programs)} program(s) from {db_path}")
    for p in programs:
        print(
            f"  - {p.major_name} ({p.grade}) "
            f"id={p.program_id} credits={p.total_credits} "
            f"courses={p.course_count}"
        )
    if not programs:
        print("ERROR: repository read returned no programs")
        return 1
    return 0


def handle(args) -> int:
    """Dispatch a parsed ``ade knowledge ...`` Namespace."""
    command = getattr(args, "knowledge_command", None)
    if command == "build":
        return cmd_build(args)
    if command == "info":
        return cmd_info(args)
    print("Usage: ade knowledge {build|info}")
    return 1


def main(argv: list[str] | None = None) -> int:
    """Standalone entry point: ``python -m knowledge.cli knowledge build``."""
    parser = argparse.ArgumentParser(
        prog="ade knowledge",
        description="ADE Knowledge DB commands",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_subcommands(subparsers)
    args = parser.parse_args(argv)
    return handle(args)


if __name__ == "__main__":
    sys.exit(main())

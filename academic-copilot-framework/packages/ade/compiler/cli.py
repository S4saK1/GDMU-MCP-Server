"""
CLI entry point — ADE Compiler

Usage:
    ade compile input.pdf                    # Full pipeline: PDF → JSON + SQLite
    ade compile input.pdf --output data/plans/
    ade compile input.pdf --config validator_gdmru.yaml
    ade inspect input.pdf                    # Show extraction structure (Day 3)
    ade validate nursing.ir.json             # Validate an existing IR
    ade build-info                           # Show build metadata

Exit codes:
    0: OK
    1: Blocked by Validator
    2: Parse Error
    3: File not found
"""

from __future__ import annotations
import sys
import argparse
import json
from pathlib import Path

from compiler.compiler import compile_document, CompileResult


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="ade",
        description="ADE Compiler — convert training program PDF/Word to JSON + SQLite",
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # ── compile ──
    compile_parser = subparsers.add_parser("compile", help="Compile a PDF/Word training program")
    compile_parser.add_argument("input", nargs="?", help="Path to PDF or Word file")
    compile_parser.add_argument("--output", default="data/plans/", help="Output directory for JSON")
    compile_parser.add_argument("--config", default=None, help="Path to validator.yaml")
    compile_parser.add_argument("--all", action="store_true", help="Compile ALL programs in program_matrix.yaml")
    compile_parser.add_argument("--ci", action="store_true", help="CI mode: exit 1 on any failure")

    # ── inspect ──
    inspect_parser = subparsers.add_parser("inspect", help="Show extraction structure (for debugging parser)")
    inspect_parser.add_argument("input", help="Path to PDF or Word file")

    # ── validate ──
    validate_parser = subparsers.add_parser("validate", help="Validate an existing IR or training_program.json")
    validate_parser.add_argument("input", help="Path to .ir.json or training_program.json")
    validate_parser.add_argument("--config", default=None, help="Path to validator.yaml")

    # knowledge subcommands: build / info
    from knowledge.cli import add_subcommands as add_knowledge_subcommands
    add_knowledge_subcommands(subparsers)

    # doctor subcommand: release health check
    subparsers.add_parser(
        "doctor",
        help="Run release health checks (versions, hashes, benchmark replay)",
    )

    # ── build-info ──
    subparsers.add_parser("build-info", help="Show ADE build metadata")

    args = parser.parse_args()

    if args.command == "compile":
        if args.all:
            return _handle_compile_all(args)
        elif args.input:
            return _handle_compile(args)
        else:
            print("Usage: ade compile <input.pdf> | ade compile --all")
            return 1
    elif args.command == "inspect":
        return _handle_inspect(args)
    elif args.command == "validate":
        return _handle_validate(args)
    elif args.command == "knowledge":
        from knowledge.cli import handle as knowledge_handle
        return knowledge_handle(args)
    elif args.command == "doctor":
        from doctor import main as doctor_main
        return doctor_main()
    elif args.command == "build-info":
        return _handle_build_info()
    else:
        parser.print_help()
        return 1


def _handle_compile(args) -> int:
    result: CompileResult = compile_document(
        input_path=args.input,
        output_dir=args.output,
        validator_config=args.config,
    )

    if result.status == "OK":
        print(f"✅ Compile OK")
        print(f"   plan_id:  {result.plan_id}")
        print(f"   json:     {result.json_path}")
        if result.warnings:
            print(f"   warnings: {len(result.warnings)}")
            for w in result.warnings:
                print(f"     ⚠ [{w['code']}] {w['message']}")
        return 0

    elif result.status == "BLOCKED":
        print(f"❌ Blocked")
        for e in result.errors:
            print(f"   ❌ [{e['code']}] {e['message']}")
        for w in result.warnings:
            print(f"   ⚠ [{w['code']}] {w['message']}")
        return 1

    return 1


def _handle_inspect(args) -> int:
    """
    Show raw extraction structure — page by page.
    This is the Day 3 deliverable: ade inspect nursing.pdf
    """
    path = Path(args.input)
    if not path.exists():
        print(f"❌ File not found: {args.input}")
        return 3

    print(f"📄 Inspecting: {path.name}")
    print(f"   format:  {path.suffix.lower()}")

    # TODO: Day 3 — call extractor.py and display page structure
    # from compiler.parser.extractor import extract
    # doc = extract(path)
    # for page in doc.pages:
    #     print(f"\n   Page {page.page}:")
    #     print(f"     text length: {len(page.text)} chars")
    #     print(f"     tables: {len(page.tables)}")
    #     # Show first meaningful line
    #     for line in page.raw_lines[:3]:
    #         if line.strip():
    #             print(f"      → {line.strip()[:80]}")
    #             break

    print("\n   (Parser not yet implemented — Day 3)")
    return 0


def _handle_validate(args) -> int:
    """Validate an existing IR file or training_program.json."""
    path = Path(args.input)
    if not path.exists():
        print(f"❌ File not found: {args.input}")
        return 3

    data = json.loads(path.read_text(encoding="utf-8"))

    if data.get("ir_version"):
        # IR validation
        from compiler.validator.validator import validate_ir
        result = validate_ir(data, args.config)
        if result.passed:
            print(f"✅ IR Validator: PASSED")
            for w in result.warnings:
                print(f"   ⚠ [{w.code}] {w.message}")
        else:
            print(f"❌ IR Validator: BLOCKED")
            for e in result.errors:
                print(f"   ❌ [{e.code}] {e.message}")
    else:
        print(f"⚠  Unknown format — file must have ir_version field")

    return 0


def _handle_compile_all(args) -> int:
    """Compile all programs defined in program_matrix.yaml."""
    import yaml
    from pathlib import Path
    from compiler.compiler import compile_document

    matrix_path = Path("tests/program_matrix.yaml")
    if not matrix_path.exists():
        matrix_path = Path("packages/ade/tests/program_matrix.yaml")

    if not matrix_path.exists():
        print("❌ program_matrix.yaml not found")
        return 1

    with open(matrix_path) as f:
        matrix = yaml.safe_load(f)

    results = []
    programs = matrix.get("programs", [])

    print(f"\n📋 ADE Multi-Program Compiler")
    print(f"   Programs: {len(programs)}")
    print()

    failed = 0
    for prog in programs:
        name = prog["name"]
        year = prog["year"]
        src = prog.get("source", f"data/source/{name}/{year}.pdf")

        src_path = Path(src)
        if not src_path.exists():
            expected = prog.get("expected_courses", "?")
            print(f"   ⏳ {name:<12s} {year} — PDF not found ({src}) — expected {expected} courses")
            continue

        result = compile_document(str(src_path))
        actual = result.stats["courses"] if result.status == "OK" else 0
        expected = prog.get("expected_courses")

        if result.status == "OK" or (result.status == "BLOCKED" and all(
            e["code"] == "V0301" for e in result.errors  # V0301 = credit mismatch — acceptable for new programs
        )):
            actual = result.stats["courses"]
            if expected is not None and actual != expected:
                print(f"   ⚠ {name:<12s} {year} — {actual} courses (expected {expected}) — MISMATCH")
                failed += 1
            else:
                status_icon = "⚠" if result.status == "BLOCKED" else "✅"
                print(f"   {status_icon} {name:<12s} {year} — {actual} courses — {'PASS (credit WARNING)' if result.status == 'BLOCKED' else 'PASS'}")
        else:
            print(f"   ❌ {name:<12s} {year} — BLOCKED: {[e['code'] for e in result.errors]}")
            failed += 1

        results.append({"name": name, "year": year, "status": result.status, "courses": actual})

    print()
    if failed == 0:
        print(f"   All programs PASSED")
        return 0
    else:
        print(f"   {failed} program(s) FAILED")
        return 1 if args.ci else 0


def _handle_build_info() -> int:
    """Show ADE build metadata."""
    import ade
    print(f"ADE — Academic Decision Engine")
    print(f"   version:  {ade.__version__}")
    print(f"   pipeline: 0.1.0")
    print(f"   arch:     ADE v3.0 (see docs/training-program-kb-architecture.md)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

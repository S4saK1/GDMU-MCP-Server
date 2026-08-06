"""
Compile a training-program PDF to plan JSON, tolerating V0301 credit
mismatch (same policy as batch_compile.py).

Reuses the compiler pipeline components (extract -> sections -> courses
-> AST -> IR -> JSON) without modifying the frozen compiler. V0301 is
recorded as a warning; the plan is still written to disk.

Usage:
    python scripts/compile_plan.py --major clinical --year 2023
    python scripts/compile_plan.py --major 医学检验技术 --year 2023
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _SCRIPT_DIR.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)


TOLERATED_CODES = {"V0301"}  # credit mismatch: recorded, not blocking


def compile_plan(
    major: str, year: str = "2023", output_dir: str | None = None
) -> dict:
    """Compile one major's PDF to data/plans/{major}/{major}_{year}_v1.json."""
    from compiler.ast.validator import validate_ast as ast_validate
    from compiler.normalizer.normalizer import ast_to_ir, seal_ir
    from compiler.parser.ast_builder import build_ast_from_courses
    from compiler.parser.course_parser import parse_courses_from_table
    from compiler.parser.extractor import extract
    from compiler.parser.schema_detector import detect_schema
    from compiler.parser.section_detector import detect_sections
    from compiler.validator.validator import validate_ir

    source_dir = _ADE_ROOT / "data" / "source" / major
    pdf = source_dir / f"{year}.pdf"
    if not pdf.exists():
        return {"status": "ERROR", "errors": [{"code": "E0103", "message": str(pdf)}]}

    stats = {"pages": 0, "tables": 0, "rows": 0, "courses": 0, "modules": 0}

    raw = extract(pdf)
    stats["pages"] = len(raw.pages)
    stats["tables"] = sum(len(p.tables) for p in raw.pages)
    section_report = detect_sections(raw)

    all_courses = []
    last_good_schema = None
    table_pages = [
        p for p in raw.pages if len(p.tables) > 0 and p.page_type != "meta"
    ]
    for page in table_pages:
        for table in page.tables:
            schema = detect_schema(table)
            if schema.confidence == 0.0 and last_good_schema is not None:
                schema = last_good_schema
            elif schema.confidence > 0.0:
                last_good_schema = schema
            report = parse_courses_from_table(table, schema, page.page_number)
            all_courses.extend(report.courses)
            stats["rows"] += report.total_rows_processed
    stats["courses"] = len(all_courses)

    ast_root = build_ast_from_courses(
        section_report=section_report,
        courses=all_courses,
        source_file=pdf.name,
    )
    ast_result = ast_validate(ast_root)
    if not ast_result.passed:
        return {
            "status": "BLOCKED",
            "errors": [
                {"code": e.code, "message": e.message} for e in ast_result.errors
            ],
            "stats": stats,
        }

    ir = ast_to_ir(ast_root)
    seal_ir(ir)
    stats["modules"] = sum(len(mg["modules"]) for mg in ir["module_groups"])

    ir_result = validate_ir(ir)
    blocking = [
        {"code": e.code, "message": e.message}
        for e in ir_result.errors
        if e.code not in TOLERATED_CODES
    ]
    warnings = [
        {"code": e.code, "message": e.message}
        for e in ir_result.errors
        if e.code in TOLERATED_CODES
    ] + [
        {"code": w.code, "message": w.message} for w in ir_result.warnings
    ]

    if blocking:
        return {"status": "BLOCKED", "errors": blocking, "warnings": warnings, "stats": stats}

    major_name = section_report.meta.major_name or major
    grade = section_report.meta.grade or year
    plan_id = f"{major_name}_{grade}_v1"
    out_dir = Path(output_dir) if output_dir else (
        _ADE_ROOT / "data" / "plans" / major
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    output_path = out_dir / f"{plan_id}.json"
    output_path.write_text(
        json.dumps(dict(ir), ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )

    return {
        "status": "OK",
        "plan_id": plan_id,
        "json_path": str(output_path),
        "warnings": warnings,
        "stats": stats,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Compile one major's plan JSON")
    parser.add_argument("--major", required=True, help="major directory name")
    parser.add_argument("--year", default="2023")
    parser.add_argument("--output", default=None, help="output directory")
    args = parser.parse_args()

    result = compile_plan(args.major, args.year, args.output)
    print(f"status: {result['status']}")
    print(f"stats: {result.get('stats')}")
    for w in result.get("warnings", []):
        print(f"  warning: {w['code']} {w['message'][:120]}")
    for e in result.get("errors", []):
        print(f"  error: {e['code']} {e['message'][:120]}")
    if result.get("json_path"):
        print(f"json: {result['json_path']}")
    return 0 if result["status"] == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())

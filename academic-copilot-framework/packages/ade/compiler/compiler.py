"""
Compiler Pipeline — ADE Compiler (Real Implementation)

Full flow on REAL PDF:

  extract → detect_sections → parse_courses → build_ast
  → validate_ast → normalize → seal_ir → validate_ir
  → compile_json → output

M1 (Frontend): PDF → AST → IR → Validation Passed
M2 (Backend):  IR → training_program.json → SQLite → Golden Test → Reproducible
"""

from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import json
import hashlib
from datetime import datetime, timezone

from compiler.errors import ErrorCode
from compiler.parser.extractor import extract
from compiler.parser.raw_model import RawDocument
from compiler.parser.section_detector import detect_sections, SectionReport
from compiler.parser.schema_detector import detect_schema
from compiler.parser.course_parser import parse_courses_from_table, CourseParseReport
from compiler.ast.nodes import DocumentNode, NodeType
from compiler.ast.validator import validate_ast as ast_validate
from compiler.ir.models import IRDocument


@dataclass
class CompileResult:
    status: str                     # "OK" | "BLOCKED" | "ERROR"
    plan_id: Optional[str] = None
    json_path: Optional[str] = None
    json_hash: Optional[str] = None
    errors: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


def compile_document(
    input_path: str,
    output_dir: str = "data/plans/",
    validator_config: Optional[str] = None,
) -> CompileResult:
    """
    Full Compiler pipeline on a real PDF.

    Guarantees:
        - Same input → same output (except compiled_at timestamp)
        - Deterministic
    """
    input_file = Path(input_path)
    stats: dict = {"pages": 0, "tables": 0, "rows": 0, "courses": 0, "modules": 0}

    if not input_file.exists():
        return CompileResult(
            status="BLOCKED", errors=[{"code": ErrorCode.E0103_FILE_NOT_FOUND, "message": str(input_file)}],
        )

    # ═══════════════════════════════════════════════════
    # M1: FRONTEND — PDF → AST → IR → Validation ✓
    # ═══════════════════════════════════════════════════

    # ── Step 1: Extract ──
    raw: RawDocument = extract(input_file)
    stats["pages"] = len(raw.pages)
    stats["tables"] = sum(len(p.tables) for p in raw.pages)

    # ── Step 2: Detect Sections ──
    section_report: SectionReport = detect_sections(raw)

    # ── Step 3: Parse Courses ──
    all_courses: list = []
    last_good_schema = None  # Fallback for cross-page tables
    table_pages = [p for p in raw.pages if len(p.tables) > 0 and p.page_type != "meta"]

    for page in table_pages:
        for table in page.tables:
            schema = detect_schema(table)
            # Cross-page table fallback: use last known good schema
            if schema.confidence == 0.0 and last_good_schema is not None:
                schema = last_good_schema
            elif schema.confidence > 0.0:
                last_good_schema = schema

            report = parse_courses_from_table(table, schema, page.page_number)
            all_courses.extend(report.courses)
            stats["rows"] += report.total_rows_processed

    stats["courses"] = len(all_courses)

    # ── Step 4: Build AST ──
    from compiler.parser.ast_builder import build_ast_from_courses
    ast_root = build_ast_from_courses(
        section_report=section_report,
        courses=all_courses,
        source_file=input_file.name,
    )

    # ── Step 5: AST Validate ──
    ast_result = ast_validate(ast_root)
    if not ast_result.passed:
        return CompileResult(
            status="BLOCKED",
            errors=[{"code": e.code, "message": e.message, "path": e.path} for e in ast_result.errors],
            warnings=[{"code": w.code, "message": w.message, "path": w.path} for w in ast_result.warnings],
            stats=stats,
        )

    # ── Step 6: Normalize ──
    from compiler.normalizer.normalizer import ast_to_ir, seal_ir
    ir: IRDocument = ast_to_ir(ast_root)
    seal_ir(ir)

    stats["modules"] = sum(len(mg["modules"]) for mg in ir["module_groups"])

    # ── Step 7: IR Validate ──
    from compiler.validator.validator import validate_ir
    ir_result = validate_ir(ir, validator_config)
    if not ir_result.passed:
        return CompileResult(
            status="BLOCKED",
            errors=[{"code": e.code, "message": e.message, "detail": e.detail} for e in ir_result.errors],
            warnings=[{"code": w.code, "message": w.message, "detail": w.detail} for w in ir_result.warnings],
            stats=stats,
        )

    # ═══════════════════════════════════════════════════
    # M2: BACKEND — IR → JSON → SQLite
    # ═══════════════════════════════════════════════════

    # ── Step 8: Generate plan_id ──
    major = section_report.meta.major_name or "unknown"
    grade = section_report.meta.grade or "2023"
    plan_id = f"{major}_{grade}_v1"

    # ── Step 9: Write JSON ──
    output_path = Path(output_dir) / "gdmru" / f"{plan_id}.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Convert IR to dict (TypedDict is just a dict at runtime)
    ir_dict = dict(ir)
    output_path.write_text(
        json.dumps(ir_dict, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )

    # ── Step 10: Compute hash (excluding compiled_at) ──
    hash_data = dict(ir_dict)
    if "meta" in hash_data:
        hash_data["meta"] = dict(hash_data["meta"])
        hash_data["meta"].pop("compiled_at", None)
    json_hash = hashlib.sha256(
        json.dumps(hash_data, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:12]

    return CompileResult(
        status="OK",
        plan_id=plan_id,
        json_path=str(output_path),
        json_hash=json_hash,
        warnings=[{"code": w.code, "message": w.message} for w in ir_result.warnings],
        stats=stats,
    )

"""
Parser Facade — chains extractor → section_detector → course_parser → ast_builder.

Now uses RawDocument from the Extraction Layer (ADR-0010).
Parser only depends on RawDocument, never on pdfplumber/PyMuPDF.

Four-phase pipeline:
    extract() → RawDocument → detect_sections() → parse_courses() → build_ast()
"""

from __future__ import annotations
from pathlib import Path

from compiler.ast.nodes import DocumentNode
from compiler.parser.raw_model import RawDocument, TableSchema
from compiler.parser.extractor import extract
from compiler.parser.section_detector import detect_sections, SectionReport
from compiler.parser.course_parser import parse_courses_for_section, CourseParseReport
from compiler.parser.ast_builder import build_ast


def parse_document(input_path: str | Path) -> DocumentNode:
    """
    Full parser pipeline: file → RawDocument → AST.

    Flow:
      Step 1: extractor.extract()          → RawDocument (engine-agnostic)
      Step 2: section_detector.detect()    → SectionReport (sections + meta)
      Step 3: course_parser.parse()        → CourseParseReport (per section)
      Step 4: ast_builder.build()          → DocumentNode (AST)

    Args:
        input_path: Path to PDF or Word file.

    Returns:
        DocumentNode — root of the AST tree.
    """
    path = Path(input_path)

    # Phase 1: Extract raw content (ADR-0010 Extraction Layer)
    raw: RawDocument = extract(path)

    # Phase 2: Detect sections from raw pages
    sections: SectionReport = detect_sections(raw)

    # Phase 3: Parse courses per section
    course_reports: list[CourseParseReport] = []
    for section in sections.sections:
        if section.section_type == "module_section":
            course_reports.append(parse_courses_for_section(raw, section))

    # Phase 4: Build AST
    doc: DocumentNode = build_ast(sections, course_reports, source_file=path.name)

    return doc


# ── Utility: extract only (for ade inspect) ──

def extract_document(input_path: str | Path) -> RawDocument:
    """Extract only — no parsing. Used by ade inspect."""
    return extract(Path(input_path))

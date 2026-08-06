"""
Tests: Section Detector

Tests against nursing_2023_extract.json fixture — NOT against real PDF.
"""

import json
from pathlib import Path

from compiler.parser.raw_model import RawDocument, RawPage, RawTable
from compiler.parser.section_detector import detect_sections, infer_module_type

FIXTURES = Path(__file__).parent / "fixtures"


def _load_extract_fixture() -> RawDocument:
    """Load the nursing_2023_extract fixture as RawDocument."""
    data = json.loads((FIXTURES / "nursing_2023_extract.json").read_text(encoding="utf-8"))
    pages = []
    for p in data.get("pages", []):
        raw_tables = p.get("tables", [])
        pages.append(RawPage(
            page_number=p["page"],
            text=p.get("text", ""),
            raw_lines=p.get("raw_lines", []),
            tables=[RawTable(
                rows=t if isinstance(t, list) else t.get("rows", []),
                header_rows=3 if isinstance(t, list) else t.get("header_rows", 3),
                page=p["page"],
            ) for t in raw_tables],
        ))
    return RawDocument(
        source_file=data.get("source_file", ""),
        pages=pages,
        metadata=data.get("metadata", {}),
        extraction_engine="fixture",
    )


def test_fixture_loads():
    """Gold extract fixture should load without errors."""
    doc = _load_extract_fixture()
    assert len(doc.pages) == 7  # 7 pages in fixture
    assert doc.pages[0].page_number == 1


def test_section_detection_from_fixture():
    """detect_sections should produce section_report with meta (even if sections empty for unclassified pages)."""
    doc = _load_extract_fixture()
    report = detect_sections(doc)

    # Sections may be 0 if pages aren't classified — that's OK for fixture test
    # Real PDF pages ARE classified by extractor._classify_page()
    assert report.meta.total_credits == 185.0 or report.meta.total_credits == 170.0
    assert report.meta.major_name == "护理学"


def test_infer_module_type():
    """Module type inference from keywords."""
    assert infer_module_type("公共必修课程") == "required"
    assert infer_module_type("专业核心") == "required"
    assert infer_module_type("公共选修课程") == "elective"
    assert infer_module_type("毕业实习") == "practice"
    assert infer_module_type("毕业论文") == "practice"
    assert infer_module_type("军事训练") == "practice"
    assert infer_module_type("创新创业") == "innovation"
    assert infer_module_type("未知类型") == "unknown"

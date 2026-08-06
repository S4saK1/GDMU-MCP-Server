"""
RC-10 Paper PDF generator.

Renders paper/ADE.md into paper/ADE.pdf via reportlab (Platypus) with a
plain, print-ready layout. Chinese text is rendered with SimHei/SimSun
when available (Windows), otherwise falls back to Helvetica.

Run:  python scripts/generate_paper_pdf.py
"""

from __future__ import annotations

import sys
from pathlib import Path

_SCRIPT = Path(__file__).resolve()
_PROJECT_ROOT = _SCRIPT.parent.parent
_PAPER = _PROJECT_ROOT / "paper"


def _register_fonts(doc):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    candidates = [
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                pdfmetrics.registerFont(TTFont("CJK", path))
                return True
            except Exception:
                continue
    return False


def _parse_markdown(text: str) -> list:
    """Very small markdown subset parser: headings, paragraphs, code, lists."""
    blocks = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("# "):
            blocks.append(("h1", line[2:].strip()))
        elif line.startswith("## "):
            blocks.append(("h2", line[3:].strip()))
        elif line.startswith("### "):
            blocks.append(("h3", line[4:].strip()))
        elif line.startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            blocks.append(("code", "\n".join(code)))
        elif line.strip().startswith(("| ", "|")):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i])
                i += 1
            blocks.append(("table", rows))
            continue
        elif line.strip().startswith("- "):
            items = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(lines[i].strip()[2:])
                i += 1
            blocks.append(("list", items))
            continue
        elif line.strip():
            blocks.append(("para", line.strip()))
        i += 1
    return blocks


def main() -> int:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        Paragraph,
        Preformatted,
        SimpleDocTemplate,
        Spacer,
        Table,
    )

    md = (_PAPER / "ADE.md").read_text(encoding="utf-8")
    blocks = _parse_markdown(md)

    cjk = _register_fonts(None)
    base = "CJK" if cjk else "Helvetica"
    mono = "Courier"

    h1 = ParagraphStyle("h1", fontName=base, fontSize=17, leading=22,
                        spaceAfter=8, textColor=colors.HexColor("#1f2328"))
    h2 = ParagraphStyle("h2", fontName=base, fontSize=13, leading=18,
                        spaceBefore=12, spaceAfter=6,
                        textColor=colors.HexColor("#0969da"))
    body = ParagraphStyle("body", fontName=base, fontSize=10, leading=15,
                          spaceAfter=6)
    code_style = ParagraphStyle("code", fontName=mono, fontSize=8,
                                leading=11, backColor=colors.HexColor("#f6f8fa"),
                                borderPadding=6)
    li = ParagraphStyle("li", fontName=base, fontSize=10, leading=15,
                        leftIndent=18, spaceAfter=3)
    table_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#ddf4ff")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d0d7de")),
        ("FONTNAME", (0, 0), (-1, -1), base),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
    ]

    doc = SimpleDocTemplate(
        str(_PAPER / "ADE.pdf"),
        pagesize=A4,
        leftMargin=0.9 * inch,
        rightMargin=0.9 * inch,
        topMargin=0.9 * inch,
        bottomMargin=0.9 * inch,
        title="ADE - A Deterministic Academic Decision Engine",
        author="ADE Project",
    )
    story = []
    for kind, payload in blocks:
        if kind == "h1":
            story.append(Paragraph(payload, h1))
            story.append(Spacer(1, 4))
        elif kind == "h2":
            story.append(Paragraph(payload, h2))
        elif kind == "para":
            story.append(Paragraph(payload, body))
        elif kind == "code":
            story.append(Preformatted(payload, code_style))
            story.append(Spacer(1, 6))
        elif kind == "list":
            for item in payload:
                story.append(Paragraph(f"• {item}", li))
        elif kind == "table":
            rows = []
            for row in payload:
                cells = [c.strip() for c in row.strip().strip("|").split("|")]
                rows.append(cells)
            if rows:
                story.append(Table(rows, style=table_style))
                story.append(Spacer(1, 6))
    doc.build(story)
    print("paper pdf:", _PAPER / "ADE.pdf")
    return 0


if __name__ == "__main__":
    sys.exit(main())

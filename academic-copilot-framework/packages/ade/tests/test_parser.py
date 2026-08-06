"""
Tests: Parser — ADE Compiler

Validates that the parser produces an AST matching the gold fixture.

Day 3-4 target: parser output should closely match nursing_2023_ast.json.
"""

import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def test_gold_ast_loads_correctly():
    """Gold AST fixture must be valid JSON and have expected structure."""
    ast_data = json.loads(
        (FIXTURES / "nursing_2023_ast.json").read_text(encoding="utf-8")
    )
    assert ast_data["node_type"] == "document"
    assert ast_data["major_name"] == "护理学"
    assert len(ast_data["children"]) >= 3  # at least 3 module groups


def test_gold_ast_has_source_locations():
    """Every AST node in the gold fixture must have source_location."""
    ast_data = json.loads(
        (FIXTURES / "nursing_2023_ast.json").read_text(encoding="utf-8")
    )

    def check_node(node: dict, path: str = "root"):
        assert "source_location" in node, f"Missing source_location at {path}"
        loc = node["source_location"]
        assert "page" in loc, f"Missing page at {path}"
        assert loc["page"] >= 1, f"Invalid page at {path}: {loc['page']}"
        for child in node.get("children", []):
            check_node(child, f"{path} → {child.get('node_type', '?')}")

    check_node(ast_data)


def test_parser_produces_document_node():
    """
    Day 3-4: Replace this placeholder test with actual parser output.

    Expected: parser.parse_to_ast(text, tables) returns a DocumentNode
    with correct structure matching the gold fixture.
    """
    # TODO: Import and test actual PDF parser
    # from compiler.parser.pdf_parser import parse_to_ast
    # text, tables = extract_text("nursing_2023.pdf")
    # ast_root = parse_to_ast(text, tables)
    # assert ast_root.node_type == NodeType.DOCUMENT
    # assert ast_root.major_name == "护理学"
    pass  # Placeholder — will be replaced on Day 3

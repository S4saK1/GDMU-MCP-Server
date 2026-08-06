"""
Tests: Stage 3 Sprint 1 — Rule Infrastructure

Covers: RuleCompiler, RuleIdentity, RuleBundle, RuleHash, RuleRepository
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rule.models import CompiledRule, RuleIdentity, RuleBundle
from rule.compiler import RuleCompiler
from rule.hash import rule_hash, compiled_rule_hash, bundle_hash
from rule.repository import RuleRepository

FIXTURES = Path(__file__).parent / "fixtures"
RULES_JSON = FIXTURES / "nursing_2023_rules.json"


# ═══════════════════════════════════════════════
# RuleCompiler tests
# ═══════════════════════════════════════════════

def test_compile_single_rule():
    """Compile a single CEL expression → CompiledRule."""
    compiler = RuleCompiler()
    rule = compiler.compile_rule(
        expression="totalCredits >= 185",
        name="总学分 ≥ 185",
        program_id="nursing_2023",
    )

    assert isinstance(rule, CompiledRule)
    assert rule.expression == "totalCredits >= 185"
    assert rule.identity.name == "总学分 ≥ 185"
    assert rule.identity.program_id == "nursing_2023"
    assert rule.severity == "BLOCKING"
    assert rule.identity.category == "CREDIT"
    assert len(rule.identity.rule_id) == 12


def test_compile_infers_category():
    """Category inference from expression content."""
    compiler = RuleCompiler()
    cases = [
        ("totalCredits >= 100", "总学分", "CREDIT"),
        ('module["专业核心"].credits >= 30', "模块要求", "MODULE"),
        ('certificate["第二课堂"].passed == true', "第二课堂", "SPECIAL"),
    ]
    for expr, name, expected in cases:
        rule = compiler.compile_rule(expr, name, "p1")
        assert rule.identity.category == expected, f"{expr} → expected {expected}, got {rule.identity.category}"


def test_compile_is_deterministic():
    """Same input → same CompiledRule (same rule_id)."""
    compiler = RuleCompiler()
    r1 = compiler.compile_rule("totalCredits >= 185", "总学分", "p1")
    r2 = compiler.compile_rule("totalCredits >= 185", "总学分", "p1")

    assert r1.identity.rule_id == r2.identity.rule_id
    assert r1.expression == r2.expression


def test_compile_from_nursing_json():
    """Compile all rules from nursing_2023_rules.json."""
    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, "nursing_2023")

    assert isinstance(bundle, RuleBundle)
    assert bundle.program_id == "nursing_2023"
    assert len(bundle) >= 6  # credit reqs + directions + special + cel

    # Credit rules
    credit_rules = bundle.by_category("CREDIT")
    assert len(credit_rules) >= 1

    # Direction rules (alternative choice)
    direction_rules = bundle.by_category("MODULE")
    assert len(direction_rules) >= 1

    # BLOCKING rules
    blocking = bundle.blocking_rules()
    assert len(blocking) >= 3

    # All rules have deterministic IDs
    for rule in bundle.rules:
        assert len(rule.identity.rule_id) == 12
        assert rule.identity.program_id == "nursing_2023"


# ═══════════════════════════════════════════════
# Rule Hash tests
# ═══════════════════════════════════════════════

def test_rule_hash_deterministic():
    """L1: Same CEL → same hash."""
    expr = "totalCredits >= 185"
    assert rule_hash(expr) == rule_hash(expr)


def test_compiled_rule_hash_deterministic():
    """L2: Same CompiledRule → same hash."""
    compiler = RuleCompiler()
    r1 = compiler.compile_rule("totalCredits >= 185", "总学分", "p1")
    r2 = compiler.compile_rule("totalCredits >= 185", "总学分", "p1")

    assert compiled_rule_hash(r1) == compiled_rule_hash(r2)


def test_bundle_hash_deterministic():
    """L3: Same bundle → same hash."""
    compiler = RuleCompiler()
    b1 = compiler.compile_from_json(RULES_JSON, "nursing_2023")
    b2 = compiler.compile_from_json(RULES_JSON, "nursing_2023")

    assert bundle_hash(b1) == bundle_hash(b2)


# ═══════════════════════════════════════════════
# Rule Repository tests
# ═══════════════════════════════════════════════

def test_repository_add_and_retrieve():
    """Add bundle → retrieve by program_id."""
    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, "nursing_2023")

    repo = RuleRepository()
    repo.add_bundle(bundle)

    assert len(repo) >= 6
    assert repo.find_by_program("nursing_2023") is not None
    assert repo.find_by_program("nonexistent") is None


def test_repository_list_rules():
    """List rules by program."""
    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, "nursing_2023")

    repo = RuleRepository()
    repo.add_bundle(bundle)

    rules = repo.list_rules("nursing_2023")
    assert len(rules) >= 6


def test_repository_get_single_rule():
    """Get single rule by ID."""
    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, "nursing_2023")

    repo = RuleRepository()
    repo.add_bundle(bundle)

    first_rule = bundle.rules[0]
    rule = repo.get_rule(first_rule.identity.rule_id)
    assert rule is not None
    assert rule.identity.rule_id == first_rule.identity.rule_id


def test_repository_blocking_rules():
    """Filter BLOCKING rules."""
    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, "nursing_2023")

    repo = RuleRepository()
    repo.add_bundle(bundle)

    blocking = repo.blocking_rules("nursing_2023")
    assert len(blocking) >= 3
    for r in blocking:
        assert r.severity == "BLOCKING"


def test_repository_dependency_graph():
    """Build rule dependency graph."""
    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, "nursing_2023")

    repo = RuleRepository()
    repo.add_bundle(bundle)

    graph = repo.get_dependency_graph("nursing_2023")
    assert isinstance(graph, dict)
    assert len(graph) == len(bundle)


def test_repository_rules_by_category():
    """Group rules by category."""
    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, "nursing_2023")

    repo = RuleRepository()
    repo.add_bundle(bundle)

    by_cat = repo.rules_by_category("nursing_2023")
    assert "CREDIT" in by_cat or "MODULE" in by_cat or "SPECIAL" in by_cat


# ═══════════════════════════════════════════════
# Rule Identity tests
# ═══════════════════════════════════════════════

def test_rule_identity_hash():
    """RuleIdentity.hash() must be deterministic."""
    id1 = RuleIdentity(rule_id="", program_id="p1", name="总学分", category="CREDIT")
    id2 = RuleIdentity(rule_id="", program_id="p1", name="总学分", category="CREDIT")
    assert id1.hash() == id2.hash()


def test_rule_identity_different_by_name():
    """Different names → different hash."""
    id1 = RuleIdentity(rule_id="", program_id="p1", name="总学分", category="CREDIT")
    id2 = RuleIdentity(rule_id="", program_id="p1", name="模块学分", category="MODULE")
    assert id1.hash() != id2.hash()


# ═══════════════════════════════════════════════
# Rule Bundle tests
# ═══════════════════════════════════════════════

def test_rule_bundle_len():
    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, "nursing_2023")
    assert len(bundle) >= 6


def test_rule_bundle_blocking_rules():
    compiler = RuleCompiler()
    bundle = compiler.compile_from_json(RULES_JSON, "nursing_2023")
    blocking = bundle.blocking_rules()
    assert len(blocking) >= 3

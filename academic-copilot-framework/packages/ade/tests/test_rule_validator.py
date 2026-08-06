"""
Tests: Stage 3 Sprint 3+4 — Rule Validator + Acceptance

Covers: RuleValidator (academic domain), Rule Pipeline Determinism
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rule.models import CompiledRule
from rule.compiler import RuleCompiler
from rule.validator import RuleValidator, ValidationIssue, ValidationReport
from rule.hash import bundle_hash
from rule.repository import RuleRepository

FIXTURES = Path(__file__).parent / "fixtures"
RULES_JSON = FIXTURES / "nursing_2023_rules.json"


def _compile():
    compiler = RuleCompiler()
    return compiler.compile_from_json(RULES_JSON, "nursing_2023")


# ═══════════════════════════════════════════════
# Validator: duplicate detection
# ═══════════════════════════════════════════════

def test_validator_detects_duplicates():
    compiler = RuleCompiler()
    r1 = compiler.compile_rule("totalCredits >= 185", "总学分", "p1")
    r2 = compiler.compile_rule("totalCredits >= 185", "总学分2", "p1")

    from rule.models import RuleBundle
    bundle = RuleBundle(program_id="p1", rules=[r1, r2])

    validator = RuleValidator()
    report = validator.validate(bundle)

    dups = [i for i in report.issues if i.type == "DUPLICATE"]
    assert len(dups) >= 1


def test_duplicates_different_expressions_ok():
    """Different expressions → not duplicates."""
    compiler = RuleCompiler()
    r1 = compiler.compile_rule("totalCredits >= 185", "总学分", "p1")
    r2 = compiler.compile_rule("totalCredits >= 189", "方向学分", "p1")

    from rule.models import RuleBundle
    bundle = RuleBundle(program_id="p1", rules=[r1, r2])

    validator = RuleValidator()
    report = validator.validate(bundle)

    dups = [i for i in report.issues if i.type == "DUPLICATE"]
    assert len(dups) == 0, f"Different expressions should not be duplicates: {dups}"


# ═══════════════════════════════════════════════
# Validator: conflict detection
# ═══════════════════════════════════════════════

def test_validator_detects_conflicts():
    compiler = RuleCompiler()
    r1 = compiler.compile_rule("totalCredits >= 185", "最低学分", "p1")
    r2 = compiler.compile_rule("totalCredits <= 170", "上限学分", "p1")

    from rule.models import RuleBundle
    bundle = RuleBundle(program_id="p1", rules=[r1, r2])

    validator = RuleValidator()
    report = validator.validate(bundle)

    conflicts = [i for i in report.issues if i.type == "CONFLICT"]
    assert len(conflicts) >= 1


# ═══════════════════════════════════════════════
# Real nursing data validation
# ═══════════════════════════════════════════════

def test_nursing_rules_are_valid():
    """Real nursing rules should pass validation."""
    bundle = _compile()
    validator = RuleValidator()
    report = validator.validate(bundle)

    # Nursing rules are well-formed → no BLOCKING issues
    assert not report.has_blocking, (
        f"Expected no blocking issues, got: {[i.detail for i in report.issues if i.severity == 'BLOCKING']}"
    )


def test_validation_report_is_valid_flag():
    """is_valid must match has_blocking."""
    bundle = _compile()
    validator = RuleValidator()
    report = validator.validate(bundle)
    assert report.is_valid == (not report.has_blocking)


# ═══════════════════════════════════════════════
# Rule Pipeline Determinism (Acceptance)
# ═══════════════════════════════════════════════

def test_rule_compiler_deterministic():
    """Same JSON → same RuleBundle hash."""
    b1 = _compile()
    b2 = _compile()

    assert bundle_hash(b1) == bundle_hash(b2)


def test_rule_repository_reload_deterministic():
    """Compile → Repository → reload → same rules."""
    bundle = _compile()
    repo = RuleRepository()
    repo.add_bundle(bundle)

    reloaded = repo.find_by_program("nursing_2023")
    assert reloaded is not None
    assert len(reloaded) == len(bundle)
    assert bundle_hash(reloaded) == bundle_hash(bundle)


def test_rule_hash_stable_across_compiles():
    """Rule hash must be identical across multiple compilations."""
    hashes = []
    for _ in range(5):
        bundle = _compile()
        hashes.append(bundle_hash(bundle))
    assert len(set(hashes)) == 1, f"5 compiles must produce same hash: {set(h[:12] for h in hashes)}"


def test_rule_pipeline_full():
    """Full pipeline: Load → Compile → Validate → Hash → Repository."""
    bundle = _compile()

    # Validate
    validator = RuleValidator()
    report = validator.validate(bundle)
    assert report.is_valid

    # Hash
    h1 = bundle_hash(bundle)

    # Repository
    repo = RuleRepository()
    repo.add_bundle(bundle)

    # Retrieve
    retrieved = repo.find_by_program("nursing_2023")
    assert retrieved is not None
    h2 = bundle_hash(retrieved)
    assert h1 == h2

    # Blocking rules accessible
    blocking = repo.blocking_rules("nursing_2023")
    assert len(blocking) >= 3

    # Categories
    by_cat = repo.rules_by_category("nursing_2023")
    assert len(by_cat) >= 2

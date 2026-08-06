"""Tests: Stage 5.0 - Risk Engine (Epic 5.2 / ADR-0027).

Acceptance:
- deterministic
- explainable
- evidence based
- snapshot compatible
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit.models import AuditSnapshot, CoverageItem, CoverageReport
from knowledge.repository import ProgramContext
from risk.analyzer import RiskAnalyzer
from risk.models import RiskLevel
from student.profile import StudentProfile, StudentStatus, hash_student_id
from student.progress import AcademicProgress


def _program(**overrides):
    values = {
        "program_id": "prog-001",
        "identity_key": "nursing-2023",
        "school_code": "gdmru",
        "major_name": "nursing",
        "grade": "2023",
        "college_name": "nursing-college",
        "effective_year": "2023",
        "total_credits": 185.0,
        "course_count": 60,
        "module_count": 5,
        "status": "COMPILED",
        "data_schema": "1.0",
        "compiler_schema": "0.1.0",
        "rule_schema": "2026.1",
        "artifact_id": "art-001",
        "artifact_sha256": "a" * 64,
        "source_file": "plan.json",
        "compiled_json_path": "plan.json",
        "kqa_score": None,
        "quality_status": "READY",
        "confidence_level": None,
        "promotion_status": "PROMOTED",
        "promotion_gate": None,
        "promotion_policy": None,
    }
    values.update(overrides)
    return ProgramContext(**values)


def _profile(credits=120.0, status=StudentStatus.ACTIVE):
    return StudentProfile(
        student_id_hash=hash_student_id("S2023001"),
        major="nursing",
        grade="2023",
        completed_courses=(),
        credits_earned=credits,
        current_status=status,
    )


def _progress(remaining=65.0, missing=("medical-stats",), requirements=()):
    total = 185.0
    completed = total - remaining
    return AcademicProgress(
        student_id_hash=hash_student_id("S2023001"),
        program_id="prog-001",
        total_required=total,
        completed=completed,
        remaining=remaining,
        progress=round(completed / total, 4),
        missing_courses=tuple(sorted(missing)),
        missing_requirements=tuple(sorted(requirements)),
        matched_courses=(),
        audit_snapshot_id="",
    )


def _snapshot(items):
    return AuditSnapshot(
        snapshot_id="s" * 16,
        context_hash="c" * 16,
        program_id="prog-001",
        student_id=hash_student_id("S2023001"),
        coverage=CoverageReport(items=items),
    )


def test_risk_level_values():
    assert RiskLevel.HIGH.value == "HIGH"
    assert {e.value for e in RiskLevel} == {"LOW", "MEDIUM", "HIGH"}


def test_risk_low_when_nothing_missing():
    progress = _progress(remaining=0.0, missing=())
    assessment = RiskAnalyzer().analyze(_profile(credits=185.0), _program(), progress)
    assert assessment.risk_level == RiskLevel.LOW
    assert assessment.risk_score == 0.0
    assert assessment.reasons == ()


def test_risk_graduated_always_low():
    progress = _progress(remaining=0.0, missing=("medical-stats",))
    profile = _profile(credits=185.0, status=StudentStatus.GRADUATED)
    assessment = RiskAnalyzer().analyze(profile, _program(), progress)
    assert assessment.risk_level == RiskLevel.LOW
    assert assessment.reasons == ()


def test_risk_blocked_high():
    progress = _progress()
    profile = _profile(status=StudentStatus.BLOCKED)
    assessment = RiskAnalyzer().analyze(profile, _program(), progress)
    assert assessment.risk_level == RiskLevel.HIGH
    assert any(e.evidence_type == "status_blocked" for e in assessment.reasons)


def test_risk_medium_single_missing_course():
    progress = _progress(remaining=10.0, missing=("medical-stats",))
    assessment = RiskAnalyzer().analyze(_profile(), _program(), progress)
    assert assessment.risk_level == RiskLevel.MEDIUM
    types = {e.evidence_type for e in assessment.reasons}
    assert "missing_required_course" in types
    assert "credit_gap" in types


def test_risk_high_example_junior_behind():
    """Epic 5.2 example: missing required course + module shortfall +
    internship unscheduled + credit gap -> HIGH."""
    progress = _progress(remaining=65.0, missing=("医学统计学",))
    snapshot = _snapshot(
        [
            CoverageItem(name="基础医学模块", required=30.0, actual=18.0, status="PARTIAL", gap=12.0),
            CoverageItem(name="毕业实习", required=40.0, actual=0.0, status="MISSING", gap=40.0),
        ]
    )
    assessment = RiskAnalyzer().analyze(_profile(), _program(), progress, audit_snapshot=snapshot)
    assert assessment.risk_level == RiskLevel.HIGH
    types = {e.evidence_type for e in assessment.reasons}
    assert "missing_required_course" in types
    assert "credit_gap" in types
    assert "requirement_gap" in types
    assert "practice_not_scheduled" in types


def test_risk_deterministic():
    progress = _progress(remaining=65.0, missing=("医学统计学",))
    snapshot = _snapshot(
        [CoverageItem(name="毕业实习", required=40.0, actual=0.0, status="MISSING", gap=40.0)]
    )
    analyzer = RiskAnalyzer()
    a = analyzer.analyze(_profile(), _program(), progress, audit_snapshot=snapshot)
    b = analyzer.analyze(_profile(), _program(), progress, audit_snapshot=snapshot)
    assert a.to_dict() == b.to_dict()
    assert a.digest() == b.digest()
    assert hash(a) == hash(b)


def test_risk_evidence_trace_and_json():
    progress = _progress(remaining=65.0, missing=("医学统计学",))
    assessment = RiskAnalyzer().analyze(_profile(), _program(), progress)
    assert assessment.reasons
    for evidence in assessment.reasons:
        assert evidence.evidence_id
        assert evidence.evidence_type
        assert evidence.description
        assert isinstance(evidence.value, dict)
    json.dumps(assessment.to_dict(), ensure_ascii=False)


def test_risk_snapshot_compatible():
    snapshot = _snapshot(
        [CoverageItem(name="毕业实习", required=40.0, actual=0.0, status="MISSING", gap=40.0)]
    )
    progress = _progress(remaining=65.0, missing=("医学统计学",))
    assessment = RiskAnalyzer().analyze(_profile(), _program(), progress, audit_snapshot=snapshot)
    assert assessment.snapshot_id == snapshot.snapshot_id
    assert assessment.context_hash == snapshot.context_hash
    assert all(e.snapshot_id == snapshot.snapshot_id for e in assessment.reasons)
    payload = json.loads(json.dumps(assessment.to_dict(), ensure_ascii=False))
    assert payload["risk_level"] in ("LOW", "MEDIUM", "HIGH")

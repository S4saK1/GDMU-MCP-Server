"""Tests: Stage 5.0 - AcademicProgress + AcademicTimeline (Epic 5.1 / ADR-0027).

Covers the progress math and the deterministic remaining-state projection.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit.models import AuditSnapshot, CoverageItem, CoverageReport
from knowledge.repository import ProgramContext
from matcher.models import ProgramMatchResult, RequiredCourseMatch
from student.models import CourseRecord
from student.profile import StudentProfile, StudentStatus, hash_student_id
from student.progress import ProgressBuilder
from student.timeline import AcademicTimeline


def _program(total_credits=185.0, **overrides):
    values = {
        "program_id": "prog-001",
        "identity_key": "nursing-2023",
        "school_code": "gdmru",
        "major_name": "nursing",
        "grade": "2023",
        "college_name": "nursing-college",
        "effective_year": "2023",
        "total_credits": total_credits,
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


def _profile(credits=120.0):
    return StudentProfile(
        student_id_hash=hash_student_id("S2023001"),
        major="nursing",
        grade="2023",
        completed_courses=(),
        credits_earned=credits,
        current_status=StudentStatus.ACTIVE,
    )


def _match_result(missing=("medical-stats",), matched=("physiology",)):
    required = []
    for name in missing:
        required.append(
            RequiredCourseMatch(
                canonical_course=name,
                module="",
                group="",
                matched_courses=(),
                total_credits=0.0,
            )
        )
    for name in matched:
        required.append(
            RequiredCourseMatch(
                canonical_course=name,
                module="",
                group="",
                matched_courses=(CourseRecord(name, credits=4.0),),
                total_credits=4.0,
            )
        )
    return ProgramMatchResult(
        program_id="prog-001",
        transcript_hash="t" * 64,
        total_credits=120.0,
        required_courses=tuple(required),
    )


def _snapshot(items):
    return AuditSnapshot(
        snapshot_id="s" * 16,
        context_hash="c" * 16,
        program_id="prog-001",
        student_id=hash_student_id("S2023001"),
        coverage=CoverageReport(items=items),
    )


def test_progress_core_math():
    progress = ProgressBuilder().build(_profile(credits=120.0), _program(total_credits=185.0))
    assert progress.total_required == 185.0
    assert progress.completed == 120.0
    assert progress.remaining == 65.0
    assert progress.progress == round(120.0 / 185.0, 4)
    assert progress.completion_percentage == round(120.0 / 185.0 * 100, 2)


def test_progress_caps_at_100_percent():
    progress = ProgressBuilder().build(_profile(credits=200.0), _program(total_credits=185.0))
    assert progress.remaining == 0.0
    assert progress.progress == 1.0
    assert progress.completion_percentage == 100.0


def test_progress_missing_courses_from_match():
    progress = ProgressBuilder().build(
        _profile(),
        _program(),
        match_result=_match_result(
            missing=("medical-stats", "thesis"), matched=("physiology",)
        ),
    )
    assert progress.missing_courses == ("medical-stats", "thesis")
    assert progress.matched_courses == ("physiology",)


def test_progress_missing_requirements_from_audit_snapshot():
    snapshot = _snapshot(
        [
            CoverageItem(name="internship", required=40.0, actual=0.0, status="MISSING", gap=40.0),
            CoverageItem(name="thesis", required=8.0, actual=0.0, status="PARTIAL", gap=8.0),
            CoverageItem(name="total-credits", required=185.0, actual=120.0, status="MISSING", gap=65.0),
            CoverageItem(name="done", required=1.0, actual=1.0, status="MET", gap=0.0),
        ]
    )
    progress = ProgressBuilder().build(_profile(), _program(), audit_snapshot=snapshot)
    assert progress.missing_requirements == ("internship", "thesis", "total-credits")
    assert progress.audit_snapshot_id == "s" * 16


def test_progress_deterministic_and_serializable():
    builder = ProgressBuilder()
    snapshot = _snapshot(
        [CoverageItem(name="x", required=1.0, actual=0.0, status="MISSING", gap=1.0)]
    )
    p1 = builder.build(_profile(), _program(), match_result=_match_result(), audit_snapshot=snapshot)
    p2 = builder.build(_profile(), _program(), match_result=_match_result(), audit_snapshot=snapshot)
    assert p1.to_dict() == p2.to_dict()
    assert p1.digest() == p2.digest()
    json.dumps(p1.to_dict(), ensure_ascii=False)


def test_timeline_from_progress_deterministic():
    progress = ProgressBuilder().build(
        _profile(), _program(), match_result=_match_result()
    )
    t1 = AcademicTimeline.from_progress(progress)
    t2 = AcademicTimeline.from_progress(progress)
    assert t1.to_dict() == t2.to_dict()
    assert t1.state_hash == t2.state_hash
    assert t1.remaining_courses == progress.missing_courses
    assert t1.remaining_credits == progress.remaining

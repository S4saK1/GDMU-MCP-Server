"""Tests: Stage 5.0 - StudentProfile (Epic 5.1 / ADR-0027).

Acceptance covered here:
- frozen dataclass
- deterministic hash (stable across processes)
- no PII: only student_id_hash is stored
- upgrade path from TranscriptSnapshot
"""

import json
import re
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from student.models import CourseRecord, TranscriptSnapshot
from student.profile import StudentProfile, StudentStatus, hash_student_id

HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _profile(**overrides):
    values = {
        "student_id_hash": hash_student_id("S2023001"),
        "major": "nursing",
        "grade": "2023",
        "completed_courses": (),
        "credits_earned": 0.0,
        "current_status": StudentStatus.ACTIVE,
    }
    values.update(overrides)
    return StudentProfile(**values)


def test_profile_is_frozen():
    profile = _profile()
    with pytest.raises(FrozenInstanceError):
        profile.major = "clinical"


def test_student_hash_is_deterministic_and_not_raw_id():
    h1 = hash_student_id("S2023001")
    h2 = hash_student_id("S2023001")
    assert h1 == h2
    assert HEX64.match(h1)
    assert h1 != "S2023001"


def test_profile_rejects_raw_student_id():
    with pytest.raises(ValueError):
        StudentProfile(
            student_id_hash="S2023001",
            major="nursing",
            grade="2023",
            completed_courses=(),
            credits_earned=0.0,
            current_status=StudentStatus.ACTIVE,
        )


def test_profile_digest_deterministic_and_order_independent():
    a = _profile(
        completed_courses=(
            CourseRecord("A", credits=3.0),
            CourseRecord("B", credits=2.0),
        )
    )
    b = _profile(
        completed_courses=(
            CourseRecord("B", credits=2.0),
            CourseRecord("A", credits=3.0),
        )
    )
    assert a.digest() == b.digest()
    assert hash(a) == hash(b)


def test_profile_digest_stable_across_processes():
    pkg_dir = str(Path(__file__).resolve().parents[1])
    code = (
        f"import sys; sys.path.insert(0, r'{pkg_dir}'); "
        "from student.profile import StudentProfile, StudentStatus, hash_student_id; "
        "p = StudentProfile(student_id_hash=hash_student_id('S2023001'), major='nursing', "
        "grade='2023', completed_courses=(), credits_earned=0.0, "
        "current_status=StudentStatus.ACTIVE); "
        "print(p.digest())"
    )
    out1 = subprocess.check_output([sys.executable, "-c", code], text=True).strip()
    out2 = subprocess.check_output([sys.executable, "-c", code], text=True).strip()
    assert out1 == out2
    assert out1 == _profile().digest()


def test_profile_from_transcript_upgrade_no_pii():
    transcript = TranscriptSnapshot(
        student_id="S2023001",
        courses=[CourseRecord("math", credits=4.0, grade=85.0)],
    )
    profile = StudentProfile.from_transcript(
        "S2023001", transcript, major="nursing", grade="2023"
    )
    assert profile.student_id_hash == hash_student_id("S2023001")
    assert profile.credits_earned == 4.0
    assert len(profile.completed_courses) == 1
    serialized = json.dumps(profile.to_dict(), ensure_ascii=False)
    assert "S2023001" not in serialized


def test_profile_auto_computes_credits_from_passed_courses():
    courses = (
        CourseRecord("A", credits=3.0, is_passed=True),
        CourseRecord("B", credits=2.0, is_passed=False),
    )
    profile = _profile(completed_courses=courses)
    assert profile.credits_earned == 3.0


def test_profile_to_dict_json_serializable():
    profile = _profile(credits_earned=12.5)
    payload = profile.to_dict()
    json.dumps(payload, ensure_ascii=False)
    assert payload["student_id_hash"] == profile.student_id_hash
    assert payload["current_status"] == "ACTIVE"

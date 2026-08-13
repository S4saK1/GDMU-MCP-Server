# ruff: noqa: S101  （pytest 断言；占位键名非真实凭据）
"""测试：AcademicSnapshotDiff（Commit 38 Step 6/7，section E/F）。

E. Diff Model（≥10）：纯数据差异 / 学分 / 状态 / 专业 / snapshot_changed /
   diff_hash 确定性 / before/after 缺失 / 跨学生拒绝。
F. Course Diff（≥10）：stable key（course_id → course_name → #position）/
   added / removed / changed（grade/credits/status/semester/name/id）/
   顺序确定性 / 非位置比较。
"""

from __future__ import annotations

import pytest

from academic_copilot.snapshot_history.diff import (
    CHANGED_FIELDS,
    compute_snapshot_diff,
    course_stable_key,
)
from academic_copilot.snapshot_history.errors import InvalidSnapshotRecordError
from academic_copilot.student_source.model import (
    SourceCourseRecord,
    StudentDataSnapshot,
)

_COMPLETE_HASH = "0b15863394cc9d1a"
_DEMO_HASH = "e3b8bdfe1d68a13a"


# ═══ 测试辅助 ─────────────────────────────────────────────


def _course(
    course_id="ENG001",
    name="英语",
    credits=2.0,
    grade=80.0,
    semester="1",
    status="PASSED",
) -> SourceCourseRecord:
    return SourceCourseRecord(
        course_id=course_id,
        course_name=name,
        credits=credits,
        grade=grade,
        semester=semester,
        status=status,
    )


def _snapshot(
    student_hash=_COMPLETE_HASH,
    major="英语",
    courses=None,
    credits=None,
    status="ACTIVE",
) -> StudentDataSnapshot:
    return StudentDataSnapshot(
        student_hash=student_hash,
        major=major,
        completed_courses=tuple(courses) if courses is not None else (_course(),),
        credits_earned=credits if credits is not None else 2.0,
        current_status=status,
    )


# ═══ E. Diff Model（16）══════════════════════════════════


def test_identical_snapshots_empty_diff():
    a = _snapshot()
    b = _snapshot()
    diff = compute_snapshot_diff(a, b)
    assert diff.added_courses == ()
    assert diff.removed_courses == ()
    assert diff.changed_courses == ()
    assert diff.snapshot_changed is False
    assert diff.credit_delta == 0.0


def test_added_course():
    before = _snapshot(courses=(_course("ENG001"),))
    after = _snapshot(
        courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)), credits=6.0
    )
    diff = compute_snapshot_diff(before, after)
    assert [c["course_id"] for c in diff.added_courses] == ["ENG002"]
    assert diff.removed_courses == ()
    assert diff.credit_delta == 4.0


def test_removed_course():
    before = _snapshot(
        courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)), credits=6.0
    )
    after = _snapshot(courses=(_course("ENG001"),), credits=2.0)
    diff = compute_snapshot_diff(before, after)
    assert [c["course_id"] for c in diff.removed_courses] == ["ENG002"]
    assert diff.added_courses == ()
    assert diff.credit_delta == -4.0


def test_changed_grade():
    before = _snapshot(courses=(_course("ENG001", grade=80.0),))
    after = _snapshot(courses=(_course("ENG001", grade=90.0),))
    diff = compute_snapshot_diff(before, after)
    assert len(diff.changed_courses) == 1
    assert diff.changed_courses[0]["changes"] == ["grade"]


def test_changed_credits():
    before = _snapshot(courses=(_course("ENG001", credits=2.0),), credits=2.0)
    after = _snapshot(courses=(_course("ENG001", credits=3.0),), credits=3.0)
    diff = compute_snapshot_diff(before, after)
    assert diff.changed_courses[0]["changes"] == ["credits"]
    assert diff.credit_delta == 1.0


def test_changed_course_status():
    before = _snapshot(courses=(_course("ENG001", status="PASSED"),))
    after = _snapshot(courses=(_course("ENG001", status="FAILED"),), credits=0.0)
    diff = compute_snapshot_diff(before, after)
    assert diff.changed_courses[0]["changes"] == ["status"]


def test_changed_semester():
    before = _snapshot(courses=(_course("ENG001", semester="1"),))
    after = _snapshot(courses=(_course("ENG001", semester="2"),))
    diff = compute_snapshot_diff(before, after)
    assert diff.changed_courses[0]["changes"] == ["semester"]


def test_major_change():
    before = _snapshot(major="英语")
    after = _snapshot(major="临床医学")
    diff = compute_snapshot_diff(before, after)
    assert diff.major_before == "英语"
    assert diff.major_after == "临床医学"
    assert diff.snapshot_changed is True


def test_current_status_change():
    before = _snapshot(status="ACTIVE")
    after = _snapshot(status="AT_RISK")
    diff = compute_snapshot_diff(before, after)
    assert diff.status_before == "ACTIVE"
    assert diff.status_after == "AT_RISK"


def test_before_none_all_added():
    after = _snapshot(courses=(_course("ENG001"), _course("ENG002", "高数", 4.0)), credits=6.0)
    diff = compute_snapshot_diff(None, after)
    assert len(diff.added_courses) == 2
    assert diff.removed_courses == ()
    assert diff.before_digest == ""
    assert diff.credits_before == 0.0
    assert diff.credit_delta == 6.0
    assert diff.snapshot_changed is True


def test_after_none_all_removed():
    before = _snapshot(courses=(_course("ENG001"),))
    diff = compute_snapshot_diff(before, None)
    assert len(diff.removed_courses) == 1
    assert diff.added_courses == ()
    assert diff.after_digest == ""
    assert diff.credits_after == 0.0


def test_both_none_rejected():
    with pytest.raises(InvalidSnapshotRecordError):
        compute_snapshot_diff(None, None)


def test_cross_student_rejected():
    before = _snapshot(_COMPLETE_HASH)
    after = _snapshot(_DEMO_HASH)
    with pytest.raises(InvalidSnapshotRecordError):
        compute_snapshot_diff(before, after)


def test_diff_hash_deterministic():
    before = _snapshot(courses=(_course("ENG001", grade=80.0),))
    after = _snapshot(
        courses=(_course("ENG001", grade=90.0), _course("ENG002", "高数", 4.0)),
        credits=6.0,
    )
    d1 = compute_snapshot_diff(before, after)
    d2 = compute_snapshot_diff(before, after)
    assert d1.diff_hash == d2.diff_hash
    assert len(d1.diff_hash) == 64


def test_diff_hash_changes_with_content():
    base = _snapshot(courses=(_course("ENG001", grade=80.0),))
    after1 = _snapshot(courses=(_course("ENG001", grade=90.0),))
    after2 = _snapshot(courses=(_course("ENG001", grade=70.0),))
    assert compute_snapshot_diff(base, after1).diff_hash != compute_snapshot_diff(
        base, after2
    ).diff_hash


def test_to_dict_shape():
    diff = compute_snapshot_diff(_snapshot(), _snapshot(major="临床医学"))
    d = diff.to_dict()
    assert set(d) == {
        "student_hash", "before_digest", "after_digest",
        "before_snapshot", "after_snapshot",
        "added_courses", "removed_courses", "changed_courses",
        "credits_before", "credits_after", "credit_delta",
        "status_before", "status_after",
        "major_before", "major_after",
        "snapshot_changed", "diff_hash",
    }
    assert d["student_hash"] == _COMPLETE_HASH
    assert len(d["before_digest"]) == 64
    assert len(d["after_digest"]) == 64


def test_before_after_digests_recorded():
    before = _snapshot()
    after = _snapshot(major="临床医学")
    diff = compute_snapshot_diff(before, after)
    assert diff.before_digest == before.digest()
    assert diff.after_digest == after.digest()


def test_diff_frozen():
    diff = compute_snapshot_diff(_snapshot(), _snapshot())
    from dataclasses import FrozenInstanceError

    with pytest.raises(FrozenInstanceError):
        diff.student_hash = "x"  # type: ignore[misc]


# ═══ F. Course Diff（14）═════════════════════════════════


def test_stable_key_prefers_course_id():
    course = _course("ENG001", "英语", 2.0, 80.0)
    assert course_stable_key(course, 0) == "ENG001"


def test_stable_key_fallback_course_name():
    course = SourceCourseRecord(course_id="", course_name="英语", credits=2.0)
    assert course_stable_key(course, 0) == "英语"


def test_stable_key_position_last_resort():
    course = SourceCourseRecord(course_id="", course_name="", credits=2.0)
    assert course_stable_key(course, 0) == "#0"
    assert course_stable_key(course, 3) == "#3"


def test_stable_key_name_used_when_id_empty_in_diff():
    before = _snapshot(
        courses=(SourceCourseRecord(course_id="", course_name="英语", credits=2.0),)
    )
    after = _snapshot(
        courses=(
            SourceCourseRecord(course_id="", course_name="英语", credits=3.0),
        ),
        credits=3.0,
    )
    diff = compute_snapshot_diff(before, after)
    # 同 name → 视为同一门课（changed），而不是 added+removed
    assert diff.added_courses == ()
    assert diff.removed_courses == ()
    assert diff.changed_courses[0]["changes"] == ["credits"]


def test_changed_entry_shape():
    before = _snapshot(courses=(_course("ENG001", grade=80.0),))
    after = _snapshot(courses=(_course("ENG001", grade=90.0),))
    entry = compute_snapshot_diff(before, after).changed_courses[0]
    assert set(entry) == {"course_key", "before", "after", "changes"}
    assert entry["course_key"] == "ENG001"
    assert entry["before"]["grade"] == 80.0
    assert entry["after"]["grade"] == 90.0


def test_multiple_changed_fields():
    before = _snapshot(courses=(_course("ENG001", name="英语", credits=2.0, grade=80.0),), credits=2.0)
    after = _snapshot(courses=(_course("ENG001", name="大学英语", credits=3.0, grade=90.0),), credits=3.0)
    diff = compute_snapshot_diff(before, after)
    assert diff.changed_courses[0]["changes"] == ["course_name", "credits", "grade"]


def test_changed_fields_subset_of_contract():
    assert set(CHANGED_FIELDS) == {
        "course_id", "course_name", "credits", "grade", "semester", "status",
    }


def test_added_removed_preserve_source_order():
    before = _snapshot(
        courses=(_course("ENG001"), _course("ENG002", "高数"), _course("ENG003", "线代"))
    )
    after = _snapshot(
        courses=(_course("ENG002", "高数"), _course("ENG004", "物理"))
    )
    diff = compute_snapshot_diff(before, after)
    assert [c["course_id"] for c in diff.removed_courses] == ["ENG001", "ENG003"]
    assert [c["course_id"] for c in diff.added_courses] == ["ENG004"]


def test_changed_courses_deterministic_order():
    before = _snapshot(courses=(_course("ENG001", grade=1.0), _course("ENG002", grade=2.0)))
    after = _snapshot(courses=(_course("ENG001", grade=9.0), _course("ENG002", grade=9.0)))
    d1 = compute_snapshot_diff(before, after)
    d2 = compute_snapshot_diff(before, after)
    assert [c["course_key"] for c in d1.changed_courses] == [
        c["course_key"] for c in d2.changed_courses
    ]
    assert [c["changes"] for c in d1.changed_courses] == [
        c["changes"] for c in d2.changed_courses
    ]


def test_credits_float_normalization():
    before = _snapshot(courses=(_course("ENG001", credits=2.0),), credits=2.0)
    after = _snapshot(courses=(_course("ENG001", credits=2.00),), credits=2.0)
    diff = compute_snapshot_diff(before, after)
    assert diff.changed_courses == ()
    assert diff.credit_delta == 0.0


def test_grade_none_vs_value_is_change():
    before = _snapshot(courses=(_course("ENG001", grade=None),))
    after = _snapshot(courses=(_course("ENG001", grade=85.0),))
    diff = compute_snapshot_diff(before, after)
    assert diff.changed_courses[0]["changes"] == ["grade"]


def test_course_id_appears_after_name_match():
    """name 相同但 course_id 从空变有 → changed（course_id 字段）。"""
    before = _snapshot(
        courses=(
            SourceCourseRecord(
                course_id="", course_name="英语", credits=2.0,
                grade=80.0, semester="1", status="PASSED",
            ),
        )
    )
    after = _snapshot(courses=(_course("ENG001", "英语", 2.0),))
    diff = compute_snapshot_diff(before, after)
    assert diff.added_courses == ()
    assert diff.removed_courses == ()
    assert diff.changed_courses[0]["changes"] == ["course_id"]


def test_reorder_is_not_a_change():
    """同一课程集合不同顺序 → 无差异（stable key，不比较 list position）。"""
    before = _snapshot(courses=(_course("ENG001"), _course("ENG002", "高数")))
    after = _snapshot(courses=(_course("ENG002", "高数"), _course("ENG001")))
    diff = compute_snapshot_diff(before, after)
    assert diff.added_courses == ()
    assert diff.removed_courses == ()
    assert diff.changed_courses == ()

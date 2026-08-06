"""Tests: Epic 5.4 - Candidate action generator (ADR-0029)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit.models import AuditSnapshot, CoverageItem, CoverageReport
from planner.actions import AddCourseAction, RetakeCourseAction, ScheduleAction
from planner.evaluator import generate_candidate_actions
from student.profile import hash_student_id


def _snapshot(items):
    return AuditSnapshot(
        snapshot_id="s" * 16,
        context_hash="c" * 16,
        program_id="prog-001",
        student_id=hash_student_id("S2023001"),
        coverage=CoverageReport(items=items),
    )


def _item(name, gap=5.0, status="MISSING"):
    return CoverageItem(name=name, required=10.0, actual=10.0 - gap, status=status, gap=gap)


def test_internship_item_yields_schedule_action():
    actions = generate_candidate_actions(
        _snapshot([_item("实习")]), _snapshot([_item("实习")]).coverage
    )
    assert len(actions) == 1
    assert isinstance(actions[0], ScheduleAction)
    assert actions[0].course == "毕业实习"
    assert actions[0].credits == 5.0


def test_thesis_item_yields_add_thesis_action():
    actions = generate_candidate_actions(
        _snapshot([_item("毕业论文")]), _snapshot([_item("毕业论文")]).coverage
    )
    assert len(actions) == 1
    assert isinstance(actions[0], AddCourseAction)
    assert actions[0].course == "毕业论文（设计）"


def test_module_item_with_mapping_yields_mapped_course():
    actions = generate_candidate_actions(
        _snapshot([_item("公共卫生")]),
        _snapshot([_item("公共卫生")]).coverage,
        missing_by_module={"公共卫生": ["医学统计学"]},
    )
    assert len(actions) == 1
    assert actions[0].course == "医学统计学"
    assert isinstance(actions[0], AddCourseAction)


def test_credit_item_yields_first_missing_course():
    actions = generate_candidate_actions(
        _snapshot([_item("总学分≥185")]),
        _snapshot([_item("总学分≥185")]).coverage,
        missing_courses=("大学英语Ⅰ", "医学统计学"),
    )
    assert len(actions) == 1
    assert actions[0].course == "大学英语Ⅰ"
    assert actions[0].credits == 5.0


def test_credit_item_uses_default_course_when_no_missing():
    actions = generate_candidate_actions(
        _snapshot([_item("总学分≥185")]),
        _snapshot([_item("总学分≥185")]).coverage,
        default_credit_course="补修课程",
    )
    assert len(actions) == 1
    assert actions[0].course == "补修课程"


def test_credit_item_without_any_course_yields_nothing():
    actions = generate_candidate_actions(
        _snapshot([_item("总学分≥185")]),
        _snapshot([_item("总学分≥185")]).coverage,
    )
    assert actions == ()


def test_failed_courses_yield_retake_actions():
    actions = generate_candidate_actions(
        _snapshot([]),
        _snapshot([]).coverage,
        failed_courses=(("内科护理学", 5.0), ("生理学(Ⅰ)", 4.0)),
    )
    assert len(actions) == 2
    assert all(isinstance(a, RetakeCourseAction) for a in actions)
    assert [a.course for a in actions] == ["内科护理学", "生理学(Ⅰ)"]


def test_passed_items_ignored():
    actions = generate_candidate_actions(
        _snapshot([_item("实习", gap=0.0, status="MET")]),
        _snapshot([_item("实习", gap=0.0, status="MET")]).coverage,
    )
    assert actions == ()


def test_deduplication():
    snapshot = _snapshot([_item("总学分≥185"), _item("总学分≥185")])
    actions = generate_candidate_actions(
        snapshot,
        snapshot.coverage,
        missing_courses=("医学统计学",),
    )
    assert len(actions) == 1


def test_deterministic_order():
    snapshot = _snapshot([_item("毕业论文"), _item("实习"), _item("总学分≥185")])
    actions = generate_candidate_actions(
        snapshot,
        snapshot.coverage,
        missing_courses=("医学统计学",),
    )
    kinds = [a.kind for a in actions]
    assert kinds == sorted(kinds)

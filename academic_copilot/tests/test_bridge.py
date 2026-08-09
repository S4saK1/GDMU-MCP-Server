"""测试：Data Bridge 转换层（Commit 1）。

覆盖：单课程转换、成绩判定、去重、多学期循环抓取、StudentProfile 组装。
不依赖 gdmu_agent 真实安装（工具以 stub 注入）。
"""

import pytest

from academic_copilot.bridge import (
    CjDataSource,
    GrxxDataSource,
    build_semester_list,
    build_student_profile,
    dedupe_courses,
    fetch_transcript,
    _convert_items,
)


class FakeCjTool:
    """CjTool stub：记录调用，按 (xnm, xqm) 返回固定 items。"""

    def __init__(self, responses: dict | None = None):
        self.responses = responses or {}
        self.calls: list[tuple[int | None, int | None]] = []

    def execute(self, session=None, **kwargs):
        xnm, xqm = kwargs.get("xnm"), kwargs.get("xqm")
        self.calls.append((xnm, xqm))
        items = self.responses.get((xnm, xqm), self.responses.get("*", []))
        return {"ok": True, "data": {"items": items}}


class FakeGrxxTool:
    """GrxxTool stub：返回固定学籍信息。"""

    def __init__(self, data: dict):
        self._data = data

    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": self._data}


# ── 单课程转换 ──────────────────────────────────────────────


def test_convert_items_numeric():
    raw = {"kcmc": "高等数学A", "xf": 4, "cj": 85, "xq": "2024-2025-1"}
    course = _convert_items(raw)
    assert course.grade == 85
    assert course.is_passed is True
    assert course.course_name == "高等数学A"
    assert course.credits == 4.0
    assert course.semester == "2024-2025-1"
    assert course.source == "gdmu"


def test_convert_items_failed():
    raw = {"kcmc": "大学物理B", "xf": 3, "cj": 55, "xq": "2024-2025-1"}
    course = _convert_items(raw)
    assert course.grade == 55
    assert course.is_passed is False


@pytest.mark.parametrize("level", ["优秀", "良好", "中等", "及格", "合格"])
def test_convert_items_level(level):
    raw = {"kcmc": "体育I", "xf": 1, "cj": level, "xq": "2024-2025-1"}
    course = _convert_items(raw)
    assert course.grade is None
    assert course.grade_level == level
    assert course.is_passed is True


def test_convert_items_unknown_level_fails():
    raw = {"kcmc": "未知课", "xf": 1, "cj": "待定等级", "xq": "2024-2025-1"}
    course = _convert_items(raw)
    assert course.is_passed is False
    assert course.grade_level == "待定等级"


def test_convert_items_missing_score_fails():
    raw = {"kcmc": "缺成绩课", "xf": 2, "xq": "2024-2025-1"}
    course = _convert_items(raw)
    assert course.grade is None
    assert course.is_passed is False


# ── 去重 ────────────────────────────────────────────────────


def test_duplicate_course_keep_highest():
    low = _convert_items({"kcmc": "高等数学A", "xf": 4, "cj": 60, "xq": "2024-2025-1"})
    high = _convert_items({"kcmc": "高等数学A", "xf": 4, "cj": 85, "xq": "2024-2025-1"})
    result = dedupe_courses([low, high])
    assert len(result) == 1
    assert result[0].grade == 85


def test_dedupe_keeps_different_courses():
    a = _convert_items({"kcmc": "高等数学A", "xf": 4, "cj": 85, "xq": "2024-2025-1"})
    b = _convert_items({"kcmc": "大学英语I", "xf": 3, "cj": 78, "xq": "2024-2025-1"})
    assert len(dedupe_courses([a, b])) == 2


# ── 学期列表生成 ────────────────────────────────────────────


def test_build_semester_list():
    assert build_semester_list("2023", current_year=2024) == [
        (2023, 3),
        (2023, 12),
        (2024, 3),
        (2024, 12),
    ]


# ── 多学期循环抓取 ──────────────────────────────────────────


def test_multi_semester_loop():
    tool = FakeCjTool(
        responses={
            (2023, 3): [
                {"kcmc": "高等数学A", "xf": 4, "cj": 85, "xq": "2023-2024-1"}
            ],
            (2023, 12): [],  # 空结果学期应被跳过
            (2024, 3): [
                {"kcmc": "大学英语I", "xf": 3, "cj": 78, "xq": "2024-2025-1"}
            ],
        }
    )
    source = CjDataSource(tool=tool)
    courses = fetch_transcript(
        session=None, grade_year="2023", source=source, current_year=2024
    )
    # 每个学期都被调用一次
    assert tool.calls == [
        (2023, 3),
        (2023, 12),
        (2024, 3),
        (2024, 12),
    ]
    # 空结果跳过，只合并非空学期
    assert len(courses) == 2
    assert {c["kcmc"] for c in courses} == {"高等数学A", "大学英语I"}


# ── GrxxDataSource ──────────────────────────────────────────


def test_grxx_data_source_fetch():
    grxx = {"xh": "2023010001", "xm": "张三", "zymc": "临床医学", "nj": "2023"}
    source = GrxxDataSource(tool=FakeGrxxTool(grxx))
    assert source.fetch(session=None) == grxx


# ── StudentProfile 组装 ─────────────────────────────────────


def test_build_student_profile_from_grxx():
    courses = [
        {"kcmc": "高等数学A", "xf": 4, "cj": 85, "xq": "2024-2025-1"},
        {"kcmc": "大学物理B", "xf": 3, "cj": 55, "xq": "2024-2025-1"},
        {"kcmc": "高等数学A", "xf": 4, "cj": 60, "xq": "2024-2025-1"},  # 去重：保留 85
    ]
    grxx = {"xh": "2023010001", "xm": "张三", "zymc": "临床医学", "nj": "2023"}
    profile = build_student_profile(courses, grxx)
    assert profile.major == "临床医学"
    assert profile.grade == "2023"
    assert len(profile.completed_courses) == 2  # 去重后 2 门
    assert profile.credits_earned == 4.0  # 只有通过的 85 分课计学分
    # 学号被哈希，不保留明文
    assert profile.student_id_hash != "2023010001"
    assert len(profile.student_id_hash) == 64

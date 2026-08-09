"""测试：数据质量检查器 + Kernel 验证闸门（Commit 5 Task 3/4）。

- validate_profile 四项检查（course>0 / credits>=0 / major / grade）
- kernel 在数据进入 ADE 前抛 ProfileValidationError
- MCP 层转换为统一错误契约 {ok:false, error:{code:"INVALID_PROFILE", detail}}
"""

import pytest

from academic_copilot.bridge import CjDataSource, GrxxDataSource, _convert_items
from academic_copilot.kernel import CopilotKernel
from academic_copilot.mcp import AcademicToolHandler
from academic_copilot.state import StateRepository
from academic_copilot.validation import (
    ProfileValidationError,
    validate_profile,
)

from student.models import CourseRecord  # noqa: E402
from student.profile import StudentProfile, hash_student_id  # noqa: E402


def _profile(major="护理学", grade="2023", courses=None, credits=0.0) -> StudentProfile:
    return StudentProfile(
        student_id_hash=hash_student_id("S2023001"),
        major=major,
        grade=grade,
        completed_courses=tuple(courses or []),
        credits_earned=credits,
    )


class EmptyCjTool:
    """空成绩：任何学期都无课程。"""

    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {"items": []}}


class GrxxToolWithInfo:
    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {"xh": "2023010001", "zymc": "护理学", "nj": "2023"}}


class GrxxToolNoMajor:
    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {"xh": "2023010001", "zymc": "", "nj": "2023"}}


# ── validate_profile ────────────────────────────────────────


def test_validate_valid_profile():
    course = CourseRecord(course_name="高等数学A", credits=4.0, grade=85.0, is_passed=True)
    report = validate_profile(_profile(courses=[course], credits=4.0))
    assert report.ok is True
    assert report.errors == ()


def test_validate_empty_courses():
    report = validate_profile(_profile(courses=[]))
    assert report.ok is False
    assert any("课程" in e for e in report.errors)


def test_validate_missing_major():
    course = CourseRecord(course_name="A", credits=2.0, grade=80.0, is_passed=True)
    report = validate_profile(_profile(major="", courses=[course], credits=2.0))
    assert report.ok is False
    assert any("major" in e for e in report.errors)


def test_validate_missing_grade():
    course = CourseRecord(course_name="A", credits=2.0, grade=80.0, is_passed=True)
    report = validate_profile(_profile(grade="", courses=[course], credits=2.0))
    assert report.ok is False
    assert any("grade" in e for e in report.errors)


def test_validate_negative_credits():
    course = CourseRecord(course_name="A", credits=-1.0, grade=80.0, is_passed=True)
    report = validate_profile(_profile(courses=[course], credits=-1.0))
    assert report.ok is False
    assert any("负学分" in e for e in report.errors)


# ── Kernel 闸门：验证早于 ADE 触发（无需知识库）────────────


@pytest.fixture
def bare_kernel(tmp_path):
    """直接构造 Kernel（application=None）：验证失败路径不会触达 ADE。"""

    def _make(grxx_tool):
        return CopilotKernel(
            application=None,
            state_repo=StateRepository(str(tmp_path / "state.sqlite")),
            cj_source=CjDataSource(tool=EmptyCjTool()),
            grxx_source=GrxxDataSource(tool=grxx_tool),
        )

    return _make


def test_kernel_raises_on_empty_transcript(bare_kernel):
    kernel = bare_kernel(GrxxToolWithInfo())
    with pytest.raises(ProfileValidationError) as exc:
        kernel.get_status(hash_student_id("2023010001"), refresh=True)
    assert exc.value.code == "INVALID_PROFILE"
    assert "课程" in exc.value.detail


def test_kernel_raises_on_missing_major(bare_kernel):
    kernel = bare_kernel(GrxxToolNoMajor())
    with pytest.raises(ProfileValidationError) as exc:
        kernel.get_status(hash_student_id("2023010001"), refresh=True)
    assert "major" in exc.value.detail


def test_mcp_structured_error_contract(bare_kernel):
    kernel = bare_kernel(GrxxToolWithInfo())
    handler = AcademicToolHandler(kernel)
    result = handler.call(
        "academic.get_status", {"student_hash": hash_student_id("2023010001")}
    )

    assert result["ok"] is False
    assert result["error"]["code"] == "INVALID_PROFILE"
    assert result["error"]["detail"]


# ── 合法数据不被误拦（回归）───────────────────────────────


def test_valid_fixture_profile_passes_validation():
    raw = {
        "kcmc": "军事理论",
        "xf": "2.5",
        "cj": "85",
        "xq": "2023-2024-1",
        "kcxzmc": "必修",
    }
    course = _convert_items(raw)
    assert course.credits == 2.5
    report = validate_profile(_profile(courses=[course], credits=2.5))
    assert report.ok is True

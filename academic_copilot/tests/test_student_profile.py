"""测试：Student Academic Profile Layer（Commit 24 Step 7）。

面向学生的**只读学业画像层**——Student Transcript + Knowledge Dataset
→ StudentAcademicProfile → AcademicInsight（复用 Commit 23 AcademicAnalyzer）。

- 确定性：同输入同输出（profile_hash / insight_hash 可复现、时间无关）；
- 只读：adapter/validator/builder 零写入，不 import ADE、不触碰任何仓库；
- 无 LLM / 无 Agent / 无自动决策；
- 暴露面：Kernel.get_student_profile / MCP academic.get_student_profile。

覆盖（=68，≥60）：A. Model（10） / B. Adapter（10） / C. GPA（10） /
D. Profile Builder（11） / E. Kernel（10） / F. MCP（10） /
G. Validator（7，PII 硬检查）。
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from academic_copilot.intelligence.analyzer import compute_gpa
from academic_copilot.knowledge_dataset.loader import DatasetLoader
from academic_copilot.student_profile.adapter import CourseRecordAdapter
from academic_copilot.student_profile.builder import ProfileBuilder
from academic_copilot.student_profile.model import (
    ProfileCourse,
    StudentAcademicProfile,
)
from academic_copilot.student_profile.validator import ProfileValidator

_REPO = Path(__file__).resolve().parents[2]
_PLANS = Path(__file__).resolve().parent / "fixtures" / "program"

# 英语知识包（数据集 050201@2025；total_credits=124.0，必修模块 90.0）
_PACKAGE = DatasetLoader().load_major("050201", "2025")

_ADAPTER = CourseRecordAdapter()
_BUILDER = ProfileBuilder()

_SID = "a1b2c3d4e5f60718"  # 16 位 fixture 风格哈希
_SID64 = "b" * 64


# ── 鸭子类型（证明画像层不依赖 ADE）───────────────────────


@dataclass
class _Course:
    """ADE CourseRecord 鸭子类型（course_name/credits/grade/semester/is_passed）。"""

    course_name: str
    credits: float = 2.0
    grade: float | None = None
    semester: str = ""
    course_code: str = ""
    is_passed: bool = True


@dataclass
class _Profile:
    """ADE StudentProfile 鸭子类型（student_id_hash/major/grade/completed_courses）。"""

    student_id_hash: str = _SID
    major: str = "英语(050201)"
    grade: str = "2023"
    completed_courses: list = field(default_factory=list)
    credits_earned: float = 0.0


def _courses() -> list:
    """健康成绩单：必修核心通过 + 高 GPA + 无学期信息（画像层最小输入）。"""
    return [
        _Course("综合英语(I)", 4.0, 92.0, "2023-1", "ENG001"),
        _Course("英语口语", 2.0, 90.0, "2023-1", "ENG024"),
        _Course("日语(I)", 2.0, 91.0, "2023-2", "ENG012"),
    ]


def _academic_profile(**overrides) -> StudentAcademicProfile:
    """直接构造 StudentAcademicProfile（Model 区测试用）。"""
    base = {
        "student_id_hash": _SID,
        "major": "英语",
        "major_code": "050201",
        "grade": "2023",
        "academic_year": "2025",
        "completed_courses": tuple(
            ProfileCourse(course_name=c.course_name, credits=c.credits,
                          grade=c.grade, semester=c.semester,
                          course_id=c.course_code)
            for c in _courses()
        ),
        "credits_completed": 8.0,
        "credits_required": 124.0,
        "gpa": 4.0,
        "gpa_level": "excellent",
        "graduation_progress": None,
        "risk_level": "LOW",
        "created_at": "",
        "profile_hash": "",
    }
    base.update(overrides)
    return StudentAcademicProfile(**base)


# ═══ A. Model（10）═══════════════════════════════════════


def test_model_immutable():
    """frozen：不可变（属性赋值被拒绝）。"""
    profile = _academic_profile()
    with pytest.raises(AttributeError):
        profile.major = "护理学"  # type: ignore[misc]


def test_model_rejects_raw_student_id():
    """student_id_hash 必须为确定性 hex——明文学号被拒绝。"""
    with pytest.raises(ValueError):
        StudentAcademicProfile(
            student_id_hash="2023010001", major="英语", major_code="050201"
        )


def test_model_accepts_16_and_64_hex():
    """16 位 fixture 哈希与 64 位 SHA-256 均接受。"""
    StudentAcademicProfile(student_id_hash=_SID, major="英语", major_code="050201")
    StudentAcademicProfile(student_id_hash=_SID64, major="英语", major_code="050201")


def test_model_profile_hash_deterministic():
    """同输入任意时刻 → 同 profile_hash。"""
    a = _academic_profile()
    b = _academic_profile()
    assert a.profile_hash == b.profile_hash


def test_model_profile_hash_64_hex():
    """profile_hash = 64 hex（SHA-256 全量）。"""
    profile = _academic_profile()
    assert len(profile.profile_hash) == 64
    int(profile.profile_hash, 16)


def test_model_profile_hash_excludes_created_at():
    """created_at 不参与哈希（时间无关）。"""
    a = _academic_profile(created_at="2026-01-01T00:00:00+00:00")
    b = _academic_profile(created_at="2026-06-01T12:00:00+00:00")
    assert a.created_at != b.created_at
    assert a.profile_hash == b.profile_hash


def test_model_profile_hash_sensitive_to_gpa():
    """业务字段变化 → 哈希变化（gpa 参与哈希）。"""
    a = _academic_profile(gpa=4.0, gpa_level="excellent")
    b = _academic_profile(gpa=3.0, gpa_level="good")
    assert a.profile_hash != b.profile_hash


def test_model_to_dict_contract():
    """to_dict 含规格全部字段，且不含敏感键。"""
    data = _academic_profile().to_dict()
    assert set(data) == {
        "student_id_hash", "major", "major_code", "grade", "academic_year",
        "completed_courses", "credits_completed", "credits_required",
        "gpa", "gpa_level", "graduation_progress", "risk_level",
        "created_at", "profile_hash",
    }
    assert "name" not in data and "student_id" not in data  # 无敏感信息


def test_model_json_roundtrip():
    """to_dict → from_dict 字段一致（含 profile_hash 保留）。"""
    profile = _academic_profile()
    restored = StudentAcademicProfile.from_dict(profile.to_dict())
    assert restored == profile
    assert restored.profile_hash == profile.profile_hash


def test_model_credits_derived():
    """credits_completed 缺省由 PASSED 课程推导；graduation_progress 比例推导。"""
    profile = _academic_profile(
        completed_courses=(
            ProfileCourse(course_name="A", credits=3.0, grade=80.0, is_passed=True),
            ProfileCourse(course_name="B", credits=2.0, grade=50.0, is_passed=False),
            ProfileCourse(course_name="C", credits=1.0, grade=None, is_passed=True),
        ),
        credits_completed=0.0,
        credits_required=6.0,
        graduation_progress=None,
    )
    assert profile.credits_completed == 4.0  # 3.0 + 1.0（未通过不计）
    assert profile.graduation_progress == pytest.approx(4.0 / 6.0, abs=1e-4)


# ═══ B. Adapter（10）═════════════════════════════════════


def test_adapter_convert_maps_fields():
    """CourseRecord → ProfileCourse：五字段映射（course_code → course_id）。"""
    converted = _ADAPTER.convert(_courses())
    first = converted[0]
    assert isinstance(first, ProfileCourse)
    assert first.course_name == "综合英语(I)"
    assert first.course_id == "ENG001"
    assert first.credits == 4.0
    assert first.grade == 92.0
    assert first.semester == "2023-1"
    assert first.is_passed is True


def test_adapter_convert_keeps_none_grade():
    """无成绩课程 → grade=None（不伪造数字）。"""
    course = _Course("未出成绩课程", 2.0, None)
    converted = _ADAPTER.from_course_record(course)
    assert converted.grade is None


def test_adapter_convert_semester_string():
    """semester 统一为字符串（GPA 趋势分析可排序）。"""
    converted = _ADAPTER.convert([_Course("A", 1.0, 80.0, "2023-1")])
    assert converted[0].semester == "2023-1"
    assert isinstance(converted[0].semester, str)


def test_adapter_credits_completed_passed_only():
    """credits_completed = PASSED 课程学分之和。"""
    courses = [
        _Course("A", 3.0, 85.0, is_passed=True),
        _Course("B", 2.0, 55.0, is_passed=False),
        _Course("C", 1.5, 90.0, is_passed=True),
    ]
    assert _ADAPTER.credits_completed(courses) == 4.5


def test_adapter_credits_completed_excludes_failed():
    """未通过课程学分不计入。"""
    courses = [_Course("A", 2.0, 48.0, is_passed=False)]
    assert _ADAPTER.credits_completed(courses) == 0.0


def test_adapter_gpa_matches_intelligence():
    """adapter.gpa == intelligence.compute_gpa（复用同一规则）。"""
    profile = _Profile(completed_courses=_courses())
    assert _ADAPTER.gpa(_courses()) == compute_gpa(profile)


def test_adapter_gpa_none_without_numeric_grades():
    """无数值成绩 → None（不伪造数字）。"""
    courses = [_Course("A", 2.0, None, is_passed=True)]
    assert _ADAPTER.gpa(courses) is None


def test_adapter_build_full_profile():
    """build → StudentAcademicProfile（画像字段齐全）。"""
    profile = _ADAPTER.build(
        _courses(),
        student_id_hash=_SID,
        major="英语",
        major_code="050201",
        grade="2023",
        academic_year="2025",
        credits_required=124.0,
    )
    assert profile.student_id_hash == _SID
    assert profile.major == "英语" and profile.major_code == "050201"
    assert profile.credits_completed == 8.0
    assert profile.credits_required == 124.0
    assert profile.gpa == 4.0  # 92/90/91 → 4.0/4.0/4.0
    assert profile.gpa_level == "excellent"
    assert len(profile.completed_courses) == 3


def test_adapter_build_credits_required():
    """credits_required 透传（知识数据集 total_credits）。"""
    profile = _ADAPTER.build(
        _courses(), student_id_hash=_SID, major="英语",
        major_code="050201", credits_required=124.0,
    )
    assert profile.credits_required == 124.0
    assert profile.graduation_progress == pytest.approx(8.0 / 124.0, abs=1e-4)


def test_adapter_build_deterministic():
    """同输入两次 build → 同 profile_hash；转换保持输入顺序。"""
    a = _ADAPTER.build(_courses(), student_id_hash=_SID, major="英语",
                       major_code="050201", credits_required=124.0)
    b = _ADAPTER.build(list(_courses()), student_id_hash=_SID, major="英语",
                       major_code="050201", credits_required=124.0)
    assert a.profile_hash == b.profile_hash
    assert [c.course_name for c in a.completed_courses] == [
        c.course_name for c in _courses()
    ]


# ═══ C. GPA（10）═════════════════════════════════════════


def test_gpa_scale_90_plus():
    """>=90 → 4.0。"""
    assert _ADAPTER.gpa([_Course("A", 2.0, 90.0)]) == 4.0
    assert _ADAPTER.gpa([_Course("A", 2.0, 100.0)]) == 4.0


def test_gpa_scale_85_89():
    """85-89 → 3.7。"""
    assert _ADAPTER.gpa([_Course("A", 2.0, 85.0)]) == 3.7
    assert _ADAPTER.gpa([_Course("A", 2.0, 89.0)]) == 3.7


def test_gpa_scale_78_81():
    """78-81 → 3.0。"""
    assert _ADAPTER.gpa([_Course("A", 2.0, 78.0)]) == 3.0
    assert _ADAPTER.gpa([_Course("A", 2.0, 81.0)]) == 3.0


def test_gpa_scale_60_63():
    """60-63 → 1.0（及格最低档）。"""
    assert _ADAPTER.gpa([_Course("A", 2.0, 60.0)]) == 1.0
    assert _ADAPTER.gpa([_Course("A", 2.0, 63.0)]) == 1.0


def test_gpa_scale_below_60_zero():
    """<60 → 0.0（不及格课程参与加权，绩点 0）。"""
    assert _ADAPTER.gpa([_Course("A", 2.0, 59.0)]) == 0.0


def test_gpa_weighted_by_credits():
    """学分加权：4 学分 92 分（4.0）+ 2 学分 85 分（3.7）→ (16+7.4)/6 = 3.9。"""
    gpa = _ADAPTER.gpa([
        _Course("A", 4.0, 92.0),
        _Course("B", 2.0, 85.0),
    ])
    assert gpa == pytest.approx(3.9, abs=1e-4)


def test_gpa_excludes_no_grade_courses():
    """无数值成绩课程不参与加权（学分不纳入分母）。"""
    gpa = _ADAPTER.gpa([
        _Course("A", 4.0, 92.0),
        _Course("B", 10.0, None),  # 不计
    ])
    assert gpa == 4.0


def test_gpa_none_when_all_no_grade():
    """全部无数值成绩 → None。"""
    courses = [
        _Course("A", 2.0, None),
        _Course("B", 3.0, None),
    ]
    assert _ADAPTER.gpa(courses) is None


def test_gpa_level_classification():
    """gpa_level 四档（excellent/good/normal/risk）由 builder 装配。"""
    def level(grade: float) -> str:
        profile = _Profile(completed_courses=[_Course("A", 2.0, grade)])
        return _BUILDER.build(profile, _PACKAGE).gpa_level

    # 分类作用于 GPA 值（4.0 标尺）：>=3.5 excellent / >=3.0 good /
    # >=2.5 normal / else risk；90→4.0 / 80→3.0 / 76→2.7 / 55→0.0
    assert level(90.0) == "excellent"
    assert level(80.0) == "good"
    assert level(76.0) == "normal"
    assert level(55.0) == "risk"


def test_gpa_level_unknown_when_none():
    """无 GPA → unknown。"""
    profile = _Profile(completed_courses=[_Course("A", 2.0, None)])
    assert _BUILDER.build(profile, _PACKAGE).gpa_level == "unknown"


# ═══ D. Profile Builder（10）═════════════════════════════


def test_builder_credits_completed_from_transcript():
    """credits_completed 来自成绩单（PASSED 学分和）。"""
    profile = _Profile(completed_courses=_courses())
    academic = _BUILDER.build(profile, _PACKAGE)
    assert academic.credits_completed == 8.0


def test_builder_credits_required_from_package():
    """credits_required 来自知识包 total_credits。"""
    profile = _Profile(completed_courses=_courses())
    academic = _BUILDER.build(profile, _PACKAGE)
    assert academic.credits_required == 124.0
    assert academic.major == "英语"
    assert academic.major_code == "050201"


def test_builder_gpa_and_level():
    """gpa / gpa_level 由成绩单计算。"""
    profile = _Profile(completed_courses=_courses())
    academic = _BUILDER.build(profile, _PACKAGE)
    assert academic.gpa == 4.0
    assert academic.gpa_level == "excellent"


def test_builder_graduation_progress():
    """graduation_progress = credits_completed / credits_required。"""
    profile = _Profile(completed_courses=_courses())
    academic = _BUILDER.build(profile, _PACKAGE)
    assert academic.graduation_progress == pytest.approx(8.0 / 124.0, abs=1e-4)


def test_builder_analyze_returns_insight():
    """analyze → AcademicInsight（9 键，student_hash 一致）。"""
    academic = _BUILDER.build(_Profile(completed_courses=_courses()), _PACKAGE)
    insight = _BUILDER.analyze(academic, _PACKAGE)
    assert set(insight.to_dict()) == {
        "student_hash", "gpa", "gpa_class", "credit_progress",
        "graduation_status", "risks", "recommendations",
        "risk_level", "insight_hash",
    }
    assert insight.student_hash == _SID
    assert len(insight.insight_hash) == 64


def test_builder_mandatory_from_package():
    """必修要求/完成来自知识包 MANDATORY 模块（90.0 / 已匹配学分）。"""
    academic = _BUILDER.build(_Profile(completed_courses=_courses()), _PACKAGE)
    insight = _BUILDER.analyze(academic, _PACKAGE)
    assert insight.graduation_status["missing_mandatory_credits"] < 90.0
    assert insight.credit_progress["required_credits"] == 124.0


def test_builder_core_courses_derived():
    """core_courses 来自必修模块课程清单（非空、规范化名）。"""
    academic = _BUILDER.build(_Profile(completed_courses=_courses()), _PACKAGE)
    insight = _BUILDER.analyze(academic, _PACKAGE)
    missing_core = insight.graduation_status["missing_core_courses"]
    assert len(missing_core) > 0  # 必修模块 34 门，仅通过 3 门
    assert "综合英语(I)" not in missing_core  # 已通过（归一化命中）
    assert "英语口语" not in missing_core


def test_builder_graduation_status_unknown():
    """graduation_status.status = UNKNOWN（本层不伪造 ADE 毕业判定）。"""
    academic = _BUILDER.build(_Profile(completed_courses=_courses()), _PACKAGE)
    insight = _BUILDER.analyze(academic, _PACKAGE)
    assert insight.graduation_status["status"] == "UNKNOWN"


def test_builder_build_with_insight_risk_backfilled():
    """build_with_insight：risk_level 回填画像（高风险学生 → HIGH）。"""
    result = _BUILDER.build_with_insight(
        _Profile(completed_courses=_courses()), _PACKAGE
    )
    assert result["profile"].risk_level == result["insight"].risk_level.value
    assert result["profile"].risk_level == "HIGH"  # 必修缺口 82+ → HIGH


def test_builder_deterministic():
    """同输入两次 build_with_insight → 同 profile_hash / insight_hash。"""
    a = _BUILDER.build_with_insight(_Profile(completed_courses=_courses()), _PACKAGE)
    b = _BUILDER.build_with_insight(_Profile(completed_courses=_courses()), _PACKAGE)
    assert a["profile"].profile_hash == b["profile"].profile_hash
    assert a["insight"].insight_hash == b["insight"].insight_hash


def test_builder_does_not_mutate_input():
    """build / analyze 不修改输入 profile 与课程。"""
    courses = _courses()
    profile = _Profile(completed_courses=courses)
    before = [c.course_name for c in profile.completed_courses]
    _BUILDER.build_with_insight(profile, _PACKAGE)
    after = [c.course_name for c in profile.completed_courses]
    assert before == after
    assert profile.credits_earned == 0.0  # 未被改写


# ═══ E. Kernel（10）══════════════════════════════════════


@pytest.fixture(scope="module")
def kernel(tmp_path_factory):
    """真实 kernel（english fixture plan，闸门关闭——聚焦画像层）。"""
    from academic_copilot.kernel import CopilotKernel

    base = tmp_path_factory.mktemp("profile")
    return CopilotKernel.build(
        plans_dir=str(_PLANS),
        knowledge_db=str(base / "kb.sqlite"),
        state_db=str(base / "state.sqlite"),
        registry_db=str(base / "registry.sqlite"),
        release_db=str(base / "release.sqlite"),
        audit_db=str(base / "audit.sqlite"),
        enforce_knowledge_gate=False,
    )


def _ade_profile(sid: str, courses, credits: float):
    """ADE StudentProfile（kernel._resolve_profile 缓存命中路径）。"""
    from student.models import CourseRecord
    from student.profile import StudentProfile, StudentStatus

    return StudentProfile(
        student_id_hash=sid,
        major="英语(050201)",
        grade="2023",
        completed_courses=[
            CourseRecord(
                course_name=c.course_name,
                course_code=c.course_code,
                credits=c.credits,
                grade=c.grade,
                semester=c.semester,
                course_type="必修",
                is_passed=c.is_passed,
            )
            for c in courses
        ],
        credits_earned=credits,
        current_status=StudentStatus.ACTIVE,
    )


def _seed_state(kernel, sid: str, profile) -> None:
    """把 profile 写入 state 缓存（画像走缓存，不触网）。"""
    from datetime import datetime, timezone

    from academic_copilot.state import StateRepository, StudentState

    StateRepository(kernel._state_repo._db_path).upsert(
        StudentState(
            student_hash=sid,
            profile_json=json.dumps(profile.to_dict(), ensure_ascii=False),
            context_hash="c",
            snapshot_id="s",
            updated_at=datetime.now(timezone.utc).isoformat(),
            response_json="",
        )
    )


def test_kernel_profile_shape(kernel):
    """kernel.get_student_profile → 六要素 {student, major, progress, gpa, risk, insight}。"""
    from student.profile import hash_student_id

    sid = hash_student_id("P9001")
    _seed_state(kernel, sid, _ade_profile(sid, _courses(), credits=8.0))
    view = kernel.get_student_profile(sid)
    assert set(view) == {"student", "major", "progress", "gpa", "risk", "insight"}


def test_kernel_profile_insight_complete(kernel):
    """insight：完整 AcademicInsight（9 键 + student_hash 一致）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("P9002")
    _seed_state(kernel, sid, _ade_profile(sid, _courses(), credits=8.0))
    view = kernel.get_student_profile(sid)
    assert view["insight"]["student_hash"] == sid
    assert len(view["insight"]["insight_hash"]) == 64


def test_kernel_profile_progress_consistent(kernel):
    """progress 与 student 字段一致（completed/required/completion_rate）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("P9003")
    _seed_state(kernel, sid, _ade_profile(sid, _courses(), credits=8.0))
    view = kernel.get_student_profile(sid)
    student = view["student"]
    assert view["progress"] == {
        "completed_credits": student["credits_completed"],
        "required_credits": student["credits_required"],
        "completion_rate": student["graduation_progress"],
    }


def test_kernel_profile_gpa_risk_consistency(kernel):
    """gpa / risk 与 insight 一致（单一真相源）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("P9004")
    _seed_state(kernel, sid, _ade_profile(sid, _courses(), credits=8.0))
    view = kernel.get_student_profile(sid)
    assert view["gpa"] == view["insight"]["gpa"]
    assert view["risk"] == view["insight"]["risk_level"]


def test_kernel_profile_deterministic(kernel):
    """同学生两次查询 → 同 profile_hash / insight_hash。"""
    from student.profile import hash_student_id

    sid = hash_student_id("P9005")
    _seed_state(kernel, sid, _ade_profile(sid, _courses(), credits=8.0))
    a = kernel.get_student_profile(sid)
    b = kernel.get_student_profile(sid)
    assert a["student"]["profile_hash"] == b["student"]["profile_hash"]
    assert a["insight"]["insight_hash"] == b["insight"]["insight_hash"]


def test_kernel_profile_read_only(kernel):
    """只读：audit / registry / release / state 全不变（不写数据库）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("P9006")
    _seed_state(kernel, sid, _ade_profile(sid, _courses(), credits=8.0))
    audit_before = kernel._audit_repo.stats()
    registry_before = kernel._registry_repo.stats()
    release_before = kernel._release_repo.stats()
    state_before = kernel._state_repo.get(sid)

    kernel.get_student_profile(sid)

    assert kernel._audit_repo.stats() == audit_before
    assert kernel._registry_repo.stats() == registry_before
    assert kernel._release_repo.stats() == release_before
    state_after = kernel._state_repo.get(sid)
    assert state_after.profile_json == state_before.profile_json
    assert state_after.response_json == state_before.response_json


def test_kernel_profile_no_pii(kernel):
    """student 输出无敏感信息：只有 student_id_hash，无 name/student_id。"""
    from student.profile import hash_student_id

    sid = hash_student_id("P9007")
    _seed_state(kernel, sid, _ade_profile(sid, _courses(), credits=8.0))
    view = kernel.get_student_profile(sid)
    assert view["student"]["student_id_hash"] == sid
    assert "name" not in view["student"]
    assert "student_id" not in view["student"]
    for course in view["student"]["completed_courses"]:
        assert "course_code" not in course  # ADE 内部字段不投影


def test_kernel_profile_graduation_unknown(kernel):
    """graduation_status.status = UNKNOWN（画像层不参与毕业判定）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("P9008")
    _seed_state(kernel, sid, _ade_profile(sid, _courses(), credits=8.0))
    view = kernel.get_student_profile(sid)
    assert view["insight"]["graduation_status"]["status"] == "UNKNOWN"


def test_kernel_profile_dataset_version_fallback(kernel):
    """版本兜底：grade=2023 数据集无该版本 → 加载 2025（academic_year=2025）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("P9009")
    _seed_state(kernel, sid, _ade_profile(sid, _courses(), credits=8.0))
    view = kernel.get_student_profile(sid)
    assert view["student"]["academic_year"] == "2025"
    assert view["student"]["credits_required"] == 124.0


def test_kernel_profile_unknown_major_raises(kernel):
    """数据集未收录专业 → DatasetLoadError（fail-fast，不臆造画像）。"""
    from student.models import CourseRecord
    from student.profile import StudentProfile, StudentStatus, hash_student_id

    from academic_copilot.knowledge_dataset.loader import DatasetLoadError

    sid = hash_student_id("P9010")
    unknown = StudentProfile(
        student_id_hash=sid,
        major="不存在的专业",
        grade="2023",
        completed_courses=[
            CourseRecord(
                course_name="任意课程", credits=2.0, grade=80.0,
                semester="2023-1", is_passed=True,
            )
        ],
        credits_earned=2.0,
        current_status=StudentStatus.ACTIVE,
    )
    _seed_state(kernel, sid, unknown)
    with pytest.raises(DatasetLoadError):
        kernel.get_student_profile(sid)


# ═══ F. MCP（10）═════════════════════════════════════════


def test_mcp_spec_present():
    """academic.get_student_profile spec：student_hash 必填 + refresh 可选。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS
        if s["name"] == "academic.get_student_profile"
    )
    assert spec["inputSchema"]["required"] == ["student_hash"]
    assert set(spec["inputSchema"]["properties"]) == {"student_hash", "refresh"}


def test_mcp_spec_is_query_not_agent():
    """查询接口，非 Agent：schema 无任何 agent/llm/决策字段。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS
        if s["name"] == "academic.get_student_profile"
    )
    props = set(spec["inputSchema"]["properties"])
    assert not (props & {"goal", "intent", "prompt", "query", "agent"})
    assert "student" not in props and "major" not in props  # 只接受 student_hash


def test_mcp_handler_ok():
    """handler 透传 kernel 输出（{ok: True, data: 画像}）。"""
    from academic_copilot.mcp import AcademicToolHandler

    payload = {"student": {"student_id_hash": "h1"}, "major": "英语",
               "progress": {}, "gpa": 3.5, "risk": "MEDIUM",
               "insight": {"insight_hash": "x" * 64}}

    class _FakeKernel:
        def get_student_profile(self, student_hash, refresh=False, session=None):
            assert student_hash == "h1"
            return payload

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.get_student_profile("h1")
    assert result["ok"] is True
    assert result["data"] == payload


def test_mcp_call_dispatch():
    """call() 路由 academic.get_student_profile → handler。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_student_profile(self, student_hash, refresh=False, session=None):
            return {"student": {"student_id_hash": student_hash},
                    "insight": {"insight_hash": "y" * 64}}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_student_profile", {"student_hash": "h2"})
    assert result["ok"] is True
    assert result["data"]["student"]["student_id_hash"] == "h2"


def test_mcp_handler_missing_student_hash():
    """缺 student_hash → {ok: False, error}。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_student_profile(self, student_hash, refresh=False, session=None):
            raise AssertionError("不应被调用")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_student_profile", {})
    assert result["ok"] is False
    assert "student_hash" in result["error"]


def test_mcp_handler_passes_refresh():
    """refresh 参数透传 kernel。"""
    from academic_copilot.mcp import AcademicToolHandler

    seen = {}

    class _FakeKernel:
        def get_student_profile(self, student_hash, refresh=False, session=None):
            seen["refresh"] = refresh
            return {"student": {}, "insight": {}}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    handler.call(
        "academic.get_student_profile", {"student_hash": "h3", "refresh": "true"}
    )
    assert seen["refresh"] is True


def test_mcp_handler_major_not_found():
    """DatasetLoadError → {ok: False, code: MAJOR_NOT_FOUND}。"""
    from academic_copilot.knowledge_dataset.loader import DatasetLoadError
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_student_profile(self, student_hash, refresh=False, session=None):
            raise DatasetLoadError("专业不存在: 不存在的专业")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.get_student_profile("h4")
    assert result["ok"] is False
    assert result["error"]["code"] == "MAJOR_NOT_FOUND"


def test_mcp_get_student_progress_still_works():
    """回归：get_student_progress 改调 get_student_academic_view（改名兼容）。"""
    from academic_copilot.mcp import AcademicToolHandler

    calls = []

    class _FakeKernel:
        def get_student_academic_view(self, student, major="", version=""):
            calls.append((student, major, version))
            return {
                "profile": {"student_id": "abc"},
                "progress": {
                    "major": "英语", "earned_credit": 8.0,
                    "completion_rate": 0.0645, "missing_requirements": [],
                },
                "completed_courses": [],
            }

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call(
        "academic.get_student_progress", {"student": "demo"}
    )
    assert result["ok"] is True
    assert result["data"]["credits"] == 8.0
    assert calls == [("demo", "", "")]
    # 新接口（student_hash）与旧接口（student）并存，互不干扰


def test_mcp_both_specs_registered():
    """画像与进度两个工具同时注册（新接口 + 旧接口并存）。"""
    from academic_copilot.mcp import _ACADEMIC_NAMES, ACADEMIC_TOOL_SPECS

    names = set(_ACADEMIC_NAMES)
    assert "academic.get_student_profile" in names
    assert "academic.get_student_progress" in names
    assert "academic.analyze_academic_state" in names
    assert len(names) == len(ACADEMIC_TOOL_SPECS)  # 无重复


def test_mcp_kernel_server_registers_tool():
    """kernel_server 自动注册新工具（ACADEMIC_TOOL_SPECS 驱动）。"""
    import kernel_server as kernel_server_module

    registered = {
        spec["name"] for spec in kernel_server_module.ACADEMIC_TOOL_SPECS
    }
    assert "academic.get_student_profile" in registered


# ═══ G. Validator（7）═════════════════════════════════════


def _valid_profile_dict(**overrides) -> dict:
    """合法画像 dict（validator 输入）。"""
    data = {
        "student_id_hash": _SID,
        "major": "英语",
        "major_code": "050201",
        "grade": "2023",
        "academic_year": "2025",
        "completed_courses": [
            {"course_name": "综合英语(I)", "credits": 4.0, "grade": 92.0,
             "semester": "2023-1", "is_passed": True},
        ],
        "credits_completed": 4.0,
        "credits_required": 124.0,
        "gpa": 4.0,
        "gpa_level": "excellent",
        "graduation_progress": 0.0323,
        "risk_level": "LOW",
    }
    data.update(overrides)
    return data


def test_validator_ok_for_valid_profile():
    """合法画像 → ok=True，无错误。"""
    report = ProfileValidator.validate(_valid_profile_dict())
    assert report.ok is True
    assert report.errors == ()


def test_validator_ok_for_academic_profile_object():
    """StudentAcademicProfile 对象 → ok=True（to_dict 契约）。"""
    report = ProfileValidator.validate(_academic_profile())
    assert report.ok is True


def test_validator_rejects_raw_student_id():
    """明文学号（非 hex）→ 拒绝（不保存敏感信息）。"""
    report = ProfileValidator.validate(
        _valid_profile_dict(student_id_hash="2023010001")
    )
    assert report.ok is False
    assert any("student_id_hash" in e for e in report.errors)


def test_validator_rejects_pii_keys():
    """含 name / student_id 等敏感键 → 拒绝。"""
    report = ProfileValidator.validate(
        _valid_profile_dict(name="张三", student_id="2023010001")
    )
    assert report.ok is False
    assert any("敏感字段" in e for e in report.errors)


def test_validator_rejects_negative_credits():
    """负学分 → 拒绝。"""
    report = ProfileValidator.validate(
        _valid_profile_dict(credits_completed=-1.0)
    )
    assert report.ok is False
    assert any("credits_completed" in e for e in report.errors)


def test_validator_rejects_gpa_out_of_range():
    """gpa 超 [0,4] → 拒绝。"""
    report = ProfileValidator.validate(_valid_profile_dict(gpa=5.0))
    assert report.ok is False
    assert any("gpa" in e for e in report.errors)


def test_validator_rejects_bad_course():
    """课程负学分 / 缺课程名 → 拒绝（错误定位到课程下标）。"""
    bad = _valid_profile_dict(
        completed_courses=[
            {"course_name": "", "credits": -2.0, "grade": 80.0,
             "semester": "2023-1", "is_passed": True},
        ]
    )
    report = ProfileValidator.validate(bad)
    assert report.ok is False
    assert any("completed_courses[0]" in e for e in report.errors)

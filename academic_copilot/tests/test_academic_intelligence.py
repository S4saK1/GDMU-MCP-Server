"""测试：Academic Intelligence Layer（Commit 23 Step 6）。

面向学生的只读学业智能层——GPA 分类 + 毕业风险 + 建议 + 确定性 insight_hash。

- 确定性：同输入同输出（hash 可复现、risks/recommendations 排序稳定）；
- 不包含时间：insight_hash / to_dict 无任何时间戳；
- 只读：analyzer 零写入（不 import 仓库 / sqlite / 网络）；
- 无 LLM / 无自动修改 / 无自动选课；
- 暴露面：Kernel.analyze_academic_state / MCP academic.analyze_academic_state。

覆盖（≥50）：A. model hash / B. GPA / C. 风险规则 / D. graduation /
E. recommendations / F. determinism / G. no mutation / H. kernel /
I. MCP schema。
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from academic_copilot.intelligence.analyzer import (
    AcademicAnalyzer,
    KnowledgeContext,
    classify_gpa,
    compute_gpa,
)
from academic_copilot.intelligence.model import (
    AcademicInsight,
    AcademicRiskLevel,
    compute_insight_hash,
)

_REPO = Path(__file__).resolve().parents[2]
_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_PLANS = _FIXTURES / "program"

_MAJOR = "英语(050201)"
_VERSION = "2023"

_ANALYZER = AcademicAnalyzer()


# ── 轻量鸭子类型（证明 analyzer 不依赖 ADE）───────────────


@dataclass
class _Course:
    course_name: str
    credits: float = 2.0
    grade: float | None = None
    semester: str = ""
    course_type: str = ""
    is_passed: bool = True


@dataclass
class _Profile:
    student_id_hash: str = "stu-1"
    major: str = _MAJOR
    grade: str = _VERSION
    completed_courses: list = field(default_factory=list)
    credits_earned: float = 0.0


def _ctx(**overrides) -> KnowledgeContext:
    """默认知识上下文：124 总学分 / 90 必修 / 3 门核心 / ADE 判定 FAIL。"""
    base = {
        "major": _MAJOR,
        "version": _VERSION,
        "total_required_credits": 124.0,
        "mandatory_required_credits": 90.0,
        "mandatory_completed_credits": 0.0,
        "core_courses": ("综合英语(I)", "英语口语", "日语(I)"),
        "course_aliases": {},
        "graduation_status": "FAIL",
    }
    base.update(overrides)
    return KnowledgeContext(**base)


def _profile(courses=None, credits=0.0, **overrides) -> _Profile:
    return _Profile(
        completed_courses=list(courses or []),
        credits_earned=credits,
        **overrides,
    )


def _good_courses() -> list:
    """健康成绩单：全部核心通过 + GPA 4.0 + 无下降。"""
    return [
        _Course("综合英语(I)", 4.0, 92.0, "2023-1", "必修", True),
        _Course("英语口语", 2.0, 90.0, "2023-1", "必修", True),
        _Course("日语(I)", 2.0, 91.0, "2023-2", "必修", True),
    ]


def _analyze(profile, ctx=None) -> AcademicInsight:
    return _ANALYZER.analyze(profile, ctx or _ctx())


# ═══ A. model：确定性 hash ════════════════════════════════


def test_insight_hash_deterministic():
    """同输入任意时刻 → 同 insight_hash。"""
    a = compute_insight_hash("s1", 3.2, "good", {"a": 1}, {"b": 2}, (), ())
    b = compute_insight_hash("s1", 3.2, "good", {"a": 1}, {"b": 2}, (), ())
    assert a == b


def test_insight_hash_length_hex():
    """insight_hash = 64 hex（SHA256 全量，与 release_hash 同风格）。"""
    h = compute_insight_hash("s1", 3.2, "good", {}, {}, (), ())
    assert len(h) == 64
    int(h, 16)  # 合法 hex


def test_insight_hash_differs_on_gpa():
    """gpa 参与哈希。"""
    a = compute_insight_hash("s1", 3.2, "good", {}, {}, (), ())
    b = compute_insight_hash("s1", 3.0, "good", {}, {}, (), ())
    assert a != b


def test_insight_hash_differs_on_student_hash():
    """student_hash 参与哈希。"""
    a = compute_insight_hash("s1", 3.2, "good", {}, {}, (), ())
    b = compute_insight_hash("s2", 3.2, "good", {}, {}, (), ())
    assert a != b


def test_insight_hash_differs_on_risks():
    """risks 参与哈希。"""
    a = compute_insight_hash("s1", 3.2, "good", {}, {}, (), ())
    b = compute_insight_hash("s1", 3.2, "good", {}, {}, ({"level": "HIGH"},), ())
    assert a != b


def test_insight_hash_no_time_parameter():
    """compute_insight_hash 签名不含任何时间参数。"""
    import inspect

    params = inspect.signature(compute_insight_hash).parameters
    assert "created_at" not in params
    assert "datetime" not in params
    assert "time" not in params
    assert set(params) == {
        "student_hash", "gpa", "gpa_class", "credit_progress",
        "graduation_status", "risks", "recommendations",
    }


def test_insight_auto_hash_matches_explicit():
    """AcademicInsight 自动 hash == compute_insight_hash 显式值。"""
    insight = AcademicInsight(
        student_hash="s1",
        gpa=3.2,
        gpa_class="good",
        credit_progress={"completed_credits": 100.0},
        graduation_status={"status": "PASS"},
        risks=(),
        recommendations=(),
    )
    expected = compute_insight_hash(
        "s1", 3.2, "good",
        {"completed_credits": 100.0},
        {"status": "PASS"},
        (), (),
    )
    assert insight.insight_hash == expected


def test_insight_to_dict_contract():
    """to_dict 只含契约字段（9 键，无时间戳）。"""
    insight = _analyze(_profile())
    assert set(insight.to_dict()) == {
        "student_hash", "gpa", "gpa_class", "credit_progress",
        "graduation_status", "risks", "recommendations",
        "risk_level", "insight_hash",
    }
    assert "created_at" not in insight.to_dict()


def test_insight_json_serializable():
    """to_dict 可 JSON 序列化（MCP 输出契约）。"""
    insight = _analyze(_profile())
    payload = json.dumps(insight.to_dict(), ensure_ascii=False)
    assert "insight_hash" in payload


def test_insight_frozen():
    """AcademicInsight 不可变（frozen dataclass）。"""
    insight = _analyze(_profile())
    with pytest.raises(AttributeError):
        insight.gpa = 4.0  # type: ignore[misc]


def test_risk_level_enum_values():
    """AcademicRiskLevel: LOW / MEDIUM / HIGH。"""
    assert [r.value for r in AcademicRiskLevel] == ["LOW", "MEDIUM", "HIGH"]


# ═══ B. GPA：计算与分类 ═══════════════════════════════════


def test_score_to_gpa_boundaries():
    """百分制 → 绩点分段边界（90/85/82/78/75/72/68/64/60/59）。"""
    from academic_copilot.intelligence.analyzer import _score_to_gpa

    cases = {
        90: 4.0, 89: 3.7, 85: 3.7, 84: 3.3, 82: 3.3, 81: 3.0, 78: 3.0,
        77: 2.7, 75: 2.7, 74: 2.3, 72: 2.3, 71: 2.0, 68: 2.0, 67: 1.5,
        64: 1.5, 63: 1.0, 60: 1.0, 59: 0.0, 0: 0.0,
    }
    for score, expected in cases.items():
        assert _score_to_gpa(score) == expected


def test_compute_gpa_weighted():
    """学分加权 GPA：(4.0×4 + 3.7×2) / 6 = 3.9。"""
    profile = _profile([
        _Course("A", 4.0, 92.0),   # 4.0
        _Course("B", 2.0, 86.0),   # 3.7
    ])
    assert compute_gpa(profile) == round((4.0 * 4 + 3.7 * 2) / 6, 4)


def test_compute_gpa_failed_course_zero():
    """不及格课程（<60）绩点 0.0，参与加权。"""
    profile = _profile([
        _Course("A", 4.0, 92.0),   # 4.0
        _Course("B", 4.0, 55.0),   # 0.0（不及格）
    ])
    assert compute_gpa(profile) == 2.0


def test_compute_gpa_ignores_no_grade():
    """无数值成绩课程不参与 GPA（学分也不计）。"""
    profile = _profile([
        _Course("A", 4.0, 92.0),
        _Course("B", 4.0, None),
    ])
    assert compute_gpa(profile) == 4.0


def test_compute_gpa_none_no_grades():
    """全部无数值成绩 → gpa None（不伪造数字）。"""
    profile = _profile([_Course("A", 4.0, None)])
    assert compute_gpa(profile) is None


def test_classify_gpa_thresholds():
    """四档阈值：3.5 / 3.0 / 2.5。"""
    assert classify_gpa(3.5) == "excellent"
    assert classify_gpa(3.49) == "good"
    assert classify_gpa(3.0) == "good"
    assert classify_gpa(2.99) == "normal"
    assert classify_gpa(2.5) == "normal"
    assert classify_gpa(2.49) == "risk"
    assert classify_gpa(0.0) == "risk"


def test_classify_gpa_none_unknown():
    """gpa=None → unknown。"""
    assert classify_gpa(None) == "unknown"


def test_compute_gpa_deterministic():
    """同 profile 重复计算 → 同值（round 4 稳定）。"""
    profile = _profile(_good_courses())
    assert compute_gpa(profile) == compute_gpa(profile)
    assert compute_gpa(profile) == 4.0


def test_analyze_gpa_class_echoes():
    """insight.gpa_class 与 classify_gpa 一致。"""
    profile = _profile(_good_courses())
    insight = _analyze(profile, _ctx(mandatory_completed_credits=90.0))
    assert insight.gpa == compute_gpa(profile)
    assert insight.gpa_class == classify_gpa(insight.gpa)


# ═══ C. 风险规则 ══════════════════════════════════════════


def test_clean_profile_no_risks():
    """健康 profile：必修满、核心全过、GPA 高 → 无风险 + LOW。"""
    profile = _profile(_good_courses(), credits=124.0)
    ctx = _ctx(
        mandatory_completed_credits=90.0,
        graduation_status="PASS",
    )
    insight = _analyze(profile, ctx)
    assert insight.risks == ()
    assert insight.risk_level == AcademicRiskLevel.LOW


def test_gpa_below_threshold_risk():
    """GPA < 2.5 → gpa_class=risk + HIGH 风险项。"""
    profile = _profile([_Course("A", 4.0, 60.0)])
    insight = _analyze(profile, _ctx(mandatory_completed_credits=90.0))
    assert insight.gpa_class == "risk"
    risk = next(r for r in insight.risks if r["type"] == "GPA_BELOW_THRESHOLD")
    assert risk["level"] == "HIGH"
    assert risk["detail"]["threshold"] == 2.5


def test_mandatory_shortfall_medium():
    """必修缺口 > 0 且 < 15 → MEDIUM。"""
    insight = _analyze(
        _profile(), _ctx(mandatory_completed_credits=85.0)  # 短 5
    )
    risk = next(r for r in insight.risks if r["type"] == "MANDATORY_CREDITS")
    assert risk["level"] == "MEDIUM"
    assert risk["detail"]["shortfall"] == 5.0
    assert risk["detail"]["required"] == 90.0
    assert risk["detail"]["completed"] == 85.0


def test_mandatory_shortfall_high():
    """必修缺口 >= 15 → HIGH。"""
    insight = _analyze(
        _profile(), _ctx(mandatory_completed_credits=70.0)  # 短 20
    )
    risk = next(r for r in insight.risks if r["type"] == "MANDATORY_CREDITS")
    assert risk["level"] == "HIGH"


def test_mandatory_full_no_risk():
    """必修已满 → 无 MANDATORY_CREDITS 风险。"""
    insight = _analyze(
        _profile(), _ctx(mandatory_completed_credits=90.0)
    )
    assert all(r["type"] != "MANDATORY_CREDITS" for r in insight.risks)


def test_core_course_missing_high():
    """核心课程缺失 → HIGH，列出缺失清单。"""
    insight = _analyze(_profile([_Course("综合英语(I)", 4.0, 90.0)]))
    risk = next(r for r in insight.risks if r["type"] == "CORE_COURSE_MISSING")
    assert risk["level"] == "HIGH"
    assert set(risk["detail"]["missing_courses"]) == {"英语口语", "日语(I)"}


def test_core_all_passed_no_risk():
    """核心全过 → 无 CORE_COURSE_MISSING 风险。"""
    insight = _analyze(
        _profile(_good_courses()), _ctx(mandatory_completed_credits=90.0)
    )
    assert all(r["type"] != "CORE_COURSE_MISSING" for r in insight.risks)


def test_core_alias_match():
    """别名映射命中 → 视为已通过。"""
    profile = _profile([_Course("口语课", 2.0, 90.0, is_passed=True)])
    ctx = _ctx(course_aliases={"口语课": "英语口语"}, core_courses=("英语口语",))
    insight = _analyze(profile, ctx)
    assert all(r["type"] != "CORE_COURSE_MISSING" for r in insight.risks)
    assert insight.graduation_status["missing_core_courses"] == []


def test_gpa_drop_medium():
    """最近学期 GPA 较先前均值下降 0.6 → MEDIUM。"""
    profile = _profile([
        _Course("A", 4.0, 92.0, "2023-1"),
        _Course("B", 4.0, 90.0, "2023-1"),
        _Course("C", 4.0, 82.0, "2023-2"),   # 3.3 vs 4.0 → drop 0.7
    ])
    insight = _analyze(profile)
    risk = next(r for r in insight.risks if r["type"] == "GPA_DROP")
    assert risk["level"] == "MEDIUM"
    assert risk["detail"]["last_semester"] == "2023-2"


def test_gpa_drop_high():
    """下降 > 1.0 → HIGH。"""
    profile = _profile([
        _Course("A", 4.0, 92.0, "2023-1"),
        _Course("B", 4.0, 90.0, "2023-1"),
        _Course("C", 4.0, 72.0, "2023-2"),   # 2.3 vs 4.0 → drop 1.7
    ])
    insight = _analyze(profile)
    risk = next(r for r in insight.risks if r["type"] == "GPA_DROP")
    assert risk["level"] == "HIGH"
    assert risk["detail"]["drop"] > 1.0


def test_gpa_drop_small_no_risk():
    """小幅波动（<=0.5）→ 无 GPA_DROP 风险。"""
    profile = _profile([
        _Course("A", 4.0, 92.0, "2023-1"),
        _Course("B", 4.0, 90.0, "2023-1"),
        _Course("C", 4.0, 88.0, "2023-2"),   # 3.7 vs 4.0 → drop 0.3
    ])
    insight = _analyze(profile)
    assert all(r["type"] != "GPA_DROP" for r in insight.risks)


def test_gpa_drop_needs_two_semesters():
    """单学期 → 无 GPA_DROP（无趋势可比）。"""
    profile = _profile([
        _Course("A", 4.0, 92.0, "2023-1"),
        _Course("B", 4.0, 90.0, "2023-1"),
    ])
    insight = _analyze(profile)
    assert all(r["type"] != "GPA_DROP" for r in insight.risks)


def test_overall_risk_max_level():
    """整体风险 = 最高单项（MEDIUM 必修 + HIGH 核心 → HIGH）。"""
    insight = _analyze(_profile([_Course("综合英语(I)", 4.0, 60.0)]))
    assert insight.risk_level == AcademicRiskLevel.HIGH


def test_overall_risk_medium_only():
    """只有 MEDIUM 必修缺口 → 整体 MEDIUM。"""
    insight = _analyze(
        _profile(_good_courses()),
        _ctx(mandatory_completed_credits=85.0, core_courses=()),
    )
    assert insight.risk_level == AcademicRiskLevel.MEDIUM


# ═══ D. graduation ════════════════════════════════════════


def test_graduation_status_echoes_context():
    """graduation_status.status = 知识上下文回声（本层不独立判定）。"""
    insight = _analyze(_profile(), _ctx(graduation_status="PASS"))
    assert insight.graduation_status["status"] == "PASS"


def test_graduation_status_unknown_default():
    """上下文缺省 → UNKNOWN。"""
    insight = _analyze(_profile(), _ctx(graduation_status=""))
    assert insight.graduation_status["status"] == "UNKNOWN"


def test_missing_required_credits():
    """总学分缺口 = max(0, 要求 - 已修)。"""
    insight = _analyze(_profile(credits=100.0))
    assert insight.graduation_status["missing_required_credits"] == 24.0


def test_missing_required_capped_at_zero():
    """已修超过要求 → 缺口 0。"""
    insight = _analyze(_profile(credits=130.0))
    assert insight.graduation_status["missing_required_credits"] == 0.0


def test_missing_mandatory_credits():
    """必修缺口进入 graduation_status。"""
    insight = _analyze(_profile(), _ctx(mandatory_completed_credits=80.0))
    assert insight.graduation_status["missing_mandatory_credits"] == 10.0


def test_missing_core_courses_listed():
    """缺失核心课程清单进入 graduation_status。"""
    insight = _analyze(_profile())
    assert set(insight.graduation_status["missing_core_courses"]) == {
        "综合英语(I)", "英语口语", "日语(I)",
    }


def test_credit_progress_rate():
    """completion_rate = 已修 / 要求（round 4）。"""
    insight = _analyze(_profile(credits=62.0))
    assert insight.credit_progress["completed_credits"] == 62.0
    assert insight.credit_progress["required_credits"] == 124.0
    assert insight.credit_progress["completion_rate"] == round(62.0 / 124.0, 4)


def test_credit_progress_rate_none_no_requirement():
    """要求为 0 → completion_rate None（不伪造）。"""
    insight = _analyze(_profile(credits=10.0), _ctx(total_required_credits=0.0))
    assert insight.credit_progress["completion_rate"] is None


# ═══ E. recommendations ═══════════════════════════════════


def test_recommend_keep_pace():
    """无任何风险 → KEEP_PACE（积极建议）。"""
    insight = _analyze(
        _profile(_good_courses(), credits=124.0),
        _ctx(mandatory_completed_credits=90.0, graduation_status="PASS"),
    )
    types = [r["type"] for r in insight.recommendations]
    assert types == ["KEEP_PACE"]


def test_recommend_improve_gpa():
    """GPA < 3.0 → IMPROVE_GPA。"""
    profile = _profile([_Course("A", 4.0, 75.0)])  # 75 → 2.7 绩点
    insight = _analyze(profile, _ctx(mandatory_completed_credits=90.0))
    assert any(r["type"] == "IMPROVE_GPA" for r in insight.recommendations)


def test_recommend_complete_mandatory():
    """必修缺口 → COMPLETE_MANDATORY。"""
    insight = _analyze(_profile(), _ctx(mandatory_completed_credits=80.0))
    rec = next(r for r in insight.recommendations if r["type"] == "COMPLETE_MANDATORY")
    assert "10.0" in rec["text"]


def test_recommend_complete_core():
    """核心缺失 → COMPLETE_CORE（列出课程名）。"""
    insight = _analyze(_profile())
    rec = next(r for r in insight.recommendations if r["type"] == "COMPLETE_CORE")
    assert "综合英语(I)" in rec["text"]


def test_recommend_watch_trend():
    """GPA 下降 → WATCH_TREND。"""
    profile = _profile([
        _Course("A", 4.0, 92.0, "2023-1"),
        _Course("B", 4.0, 90.0, "2023-1"),
        _Course("C", 4.0, 82.0, "2023-2"),
    ])
    insight = _analyze(profile)
    assert any(r["type"] == "WATCH_TREND" for r in insight.recommendations)


# ═══ F. determinism ═══════════════════════════════════════


def test_analyze_twice_identical():
    """同输入两次分析 → 完全相同的输出（含 hash）。"""
    profile = _profile([_Course("综合英语(I)", 4.0, 92.0, "2023-1")])
    ctx = _ctx()
    a = _analyze(profile, ctx)
    b = _analyze(profile, ctx)
    assert a.to_dict() == b.to_dict()
    assert a.insight_hash == b.insight_hash


def test_risks_sorted_by_type():
    """risks 按 type 升序（确定性输出）。"""
    insight = _analyze(_profile([_Course("综合英语(I)", 4.0, 60.0)]))
    types = [r["type"] for r in insight.risks]
    assert types == sorted(types)
    assert types == [
        "CORE_COURSE_MISSING", "GPA_BELOW_THRESHOLD", "MANDATORY_CREDITS",
    ]


def test_output_no_datetime():
    """to_dict 不含任何时间字段（created_at / 时间戳）。"""
    insight = _analyze(_profile())
    serialized = json.dumps(insight.to_dict())
    for forbidden in ("created_at", "timestamp", "T00:00:00"):
        assert forbidden not in serialized


def test_duck_typed_profile_matches_ade_shape():
    """鸭子类型 profile（非 ADE）与同名同值对象 → 同一 insight。"""
    from types import SimpleNamespace

    def _ns():
        return SimpleNamespace(
            student_id_hash="s1",
            major=_MAJOR,
            grade=_VERSION,
            credits_earned=6.0,
            completed_courses=[
                SimpleNamespace(
                    course_name="综合英语(I)", credits=4.0, grade=92.0,
                    semester="2023-1", is_passed=True,
                )
            ],
        )

    ctx = _ctx()
    a = _ANALYZER.analyze(_ns(), ctx)
    b = _ANALYZER.analyze(_ns(), ctx)
    assert a.to_dict() == b.to_dict()


# ═══ G. no mutation / 约束 ════════════════════════════════


def test_analyzer_module_no_persistence():
    """analyzer 不 import 仓库 / sqlite（零写入保证的源码证据）。"""
    from academic_copilot.intelligence import analyzer

    source = Path(analyzer.__file__).read_text(encoding="utf-8")
    assert "sqlite" not in source.lower()
    assert "repository" not in source.lower()
    assert "import requests" not in source
    assert "import openai" not in source
    assert "http" not in source.lower()


def test_analyzer_module_no_llm():
    """analyzer 无 LLM 调用（无 openai / 外部服务 import）。"""
    from academic_copilot.intelligence import analyzer

    source = Path(analyzer.__file__).read_text(encoding="utf-8")
    assert "openai" not in source.lower()
    assert "chatgpt" not in source.lower()
    assert "urlopen" not in source


def test_knowledge_context_frozen():
    """KnowledgeContext 不可变。"""
    ctx = _ctx()
    with pytest.raises(AttributeError):
        ctx.core_courses = ("x",)  # type: ignore[misc]


def test_analyze_does_not_mutate_profile():
    """analyze 不修改输入 profile（course 列表原样）。"""
    courses = _good_courses()
    profile = _profile(courses, credits=100.0)
    before = [c.course_name for c in profile.completed_courses]
    _analyze(profile, _ctx())
    after = [c.course_name for c in profile.completed_courses]
    assert before == after


# ═══ H. kernel 集成 ═══════════════════════════════════════


@pytest.fixture(scope="module")
def kernel(tmp_path_factory):
    """真实 kernel（english fixture plan，闸门关闭——聚焦智能层）。"""
    from academic_copilot.kernel import CopilotKernel

    base = tmp_path_factory.mktemp("intel")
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
        major=_MAJOR,
        grade=_VERSION,
        completed_courses=[
            CourseRecord(
                course_name=c.course_name,
                credits=c.credits,
                grade=c.grade,
                semester=c.semester,
                course_type=c.course_type,
                is_passed=c.is_passed,
            )
            for c in courses
        ],
        credits_earned=credits,
        current_status=StudentStatus.ACTIVE,
    )


def _seed_state(kernel, sid: str, profile) -> None:
    """把 profile 写入 state 缓存（analyze 走缓存，不触网）。"""
    import json as _json
    from datetime import datetime, timezone

    from academic_copilot.state import StateRepository, StudentState

    StateRepository(kernel._state_repo._db_path).upsert(
        StudentState(
            student_hash=sid,
            profile_json=_json.dumps(profile.to_dict(), ensure_ascii=False),
            context_hash="c",
            snapshot_id="s",
            updated_at=datetime.now(timezone.utc).isoformat(),
            response_json="",
        )
    )


def test_kernel_analyze_returns_full_insight(kernel):
    """kernel.analyze_academic_state → 完整 AcademicInsight（9 键）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("S9001")
    _seed_state(kernel, sid, _ade_profile(sid, _good_courses(), credits=60.0))
    view = kernel.analyze_academic_state(sid)
    assert set(view) == {
        "student_hash", "gpa", "gpa_class", "credit_progress",
        "graduation_status", "risks", "recommendations",
        "risk_level", "insight_hash",
    }
    assert view["student_hash"] == sid
    assert len(view["insight_hash"]) == 64


def test_kernel_analyze_echoes_ade_graduation(kernel):
    """graduation_status.status = ADE 判定回声（本 profile → FAIL）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("S9002")
    _seed_state(kernel, sid, _ade_profile(sid, _good_courses(), credits=6.0))
    view = kernel.analyze_academic_state(sid)
    assert view["graduation_status"]["status"] == "FAIL"
    assert view["credit_progress"]["required_credits"] == 124.0


def test_kernel_analyze_mandatory_from_semantic_modules(kernel):
    """必修要求/完成来自语义层 MANDATORY 模块（english fixture: 90.0）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("S9003")
    _seed_state(kernel, sid, _ade_profile(sid, _good_courses(), credits=6.0))
    view = kernel.analyze_academic_state(sid)
    assert view["graduation_status"]["missing_mandatory_credits"] == 82.0


def test_kernel_analyze_core_courses_derived(kernel):
    """核心课程来自必修模块课程清单（非空、规范化名）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("S9004")
    _seed_state(kernel, sid, _ade_profile(sid, _good_courses(), credits=6.0))
    view = kernel.analyze_academic_state(sid)
    missing = view["graduation_status"]["missing_core_courses"]
    assert len(missing) > 0  # 仅 3 门必修课通过，必修模块有 34 门
    assert "综合英语(I)" not in missing  # 已通过（全角→半角归一化命中）
    assert "英语口语" not in missing


def test_kernel_analyze_gpa_consistency(kernel):
    """kernel 输出 gpa == intelligence.compute_gpa（同一 profile）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("S9005")
    profile = _ade_profile(sid, _good_courses(), credits=6.0)
    _seed_state(kernel, sid, profile)
    view = kernel.analyze_academic_state(sid)
    assert view["gpa"] == compute_gpa(profile)
    assert view["gpa_class"] == classify_gpa(view["gpa"])


def test_kernel_analyze_deterministic(kernel):
    """同学生两次分析 → 同 insight_hash（确定性）。"""
    from student.profile import hash_student_id

    sid = hash_student_id("S9006")
    _seed_state(kernel, sid, _ade_profile(sid, _good_courses(), credits=6.0))
    a = kernel.analyze_academic_state(sid)
    b = kernel.analyze_academic_state(sid)
    assert a == b
    assert a["insight_hash"] == b["insight_hash"]


def test_kernel_analyze_read_only(kernel):
    """只读：audit / registry / release / state 全不变。"""
    from student.profile import hash_student_id

    sid = hash_student_id("S9007")
    _seed_state(kernel, sid, _ade_profile(sid, _good_courses(), credits=6.0))
    audit_before = kernel._audit_repo.stats()
    registry_before = kernel._registry_repo.stats()
    release_before = kernel._release_repo.stats()
    state_before = kernel._state_repo.get(sid)

    kernel.analyze_academic_state(sid)

    assert kernel._audit_repo.stats() == audit_before
    assert kernel._registry_repo.stats() == registry_before
    assert kernel._release_repo.stats() == release_before
    state_after = kernel._state_repo.get(sid)
    assert state_after is not None
    assert state_after.profile_json == state_before.profile_json
    assert state_after.response_json == state_before.response_json


def test_kernel_analyze_does_not_bypass_gate(kernel):
    """analyze 不触发 Gate：不加载知识、不产生 GATE_CHECK/COMPILE_GATE 事件。"""
    from student.profile import hash_student_id

    sid = hash_student_id("S9008")
    _seed_state(kernel, sid, _ade_profile(sid, _good_courses(), credits=6.0))
    before = {e.event_type.value for e in kernel._audit_repo.list()}
    kernel.analyze_academic_state(sid)
    after = {e.event_type.value for e in kernel._audit_repo.list()}
    assert before == after
    assert "GATE_CHECK" not in after  # 只读分析不执行闸门


# ═══ I. MCP ═══════════════════════════════════════════════


def test_mcp_spec_present():
    """academic.analyze_academic_state spec：student_hash 必填 + refresh。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.analyze_academic_state"
    )
    assert spec["inputSchema"]["required"] == ["student_hash"]
    assert set(spec["inputSchema"]["properties"]) == {"student_hash", "refresh"}
    assert "major" not in spec["inputSchema"]["properties"]


def test_mcp_handler_ok():
    """handler 透传 kernel 输出（{ok: True, data: insight}）。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def analyze_academic_state(self, student_hash, refresh=False, session=None):
            assert student_hash == "h1"
            return {"student_hash": student_hash, "insight_hash": "x" * 64}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.analyze_academic_state("h1")
    assert result["ok"] is True
    assert result["data"]["student_hash"] == "h1"
    assert result["data"]["insight_hash"] == "x" * 64


def test_mcp_call_dispatch():
    """call() 路由 academic.analyze_academic_state → handler。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def analyze_academic_state(self, student_hash, refresh=False, session=None):
            return {"student_hash": student_hash, "insight_hash": "y" * 64}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call(
        "academic.analyze_academic_state", {"student_hash": "h2"}
    )
    assert result["ok"] is True
    assert result["data"]["insight_hash"] == "y" * 64


def test_mcp_handler_missing_student_hash():
    """缺 student_hash → {ok: False, error}。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def analyze_academic_state(self, student_hash, refresh=False, session=None):
            raise AssertionError("不应被调用")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.analyze_academic_state", {})
    assert result["ok"] is False
    assert "student_hash" in result["error"]


def test_mcp_handler_passes_refresh():
    """refresh 参数透传 kernel。"""
    from academic_copilot.mcp import AcademicToolHandler

    seen = {}

    class _FakeKernel:
        def analyze_academic_state(self, student_hash, refresh=False, session=None):
            seen["refresh"] = refresh
            return {"student_hash": student_hash, "insight_hash": "z" * 64}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    handler.call(
        "academic.analyze_academic_state", {"student_hash": "h3", "refresh": "true"}
    )
    assert seen["refresh"] is True

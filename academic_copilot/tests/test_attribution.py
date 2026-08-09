"""测试：Course Attribution（Commit 8 Step 7）。

覆盖：exact / normalized / alias / unmatched / duplicate / aggregation /
empty curriculum / MCP 输出 / 真实 fixture 归属 / 确定性哈希。
"""

import json
from pathlib import Path

import pytest

from academic_copilot.curriculum.attribution import (
    MatchConfidence,
    build_attribution_report,
    normalize_name,
)
from academic_copilot.curriculum.model import (
    CurriculumModel,
    CurriculumModule,
    ModuleType,
)
from academic_copilot.kernel import CopilotKernel
from academic_copilot.mcp import AcademicToolHandler

from student.models import CourseRecord  # noqa: E402
from student.profile import StudentProfile, hash_student_id  # noqa: E402

from academic_copilot.bridge import build_student_profile  # noqa: E402

_FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _curriculum() -> CurriculumModel:
    return CurriculumModel(
        major="测试",
        grade="2023",
        total_credits=10.0,
        modules=(
            CurriculumModule(
                name="必修课",
                category="",
                module_type=ModuleType.MANDATORY,
                required_credits=6.0,
                courses=("综合英语（Ⅰ）", "体育"),
            ),
            CurriculumModule(
                name="专业方向选修课",
                category="",
                module_type=ModuleType.TRACK,
                required_credits=0.0,
                courses=("医学英语阅读",),
            ),
        ),
    )


def _profile(courses):
    return StudentProfile(
        student_id_hash=hash_student_id("S1"),
        major="测试",
        grade="2023",
        completed_courses=tuple(courses),
        credits_earned=sum(c.credits for c in courses if c.is_passed),
    )


def _course(name, credits, passed=True):
    return CourseRecord(course_name=name, credits=credits, grade=85.0, is_passed=passed)


# ── 匹配级别 ────────────────────────────────────────────


def test_exact_match():
    report = build_attribution_report(
        _profile([_course("综合英语（Ⅰ）", 3.0)]), _curriculum()
    )
    assert report.attributed_courses == 1
    assert report.unmatched_courses == ()
    assert report.module_summary["mandatory"].completed == 3.0


def test_normalized_match():
    """半角括号 + 罗马数字 → 与全角方案名归一化匹配。"""
    report = build_attribution_report(
        _profile([_course("综合英语(Ⅰ)", 3.0)]), _curriculum()
    )
    assert report.attributed_courses == 1
    assert report.module_summary["mandatory"].completed == 3.0
    # 归一化不改变原课程名
    assert normalize_name("综合英语(Ⅰ)") == normalize_name("综合英语（Ⅰ）")


def test_alias_match():
    report = build_attribution_report(
        _profile([_course("体育(一)", 2.0)]),
        _curriculum(),
        aliases={"体育(一)": "体育", "体育(二)": "体育"},
    )
    assert report.attributed_courses == 1
    assert report.module_summary["mandatory"].completed == 2.0


def test_unmatched():
    report = build_attribution_report(
        _profile([_course("军事理论", 2.5)]), _curriculum()
    )
    assert report.attributed_courses == 0
    assert len(report.unmatched_courses) == 1
    assert report.unmatched_courses[0].confidence == MatchConfidence.UNMATCHED
    assert "无对应" in report.unmatched_courses[0].reason


# ── 重复课程 / 聚合 ─────────────────────────────────────


def test_duplicate_course():
    """同课程两条成绩（重修）→ 各自归属，完成学分累加。"""
    report = build_attribution_report(
        _profile([_course("综合英语(Ⅰ)", 3.0), _course("综合英语(Ⅰ)", 3.0)]),
        _curriculum(),
    )
    assert report.attributed_courses == 2
    assert report.module_summary["mandatory"].completed == 6.0


def test_module_aggregation():
    courses = [
        _course("综合英语（Ⅰ）", 3.0),
        _course("体育(一)", 2.0, passed=False),  # 未通过不计学分
        _course("医学英语阅读", 2.0),
    ]
    report = build_attribution_report(
        _profile(courses), _curriculum(), aliases={"体育(一)": "体育"}
    )
    mandatory = report.module_summary["mandatory"]
    track = report.module_summary["track"]
    assert mandatory.required == 6.0
    assert mandatory.completed == 3.0  # 体育(一) 未通过不计
    assert "综合英语（Ⅰ）" in mandatory.courses
    assert track.completed == 2.0
    assert report.total_courses == 3


# ── 空方案 / 哈希 ───────────────────────────────────────


def test_empty_curriculum():
    empty = CurriculumModel(major="x", grade="2023", total_credits=0.0, modules=())
    report = build_attribution_report(_profile([_course("任意课", 1.0)]), empty)
    assert report.attributed_courses == 0
    assert len(report.unmatched_courses) == 1
    # 五个模块键稳定存在（全零）
    assert set(report.module_summary) == {
        "mandatory", "optional", "track", "practice", "certificate", "unknown",
    }


def test_deterministic_hash():
    courses = [_course("综合英语(Ⅰ)", 3.0), _course("军事理论", 2.5)]
    aliases = {"体育(一)": "体育"}
    r1 = build_attribution_report(_profile(courses), _curriculum(), aliases=aliases)
    r2 = build_attribution_report(_profile(courses), _curriculum(), aliases=aliases)
    assert r1.report_hash == r2.report_hash
    assert r1.report_hash


# ── 真实 fixture 归属（51 门真实英语成绩）────────────────


def _english_curriculum() -> CurriculumModel:
    plan = json.loads((_FIXTURES / "program" / "english_2023.json").read_text(encoding="utf-8"))
    return CurriculumModel.from_semantic_dicts(
        "英语(050201)", "2023", plan.get("total_credits", 0.0),
        plan.get("metadata", {}).get("modules", []),
    )


def _english_aliases() -> dict:
    seed = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "academic-copilot-framework" / "packages" / "ade"
            / "knowledge" / "ontology" / "data" / "english_seed.json"
        ).read_text(encoding="utf-8")
    )
    return {
        str(a["alias"]): str(a["canonical_course"])
        for a in seed.get("aliases", [])
    }


def test_real_fixture_attribution():
    grxx = json.loads((_FIXTURES / "real" / "grxx_real.json").read_text(encoding="utf-8"))
    items = json.loads((_FIXTURES / "real" / "cj_real.json").read_text(encoding="utf-8"))["data"]["items"]
    profile = build_student_profile(items, grxx)
    assert len(profile.completed_courses) == 51

    report = build_attribution_report(profile, _english_curriculum(), aliases=_english_aliases())
    assert report.total_courses == 51
    assert report.attributed_courses >= 38
    # 未归属学分：别名增强后原 24 学分黑洞回收至 ~19（含思政/军事理论等）
    unmatched_credits = sum(a.credits for a in report.unmatched_courses)
    assert 15 <= unmatched_credits <= 25
    # 未归属课程如实列出（思政/军事理论等，不自动归类）
    unmatched_names = {a.course_name for a in report.unmatched_courses}
    assert "军事理论" in unmatched_names


# ── MCP 输出 ─────────────────────────────────────────────


class _RealCjTool:
    def execute(self, session=None, **kwargs):
        items = json.loads((_FIXTURES / "real" / "cj_real.json").read_text(encoding="utf-8"))["data"]["items"]
        return {"ok": True, "data": {"items": list(items)}}


class _RealGrxxTool:
    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": json.loads((_FIXTURES / "real" / "grxx_real.json").read_text(encoding="utf-8"))}


def test_mcp_attribution(tmp_path_factory):
    kb = str(tmp_path_factory.mktemp("kb") / "kb.sqlite")
    state = str(tmp_path_factory.mktemp("state") / "state.sqlite")
    kernel = CopilotKernel.build(
        plans_dir=_FIXTURES / "program",
        knowledge_db=kb,
        ontology_seed=None,
        rules_json_path=None,
        state_db=state,
        cj_tool=_RealCjTool(),
        grxx_tool=_RealGrxxTool(),
        enforce_knowledge_gate=False,
    )
    handler = AcademicToolHandler(kernel)
    result = handler.call("academic.get_attribution", {"student_hash": hash_student_id("2023010001")})
    assert result["ok"] is True
    data = result["data"]
    assert set(data) == {"modules", "unmatched", "coverage_rate", "report_hash"}
    assert data["coverage_rate"] > 0.7
    assert data["unmatched"]
    assert data["modules"]["mandatory"]["completed"] > 0

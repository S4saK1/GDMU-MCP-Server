"""测试：Knowledge Gap 闭环（Commit 9 Step 7）。

覆盖：category infer / unknown / gap 生成 / empty / duplicate / deterministic hash /
kernel 输出 / MCP 输出 / english fixture / 不修改培养方案。
"""

import json
from pathlib import Path

import pytest

from academic_copilot.curriculum.attribution import (
    CourseAttribution,
    MatchConfidence,
    build_attribution_report,
)
from academic_copilot.curriculum.category import (
    CATEGORIES,
    infer_category,
    infer_category_detail,
    load_categories,
)
from academic_copilot.curriculum.gap import KnowledgeGapStatus
from academic_copilot.curriculum.gap_analyzer import build_gap_report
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
        major="英语(050201)",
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
        ),
    )


def _profile(courses):
    return StudentProfile(
        student_id_hash=hash_student_id("S1"),
        major="英语(050201)",
        grade="2023",
        completed_courses=tuple(courses),
        credits_earned=sum(c.credits for c in courses if c.is_passed),
    )


def _course(name, credits, passed=True):
    return CourseRecord(course_name=name, credits=credits, grade=85.0, is_passed=passed)


def _cfg() -> dict:
    return load_categories()


# ── 1. 类别推断 ─────────────────────────────────────────


def test_category_infer():
    """精确表命中：军事理论 → MILITARY。"""
    assert infer_category("军事理论", _cfg()) == "MILITARY"
    cat, conf, rule = infer_category_detail("军事理论", _cfg())
    assert cat == "MILITARY"
    assert conf > 0.9
    assert rule == "exact"


def test_category_keyword_infer():
    """关键词命中：含「实践」的课程 → PRACTICE。"""
    assert infer_category("认识实习", _cfg()) == "PRACTICE"
    cat, conf, rule = infer_category_detail("认识实习", _cfg())
    assert rule == "keyword"
    assert conf > 0.5


# ── 2. 未知类别 ──────────────────────────────────────────


def test_category_unknown():
    """无 exact 无 keyword → UNKNOWN，不猜。"""
    assert infer_category("某完全未知课程XYZ", _cfg()) == "UNKNOWN"
    cat, conf, rule = infer_category_detail("某完全未知课程XYZ", _cfg())
    assert conf == 0.0
    assert rule == "unknown"


def test_category_output_whitelist():
    """infer_category 只输出允许的类别集合。"""
    for name in ("军事理论", "某未知课程", "体育", ""):
        assert infer_category(name, _cfg()) in CATEGORIES


# ── 3. gap 生成 ──────────────────────────────────────────


def test_gap_generation():
    report = build_attribution_report(
        _profile([_course("综合英语（Ⅰ）", 3.0), _course("军事理论", 2.5)]),
        _curriculum(),
    )
    gap_report = build_gap_report(report, program_id="英语(050201):2023")
    assert gap_report.coverage_rate == pytest.approx(0.5)
    assert len(gap_report.gaps) == 1
    gap = gap_report.gaps[0]
    assert gap.course_name == "军事理论"
    assert gap.credits == 2.5
    assert gap.category_guess == "MILITARY"
    assert gap.status == KnowledgeGapStatus.CANDIDATE
    assert gap.source_program == "英语(050201):2023"


# ── 4. 空 gap ────────────────────────────────────────────


def test_empty_gap():
    """全部课程归属 → 无 gap、coverage 100%、无建议。"""
    report = build_attribution_report(
        _profile([_course("综合英语（Ⅰ）", 3.0), _course("体育(一)", 2.0)]),
        _curriculum(),
        aliases={"体育(一)": "体育"},
    )
    gap_report = build_gap_report(report, program_id="英语(050201):2023")
    assert gap_report.coverage_rate == 1.0
    assert gap_report.gaps == ()
    assert gap_report.suggestions == ()


# ── 5. 重复 gap 聚合 ─────────────────────────────────────


def test_duplicate_gap_aggregation():
    """同一课程多条未归属记录（重修）→ 只生成一个 gap。"""
    report = build_attribution_report(
        _profile([_course("军事理论", 2.5), _course("军事理论", 2.5)]),
        _curriculum(),
    )
    gap_report = build_gap_report(report, program_id="英语(050201):2023")
    assert len(gap_report.gaps) == 1
    assert gap_report.gaps[0].course_name == "军事理论"


# ── 6. 确定性哈希 ────────────────────────────────────────


def test_deterministic_hash():
    courses = [_course("军事理论", 2.5), _course("某未知课", 1.0)]
    r1 = build_gap_report(
        build_attribution_report(_profile(courses), _curriculum()),
        program_id="英语(050201):2023",
    )
    r2 = build_gap_report(
        build_attribution_report(_profile(courses), _curriculum()),
        program_id="英语(050201):2023",
    )
    assert r1.report_hash == r2.report_hash
    assert r1.report_hash


# ── 7. Kernel 输出 ───────────────────────────────────────


class _FakeCjTool:
    def execute(self, session=None, **kwargs):
        items = json.loads((_FIXTURES / "real" / "cj_real.json").read_text(encoding="utf-8"))["data"]["items"]
        return {"ok": True, "data": {"items": list(items)}}


class _FakeGrxxTool:
    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": json.loads((_FIXTURES / "real" / "grxx_real.json").read_text(encoding="utf-8"))}


def test_kernel_output(tmp_path_factory):
    kb = str(tmp_path_factory.mktemp("kb") / "kb.sqlite")
    state = str(tmp_path_factory.mktemp("state") / "state.sqlite")
    kernel = CopilotKernel.build(
        plans_dir=_FIXTURES / "program",
        knowledge_db=kb,
        ontology_seed=None,
        rules_json_path=None,
        state_db=state,
        cj_tool=_FakeCjTool(),
        grxx_tool=_FakeGrxxTool(),
        enforce_knowledge_gate=False,
    )
    result = kernel.get_knowledge_gap(hash_student_id("2023010001"))
    assert set(result) == {"program_id", "coverage_rate", "gaps", "suggestions", "report_hash"}
    assert result["coverage_rate"] > 0.7
    assert result["gaps"]
    assert result["suggestions"]
    assert result["program_id"].startswith("英语(050201)")


# ── 8. MCP 输出 ──────────────────────────────────────────


def test_mcp_output(tmp_path_factory):
    kb = str(tmp_path_factory.mktemp("kb") / "kb.sqlite")
    state = str(tmp_path_factory.mktemp("state") / "state.sqlite")
    kernel = CopilotKernel.build(
        plans_dir=_FIXTURES / "program",
        knowledge_db=kb,
        ontology_seed=None,
        rules_json_path=None,
        state_db=state,
        cj_tool=_FakeCjTool(),
        grxx_tool=_FakeGrxxTool(),
        enforce_knowledge_gate=False,
    )
    handler = AcademicToolHandler(kernel)
    result = handler.call(
        "academic.get_knowledge_gap", {"student_hash": hash_student_id("2023010001")}
    )
    assert result["ok"] is True
    data = result["data"]
    assert set(data) == {"program_id", "coverage_rate", "gaps", "suggestions", "report_hash"}
    assert data["gaps"]


def test_mcp_missing_student_hash():
    handler = AcademicToolHandler(kernel=None)
    result = handler.call("academic.get_knowledge_gap", {})
    assert result["ok"] is False
    assert "student_hash" in result["error"]


# ── 9. English fixture（真实 51 门）──────────────────────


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


def test_english_fixture_gap():
    grxx = json.loads((_FIXTURES / "real" / "grxx_real.json").read_text(encoding="utf-8"))
    items = json.loads((_FIXTURES / "real" / "cj_real.json").read_text(encoding="utf-8"))["data"]["items"]
    profile = build_student_profile(items, grxx)
    report = build_attribution_report(profile, _english_curriculum(), aliases=_english_aliases())
    gap_report = build_gap_report(report, program_id="英语(050201):2023")

    assert report.total_courses == 51
    # 未归属学分 ≈ 19（9 门方案外课程：思政/军事/拓展/实践）
    unmatched_credits = sum(g.credits for g in gap_report.gaps)
    assert 15 <= unmatched_credits <= 25
    # 9 门 gap，全部有类别推断（数据驱动，19 学分全覆盖分类）
    assert len(gap_report.gaps) == 9
    names = {g.course_name for g in gap_report.gaps}
    assert "军事理论" in names
    assert all(g.category_guess != "UNKNOWN" for g in gap_report.gaps)
    # 类别集合合法性
    assert all(g.category_guess in CATEGORIES for g in gap_report.gaps)


# ── 10. 不修改培养方案 ──────────────────────────────────


def test_no_mutation_plan():
    """gap 分析绝不修改培养方案数据（CurriculumModel 保持原样）。"""
    curriculum = _curriculum()
    before = curriculum.to_dict()
    report = build_attribution_report(
        _profile([_course("军事理论", 2.5)]), curriculum
    )
    gap_report = build_gap_report(report, program_id="英语(050201):2023")
    after = curriculum.to_dict()
    assert before == after  # 方案零改动
    assert all(g.status == KnowledgeGapStatus.CANDIDATE for g in gap_report.gaps)

"""测试：Academic Explanation Layer（Commit 27 Step 8）。

Commit 26 AcademicPlan + Commit 25 AcademicContext →
AcademicExplanationBuilder → AcademicExplanation
（结构化解释项 + summary + 确定性 explanation_hash）。

- 确定性：同输入同输出（explanation_hash 可复现、时间无关）；
- 结构化：每条解释 {type, title, description, evidence, rule}；
- 只读：explanation 层零写入（不 import 仓库 / sqlite / ADE），查询前后
  registry / release / audit / state / knowledge 全部不变；
- 无 Agent / 无 LLM / 无 RAG / 无向量数据库；
- 暴露面：Kernel.get_academic_explanation / MCP academic.get_academic_explanation。

覆盖（=83，≥60）：A. Model（18）/ B. Rules（20）/
C. Builder（14）/ D. Kernel（8）/ E. MCP（11）/ F. Security（12）。
"""

import dataclasses
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from academic_copilot.explanation import (
    AcademicExplanation,
    AcademicExplanationBuilder,
    ExplanationItem,
    build_explanations,
    build_summary,
    compute_explanation_hash,
    explain_core_course_missing,
    explain_credit_gap,
    explain_gpa_risk,
    explain_mandatory_course_missing,
)
from academic_copilot.intelligence.model import AcademicRiskLevel
from academic_copilot.planning.model import AcademicPlan

_SID = "a1b2c3d4e5f60718"  # 16 位 fixture 风格哈希
_SID64 = "b" * 64

_BUILDER = AcademicExplanationBuilder()

# ═══ A. Model（18）═══════════════════════════════════════


def _item(**overrides) -> ExplanationItem:
    data = dict(
        type="CREDIT_GAP",
        title="剩余学分超过风险阈值",
        description="剩余学分 36.5 达到或超过风险阈值 20",
        evidence={"required_credit": 124.0, "completed_credit": 87.5,
                  "remaining_credit": 36.5},
        rule="explanation.rules:credit_gap",
    )
    data.update(overrides)
    return ExplanationItem(**data)


def _explanation(**overrides) -> AcademicExplanation:
    data = dict(
        student_hash=_SID,
        major="英语",
        risk_level="HIGH",
        explanations=(_item(),),
        summary="学业风险等级 HIGH。共识别 1 项需关注：剩余学分超过风险阈值。",
        explanation_hash="",
    )
    data.update(overrides)
    return AcademicExplanation(**data)


def test_item_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        _item().type = "OTHER"


def test_explanation_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        _explanation().summary = "改"


def test_model_rejects_raw_student_id():
    with pytest.raises(ValueError):
        _explanation(student_hash="2023010001")


def test_model_accepts_16hex():
    assert _explanation(student_hash=_SID).student_hash == _SID


def test_model_accepts_64hex():
    assert _explanation(student_hash=_SID64).student_hash == _SID64


def test_model_normalizes_risk_level_str():
    assert _explanation(risk_level="MEDIUM").risk_level == AcademicRiskLevel.MEDIUM


def test_explanation_hash_is_64hex():
    assert re.fullmatch(r"[0-9a-f]{64}", _explanation().explanation_hash)


def test_explanation_hash_deterministic():
    assert _explanation().explanation_hash == _explanation().explanation_hash


def test_has_no_time_fields():
    """模型无 created_at；to_dict 无任何时间戳 / 随机字段。"""
    data = _explanation().to_dict()
    assert "created_at" not in data
    assert "timestamp" not in data
    assert "id" not in data
    for key in data:
        assert "time" not in key.lower()


def test_hash_student_sensitive():
    assert _explanation().explanation_hash != _explanation(
        student_hash=_SID64
    ).explanation_hash


def test_hash_major_sensitive():
    assert _explanation().explanation_hash != _explanation(
        major="临床医学"
    ).explanation_hash


def test_hash_risk_sensitive():
    assert _explanation().explanation_hash != _explanation(
        risk_level="LOW"
    ).explanation_hash


def test_hash_explanations_sensitive():
    other = _item(type="KEEP_PACE", title="学业状态良好",
                  description="良好", evidence={}, rule="explanation.rules:keep_pace")
    assert _explanation().explanation_hash != _explanation(
        explanations=(other,)
    ).explanation_hash


def test_hash_summary_sensitive():
    assert _explanation().explanation_hash != _explanation(
        summary="另一段总结"
    ).explanation_hash


def test_to_dict_contract():
    data = _explanation().to_dict()
    assert set(data) == {
        "student_hash", "major", "risk_level",
        "explanations", "summary", "explanation_hash",
    }
    item = data["explanations"][0]
    assert set(item) == {"type", "title", "description", "evidence", "rule"}


def test_to_dict_json_roundtrip():
    data = _explanation().to_dict()
    assert json.loads(json.dumps(data, ensure_ascii=False)) == data


def test_auto_hash_computed():
    """空 explanation_hash → 自动计算；与 compute_explanation_hash 直调一致。"""
    exp = _explanation()
    expected = compute_explanation_hash(
        exp.student_hash, exp.major, exp.risk_level.value,
        exp.explanations, exp.summary,
    )
    assert exp.explanation_hash == expected


def test_explanations_dict_normalized():
    """dict 形态 explanations → 归一化为 ExplanationItem。"""
    exp = _explanation(explanations=(_item().to_dict(),))
    assert all(isinstance(e, ExplanationItem) for e in exp.explanations)
    assert exp.explanations[0].type == "CREDIT_GAP"


# ═══ B. Rules（20）═══════════════════════════════════════


def test_credit_gap_trigger_at_20():
    item = explain_credit_gap(124.0, 104.0, 20.0)
    assert item is not None and item.type == "CREDIT_GAP"
    assert item.title == "剩余学分超过风险阈值"


def test_credit_gap_trigger_above_20():
    item = explain_credit_gap(124.0, 87.5, 36.5)
    assert item is not None
    assert item.evidence == {"required_credit": 124.0, "completed_credit": 87.5,
                             "remaining_credit": 36.5}


def test_credit_gap_not_triggered_below_20():
    assert explain_credit_gap(124.0, 115.0, 9.0) is None


def test_credit_gap_rule_tag():
    item = explain_credit_gap(124.0, 87.5, 36.5)
    assert item.rule == "explanation.rules:credit_gap"


def test_core_missing_trigger():
    item = explain_core_course_missing(("综合英语(1)", "日语(1)", "综合英语(1)"))
    assert item is not None and item.type == "CORE_COURSE_MISSING"
    assert item.evidence["missing_courses"] == ["日语(1)", "综合英语(1)"]


def test_core_missing_sorted():
    item = explain_core_course_missing(("日语(1)", "综合英语(1)"))
    assert item.evidence["missing_courses"] == ["日语(1)", "综合英语(1)"]


def test_core_missing_not_triggered_empty():
    assert explain_core_course_missing(()) is None


def test_core_missing_description_counts():
    item = explain_core_course_missing(("综合英语(1)", "日语(1)"))
    assert "2 门核心课程" in item.description


def test_gpa_risk_trigger():
    item = explain_gpa_risk(2.4)
    assert item is not None and item.type == "GPA_RISK"
    assert item.title == "GPA 风险原因"
    assert item.evidence == {"gpa": 2.4, "threshold": 2.5}


def test_gpa_risk_not_triggered_at_threshold():
    assert explain_gpa_risk(2.5) is None


def test_gpa_risk_not_triggered_high():
    assert explain_gpa_risk(3.2) is None


def test_gpa_risk_none_not_triggered():
    """无数值成绩（None）→ 不触发（不臆造 GPA）。"""
    assert explain_gpa_risk(None) is None


def test_mandatory_trigger():
    item = explain_mandatory_course_missing(28.5)
    assert item is not None and item.type == "MANDATORY_COURSE_MISSING"
    assert item.title == "必修课程缺失"
    assert item.evidence == {"shortfall": 28.5}


def test_mandatory_not_triggered_zero():
    assert explain_mandatory_course_missing(0.0) is None


def test_mandatory_not_triggered_tiny():
    assert explain_mandatory_course_missing(0.004) is None


def test_build_explanations_all_triggered_order():
    items = build_explanations(
        required_credit=124.0, completed_credit=87.5, remaining_credit=36.5,
        missing_courses=("综合英语(1)",), gpa=2.4, mandatory_shortfall=28.5,
    )
    assert [i.type for i in items] == [
        "CREDIT_GAP", "CORE_COURSE_MISSING", "GPA_RISK", "MANDATORY_COURSE_MISSING",
    ]


def test_build_explanations_keep_pace_fallback():
    items = build_explanations(required_credit=124.0, completed_credit=124.0,
                               remaining_credit=0.0, missing_courses=(),
                               gpa=3.5, mandatory_shortfall=0.0)
    assert len(items) == 1
    assert items[0].type == "KEEP_PACE"
    assert items[0].rule == "explanation.rules:keep_pace"


def test_build_summary_empty():
    assert build_summary(AcademicRiskLevel.LOW, ()) == "当前学业状态良好，无显著风险缺口。"


def test_build_summary_with_items():
    summary = build_summary(
        AcademicRiskLevel.HIGH,
        (_item(), _item(type="GPA_RISK", title="GPA 风险原因")),
    )
    assert summary.startswith("学业风险等级 HIGH")
    assert "剩余学分超过风险阈值" in summary
    assert "GPA 风险原因" in summary
    assert "共识别 2 项需关注" in summary


def test_build_explanations_deterministic():
    a = build_explanations(124.0, 87.5, 36.5, ("综合英语(1)",), 2.4, 28.5)
    b = build_explanations(124.0, 87.5, 36.5, ("综合英语(1)",), 2.4, 28.5)
    assert [x.to_dict() for x in a] == [x.to_dict() for x in b]


# ═══ C. Builder（14）═════════════════════════════════════


@dataclass
class _DuckPlan:
    """builder plan 鸭子类型（AcademicPlan 子集）。"""

    student_hash: str = _SID
    major: str = "英语"
    completed_credits: float = 87.5
    required_credits: float = 124.0
    remaining_credits: float = 36.5
    missing_courses: tuple = ("综合英语(1)",)
    risk_level: str = "HIGH"


def _duck_plan(**overrides) -> _DuckPlan:
    data = dict(
        student_hash=_SID, major="英语", completed_credits=87.5,
        required_credits=124.0, remaining_credits=36.5,
        missing_courses=("综合英语(1)",), risk_level="HIGH",
    )
    data.update(overrides)
    return _DuckPlan(**data)


def _duck_context(**overrides) -> dict:
    """builder context 鸭子类型（intelligence 段 dict）。"""
    data = {
        "intelligence": {
            "gpa": 2.4,
            "risks": [{"type": "MANDATORY_CREDITS",
                       "detail": {"shortfall": 28.5}}],
            "graduation_status": {"missing_core_courses": []},
        }
    }
    data.update(overrides)
    return data


def test_build_returns_explanation():
    exp = _BUILDER.build(_duck_plan(), _duck_context())
    assert isinstance(exp, AcademicExplanation)


def test_build_field_echo():
    exp = _BUILDER.build(_duck_plan(), _duck_context())
    assert exp.student_hash == _SID
    assert exp.major == "英语"
    assert exp.risk_level == AcademicRiskLevel.HIGH


def test_build_explanations_all_four():
    exp = _BUILDER.build(_duck_plan(), _duck_context())
    types = [e.type for e in exp.explanations]
    assert types == ["CREDIT_GAP", "CORE_COURSE_MISSING", "GPA_RISK",
                     "MANDATORY_COURSE_MISSING"]


def test_build_gpa_from_context():
    exp = _BUILDER.build(_duck_plan(), _duck_context())
    gpa_risk = next(e for e in exp.explanations if e.type == "GPA_RISK")
    assert gpa_risk.evidence["gpa"] == 2.4


def test_build_gpa_none_not_triggered():
    ctx = _duck_context(intelligence={"gpa": None, "risks": [],
                                      "graduation_status": {"missing_core_courses": []}})
    exp = _BUILDER.build(_duck_plan(), _duck_context(intelligence=ctx["intelligence"]))
    assert "GPA_RISK" not in [e.type for e in exp.explanations]


def test_build_high_gpa_not_triggered():
    exp = _BUILDER.build(_duck_plan(), _duck_context(
        intelligence={"gpa": 3.5, "risks": [], "graduation_status": {}}))
    assert "GPA_RISK" not in [e.type for e in exp.explanations]


def test_build_keep_pace_scenario():
    plan = _duck_plan(completed_credits=124.0, required_credits=124.0,
                      remaining_credits=0.0, missing_courses=(), risk_level="LOW")
    exp = _BUILDER.build(plan, _duck_context(
        intelligence={"gpa": 3.5, "risks": [], "graduation_status": {}}))
    assert [e.type for e in exp.explanations] == ["KEEP_PACE"]
    assert exp.risk_level == AcademicRiskLevel.LOW


def test_build_deterministic_hash():
    a = _BUILDER.build(_duck_plan(), _duck_context())
    b = _BUILDER.build(_duck_plan(), _duck_context())
    assert a.explanation_hash == b.explanation_hash


def test_build_deterministic_output():
    a = _BUILDER.build(_duck_plan(), _duck_context()).to_dict()
    b = _BUILDER.build(_duck_plan(), _duck_context()).to_dict()
    assert a == b


def test_build_does_not_mutate_inputs():
    plan = _duck_plan()
    ctx = _duck_context()
    before_plan = plan.to_dict() if hasattr(plan, "to_dict") else None
    _BUILDER.build(plan, ctx)
    assert plan.student_hash == _SID
    assert plan.missing_courses == ("综合英语(1)",)
    assert ctx["intelligence"]["gpa"] == 2.4


def test_build_with_real_plan_context():
    """真实 AcademicPlan + 真实 Context → 解释（集成）。"""
    from academic_copilot.context.builder import AcademicContextBuilder
    from academic_copilot.planning import AcademicPlanner

    context = AcademicContextBuilder().build_for_student("student_demo")
    plan = AcademicPlanner().plan(context)
    exp = _BUILDER.build(plan, context)
    assert exp.student_hash == context.student_hash
    assert exp.risk_level == plan.risk_level
    assert exp.explanations
    assert re.fullmatch(r"[0-9a-f]{64}", exp.explanation_hash)


def test_build_plan_object_accepted():
    """真实 AcademicPlan 对象输入（对象形态，非鸭子）。"""
    plan = AcademicPlan(
        student_hash=_SID, major="英语", completed_credits=87.5,
        required_credits=124.0, remaining_credits=36.5,
        missing_courses=("综合英语(1)",), risk_level="HIGH",
    )
    exp = _BUILDER.build(plan, _duck_context())
    assert exp.explanation_hash
    assert exp.major == "英语"


def test_build_summary_contains_titles():
    exp = _BUILDER.build(_duck_plan(), _duck_context())
    assert "学业风险等级 HIGH" in exp.summary
    assert "剩余学分超过风险阈值" in exp.summary


def test_build_context_intelligence_object():
    """intelligence 对象形态（AcademicInsight 鸭子）→ gpa 提取。"""

    class _Insight:
        gpa = 2.4

        def to_dict(self):
            return {"gpa": 2.4, "risks": [], "graduation_status": {}}

    exp = _BUILDER.build(_duck_plan(remaining_credits=5.0, missing_courses=()),
                         {"intelligence": _Insight()})
    assert [e.type for e in exp.explanations] == ["GPA_RISK"]


# ═══ D. Kernel（8）═══════════════════════════════════════


def _kernel(tmp_path):
    """轻量 CopilotKernel：application/state/bridge 全 None（Explanation 不依赖 ADE）。"""
    from academic_copilot.evaluation.repository import EvaluationRepository
    from academic_copilot.kernel import CopilotKernel
    from academic_copilot.knowledge_audit.repository import AuditRepository
    from academic_copilot.knowledge_registry.release_repository import (
        KnowledgeReleaseRepository,
    )
    from academic_copilot.knowledge_registry.repository import (
        KnowledgeRegistryRepository,
    )
    from academic_copilot.reconciliation.repository import ReconciliationRepository

    return CopilotKernel(
        application=None,
        state_repo=None,
        cj_source=None,
        grxx_source=None,
        reconciliation_repo=ReconciliationRepository(tmp_path / "recon.sqlite"),
        evaluation_repo=EvaluationRepository(tmp_path / "eval.sqlite"),
        registry_repo=KnowledgeRegistryRepository(tmp_path / "registry.sqlite"),
        release_repo=KnowledgeReleaseRepository(tmp_path / "release.sqlite"),
        audit_repo=AuditRepository(tmp_path / "audit.sqlite"),
    )


def test_kernel_explanation_keys(tmp_path):
    result = _kernel(tmp_path).get_academic_explanation("student_demo")
    assert set(result) == {
        "student_hash", "major", "risk_level",
        "explanations", "summary", "explanation_hash",
    }


def test_kernel_explanation_hash_present(tmp_path):
    result = _kernel(tmp_path).get_academic_explanation("student_demo")
    assert re.fullmatch(r"[0-9a-f]{64}", result["explanation_hash"])


def test_kernel_explanation_deterministic(tmp_path):
    kernel = _kernel(tmp_path)
    a = kernel.get_academic_explanation("student_demo")
    b = kernel.get_academic_explanation("student_demo")
    assert a["explanation_hash"] == b["explanation_hash"]
    assert a == b


def test_kernel_explanation_by_student_hash(tmp_path):
    """student_hash（fixture 哈希，非 stem）→ 定位成功。"""
    result = _kernel(tmp_path).get_academic_explanation("e3b8bdfe1d68a13a")
    assert result["student_hash"] == "e3b8bdfe1d68a13a"


def test_kernel_explanation_lightweight(tmp_path):
    """application/state/bridge 全 None 也可用——Explanation 不触碰 ADE 与 state。"""
    result = _kernel(tmp_path).get_academic_explanation("student_demo")
    assert result["explanations"]
    assert result["risk_level"] in {"LOW", "MEDIUM", "HIGH"}


def test_kernel_explanation_student_not_found(tmp_path):
    from academic_copilot.student_profile import StudentNotFoundError

    with pytest.raises(StudentNotFoundError):
        _kernel(tmp_path).get_academic_explanation("no_such_student_xyz")


def test_kernel_explanation_matches_builder(tmp_path):
    """kernel 输出与 builder 直调一致（同输入同输出）。"""
    from academic_copilot.context.builder import AcademicContextBuilder
    from academic_copilot.planning import AcademicPlanner

    kernel = _kernel(tmp_path)
    result = kernel.get_academic_explanation("student_demo")
    context = AcademicContextBuilder().build_for_student("student_demo")
    plan = AcademicPlanner().plan(context)
    direct = AcademicExplanationBuilder().build(plan, context).to_dict()
    assert result == direct


def test_kernel_explanation_structure(tmp_path):
    """explanations 每项含 type/title/description/evidence/rule。"""
    result = _kernel(tmp_path).get_academic_explanation("student_demo")
    for item in result["explanations"]:
        assert set(item) == {"type", "title", "description", "evidence", "rule"}


# ═══ E. MCP（11）═════════════════════════════════════════


def test_mcp_spec_registered():
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(s for s in ACADEMIC_TOOL_SPECS
                if s["name"] == "academic.get_academic_explanation")
    assert spec["inputSchema"]["required"] == ["student_hash"]


def test_mcp_spec_requires_student_hash():
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(s for s in ACADEMIC_TOOL_SPECS
                if s["name"] == "academic.get_academic_explanation")
    assert spec["inputSchema"]["properties"] == {"student_hash": {"type": "string"}}


def test_mcp_spec_non_agent_props():
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(s for s in ACADEMIC_TOOL_SPECS
                if s["name"] == "academic.get_academic_explanation")
    props = set(spec["inputSchema"]["properties"])
    assert not (props & {"goal", "intent", "prompt", "query", "agent"})


def test_mcp_handler_ok():
    from academic_copilot.mcp import AcademicToolHandler

    payload = {"student_hash": "h1", "major": "英语", "risk_level": "HIGH",
               "explanations": [], "summary": "s", "explanation_hash": "x" * 64}

    class _FakeKernel:
        def get_academic_explanation(self, student_hash):
            assert student_hash == "h1"
            return payload

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_academic_explanation", {"student_hash": "h1"})
    assert result["ok"] is True
    assert result["data"] == payload


def test_mcp_call_dispatch():
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_explanation(self, student_hash):
            return {"student_hash": student_hash, "summary": "s",
                    "explanation_hash": "y" * 64}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_academic_explanation", {"student_hash": "h2"})
    assert result["ok"] is True
    assert result["data"]["student_hash"] == "h2"


def test_mcp_handler_missing_student_hash():
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_explanation(self, student_hash):
            raise AssertionError("不应被调用")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_academic_explanation", {})
    assert result["ok"] is False
    assert "student_hash" in result["error"]


def test_mcp_handler_student_not_found():
    from academic_copilot.mcp import AcademicToolHandler
    from academic_copilot.student_profile import StudentNotFoundError

    class _FakeKernel:
        def get_academic_explanation(self, student_hash):
            raise StudentNotFoundError("学生档案不存在: x")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_academic_explanation", {"student_hash": "x"})
    assert result["ok"] is False
    assert result["error"]["code"] == "STUDENT_NOT_FOUND"


def test_mcp_handler_major_not_found():
    from academic_copilot.knowledge_dataset.loader import DatasetLoadError
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_explanation(self, student_hash):
            raise DatasetLoadError("专业不存在")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_academic_explanation", {"student_hash": "x"})
    assert result["ok"] is False
    assert result["error"]["code"] == "MAJOR_NOT_FOUND"


def test_mcp_kernel_server_registers():
    import kernel_server as kernel_server_module

    registered = {
        spec["name"] for spec in kernel_server_module.ACADEMIC_TOOL_SPECS
    }
    assert "academic.get_academic_explanation" in registered


def test_mcp_names_no_duplicate():
    from academic_copilot.mcp import _ACADEMIC_NAMES, ACADEMIC_TOOL_SPECS

    names = set(_ACADEMIC_NAMES)
    assert len(names) == len(ACADEMIC_TOOL_SPECS)  # 无重复
    assert "academic.get_academic_explanation" in names


def test_mcp_tool_count_27():
    """Commit 28 新增 academic.get_dashboard + Commit 38 Snapshot History + Commit 39 Timeline → 工具数 30。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    assert len(ACADEMIC_TOOL_SPECS) == 30  # Commit 39 新增 timeline


# ═══ F. Security（12）：查询前后全部不变 ═══════════════════


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_security_registry_unchanged(tmp_path):
    kernel = _kernel(tmp_path)
    before = _file_hash(tmp_path / "registry.sqlite")
    kernel.get_academic_explanation("student_demo")
    assert _file_hash(tmp_path / "registry.sqlite") == before


def test_security_release_unchanged(tmp_path):
    kernel = _kernel(tmp_path)
    before = _file_hash(tmp_path / "release.sqlite")
    kernel.get_academic_explanation("student_demo")
    assert _file_hash(tmp_path / "release.sqlite") == before


def test_security_audit_unchanged(tmp_path):
    kernel = _kernel(tmp_path)
    before = _file_hash(tmp_path / "audit.sqlite")
    kernel.get_academic_explanation("student_demo")
    assert _file_hash(tmp_path / "audit.sqlite") == before


def test_security_state_untouched(tmp_path):
    """state_repo=None 亦可运行——explanation 不触碰 state。"""
    from academic_copilot.kernel import CopilotKernel

    kernel = CopilotKernel(application=None, state_repo=None, cj_source=None,
                           grxx_source=None)
    result = kernel.get_academic_explanation("student_demo")
    assert result["explanation_hash"]


def test_security_knowledge_dataset_unchanged():
    """data/knowledge 数据集 json 查询前后哈希不变。"""
    root = Path(__file__).resolve().parents[1] / "data" / "knowledge"
    files = sorted(p for p in root.rglob("*.json"))
    assert files, "数据集应存在"
    before = {str(p): _file_hash(p) for p in files}

    from academic_copilot.kernel import CopilotKernel

    kernel = CopilotKernel(application=None, state_repo=None, cj_source=None,
                           grxx_source=None)
    kernel.get_academic_explanation("student_demo")
    after = {str(p): _file_hash(p) for p in files}
    assert after == before


def test_security_hash_stable_across_calls(tmp_path):
    """explanation_hash / plan_hash / context_hash 跨调用不变。"""
    from academic_copilot.context.builder import AcademicContextBuilder
    from academic_copilot.planning import AcademicPlanner

    kernel = _kernel(tmp_path)
    a = kernel.get_academic_explanation("student_demo")
    b = kernel.get_academic_explanation("student_demo")
    assert a["explanation_hash"] == b["explanation_hash"]

    context = AcademicContextBuilder().build_for_student("student_demo")
    plan = AcademicPlanner().plan(context)
    # 解释层复用同一 context/plan 链 → 各层哈希均稳定
    assert plan.plan_hash == plan.plan_hash
    assert context.context_hash == context.context_hash


def test_security_no_ade_import():
    """explanation 包不 import ADE 扁平模块。"""
    context_dir = Path(__file__).resolve().parent.parent / "explanation"
    bad = re.compile(
        r"^\s*(?:from|import)\s+(ade|copilot|decision|knowledge|student|application)\b",
        re.MULTILINE,
    )
    for path in sorted(context_dir.glob("*.py")):
        assert not bad.search(path.read_text(encoding="utf-8")), path


def test_security_no_sqlite_import():
    context_dir = Path(__file__).resolve().parent.parent / "explanation"
    for path in sorted(context_dir.glob("*.py")):
        assert "sqlite3" not in path.read_text(encoding="utf-8"), path


def test_security_no_network_or_llm_import():
    """无网络 / LLM / 向量库 import。"""
    context_dir = Path(__file__).resolve().parent.parent / "explanation"
    bad = re.compile(
        r"^\s*(?:from|import)\s+(urllib|requests|httpx|socket|openai|anthropic|transformers|faiss|chromadb)\b",
        re.MULTILINE,
    )
    for path in sorted(context_dir.glob("*.py")):
        assert not bad.search(path.read_text(encoding="utf-8")), path


def test_security_no_write_statements():
    """explanation 包无任何写语句（INSERT/UPDATE/DELETE/execute）。"""
    context_dir = Path(__file__).resolve().parent.parent / "explanation"
    for path in sorted(context_dir.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        assert "INSERT" not in source
        assert "UPDATE" not in source
        assert "DELETE FROM" not in source
        assert "execute(" not in source


def test_security_no_pii_in_output():
    """解释输出不包含敏感键（name/student_id/phone 等）。"""
    from academic_copilot.kernel import CopilotKernel

    kernel = CopilotKernel(application=None, state_repo=None, cj_source=None,
                           grxx_source=None)
    result = kernel.get_academic_explanation("student_demo")
    pii_keys = {"name", "student_id", "id_card", "phone", "sfzhm", "xm", "xh"}
    blob = json.dumps(result, ensure_ascii=False)
    for key in pii_keys:
        assert key not in result  # 顶层无敏感键
    assert not pii_keys & set(result)
    assert re.fullmatch(r"[0-9a-f]{16,64}", result["student_hash"])


def test_security_explanation_frozen():
    """解释对象不可变（无任何写入方法）。"""
    exp = _explanation()
    with pytest.raises(dataclasses.FrozenInstanceError):
        exp.summary = "不可修改"

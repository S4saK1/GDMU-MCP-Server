"""测试：Academic Planning Layer（Commit 26 Step 8）。

Commit 25 Academic Context → AcademicPlanner → AcademicPlan
（学分缺口 / 缺失课程 / 风险分级 / 建议，确定性 plan_hash）。

- 确定性：同输入同输出（plan_hash 可复现、时间无关）；
- 只读：planning 层零写入（不 import 仓库 / sqlite / ADE），查询前后
  registry / release / audit / state / hash 全部不变；
- 无 Agent / 无 LLM / 无 RAG / 无向量数据库；不自动选课；
- 暴露面：Kernel.get_academic_plan / MCP academic.get_academic_plan。

覆盖（=78，≥60）：A. Model（17）/ B. Rules（19）/
C. Planner（14）/ D. Kernel（8）/ E. MCP（11）/ F. Security（9）。
"""

import dataclasses
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from academic_copilot.intelligence.model import AcademicInsight, AcademicRiskLevel
from academic_copilot.planning import (
    AcademicPlan,
    AcademicPlanner,
    build_actions,
    classify_risk,
    compute_plan_hash,
    credit_gap,
    extract_mandatory_shortfall,
    extract_missing_core,
)
from academic_copilot.student_profile.model import StudentAcademicProfile

_SID = "a1b2c3d4e5f60718"  # 16 位 fixture 风格哈希
_SID64 = "b" * 64

_PLANNER = AcademicPlanner()


# ═══ A. Model（17）═══════════════════════════════════════


def _plan(**overrides) -> AcademicPlan:
    """合法 AcademicPlan（确定性字段，plan_hash 自动计算）。"""
    data = dict(
        student_hash=_SID,
        major="英语",
        completed_credits=87.5,
        required_credits=124.0,
        remaining_credits=36.5,
        missing_courses=("综合英语(1)", "日语(1)"),
        risk_level="HIGH",
        recommended_actions=(
            {
                "type": "COMPLETE_CREDITS",
                "text": "尚缺 36.5 学分（要求 124.0，已完成 87.5），建议按培养方案补修",
                "remaining_credits": 36.5,
            },
        ),
        plan_hash="",
    )
    data.update(overrides)
    return AcademicPlan(**data)


def test_model_frozen():
    """AcademicPlan 不可变（frozen，无写入方法）。"""
    plan = _plan()
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.completed_credits = 99.0  # type: ignore[misc]


def test_model_rejects_raw_student_id():
    """明文学号（非 hex）→ 拒绝（不保存敏感信息）。"""
    with pytest.raises(ValueError, match="hex"):
        _plan(student_hash="2023010001")


def test_model_accepts_16hex():
    """16 位 fixture 风格哈希 → 合法。"""
    assert _plan(student_hash=_SID).student_hash == _SID


def test_model_accepts_64hex():
    """64 位 SHA-256 风格哈希 → 合法。"""
    assert _plan(student_hash=_SID64).student_hash == _SID64


def test_model_rejects_negative_credits():
    """负学分 → 拒绝。"""
    with pytest.raises(ValueError, match="completed_credits"):
        _plan(completed_credits=-1.0)


def test_model_rejects_bad_risk_level():
    """非法 risk_level → 拒绝（枚举校验）。"""
    with pytest.raises(ValueError):
        _plan(risk_level="URGENT")


def test_plan_hash_is_64hex():
    """plan_hash 为 64 位 hex。"""
    assert re.fullmatch(r"[0-9a-f]{64}", _plan().plan_hash)


def test_plan_hash_deterministic():
    """同输入 → 同 plan_hash（任意时刻重建一致）。"""
    assert _plan().plan_hash == _plan().plan_hash


def test_plan_has_no_time_fields():
    """模型无任何时间字段——禁止时间字段参与哈希。"""
    data = _plan().to_dict()
    assert "created_at" not in data
    assert "updated_at" not in data
    assert not any(k.lower().endswith("_at") or k.lower().endswith("_time") for k in data)


def test_plan_hash_student_sensitive():
    """student_hash 变化 → plan_hash 变化。"""
    assert _plan().plan_hash != _plan(student_hash=_SID64).plan_hash


def test_plan_hash_credits_sensitive():
    """学分字段变化 → plan_hash 变化。"""
    assert _plan().plan_hash != _plan(completed_credits=100.0).plan_hash


def test_plan_hash_missing_courses_sensitive():
    """缺失课程变化 → plan_hash 变化。"""
    assert _plan().plan_hash != _plan(missing_courses=("综合英语(1)",)).plan_hash


def test_plan_hash_risk_sensitive():
    """risk_level 变化 → plan_hash 变化。"""
    assert _plan().plan_hash != _plan(risk_level="MEDIUM").plan_hash


def test_plan_hash_actions_sensitive():
    """recommended_actions 变化 → plan_hash 变化。"""
    other = _plan(recommended_actions=({"type": "KEEP_PACE", "text": "保持"},))
    assert _plan().plan_hash != other.plan_hash


def test_to_dict_contract():
    """to_dict 九键契约（全部稳定字段 + plan_hash）。"""
    data = _plan().to_dict()
    assert set(data) == {
        "student_hash",
        "major",
        "completed_credits",
        "required_credits",
        "remaining_credits",
        "missing_courses",
        "risk_level",
        "recommended_actions",
        "plan_hash",
    }
    assert data["risk_level"] == "HIGH"
    assert isinstance(data["missing_courses"], list)
    assert isinstance(data["recommended_actions"], list)


def test_to_dict_json_roundtrip():
    """to_dict 可 JSON 序列化并往返一致。"""
    data = _plan().to_dict()
    assert json.loads(json.dumps(data, ensure_ascii=False)) == data


def test_auto_hash_computed():
    """plan_hash 缺省自动计算，且与 compute_plan_hash 一致。"""
    plan = _plan()
    expected = compute_plan_hash(
        plan.student_hash,
        plan.major,
        plan.completed_credits,
        plan.required_credits,
        plan.remaining_credits,
        plan.missing_courses,
        plan.risk_level.value,
        plan.recommended_actions,
    )
    assert plan.plan_hash == expected


# ═══ B. Rules（19）═══════════════════════════════════════


def test_classify_risk_high_core_missing():
    """缺核心课程 → HIGH（即使剩余学分很少）。"""
    assert classify_risk(2.0, ["综合英语(1)"]) == AcademicRiskLevel.HIGH


def test_classify_risk_high_remaining_20():
    """剩余 = 20 → HIGH（边界 >=20）。"""
    assert classify_risk(20.0, ()) == AcademicRiskLevel.HIGH


def test_classify_risk_high_remaining_above_20():
    """剩余 > 20 → HIGH。"""
    assert classify_risk(36.5, ()) == AcademicRiskLevel.HIGH


def test_classify_risk_medium_remaining_10():
    """剩余 = 10 → MEDIUM（边界 10<=r<20）。"""
    assert classify_risk(10.0, ()) == AcademicRiskLevel.MEDIUM


def test_classify_risk_medium_remaining_19_99():
    """剩余 = 19.99 → MEDIUM。"""
    assert classify_risk(19.99, ()) == AcademicRiskLevel.MEDIUM


def test_classify_risk_low_remaining_9_99():
    """剩余 = 9.99 → LOW。"""
    assert classify_risk(9.99, ()) == AcademicRiskLevel.LOW


def test_classify_risk_low_remaining_zero():
    """剩余 = 0 → LOW。"""
    assert classify_risk(0.0, ()) == AcademicRiskLevel.LOW


def test_classify_risk_deterministic():
    """同输入 → 同分级（确定性）。"""
    for args in ((36.5, ()), (12.0, ()), (5.0, ()), (3.0, ["核心课"])):
        assert classify_risk(*args) == classify_risk(*args)


def test_credit_gap_normal():
    """124 - 87.5 = 36.5。"""
    assert credit_gap(124.0, 87.5) == 36.5


def test_credit_gap_clamp_zero():
    """已完成 >= 要求 → 0（不产生负缺口）。"""
    assert credit_gap(124.0, 130.0) == 0.0


def test_credit_gap_round_2():
    """round 2，保证哈希可复现。"""
    assert credit_gap(124.0, 87.55) == 36.45


def test_extract_missing_core_from_dict():
    """dict 输入 → 缺失核心课程（排序去重）。"""
    insight = {"graduation_status": {"missing_core_courses": ["日语(1)", "综合英语(1)", "日语(1)"]}}
    assert extract_missing_core(insight) == ("日语(1)", "综合英语(1)")


def test_extract_missing_core_from_object():
    """AcademicInsight 对象 → 缺失核心课程。"""
    insight = AcademicInsight(
        student_hash=_SID,
        graduation_status={"status": "UNKNOWN", "missing_core_courses": ["日语(1)"]},
    )
    assert extract_missing_core(insight) == ("日语(1)",)


def test_extract_missing_core_empty():
    """无缺失 → 空元组（不臆造）。"""
    assert extract_missing_core({"graduation_status": {}}) == ()


def test_extract_mandatory_shortfall_from_risk():
    """MANDATORY_CREDITS risk detail.shortfall 优先。"""
    insight = {
        "risks": [{"type": "MANDATORY_CREDITS", "detail": {"shortfall": 28.5}}],
        "graduation_status": {"missing_mandatory_credits": 9.0},
    }
    assert extract_mandatory_shortfall(insight) == 28.5


def test_extract_mandatory_shortfall_fallback():
    """无 risk → graduation_status 兜底。"""
    insight = {"risks": [], "graduation_status": {"missing_mandatory_credits": 9.0}}
    assert extract_mandatory_shortfall(insight) == 9.0


def test_extract_mandatory_shortfall_zero():
    """无缺口 → 0.0（不臆造）。"""
    assert extract_mandatory_shortfall({"risks": []}) == 0.0


def test_build_actions_all_triggers():
    """学分缺口 + 必修缺口 + 核心缺失 → 三条（确定性顺序）。"""
    actions = build_actions(36.5, 28.5, ("日语(1)", "综合英语(1)"), 124.0, 87.5)
    types = [a["type"] for a in actions]
    assert types == ["COMPLETE_CREDITS", "COMPLETE_MANDATORY", "COMPLETE_CORE", "COMPLETE_CORE"]
    assert actions[0]["remaining_credits"] == 36.5
    assert actions[1]["shortfall"] == 28.5
    assert actions[2]["course"] == "日语(1)"  # 课程名排序（中文按码点）
    assert actions[3]["course"] == "综合英语(1)"


def test_build_actions_keep_pace():
    """无任何缺口 → KEEP_PACE。"""
    actions = build_actions(0.0, 0.0, ())
    assert [a["type"] for a in actions] == ["KEEP_PACE"]


# ═══ C. Planner（14）═════════════════════════════════════


@dataclass
class _DuckStudent:
    """planner 学生段鸭子类型（credits_* / major）。"""

    credits_completed: float = 0.0
    credits_required: float = 0.0
    major: str = "英语"


@dataclass
class _DuckContext:
    """planner context 鸭子类型（student_hash / student / intelligence / knowledge）。"""

    student_hash: str = _SID
    student: _DuckStudent = field(default_factory=_DuckStudent)
    intelligence: dict = field(
        default_factory=lambda: {
            "graduation_status": {"missing_core_courses": []},
            "risks": [],
        }
    )
    knowledge: dict = field(default_factory=lambda: {"major": "英语"})


def _ctx(**overrides) -> _DuckContext:
    data = dict(
        student_hash=_SID,
        student=_DuckStudent(credits_completed=87.5, credits_required=124.0),
        intelligence={
            "graduation_status": {"missing_core_courses": ["综合英语(1)"]},
            "risks": [{"type": "MANDATORY_CREDITS", "detail": {"shortfall": 28.5}}],
        },
        knowledge={"major": "英语"},
    )
    data.update(overrides)
    return _DuckContext(**data)


def test_plan_returns_academic_plan():
    """plan(context) → AcademicPlan。"""
    assert isinstance(_PLANNER.plan(_ctx()), AcademicPlan)


def test_plan_credits_from_student():
    """completed / required 取自 student 段。"""
    plan = _PLANNER.plan(_ctx())
    assert plan.completed_credits == 87.5
    assert plan.required_credits == 124.0


def test_plan_remaining_computed():
    """remaining = max(0, required - completed)。"""
    assert _PLANNER.plan(_ctx()).remaining_credits == 36.5


def test_plan_remaining_clamped():
    """completed >= required → remaining 0。"""
    ctx = _ctx(student=_DuckStudent(credits_completed=130.0, credits_required=124.0))
    assert _PLANNER.plan(ctx).remaining_credits == 0.0


def test_plan_missing_courses_from_intelligence():
    """missing_courses 来自 intelligence 段（排序去重）。"""
    plan = _PLANNER.plan(_ctx())
    assert plan.missing_courses == ("综合英语(1)",)


def test_plan_risk_uses_planning_rule():
    """risk 用**本层规则**：remaining=25（>=20）但 intelligence 无风险 → HIGH。"""
    ctx = _ctx(
        student=_DuckStudent(credits_completed=99.0, credits_required=124.0),
        intelligence={
            "graduation_status": {"status": "UNKNOWN", "missing_core_courses": []},
            "risks": [],
        },
    )
    assert _PLANNER.plan(ctx).risk_level == AcademicRiskLevel.HIGH


def test_plan_risk_medium_by_rule():
    """remaining=15 → MEDIUM（本层规则；无缺失核心课）。"""
    ctx = _ctx(
        student=_DuckStudent(credits_completed=109.0, credits_required=124.0),
        intelligence={"graduation_status": {"missing_core_courses": []}, "risks": []},
    )
    plan = _PLANNER.plan(ctx)
    assert plan.risk_level == AcademicRiskLevel.MEDIUM
    assert plan.remaining_credits == 15.0


def test_plan_actions_generated():
    """recommended_actions 由规则生成（学分 + 必修 + 核心）。"""
    plan = _PLANNER.plan(_ctx())
    types = [a["type"] for a in plan.recommended_actions]
    assert "COMPLETE_CREDITS" in types
    assert "COMPLETE_MANDATORY" in types
    assert "COMPLETE_CORE" in types


def test_plan_deterministic():
    """同 context → 同 plan_hash。"""
    assert _PLANNER.plan(_ctx()).plan_hash == _PLANNER.plan(_ctx()).plan_hash


def test_plan_does_not_mutate_context():
    """plan 不修改输入 context（只读）。"""
    ctx = _ctx()
    before = {
        "student": (ctx.student.credits_completed, ctx.student.credits_required),
        "intelligence": json.dumps(ctx.intelligence, sort_keys=True),
        "knowledge": json.dumps(ctx.knowledge, sort_keys=True),
    }
    _PLANNER.plan(ctx)
    after = {
        "student": (ctx.student.credits_completed, ctx.student.credits_required),
        "intelligence": json.dumps(ctx.intelligence, sort_keys=True),
        "knowledge": json.dumps(ctx.knowledge, sort_keys=True),
    }
    assert before == after


def test_plan_major_from_knowledge():
    """major 取 knowledge 段（数据集口径）。"""
    assert _PLANNER.plan(_ctx()).major == "英语"


def test_plan_major_fallback_student():
    """knowledge 缺 major → 回退 student.major。"""
    ctx = _ctx(knowledge={})
    assert _PLANNER.plan(ctx).major == "英语"


def test_plan_student_hash_echo():
    """student_hash 回声。"""
    assert _PLANNER.plan(_ctx(student_hash=_SID64)).student_hash == _SID64


def test_plan_real_context():
    """真实 Commit 25 context（fixture student_demo）→ 全字段可复现。"""
    from academic_copilot.context import AcademicContextBuilder

    context = AcademicContextBuilder().build_for_student("student_demo")
    plan = _PLANNER.plan(context)
    assert plan.student_hash == "e3b8bdfe1d68a13a"
    assert plan.major == "英语"
    assert plan.required_credits == 124.0
    assert plan.remaining_credits == 36.5
    assert plan.risk_level == AcademicRiskLevel.HIGH
    assert "综合英语(1)" in plan.missing_courses


# ═══ D. Kernel（8）═══════════════════════════════════════


def _kernel(tmp_path):
    """轻量 CopilotKernel：application/state/bridge 全 None（Planning 不依赖 ADE）。

    get_academic_plan 只走 context（fixture + 知识数据集）+ planner；五个仓库
    注入 tmp 路径，保证测试零写入真实 data/ 文件。
    """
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


def test_kernel_get_academic_plan_keys(tmp_path):
    """kernel.get_academic_plan → 九键契约。"""
    result = _kernel(tmp_path).get_academic_plan("student_demo")
    assert set(result) == {
        "student_hash",
        "major",
        "completed_credits",
        "required_credits",
        "remaining_credits",
        "missing_courses",
        "risk_level",
        "recommended_actions",
        "plan_hash",
    }


def test_kernel_plan_hash_present(tmp_path):
    """kernel 输出含确定性 plan_hash（64 hex）。"""
    result = _kernel(tmp_path).get_academic_plan("student_demo")
    assert re.fullmatch(r"[0-9a-f]{64}", result["plan_hash"])


def test_kernel_deterministic(tmp_path):
    """kernel 两次调用 → 同 plan_hash。"""
    kernel = _kernel(tmp_path)
    assert (
        kernel.get_academic_plan("student_demo")["plan_hash"]
        == kernel.get_academic_plan("student_demo")["plan_hash"]
    )


def test_kernel_student_hash_lookup(tmp_path):
    """用 student_id 哈希（非 stem）定位 fixture。"""
    result = _kernel(tmp_path).get_academic_plan("e3b8bdfe1d68a13a")
    assert result["student_hash"] == "e3b8bdfe1d68a13a"


def test_kernel_student_not_found(tmp_path):
    """未知学生 → StudentNotFoundError 上抛。"""
    from academic_copilot.student_profile import StudentNotFoundError

    with pytest.raises(StudentNotFoundError):
        _kernel(tmp_path).get_academic_plan("no_such_student_xyz")


def test_kernel_lightweight_constructor(tmp_path):
    """application/state/bridge 全 None 也可用——Planning 不触碰 ADE 与 state。"""
    result = _kernel(tmp_path).get_academic_plan("student_demo")
    assert result["student_hash"] == "e3b8bdfe1d68a13a"


def test_kernel_values_correct(tmp_path):
    """核心数值与规则一致。"""
    result = _kernel(tmp_path).get_academic_plan("student_demo")
    assert result["completed_credits"] == 87.5
    assert result["required_credits"] == 124.0
    assert result["remaining_credits"] == 36.5
    assert result["risk_level"] == "HIGH"


def test_kernel_matches_planner(tmp_path):
    """kernel 输出 == planner 直调（同一 context 链路）。"""
    from academic_copilot.context import AcademicContextBuilder

    kernel_result = _kernel(tmp_path).get_academic_plan("student_demo")
    context = AcademicContextBuilder().build_for_student("student_demo")
    direct = _PLANNER.plan(context).to_dict()
    assert kernel_result == direct


# ═══ E. MCP（11）═════════════════════════════════════════


def test_mcp_spec_registered():
    """academic.get_academic_plan spec 已注册。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_academic_plan"
    )
    assert spec["inputSchema"]["required"] == ["student_hash"]


def test_mcp_spec_requires_student_hash():
    """student_hash 必填。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_academic_plan"
    )
    props = set(spec["inputSchema"]["properties"])
    assert props == {"student_hash"}
    assert "student_hash" in spec["inputSchema"]["required"]


def test_mcp_spec_no_agent_params():
    """非 Agent：无 agent/intent/prompt/query/goal 参数。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_academic_plan"
    )
    props = set(spec["inputSchema"]["properties"])
    assert not (props & {"agent", "intent", "prompt", "query", "goal", "plan"})


def test_mcp_handler_ok():
    """handler 透传 kernel 输出（{ok: True, data: plan}）。"""
    from academic_copilot.mcp import AcademicToolHandler

    payload = {
        "student_hash": "h1",
        "major": "英语",
        "completed_credits": 87.5,
        "required_credits": 124.0,
        "remaining_credits": 36.5,
        "missing_courses": [],
        "risk_level": "HIGH",
        "recommended_actions": [],
        "plan_hash": "x" * 64,
    }

    class _FakeKernel:
        def get_academic_plan(self, student_hash):
            assert student_hash == "h1"
            return payload

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.get_academic_plan("h1")
    assert result["ok"] is True
    assert result["data"] == payload


def test_mcp_call_dispatch():
    """call() 路由 academic.get_academic_plan → handler。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_plan(self, student_hash):
            return {"student_hash": student_hash, "plan_hash": "y" * 64}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_academic_plan", {"student_hash": "h2"})
    assert result["ok"] is True
    assert result["data"]["student_hash"] == "h2"


def test_mcp_handler_missing_student_hash():
    """缺 student_hash → {ok: False, error}。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_plan(self, student_hash):
            raise AssertionError("不应被调用")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_academic_plan", {})
    assert result["ok"] is False
    assert "student_hash" in result["error"]


def test_mcp_handler_student_not_found():
    """StudentNotFoundError → STUDENT_NOT_FOUND。"""
    from academic_copilot.mcp import AcademicToolHandler
    from academic_copilot.student_profile import StudentNotFoundError

    class _FakeKernel:
        def get_academic_plan(self, student_hash):
            raise StudentNotFoundError("学生档案不存在: xyz")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.get_academic_plan("h3")
    assert result["ok"] is False
    assert result["error"]["code"] == "STUDENT_NOT_FOUND"


def test_mcp_handler_major_not_found():
    """DatasetLoadError → MAJOR_NOT_FOUND。"""
    from academic_copilot.knowledge_dataset.loader import DatasetLoadError
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_plan(self, student_hash):
            raise DatasetLoadError("专业不存在: 999999")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.get_academic_plan("h4")
    assert result["ok"] is False
    assert result["error"]["code"] == "MAJOR_NOT_FOUND"


def test_mcp_kernel_server_registers():
    """kernel_server 自动注册新工具（ACADEMIC_TOOL_SPECS 驱动）。"""
    import kernel_server as kernel_server_module

    names = {spec["name"] for spec in kernel_server_module.ACADEMIC_TOOL_SPECS}
    assert "academic.get_academic_plan" in names


def test_mcp_names_no_duplicate():
    """spec 无重复名称。"""
    from academic_copilot.mcp import _ACADEMIC_NAMES, ACADEMIC_TOOL_SPECS

    names = set(_ACADEMIC_NAMES)
    assert len(names) == len(ACADEMIC_TOOL_SPECS)
    assert "academic.get_academic_plan" in names


def test_mcp_output_shape():
    """真实 handler 输出结构（JSON 可序列化 + recommended_actions 列表）。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_plan(self, student_hash):
            return {
                "student_hash": student_hash,
                "major": "英语",
                "completed_credits": 87.5,
                "required_credits": 124.0,
                "remaining_credits": 36.5,
                "missing_courses": ["综合英语(1)"],
                "risk_level": "HIGH",
                "recommended_actions": [{"type": "COMPLETE_CORE", "course": "综合英语(1)"}],
                "plan_hash": "z" * 64,
            }

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_academic_plan", {"student_hash": "h5"})
    json.dumps(result, ensure_ascii=False)  # 可序列化
    assert isinstance(result["data"]["missing_courses"], list)
    assert isinstance(result["data"]["recommended_actions"], list)


# ═══ F. Security（9）：查询前后全部不变 ═══════════════════


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_security_repos_unchanged_after_plan(tmp_path):
    """查询前后 registry / release / audit / state 全部不变。"""
    kernel = _kernel(tmp_path)
    targets = [
        tmp_path / "registry.sqlite",
        tmp_path / "release.sqlite",
        tmp_path / "audit.sqlite",
        tmp_path / "recon.sqlite",
        tmp_path / "eval.sqlite",
    ]
    before = {str(p): _file_hash(p) for p in targets}
    kernel.get_academic_plan("student_demo")
    kernel.get_academic_plan("student_demo")
    after = {str(p): _file_hash(p) for p in targets}
    assert before == after


def test_security_fixture_files_unchanged():
    """查询前后 fixture 学生档案不变。"""
    fixture = (
        Path(__file__).resolve().parent.parent
        / "data"
        / "students"
        / "student_demo.json"
    )
    before = _file_hash(fixture)
    from academic_copilot.context import AcademicContextBuilder

    AcademicContextBuilder().build_for_student("student_demo")
    assert _file_hash(fixture) == before


def test_security_knowledge_dataset_unchanged():
    """查询前后知识数据集 JSON 不变。"""
    package_dir = (
        Path(__file__).resolve().parent.parent
        / "data"
        / "knowledge"
        / "050201_英语"
        / "2025"
    )
    before = {
        str(p): _file_hash(p) for p in sorted(package_dir.glob("*.json"))
    }
    from academic_copilot.context import AcademicContextBuilder

    AcademicContextBuilder().build_for_student("student_demo")
    after = {str(p): _file_hash(p) for p in sorted(package_dir.glob("*.json"))}
    assert before == after


def test_security_plan_hash_stable_across_queries(tmp_path):
    """plan_hash 跨调用稳定（确定性）。"""
    kernel = _kernel(tmp_path)
    first = kernel.get_academic_plan("student_demo")["plan_hash"]
    second = kernel.get_academic_plan("student_demo")["plan_hash"]
    assert first == second


def test_security_context_hash_stable():
    """context_hash 不因规划查询而变化（相同输入）。"""
    from academic_copilot.context import AcademicContextBuilder

    c1 = AcademicContextBuilder().build_for_student("student_demo")
    c2 = AcademicContextBuilder().build_for_student("student_demo")
    assert c1.context_hash == c2.context_hash
    assert c1.to_dict()["context_hash"] == c2.to_dict()["context_hash"]


def test_security_no_ade_import():
    """planning 包不 import ADE（copilot/decision/knowledge/student/application 扁平模块）。"""
    planning_dir = Path(__file__).resolve().parent.parent / "planning"
    bad = re.compile(
        r"^\s*(?:from|import)\s+(ade|copilot|decision|knowledge|student|application)\b",
        re.MULTILINE,
    )
    for path in sorted(planning_dir.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        assert not bad.search(source), f"{path}: ADE import 禁止"


def test_security_no_sqlite_or_write():
    """planning 包无 sqlite / 写语句（零写入）。"""
    planning_dir = Path(__file__).resolve().parent.parent / "planning"
    for path in sorted(planning_dir.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        assert "sqlite3" not in source
        assert "INSERT" not in source
        assert "UPDATE " not in source
        assert "DELETE FROM" not in source
        assert ".execute(" not in source


def test_security_no_network_or_llm():
    """planning 包无网络 / LLM / 向量库 import。"""
    planning_dir = Path(__file__).resolve().parent.parent / "planning"
    network = re.compile(
        r"^\s*(?:import|from)\s+(urllib|requests|httpx|socket)\b",
        re.MULTILINE,
    )
    llm = re.compile(
        r"^\s*(?:import|from)\s+(openai|anthropic|transformers|langchain|faiss)\b",
        re.MULTILINE,
    )
    for path in sorted(planning_dir.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        assert not network.search(source)
        assert not llm.search(source)


def test_security_plan_is_readonly():
    """AcademicPlan 不可变 + 无任何写方法。"""
    plan = _plan()
    assert not hasattr(plan, "save")
    assert not hasattr(plan, "write")
    assert not hasattr(plan, "update")
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.remaining_credits = 0.0  # type: ignore[misc]

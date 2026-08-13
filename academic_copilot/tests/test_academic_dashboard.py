"""测试：Academic Dashboard View Layer（Commit 28 Step 8）。

Commit 25 Context + Commit 26 Plan + Commit 27 Explanation + StudentProfile
→ AcademicDashboardBuilder → AcademicDashboard（学生视角综合展示）。

- 确定性：同输入同输出（dashboard_hash 可复现、时间无关）；
- 只组合不重算：GPA / 风险 / 毕业状态全部回声既有层；
- 只读：dashboard 层零写入（不 import 仓库 / sqlite / ADE），查询前后
  registry / release / audit / state / knowledge 全部不变；
- 无 Agent / 无 LLM / 无 RAG / 无向量数据库；无自动决策 / 选课 / 改成绩；
- 暴露面：Kernel.get_academic_dashboard / MCP academic.get_dashboard /
  CLI scripts/academic_dashboard.py。

覆盖（=64，≥60）：A. Model（10）/ B. Builder（15）/
C. Formatter（10）/ D. Kernel（10）/ E. MCP（10）/ F. Security（9）。
"""

import dataclasses
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from academic_copilot.dashboard import (
    AcademicDashboard,
    AcademicDashboardBuilder,
    compute_dashboard_hash,
    format_dashboard_markdown,
)
from academic_copilot.intelligence.model import AcademicRiskLevel

_SID = "a1b2c3d4e5f60718"  # 16 位 fixture 风格哈希
_HASH64 = "a" * 64

_BUILDER = AcademicDashboardBuilder()


# ── 鸭子输入（builder 组合测试）──────────────────────────


@dataclass
class _DuckStudentProfile:
    """student_profile 段鸭子（profile_hash）。"""

    profile_hash: str = _HASH64


@dataclass
class _DuckContext:
    """context 鸭子（context_hash / intelligence / student）。"""

    student_hash: str = _SID
    context_hash: str = "b" * 64
    intelligence: dict = field(
        default_factory=lambda: {
            "gpa": 2.4,
            "graduation_status": {"status": "UNKNOWN"},
        }
    )
    student: _DuckStudentProfile = field(default_factory=_DuckStudentProfile)


@dataclass
class _DuckPlan:
    """plan 鸭子（plan_hash / credits / risk / recommendations）。"""

    student_hash: str = _SID
    major: str = "英语"
    completed_credits: float = 87.5
    required_credits: float = 124.0
    remaining_credits: float = 36.5
    missing_courses: tuple = ("综合英语(1)",)
    risk_level: str = "HIGH"
    recommended_actions: tuple = (
        {"type": "COMPLETE_CREDITS", "text": "尚缺 36.5 学分，建议按培养方案补修"},
    )
    plan_hash: str = "c" * 64


@dataclass
class _DuckExplanation:
    """explanation 鸭子（explanation_hash / explanations / summary）。"""

    explanation_hash: str = "d" * 64
    explanations: tuple = (
        {"type": "CREDIT_GAP", "title": "剩余学分超过风险阈值",
         "description": "剩余学分 36.5 达到或超过风险阈值 20",
         "evidence": {}, "rule": "explanation.rules:credit_gap"},
    )
    summary: str = "学业风险等级 HIGH。共识别 1 项需关注：剩余学分超过风险阈值。"


def _duck_student_profile(**overrides) -> _DuckStudentProfile:
    data = dict(profile_hash=_HASH64)
    data.update(overrides)
    return _DuckStudentProfile(**data)


def _duck_context(**overrides) -> _DuckContext:
    data = dict()
    data.update(overrides)
    return _DuckContext(**data)


def _duck_plan(**overrides) -> _DuckPlan:
    data = dict()
    data.update(overrides)
    return _DuckPlan(**data)


def _duck_explanation(**overrides) -> _DuckExplanation:
    data = dict()
    data.update(overrides)
    return _DuckExplanation(**data)


def _dashboard(**overrides) -> AcademicDashboard:
    """builder 组装出的标准 dashboard（默认鸭子输入）。"""
    return _BUILDER.build(
        _duck_student_profile(), _duck_context(), _duck_plan(), _duck_explanation()
    )


# ═══ A. Model（10）═══════════════════════════════════════


def test_model_frozen():
    """frozen dataclass（immutable）。"""
    dash = _dashboard()
    with pytest.raises(dataclasses.FrozenInstanceError):
        dash.major = "其他专业"


def test_model_rejects_raw_student_id():
    """明文学号（非 hex）→ 拒绝（不保存敏感信息）。"""
    with pytest.raises(ValueError):
        AcademicDashboard(
            student_hash="2023010001", major="英语",
            dashboard_hash=_HASH64,
        )


def test_model_requires_dashboard_hash():
    """dashboard_hash 缺失/非 64hex → 拒绝（builder 必须计算传入）。"""
    with pytest.raises(ValueError):
        AcademicDashboard(student_hash=_SID, major="英语", dashboard_hash="")
    with pytest.raises(ValueError):
        AcademicDashboard(student_hash=_SID, major="英语", dashboard_hash="short")


def test_dashboard_hash_is_64hex():
    assert re.fullmatch(r"[0-9a-f]{64}", _dashboard().dashboard_hash)


def test_dashboard_hash_deterministic():
    assert _dashboard().dashboard_hash == _dashboard().dashboard_hash


def test_dashboard_hash_five_tuple():
    """hash 输入 = student_hash + 四个既有哈希（五元组）。"""
    expected = compute_dashboard_hash(_SID, _HASH64, "b" * 64, "c" * 64, "d" * 64)
    assert _dashboard().dashboard_hash == expected


def test_dashboard_hash_input_sensitive():
    """任一哈希输入变化 → dashboard_hash 变化。"""
    base = _dashboard().dashboard_hash
    assert _BUILDER.build(
        _duck_student_profile(profile_hash="e" * 64), _duck_context(),
        _duck_plan(), _duck_explanation()
    ).dashboard_hash != base
    assert _BUILDER.build(
        _duck_student_profile(), _duck_context(context_hash="f" * 64),
        _duck_plan(), _duck_explanation()
    ).dashboard_hash != base
    assert _BUILDER.build(
        _duck_student_profile(), _duck_context(),
        _duck_plan(plan_hash="g" * 64), _duck_explanation()
    ).dashboard_hash != base
    assert _BUILDER.build(
        _duck_student_profile(), _duck_context(), _duck_plan(),
        _duck_explanation(explanation_hash="h" * 64)
    ).dashboard_hash != base


def test_to_dict_contract():
    """to_dict 十一键契约（无时间戳）。"""
    data = _dashboard().to_dict()
    assert set(data) == {
        "student_hash", "major", "academic_status", "credits", "gpa",
        "risk_level", "risk_summary", "plan_summary", "explanations",
        "recommendations", "dashboard_hash",
    }
    assert not (set(data) & {"created_at", "timestamp", "updated_at"})


def test_to_dict_json_roundtrip():
    data = _dashboard().to_dict()
    assert json.loads(json.dumps(data, ensure_ascii=False)) == data


def test_no_pii_keys():
    """输出无敏感键（name / student_id / id_card / phone）。"""
    data = _dashboard().to_dict()
    assert not (set(data) & {"name", "student_id", "id_card", "phone", "sfzhm"})


# ═══ B. Builder（15）═════════════════════════════════════


def test_build_returns_dashboard():
    dash = _dashboard()
    assert isinstance(dash, AcademicDashboard)


def test_build_field_echo():
    """student_hash / major / risk_level 回声 plan。"""
    dash = _dashboard()
    assert dash.student_hash == _SID
    assert dash.major == "英语"
    assert dash.risk_level == AcademicRiskLevel.HIGH


def test_build_credits_from_plan():
    """credits 三数字回声 plan。"""
    dash = _dashboard()
    assert dash.credits == {
        "completed_credits": 87.5,
        "required_credits": 124.0,
        "remaining_credits": 36.5,
    }


def test_build_gpa_from_context():
    """gpa 回声 context.intelligence（不重算）。"""
    assert _dashboard().gpa == 2.4


def test_build_gpa_none_echo():
    """无数值成绩 → gpa None（不伪造）。"""
    dash = _BUILDER.build(
        _duck_student_profile(),
        _duck_context(intelligence={"gpa": None, "graduation_status": {}}),
        _duck_plan(), _duck_explanation(),
    )
    assert dash.gpa is None


def test_build_academic_status_echo():
    """academic_status 回声 graduation_status.status（UNKNOWN 不伪造）。"""
    assert _dashboard().academic_status == "UNKNOWN"


def test_build_risk_summary_from_explanation():
    """risk_summary 复用 explanation.summary（不重写）。"""
    assert _dashboard().risk_summary == _duck_explanation().summary


def test_build_plan_summary_deterministic():
    """plan_summary 确定性模板（剩余学分/缺失课程/建议数）。"""
    assert _dashboard().plan_summary == "剩余学分 36.5；缺失核心课程 1 门；建议 1 条。"


def test_build_explanations_echo():
    dash = _dashboard()
    assert dash.explanations == _duck_explanation().explanations


def test_build_recommendations_echo():
    dash = _dashboard()
    assert dash.recommendations == _duck_plan().recommended_actions


def test_build_deterministic():
    """同输入 → 同 hash / 同输出。"""
    a = _dashboard()
    b = _dashboard()
    assert a.dashboard_hash == b.dashboard_hash
    assert a.to_dict() == b.to_dict()


def test_build_does_not_mutate_inputs():
    plan = _duck_plan()
    ctx = _duck_context()
    exp = _duck_explanation()
    _BUILDER.build(_duck_student_profile(), ctx, plan, exp)
    assert plan.remaining_credits == 36.5
    assert ctx.intelligence["gpa"] == 2.4
    assert exp.summary == _duck_explanation().summary


def test_build_duck_inputs():
    """鸭子输入（对象 + dict）即可，不 import ADE。"""
    dash = _BUILDER.build(
        {"profile_hash": _HASH64},
        {"context_hash": "b" * 64,
         "intelligence": {"gpa": 3.0, "graduation_status": {"status": "UNKNOWN"}}},
        {"student_hash": _SID, "major": "英语", "completed_credits": 100.0,
         "required_credits": 124.0, "remaining_credits": 24.0,
         "risk_level": "HIGH", "recommended_actions": ()},
        {"explanation_hash": "d" * 64, "explanations": (), "summary": ""},
    )
    assert dash.major == "英语"
    assert dash.credits["remaining_credits"] == 24.0
    assert re.fullmatch(r"[0-9a-f]{64}", dash.dashboard_hash)


def test_build_low_risk_scenario():
    """无缺口 → LOW + 空 explanations/recommendations（如实）。"""
    dash = _BUILDER.build(
        _duck_student_profile(),
        _duck_context(intelligence={"gpa": 3.8, "graduation_status": {}}),
        _duck_plan(remaining_credits=5.0, missing_courses=(), risk_level="LOW",
                   recommended_actions=()),
        _duck_explanation(explanations=(), summary="当前学业状态良好，无显著风险缺口。"),
    )
    assert dash.risk_level == AcademicRiskLevel.LOW
    assert dash.explanations == ()
    assert dash.recommendations == ()


def test_build_real_chain():
    """真实链路：context → plan → explanation → dashboard（集成）。"""
    from academic_copilot.context.builder import AcademicContextBuilder
    from academic_copilot.explanation import AcademicExplanationBuilder
    from academic_copilot.planning import AcademicPlanner

    context = AcademicContextBuilder().build_for_student("student_demo")
    plan = AcademicPlanner().plan(context)
    explanation = AcademicExplanationBuilder().build(plan, context)
    dash = _BUILDER.build(context.student, context, plan, explanation)
    assert dash.student_hash == context.student_hash
    assert dash.major == "英语"
    assert dash.risk_level == plan.risk_level
    assert dash.credits["remaining_credits"] == 36.5
    assert dash.explanations


# ═══ C. Formatter（10）═══════════════════════════════════


def test_formatter_returns_str():
    text = format_dashboard_markdown(_dashboard())
    assert isinstance(text, str)


def test_formatter_sections():
    """Markdown 含全部区块标题。"""
    text = format_dashboard_markdown(_dashboard())
    for section in ("# Academic Copilot Dashboard", "## 基本信息", "## 学业进度",
                    "## GPA", "## 风险等级", "## 当前问题", "## 建议"):
        assert section in text


def test_formatter_fields():
    text = format_dashboard_markdown(_dashboard())
    assert "专业：英语" in text
    assert "已完成学分：87.5" in text
    assert "总学分：124.0" in text
    assert "剩余学分：36.5" in text


def test_formatter_gpa():
    text = format_dashboard_markdown(_dashboard())
    assert "2.40" in text


def test_formatter_gpa_none():
    dash = _BUILDER.build(
        _duck_student_profile(),
        _duck_context(intelligence={"gpa": None, "graduation_status": {}}),
        _duck_plan(), _duck_explanation(),
    )
    assert "暂无数值成绩（不伪造）" in format_dashboard_markdown(dash)


def test_formatter_explanations():
    text = format_dashboard_markdown(_dashboard())
    assert "剩余学分超过风险阈值" in text
    assert "剩余学分 36.5 达到或超过风险阈值 20" in text


def test_formatter_recommendations():
    text = format_dashboard_markdown(_dashboard())
    assert "尚缺 36.5 学分，建议按培养方案补修" in text


def test_formatter_empty_lists():
    """空 explanations/recommendations → （无）如实标注。"""
    dash = _BUILDER.build(
        _duck_student_profile(), _duck_context(), _duck_plan(remaining_credits=5.0,
        missing_courses=(), risk_level="LOW", recommended_actions=()),
        _duck_explanation(explanations=(), summary=""),
    )
    text = format_dashboard_markdown(dash)
    assert "（无）" in text


def test_formatter_hash_footer():
    text = format_dashboard_markdown(_dashboard())
    assert f"dashboard_hash：{_dashboard().dashboard_hash}" in text


def test_formatter_pure_function():
    """纯函数：两次调用同输入 → 同输出；接受 dict 输入。"""
    dash = _dashboard()
    assert format_dashboard_markdown(dash) == format_dashboard_markdown(dash)
    assert format_dashboard_markdown(dash) == format_dashboard_markdown(dash.to_dict())


# ═══ D. Kernel（10）═══════════════════════════════════════


def _kernel(tmp_path):
    """轻量 CopilotKernel：application/state/bridge 全 None + tmp 仓库。"""
    from academic_copilot.evaluation.repository import EvaluationRepository
    from academic_copilot.kernel import CopilotKernel
    from academic_copilot.knowledge_audit.repository import AuditRepository
    from academic_copilot.knowledge_registry.release_repository import (
        KnowledgeReleaseRepository,
    )
    from academic_copilot.knowledge_registry.repository import (
        KnowledgeRegistryRepository,
    )
    from academic_copilot.reconciliation.repository import (
        ReconciliationRepository,
    )

    tmp = Path(tmp_path)

    return CopilotKernel(
        application=None,
        state_repo=None,
        cj_source=None,
        grxx_source=None,
        reconciliation_repo=ReconciliationRepository(tmp / "recon.sqlite"),
        evaluation_repo=EvaluationRepository(tmp / "eval.sqlite"),
        registry_repo=KnowledgeRegistryRepository(tmp / "registry.sqlite"),
        release_repo=KnowledgeReleaseRepository(tmp / "release.sqlite"),
        audit_repo=AuditRepository(tmp / "audit.sqlite"),
    )


def test_kernel_get_dashboard_keys(tmp_path):
    result = _kernel(tmp_path).get_academic_dashboard("student_demo")
    assert set(result) == {
        "student_hash", "major", "academic_status", "credits", "gpa",
        "risk_level", "risk_summary", "plan_summary", "explanations",
        "recommendations", "dashboard_hash",
    }


def test_kernel_dashboard_hash_present(tmp_path):
    result = _kernel(tmp_path).get_academic_dashboard("student_demo")
    assert re.fullmatch(r"[0-9a-f]{64}", result["dashboard_hash"])


def test_kernel_deterministic(tmp_path):
    kernel = _kernel(tmp_path)
    a = kernel.get_academic_dashboard("student_demo")
    b = kernel.get_academic_dashboard("student_demo")
    assert a["dashboard_hash"] == b["dashboard_hash"]
    assert a == b


def test_kernel_student_hash_lookup(tmp_path):
    """student_hash（哈希非 stem）定位 fixture。"""
    result = _kernel(tmp_path).get_academic_dashboard("e3b8bdfe1d68a13a")
    assert result["student_hash"] == "e3b8bdfe1d68a13a"


def test_kernel_credits_values(tmp_path):
    result = _kernel(tmp_path).get_academic_dashboard("student_demo")
    assert result["credits"]["remaining_credits"] == 36.5
    assert result["credits"]["required_credits"] == 124.0


def test_kernel_academic_status_unknown(tmp_path):
    """无 ADE 回声 → academic_status=UNKNOWN（不伪造毕业判定）。"""
    result = _kernel(tmp_path).get_academic_dashboard("student_demo")
    assert result["academic_status"] == "UNKNOWN"


def test_kernel_version_param(tmp_path):
    """version 透传（显式 2025 与缺省一致）。"""
    kernel = _kernel(tmp_path)
    a = kernel.get_academic_dashboard("student_demo")
    b = kernel.get_academic_dashboard("student_demo", version="2025")
    assert a["dashboard_hash"] == b["dashboard_hash"]


def test_kernel_student_not_found(tmp_path):
    with pytest.raises(ValueError):
        _kernel(tmp_path).get_academic_dashboard("no_such_student_xyz")


def test_kernel_lightweight_constructor(tmp_path):
    """无 ADE app / state / bridge 也可用（只读 fixture 路径）。"""
    result = _kernel(tmp_path).get_academic_dashboard("student_demo")
    assert result["major"] == "英语"


def test_kernel_matches_builder(tmp_path):
    """kernel 输出与 builder 直调一致（组合正确）。"""
    from academic_copilot.context.builder import AcademicContextBuilder
    from academic_copilot.explanation import AcademicExplanationBuilder
    from academic_copilot.planning import AcademicPlanner

    context = AcademicContextBuilder().build_for_student("student_demo")
    plan = AcademicPlanner().plan(context)
    explanation = AcademicExplanationBuilder().build(plan, context)
    expected = AcademicDashboardBuilder().build(
        context.student, context, plan, explanation
    ).to_dict()
    assert _kernel(tmp_path).get_academic_dashboard("student_demo") == expected


# ═══ E. MCP（10）═════════════════════════════════════════


def _mcp_spec():
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    return next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_dashboard"
    )


def test_mcp_spec_registered():
    spec = _mcp_spec()
    assert spec["inputSchema"]["required"] == ["student_hash"]
    assert set(spec["inputSchema"]["properties"]) == {"student_hash", "version"}


def test_mcp_spec_non_agent():
    """查询接口非 Agent：无 agent/intent/prompt/query 参数。"""
    props = set(_mcp_spec()["inputSchema"]["properties"])
    assert not (props & {"agent", "intent", "prompt", "query", "goal"})


def test_mcp_handler_ok():
    from academic_copilot.mcp import AcademicToolHandler

    payload = {"major": "英语", "credits": {"remaining_credits": 36.5},
               "gpa": 2.75, "risk": "HIGH", "summary": "...",
               "recommendations": [{"type": "COMPLETE_CREDITS", "text": "..."}]}

    class _FakeKernel:
        def get_academic_dashboard(self, student_hash, refresh=False, version=""):
            assert student_hash == "h1"
            return {"major": "英语", "credits": {"remaining_credits": 36.5},
                    "gpa": 2.75, "risk_level": "HIGH",
                    "risk_summary": "...",
                    "recommendations": [{"type": "COMPLETE_CREDITS", "text": "..."}]}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_dashboard", {"student_hash": "h1"})
    assert result["ok"] is True
    assert result["data"] == payload


def test_mcp_dispatch():
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_dashboard(self, student_hash, refresh=False, version=""):
            return {"major": "英语", "credits": {}, "gpa": None,
                    "risk_level": "LOW", "risk_summary": "",
                    "recommendations": []}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_dashboard", {"student_hash": "h2"})
    assert result["data"]["risk"] == "LOW"


def test_mcp_passes_version():
    from academic_copilot.mcp import AcademicToolHandler

    seen = {}

    class _FakeKernel:
        def get_academic_dashboard(self, student_hash, refresh=False, version=""):
            seen["version"] = version
            return {"major": "", "credits": {}, "gpa": None,
                    "risk_level": "LOW", "risk_summary": "", "recommendations": []}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    handler.call("academic.get_dashboard", {"student_hash": "h3", "version": "2025"})
    assert seen["version"] == "2025"


def test_mcp_missing_student_hash():
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_dashboard(self, student_hash, refresh=False, version=""):
            raise AssertionError("不应被调用")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_dashboard", {})
    assert result["ok"] is False
    assert "student_hash" in result["error"]


def test_mcp_student_not_found():
    from academic_copilot.mcp import AcademicToolHandler
    from academic_copilot.student_profile import StudentNotFoundError

    class _FakeKernel:
        def get_academic_dashboard(self, student_hash, refresh=False, version=""):
            raise StudentNotFoundError("学生档案不存在: xyz")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_dashboard", {"student_hash": "x"})
    assert result["ok"] is False
    assert result["error"]["code"] == "STUDENT_NOT_FOUND"


def test_mcp_major_not_found():
    from academic_copilot.knowledge_dataset.loader import DatasetLoadError
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_dashboard(self, student_hash, refresh=False, version=""):
            raise DatasetLoadError("专业不存在: 999999")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_dashboard", {"student_hash": "x"})
    assert result["ok"] is False
    assert result["error"]["code"] == "MAJOR_NOT_FOUND"


def test_mcp_names_no_duplicate():
    from academic_copilot.mcp import _ACADEMIC_NAMES, ACADEMIC_TOOL_SPECS

    names = set(_ACADEMIC_NAMES)
    assert len(names) == len(ACADEMIC_TOOL_SPECS) == 30  # Commit 39 新增 timeline
    assert "academic.get_dashboard" in names


def test_mcp_kernel_server_registers():
    import kernel_server as kernel_server_module

    registered = {
        spec["name"] for spec in kernel_server_module.ACADEMIC_TOOL_SPECS
    }
    assert "academic.get_dashboard" in registered


# ═══ F. Security（9）：查询前后全部不变 ═══════════════════


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _repo_files(kernel) -> list[Path]:
    """kernel 构造时注入的 tmp 仓库文件（registry/release/audit/eval/recon）。"""
    return [
        Path(repo._db_path)
        for repo in (
            kernel._registry_repo,
            kernel._release_repo,
            kernel._audit_repo,
            kernel._evaluation_repo,
            kernel._reconciliation_repo,
        )
        if hasattr(repo, "_db_path") and Path(repo._db_path).exists()
    ]


def _knowledge_files() -> list[Path]:
    root = Path(__file__).resolve().parent.parent / "data" / "knowledge"
    return sorted(p for p in root.rglob("*.json"))


def test_security_repos_unchanged(tmp_path):
    """查询前后 registry/release/audit/state sqlite 哈希不变。"""
    kernel = _kernel(tmp_path)
    before = {str(p): _file_hash(p) for p in _repo_files(kernel)}
    kernel.get_academic_dashboard("student_demo")
    kernel.get_academic_dashboard("student_complete")
    after = {str(p): _file_hash(p) for p in _repo_files(kernel)}
    assert before == after
    assert before  # 至少一个仓库文件


def test_security_knowledge_json_unchanged(tmp_path):
    """查询前后 knowledge 数据集 json 哈希不变。"""
    files = _knowledge_files()
    assert files
    before = {str(p): _file_hash(p) for p in files}
    _kernel(tmp_path).get_academic_dashboard("student_demo")
    after = {str(p): _file_hash(p) for p in files}
    assert before == after


def test_security_state_db_not_touched(tmp_path):
    """state 路径不存在（kernel 未创建任何 state 文件）。"""
    kernel = _kernel(tmp_path)
    state_db = Path(tmp_path) / "student_state.sqlite"
    kernel.get_academic_dashboard("student_demo")
    assert not state_db.exists()


def test_security_hash_stable_across_calls(tmp_path):
    """dashboard_hash 跨调用不变（时间无关）。"""
    kernel = _kernel(tmp_path)
    a = kernel.get_academic_dashboard("student_demo")["dashboard_hash"]
    b = kernel.get_academic_dashboard("student_demo")["dashboard_hash"]
    assert a == b


def test_security_no_ade_import():
    """dashboard 包不 import ADE（ade/copilot/decision/knowledge/student/application）。"""
    root = Path(__file__).resolve().parent.parent / "dashboard"
    bad = re.compile(
        r"^\s*(?:from|import)\s+(ade|copilot|decision|knowledge|student|application)\b",
        re.MULTILINE,
    )
    for path in root.glob("*.py"):
        assert not bad.search(path.read_text(encoding="utf-8")), path


def test_security_no_sqlite_import():
    root = Path(__file__).resolve().parent.parent / "dashboard"
    for path in root.glob("*.py"):
        assert "sqlite3" not in path.read_text(encoding="utf-8"), path


def test_security_no_network_import():
    root = Path(__file__).resolve().parent.parent / "dashboard"
    network = re.compile(
        r"^\s*(?:import|from)\s+(urllib|requests|httpx|socket)\b",
        re.MULTILINE,
    )
    for path in root.glob("*.py"):
        assert not network.search(path.read_text(encoding="utf-8")), path


def test_security_no_llm_import():
    root = Path(__file__).resolve().parent.parent / "dashboard"
    for path in root.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(
            r"^\s*(?:import|from)\s+(openai|anthropic|transformers)\b", text, re.MULTILINE
        ), path


def test_security_no_write_statements():
    """无 INSERT/UPDATE/DELETE/execute（零写入）。"""
    root = Path(__file__).resolve().parent.parent / "dashboard"
    for path in root.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "INSERT" not in text and "UPDATE" not in text, path
        assert "DELETE FROM" not in text, path


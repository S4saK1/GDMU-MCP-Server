"""测试：Academic Copilot Context Layer（Commit 25）。

把三层只读资产组合为**稳定、只读、确定性**的 AcademicCopilotContext：

    Student Profile（StudentAcademicProfile）+ Academic Knowledge
    （AcademicProfile 只读视图）+ Academic Intelligence（AcademicInsight）
    → AcademicCopilotContext{student, knowledge, intelligence,
       created_at, context_hash}

- 确定性：同输入同输出（context_hash 可复现、时间无关）；
- 只读：context 层零写入，不 import ADE（鸭子类型输入）、不触碰任何仓库；
- 无 Agent / 无 LLM / 无 RAG / 无向量数据库；
- 暴露面：Kernel.get_academic_context / MCP academic.get_academic_context。

覆盖（=66，≥60）：A. Model（16）/ B. Builder（14）/
C. Fixture Path（10）/ D. Kernel（8）/ E. MCP（12）/ F. No Mutation（6）。
"""

import dataclasses
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from academic_copilot.context import (
    AcademicContextBuilder,
    AcademicCopilotContext,
    compute_context_hash,
)
from academic_copilot.intelligence.model import AcademicInsight
from academic_copilot.knowledge_dataset.loader import DatasetLoader
from academic_copilot.student_profile.model import (
    CompletedCourse,
    ProfileCourse,
    StudentAcademicProfile,
)

_SID = "a1b2c3d4e5f60718"  # 16 位 fixture 风格哈希
_SID64 = "b" * 64

# 英语知识包（数据集 050201@2025；total_credits=124.0，必修模块 90.0）
_PACKAGE = DatasetLoader().load_major("050201", "2025")
_VERSION = "2025"

_BUILDER = AcademicContextBuilder()


# ═══ A. Model（16）═══════════════════════════════════════


def _academic_profile(**overrides) -> StudentAcademicProfile:
    """合法 StudentAcademicProfile（确定性字段，profile_hash 自动计算）。"""
    data = dict(
        student_id_hash=_SID,
        major="英语",
        major_code="050201",
        grade="2023",
        academic_year="2025",
        completed_courses=(
            ProfileCourse(
                course_name="综合英语(I)",
                credits=4.0,
                grade=92.0,
                semester="2023-1",
                is_passed=True,
            ),
        ),
        credits_completed=4.0,
        credits_required=124.0,
        gpa=4.0,
        gpa_level="excellent",
        graduation_progress=0.0323,
        risk_level="LOW",
    )
    data.update(overrides)
    return StudentAcademicProfile(**data)


def _insight(**overrides) -> AcademicInsight:
    """合法 AcademicInsight（确定性字段，insight_hash 自动计算）。"""
    data = dict(
        student_hash=_SID,
        gpa=4.0,
        gpa_class="excellent",
        credit_progress={
            "completed_credits": 4.0,
            "required_credits": 124.0,
            "completion_rate": 0.0323,
        },
        graduation_status={
            "status": "UNKNOWN",
            "missing_required_credits": 120.0,
            "missing_mandatory_credits": 0.0,
            "missing_core_courses": [],
        },
        risks=(),
        recommendations=(),
        risk_level="LOW",
    )
    data.update(overrides)
    return AcademicInsight(**data)


def _knowledge(**overrides) -> dict:
    """合法 Academic Knowledge 段（AcademicProfile 只读视图 dict）。"""
    data = {
        "major": "英语",
        "major_code": "050201",
        "college": "外国语学院",
        "degree": "文学学士",
        "duration": 4,
        "version": "2025",
        "academic_year": "2025",
        "total_credit": 124.0,
        "course_count": 60,
        "modules": [
            {
                "module": "general_required",
                "name": "公共必修课",
                "credits": 40.0,
                "course_count": 15,
                "type": "MANDATORY",
                "rules": [],
            }
        ],
        "graduation_requirements": {"required": {"credits": 90.0}},
        "source_type": "official",
        "source_note": "",
        "validation_ok": True,
    }
    data.update(overrides)
    return data


def _context(**overrides) -> AcademicCopilotContext:
    """合法 AcademicCopilotContext（context_hash 自动计算）。"""
    data = dict(
        student_hash=_SID,
        student=_academic_profile(),
        knowledge=_knowledge(),
        intelligence=_insight(),
        created_at="",
        context_hash="",
    )
    data.update(overrides)
    return AcademicCopilotContext(**data)


def test_model_frozen():
    """frozen dataclass：任何字段赋值 → FrozenInstanceError。"""
    ctx = _context()
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.student_hash = "other"  # type: ignore[misc]


def test_model_rejects_raw_student_id():
    """明文学号（非 hex）→ ValueError（不保存敏感信息）。"""
    with pytest.raises(ValueError):
        _context(student_hash="2023010001")


def test_model_accepts_16hex():
    """16 位 fixture 风格哈希 → 合法。"""
    assert _context(student_hash=_SID).student_hash == _SID


def test_model_accepts_64hex():
    """64 位 SHA-256 风格哈希 → 合法。"""
    assert _context(student_hash=_SID64).student_hash == _SID64


def test_model_rejects_non_insight_intelligence():
    """intelligence 必须是 AcademicInsight 实例。"""
    with pytest.raises(TypeError):
        _context(intelligence={"gpa": 4.0})  # type: ignore[arg-type]


def test_context_hash_is_64hex():
    """context_hash 为 64 位 hex。"""
    assert re.fullmatch(r"[0-9a-f]{64}", _context().context_hash)


def test_context_hash_deterministic():
    """同输入 → 同 context_hash（任意时刻重建一致）。"""
    assert _context().context_hash == _context().context_hash


def test_context_hash_time_independent():
    """created_at 不参与 context_hash（时间无关）。"""
    base = _context()
    other = _context(created_at="2099-01-01T00:00:00+00:00")
    assert base.created_at != other.created_at
    assert base.context_hash == other.context_hash


def test_context_hash_student_hash_sensitive():
    """student_hash 变化 → context_hash 变化。"""
    assert _context().context_hash != _context(student_hash=_SID64).context_hash


def test_context_hash_profile_sensitive():
    """student 段（profile_hash）变化 → context_hash 变化。"""
    different = _academic_profile(gpa=3.9)
    assert _context(student=different).context_hash != _context().context_hash


def test_context_hash_knowledge_sensitive():
    """knowledge 段变化 → context_hash 变化。"""
    different = _knowledge(total_credit=130.0)
    assert _context(knowledge=different).context_hash != _context().context_hash


def test_context_hash_insight_sensitive():
    """intelligence 段（insight_hash）变化 → context_hash 变化。"""
    different = _insight(gpa=3.9)
    assert _context(intelligence=different).context_hash != _context().context_hash


def test_to_dict_contract():
    """to_dict 五键契约（student/knowledge/intelligence/created_at/context_hash）。"""
    data = _context().to_dict()
    assert set(data) == {
        "student_hash",
        "student",
        "knowledge",
        "intelligence",
        "created_at",
        "context_hash",
    }
    assert set(data["student"]) >= {"profile_hash", "gpa", "risk_level"}
    assert set(data["knowledge"]) >= {"major", "modules", "graduation_requirements"}
    assert set(data["intelligence"]) >= {"insight_hash", "risks", "recommendations"}


def test_to_dict_json_roundtrip():
    """to_dict 可 JSON 序列化并往返一致。"""
    data = _context().to_dict()
    assert json.loads(json.dumps(data, ensure_ascii=False)) == data


def test_auto_hash_computed():
    """context_hash 为空 → 自动计算；与 compute_context_hash 一致。"""
    ctx = _context()
    expected = compute_context_hash(
        ctx.student_hash,
        ctx.student.profile_hash,
        ctx.knowledge,
        ctx.intelligence.insight_hash,
    )
    assert ctx.context_hash == expected


def test_knowledge_normalized_to_dict():
    """knowledge 内部归一化为 dict（不可变副本）。"""
    ctx = _context(knowledge={"major": "英语"})
    assert ctx.knowledge == {"major": "英语"}
    assert isinstance(ctx.knowledge, dict)


# ═══ B. Builder（14）═════════════════════════════════════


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
    major: str = "英语"
    grade: str = "2023"
    completed_courses: list = field(default_factory=list)


def _duck_profile(**overrides) -> _Profile:
    data = dict(
        completed_courses=[
            _Course(course_name="综合英语(I)", credits=4.0, grade=92.0,
                    semester="2023-1", is_passed=True),
            _Course(course_name="英语口语", credits=2.0, grade=88.0,
                    semester="2023-1", is_passed=True),
        ],
    )
    data.update(overrides)
    return _Profile(**data)


def test_build_returns_context():
    """build(profile, package) → AcademicCopilotContext。"""
    ctx = _BUILDER.build(_duck_profile(), _PACKAGE)
    assert isinstance(ctx, AcademicCopilotContext)


def test_build_student_section_is_academic_profile():
    """student 段为 StudentAcademicProfile（Commit 24 画像层）。"""
    ctx = _BUILDER.build(_duck_profile(), _PACKAGE)
    assert isinstance(ctx.student, StudentAcademicProfile)
    assert ctx.student.credits_required == 124.0


def test_build_knowledge_section_keys():
    """knowledge 段为 AcademicProfile 只读视图（专业/模块/毕业要求/校验）。"""
    ctx = _BUILDER.build(_duck_profile(), _PACKAGE)
    assert ctx.knowledge["major"] == "英语"
    assert ctx.knowledge["major_code"] == "050201"
    assert ctx.knowledge["total_credit"] == 124.0
    assert "modules" in ctx.knowledge
    assert "graduation_requirements" in ctx.knowledge
    assert ctx.knowledge["validation_ok"] is True


def test_build_intelligence_section_is_insight():
    """intelligence 段为 AcademicInsight（Commit 23 规则引擎输出）。"""
    ctx = _BUILDER.build(_duck_profile(), _PACKAGE)
    assert isinstance(ctx.intelligence, AcademicInsight)
    assert ctx.intelligence.student_hash == _SID
    assert ctx.intelligence.insight_hash


def test_build_student_hash_echo():
    """student_hash 回声 profile.student_id_hash。"""
    ctx = _BUILDER.build(_duck_profile(), _PACKAGE)
    assert ctx.student_hash == _SID
    assert ctx.student.student_id_hash == _SID


def test_build_deterministic_hash():
    """同输入两次 build → 同 context_hash。"""
    first = _BUILDER.build(_duck_profile(), _PACKAGE)
    second = _BUILDER.build(_duck_profile(), _PACKAGE)
    assert first.context_hash == second.context_hash


def test_build_duck_input_ade_free():
    """鸭子类型输入即可（course_name/credits/grade/semester/is_passed）——不依赖 ADE。"""
    ctx = _BUILDER.build(_duck_profile(), _PACKAGE)
    assert ctx.intelligence.gpa is not None  # 有数值成绩 → GPA 计算


def test_build_does_not_mutate_input():
    """build 不修改输入 profile / courses。"""
    courses = [
        _Course(course_name="综合英语(I)", credits=4.0, grade=92.0, is_passed=True)
    ]
    profile = _Profile(completed_courses=courses)
    before = list(profile.completed_courses)
    _BUILDER.build(profile, _PACKAGE)
    assert list(profile.completed_courses) == before
    assert courses[0].is_passed is True
    assert courses[0].grade == 92.0


def test_build_risk_level_backfilled():
    """risk_level 回填：student.risk_level == insight 整体风险。"""
    ctx = _BUILDER.build(_duck_profile(), _PACKAGE)
    assert ctx.student.risk_level == ctx.intelligence.risk_level.value
    assert ctx.student.risk_level in {"LOW", "MEDIUM", "HIGH"}


def test_build_knowledge_from_package_major():
    """knowledge 段取知识包 major/version（不依赖学生档案 major 形态）。"""
    ctx = _BUILDER.build(_duck_profile(), _PACKAGE)
    assert ctx.knowledge["major"] == _PACKAGE.name
    assert ctx.knowledge["version"] == _PACKAGE.version


def test_build_empty_transcript():
    """空成绩单 → gpa None、credits 0，不伪造数字。"""
    ctx = _BUILDER.build(_Profile(), _PACKAGE)
    assert ctx.student.credits_completed == 0.0
    assert ctx.student.gpa is None
    assert ctx.student.gpa_level == "unknown"


def test_build_for_student_demo():
    """真实 fixture student_demo + 050201@2025 完整链路。"""
    ctx = _BUILDER.build_for_student("student_demo")
    assert ctx.student_hash == "e3b8bdfe1d68a13a"  # fixture 哈希回声
    assert ctx.knowledge["major_code"] == "050201"
    assert isinstance(ctx.intelligence, AcademicInsight)


def test_build_for_student_version_default():
    """version 缺省 = 2025（DEFAULT_VERSION）；显式 2025 同哈希。"""
    default = _BUILDER.build_for_student("student_demo")
    explicit = _BUILDER.build_for_student("student_demo", version="2025")
    assert default.context_hash == explicit.context_hash


def test_build_for_student_major_override():
    """major 显式给其他专业 → 对照该培养方案（只读）。"""
    ctx = _BUILDER.build_for_student("student_demo", major="临床医学")
    assert ctx.knowledge["major"] == "临床医学"
    assert ctx.knowledge["major_code"] == "100201"


# ═══ C. Fixture Path（10）════════════════════════════════


def test_duck_course_passed_true():
    """CompletedCourse PASSED → 鸭子 is_passed=True。"""
    course = CompletedCourse(
        course_id="ENG001", course_name="中国文化概要", credits=2.0,
        grade=65, status="PASSED",
    )
    assert course.passed is True


def test_duck_course_failed_false():
    """CompletedCourse FAILED → 鸭子 is_passed=False（不因缺省 True 误判）。"""
    course = CompletedCourse(
        course_id="ENG020", course_name="综合英语(I)", credits=4.0,
        grade=55, status="FAILED",
    )
    assert course.passed is False


def test_duck_course_in_progress_false():
    """CompletedCourse IN_PROGRESS → 鸭子 is_passed=False。"""
    course = CompletedCourse(
        course_id="ENG108", course_name="毕业论文（设计）", credits=6.0,
        grade=None, status="IN_PROGRESS",
    )
    assert course.passed is False


def test_build_for_student_not_found():
    """学生不存在 → StudentNotFoundError（fail-fast）。"""
    from academic_copilot.student_profile.service import StudentNotFoundError

    with pytest.raises(StudentNotFoundError):
        _BUILDER.build_for_student("no_such_student_xyz")


def test_build_for_student_unknown_major():
    """专业未收录 → DatasetLoadError（不臆造画像）。"""
    from academic_copilot.knowledge_dataset.loader import DatasetLoadError

    with pytest.raises(DatasetLoadError):
        _BUILDER.build_for_student("student_demo", major="999999")


def test_build_for_student_unknown_version():
    """版本未收录 → DatasetLoadError（fail-fast，不静默补全）。"""
    from academic_copilot.knowledge_dataset.loader import DatasetLoadError

    with pytest.raises(DatasetLoadError):
        _BUILDER.build_for_student("student_demo", version="1999")


def test_build_for_student_complete_fixture():
    """student_complete fixture 同样可构建（两套 fixture 均可用）。"""
    ctx = _BUILDER.build_for_student("student_complete")
    assert re.fullmatch(r"[0-9a-f]{16,64}", ctx.student_hash)
    assert ctx.knowledge["major_code"] == "050201"


def test_build_for_student_deterministic_across_calls():
    """同一学生多次构建 → 同 context_hash（稳定）。"""
    first = _BUILDER.build_for_student("student_demo").context_hash
    second = _BUILDER.build_for_student("student_demo").context_hash
    assert first == second


def test_context_student_no_pii():
    """student 段无敏感字段（name/student_id 不投影）。"""
    ctx = _BUILDER.build_for_student("student_demo")
    student = ctx.student.to_dict()
    assert "name" not in student
    assert "student_id" not in student
    assert re.fullmatch(r"[0-9a-f]{16,64}", student["student_id_hash"])


def test_build_for_student_injectable():
    """构造器可注入 students/loader（测试隔离）。"""
    from academic_copilot.knowledge_dataset.loader import DatasetLoader
    from academic_copilot.student_profile.service import StudentProfileService

    builder = AcademicContextBuilder(
        students=StudentProfileService(),
        loader=DatasetLoader(),
    )
    ctx = builder.build_for_student("student_demo")
    assert ctx.knowledge["major_code"] == "050201"


# ═══ D. Kernel（8）═══════════════════════════════════════


def _kernel(tmp_path):
    """轻量 CopilotKernel：application/state/bridge 全 None（Context 不依赖 ADE）。

    get_academic_context 只走 fixture + 知识数据集；五个仓库注入 tmp 路径，
    保证测试零写入真实 data/ 文件。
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


def test_kernel_get_academic_context_keys(tmp_path):
    """kernel.get_academic_context → 五键契约。"""
    result = _kernel(tmp_path).get_academic_context("student_demo")
    assert set(result) == {
        "student_hash",
        "student",
        "knowledge",
        "intelligence",
        "created_at",
        "context_hash",
    }


def test_kernel_context_hash_present(tmp_path):
    """kernel 输出含确定性 context_hash。"""
    result = _kernel(tmp_path).get_academic_context("student_demo")
    assert re.fullmatch(r"[0-9a-f]{64}", result["context_hash"])


def test_kernel_deterministic(tmp_path):
    """kernel 两次调用 → 同 context_hash。"""
    kernel = _kernel(tmp_path)
    assert (
        kernel.get_academic_context("student_demo")["context_hash"]
        == kernel.get_academic_context("student_demo")["context_hash"]
    )


def test_kernel_student_not_found(tmp_path):
    """学生不存在 → StudentNotFoundError 上抛（不吞）。"""
    from academic_copilot.student_profile.service import StudentNotFoundError

    with pytest.raises(StudentNotFoundError):
        _kernel(tmp_path).get_academic_context("no_such_student_xyz")


def test_kernel_major_not_found(tmp_path):
    """专业未收录 → DatasetLoadError 上抛（不吞）。"""
    from academic_copilot.knowledge_dataset.loader import DatasetLoadError

    with pytest.raises(DatasetLoadError):
        _kernel(tmp_path).get_academic_context("student_demo", major="999999")


def test_kernel_lightweight_constructor(tmp_path):
    """application/state/bridge 全 None 也可用——Context 不触碰 ADE 与 state。"""
    result = _kernel(tmp_path).get_academic_context("student_demo")
    assert result["student"]["student_id_hash"] == "e3b8bdfe1d68a13a"


def test_kernel_knowledge_major_code(tmp_path):
    """kernel 输出 knowledge 段专业代码正确。"""
    result = _kernel(tmp_path).get_academic_context("student_demo")
    assert result["knowledge"]["major_code"] == "050201"
    assert result["knowledge"]["total_credit"] == 124.0


def test_kernel_intelligence_risk_level(tmp_path):
    """kernel 输出 intelligence 段风险等级合法。"""
    result = _kernel(tmp_path).get_academic_context("student_demo")
    assert result["intelligence"]["risk_level"] in {"LOW", "MEDIUM", "HIGH"}
    assert re.fullmatch(r"[0-9a-f]{64}", result["intelligence"]["insight_hash"])


# ═══ E. MCP（12）═════════════════════════════════════════


def test_mcp_spec_registered():
    """academic.get_academic_context 已在工具注册表。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    assert any(
        s["name"] == "academic.get_academic_context"
        for s in ACADEMIC_TOOL_SPECS
    )


def test_mcp_spec_requires_student():
    """inputSchema：student 必填。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS
        if s["name"] == "academic.get_academic_context"
    )
    assert spec["inputSchema"]["required"] == ["student"]


def test_mcp_spec_no_student_hash():
    """fixture 路径工具：不接受 student_hash（与 get_student_progress 同口径）。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS
        if s["name"] == "academic.get_academic_context"
    )
    props = set(spec["inputSchema"]["properties"])
    assert props == {"student", "major", "version"}
    assert "student_hash" not in props


def test_mcp_spec_non_agent_props():
    """非 Agent：不暴露 agent/intent/prompt/query/goal 参数。"""
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    spec = next(
        s for s in ACADEMIC_TOOL_SPECS
        if s["name"] == "academic.get_academic_context"
    )
    props = set(spec["inputSchema"]["properties"])
    assert not (props & {"agent", "intent", "prompt", "query", "goal"})


def test_mcp_handler_ok():
    """handler 透传 kernel 输出（{ok: True, data: context}）。"""
    from academic_copilot.mcp import AcademicToolHandler

    payload = {
        "student": {"student_id_hash": "h1", "gpa": 3.5},
        "knowledge": {"major": "英语"},
        "intelligence": {"risk_level": "LOW"},
        "created_at": "",
        "context_hash": "x" * 64,
        "student_hash": "h1",
    }

    class _FakeKernel:
        def get_academic_context(self, student, major="", version=""):
            assert student == "demo"
            return payload

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.get_academic_context("demo")
    assert result["ok"] is True
    assert result["data"] == payload


def test_mcp_call_dispatch():
    """call() 路由 academic.get_academic_context → handler。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_context(self, student, major="", version=""):
            return {"context_hash": "y" * 64, "student_hash": student}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call(
        "academic.get_academic_context", {"student": "demo"}
    )
    assert result["ok"] is True
    assert result["data"]["student_hash"] == "demo"


def test_mcp_call_passes_major_version():
    """major/version 参数透传 kernel。"""
    from academic_copilot.mcp import AcademicToolHandler

    seen = {}

    class _FakeKernel:
        def get_academic_context(self, student, major="", version=""):
            seen.update(student=student, major=major, version=version)
            return {"context_hash": "z" * 64}

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    handler.call(
        "academic.get_academic_context",
        {"student": "demo", "major": "050201", "version": "2025"},
    )
    assert seen == {"student": "demo", "major": "050201", "version": "2025"}


def test_mcp_handler_missing_student():
    """缺 student → {ok: False, error}（不调用 kernel）。"""
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_context(self, student, major="", version=""):
            raise AssertionError("不应被调用")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.call("academic.get_academic_context", {})
    assert result["ok"] is False
    assert "student" in result["error"]


def test_mcp_handler_student_not_found():
    """StudentNotFoundError → {ok: False, code: STUDENT_NOT_FOUND}。"""
    from academic_copilot.mcp import AcademicToolHandler
    from academic_copilot.student_profile.service import StudentNotFoundError

    class _FakeKernel:
        def get_academic_context(self, student, major="", version=""):
            raise StudentNotFoundError("学生档案不存在: xyz")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.get_academic_context("xyz")
    assert result["ok"] is False
    assert result["error"]["code"] == "STUDENT_NOT_FOUND"


def test_mcp_handler_major_not_found():
    """DatasetLoadError → {ok: False, code: MAJOR_NOT_FOUND}。"""
    from academic_copilot.knowledge_dataset.loader import DatasetLoadError
    from academic_copilot.mcp import AcademicToolHandler

    class _FakeKernel:
        def get_academic_context(self, student, major="", version=""):
            raise DatasetLoadError("专业不存在: 999999")

    handler = AcademicToolHandler(_FakeKernel())  # type: ignore[arg-type]
    result = handler.get_academic_context("demo", major="999999")
    assert result["ok"] is False
    assert result["error"]["code"] == "MAJOR_NOT_FOUND"


def test_mcp_kernel_server_registers_tool():
    """kernel_server 自动注册新工具（ACADEMIC_TOOL_SPECS 驱动）。"""
    import kernel_server as kernel_server_module

    registered = {
        spec["name"] for spec in kernel_server_module.ACADEMIC_TOOL_SPECS
    }
    assert "academic.get_academic_context" in registered


def test_mcp_names_no_duplicate():
    """_ACADEMIC_NAMES 与 ACADEMIC_TOOL_SPECS 无重复（新工具并入注册表）。"""
    from academic_copilot.mcp import _ACADEMIC_NAMES, ACADEMIC_TOOL_SPECS

    names = set(_ACADEMIC_NAMES)
    assert len(names) == len(ACADEMIC_TOOL_SPECS)
    assert "academic.get_academic_context" in names


# ═══ F. No Mutation（6）══════════════════════════════════

_CONTEXT_DIR = Path(__file__).resolve().parent.parent / "context"


def _sources() -> list[str]:
    return [
        p.read_text(encoding="utf-8")
        for p in sorted(_CONTEXT_DIR.glob("*.py"))
    ]


def test_no_ade_import():
    """context 层不 import ADE 扁平模块（ade/copilot/decision/knowledge/student/application）。"""
    bad = re.compile(
        r"^\s*(?:from|import)\s+(ade|copilot|decision|knowledge|student|application)\b",
        re.MULTILINE,
    )
    for source in _sources():
        assert not bad.search(source), "context 层禁止 import ADE"


def test_no_sqlite_import():
    """context 层不 import sqlite3（零存储访问）。"""
    for source in _sources():
        assert "sqlite3" not in source


def test_no_network_import():
    """context 层不 import 网络库（无外部调用）。"""
    network = re.compile(
        r"^\s*(?:import|from)\s+(urllib|requests|httpx|socket)\b",
        re.MULTILINE,
    )
    for source in _sources():
        assert not network.search(source)


def test_no_llm_import():
    """context 层不 import LLM / 向量库（无 openai/anthropic/transformers）。"""
    for source in _sources():
        assert not re.search(
            r"^\s*(?:import|from)\s+(openai|anthropic|transformers|langchain)\b",
            source,
            re.M,
        )


def test_no_write_statements():
    """context 层无写语句（INSERT/UPDATE/DELETE/execute）。"""
    for source in _sources():
        assert "INSERT" not in source
        assert "UPDATE" not in source
        assert "DELETE FROM" not in source
        assert "execute(" not in source


def test_context_frozen():
    """AcademicCopilotContext 不可变（frozen 硬保证）。"""
    ctx = _context()
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.student = _academic_profile(gpa=3.0)  # type: ignore[misc]

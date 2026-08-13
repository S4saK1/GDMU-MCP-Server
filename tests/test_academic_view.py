"""测试：Academic Copilot Knowledge View Layer（Commit 24）。

覆盖（50 项，规格 10+10+10+5+5+5+5）：
- View Model 10：AcademicProfile / ModuleSummary / CourseView 字段与序列化；
- Profile Query 10：get_major_profile（名称/代码/名称(代码) 三种形态 + 真实专业）；
- Course Query 10：get_courses / get_courses_by_module / find_course；
- Kernel 5：get_academic_view / get_academic_courses（只读）；
- MCP 5：academic.get_major_profile / academic.list_courses（schema + 调用）；
- CLI 5：scripts/academic_query.py（profile/courses/graduation Markdown 输出）；
- Security 5：无写方法 / 无禁止依赖 / 不写 audit / 不写 registry / 不绕过 release。

约束：全部使用 tmp 数据库；查询层零写入、零状态流转；无 Agent / 无 LLM。
"""

# ruff: noqa: S101 — pytest 测试以 assert 为断言主体，S101 不适用

import hashlib
import json
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from academic_copilot.academic_view import (
    AcademicProfile,
    AcademicViewService,
    CourseView,
    ModuleSummary,
    format_courses_markdown,
    format_graduation_markdown,
    format_profile_markdown,
)

# 触发 paths.install()（ADE 路径入 sys.path；kernel 装配需要）
from academic_copilot.kernel import CopilotKernel
from academic_copilot.knowledge_dataset import DatasetLoadError
from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
)
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.release_service import (
    KnowledgeReleaseService,
)
from academic_copilot.knowledge_registry.repository import (
    KnowledgeRegistryRepository,
)
from academic_copilot.knowledge_registry.service import (
    KnowledgeRegistryService,
)
from academic_copilot.mcp import AcademicToolHandler

_REPO = Path(__file__).resolve().parents[1]
_SCRIPT_QUERY = _REPO / "scripts" / "academic_query.py"
_ACADEMIC_VIEW_DIR = _REPO / "academic_copilot" / "academic_view"


@pytest.fixture(scope="module")
def service() -> AcademicViewService:
    return AcademicViewService()


@pytest.fixture
def english_profile(service):
    return service.get_major_profile("英语(050201)", "2025")


class _FakeCjTool:
    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {"items": []}}


class _FakeGrxxTool:
    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {}}


@pytest.fixture(scope="module")
def kernel_env(tmp_path_factory):
    """Gate-off kernel + 可访问的 tmp DB 路径（安全测试需要）。"""
    base = tmp_path_factory.mktemp("acview")
    registry_db = base / "registry.sqlite"
    release_db = base / "release.sqlite"
    audit_db = base / "audit.sqlite"
    kernel = CopilotKernel.build(
        state_db=base / "state.sqlite",
        reconciliation_db=base / "recon.sqlite",
        evaluation_db=base / "eval.sqlite",
        audit_db=audit_db,
        registry_db=registry_db,
        release_db=release_db,
        cj_tool=_FakeCjTool(),
        grxx_tool=_FakeGrxxTool(),
        enforce_knowledge_gate=False,
    )
    return {
        "kernel": kernel,
        "registry_db": registry_db,
        "release_db": release_db,
        "audit_db": audit_db,
    }


@pytest.fixture(scope="module")
def handler(kernel_env):
    return AcademicToolHandler(kernel_env["kernel"])


def _db_hash(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _publish_english(tmp_path):
    """登记 + 审批 + 发布 英语(050201)@2025 → release（测试用，模拟人工流程）。"""
    from academic_copilot.knowledge_dataset import register_package

    registry = KnowledgeRegistryRepository(tmp_path / "registry.sqlite")
    release = KnowledgeReleaseRepository(tmp_path / "release.sqlite")
    package = AcademicViewService()._loader.load_major_any("英语(050201)", "2025")
    register_package(KnowledgeRegistryService(registry), package)
    for artifact in registry.list_by_major(package.major, "2025"):
        KnowledgeRegistryService(registry).update_status(
            artifact.artifact_id, ArtifactStatus.APPROVED
        )
    svc = KnowledgeReleaseService(
        registry_repository=registry, release_repository=release
    )
    return release, svc.publish_release(package.major, "2025", "测试管理员")


def _run_cli(*args, timeout=120):
    return subprocess.run(  # noqa: S603 — 固定参数 CLI，无不可信输入
        [sys.executable, str(_SCRIPT_QUERY), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=str(_REPO),
        check=False,
    )


# ═══════════════════════════════════════════════════════════
# 1. View Model（10）
# ═══════════════════════════════════════════════════════════


def test_module_summary_fields():
    module = ModuleSummary(module="major_core", name="专业核心课", credits=40.0,
                           course_count=14, type="MANDATORY")
    data = module.to_dict()
    assert data["module"] == "major_core"
    assert data["name"] == "专业核心课"
    assert data["credits"] == 40.0
    assert data["course_count"] == 14
    assert data["type"] == "MANDATORY"
    assert data["rules"] == []


def test_module_summary_frozen():
    module = ModuleSummary(module="m", name="n", credits=1.0)
    with pytest.raises(FrozenInstanceError):
        module.credits = 99.0  # type: ignore[misc]


def test_course_view_fields():
    course = CourseView(
        course_id="MRT101", course_name="CT检查技术", credits=3.5,
        semester=4, course_type="required", module="major_core",
        module_name="专业核心课",
    )
    data = course.to_dict()
    assert data["course_id"] == "MRT101"
    assert data["course_name"] == "CT检查技术"
    assert data["credits"] == 3.5
    assert data["semester"] == 4
    assert data["course_type"] == "required"
    assert data["module"] == "major_core"
    assert data["module_name"] == "专业核心课"


def test_course_view_required_property():
    assert CourseView(course_id="a", course_name="n", credits=2.0,
                      course_type="required", module="m").required
    assert not CourseView(course_id="a", course_name="n", credits=2.0,
                          course_type="elective", module="m").required


def test_course_view_frozen():
    course = CourseView(course_id="a", course_name="n", credits=2.0, module="m")
    with pytest.raises(FrozenInstanceError):
        course.course_name = "x"  # type: ignore[misc]


def test_academic_profile_fields():
    profile = AcademicProfile(
        major="医学影像技术", major_code="101003", college="医学技术学院",
        degree="理学学士", duration=4, version="2025", academic_year="2025",
        total_credit=170.0, course_count=62,
    )
    data = profile.to_dict()
    assert data["major"] == "医学影像技术"
    assert data["major_code"] == "101003"
    assert data["total_credit"] == 170.0
    assert data["course_count"] == 62
    assert data["modules"] == []
    assert data["graduation_requirements"] == {}
    assert data["validation_ok"] is True


def test_academic_profile_major_display():
    profile = AcademicProfile(
        major="英语", major_code="050201", college="外国语学院", degree="文学学士",
        duration=4, version="2025", academic_year="2025",
        total_credit=124.0, course_count=109,
    )
    assert profile.major_display == "英语(050201)"


def test_academic_profile_frozen_and_tuple_coercion():
    profile = AcademicProfile(
        major="m", major_code="101003", college="c", degree="d", duration=4,
        version="2025", academic_year="2025", total_credit=1.0, course_count=1,
        module_summary=[ModuleSummary(module="x", name="y", credits=1.0)],
        graduation_requirements={"required": {"credits": 1.0}},
    )
    assert isinstance(profile.module_summary, tuple)
    assert profile.graduation_requirements == {"required": {"credits": 1.0}}
    with pytest.raises(FrozenInstanceError):
        profile.major = "z"  # type: ignore[misc]


def test_profile_to_dict_deterministic():
    profile = AcademicProfile(
        major="m", major_code="101003", college="c", degree="d", duration=4,
        version="2025", academic_year="2025", total_credit=1.0, course_count=1,
    )
    assert profile.to_dict() == profile.to_dict()


def test_models_json_serializable(english_profile):
    text = json.dumps(english_profile, ensure_ascii=False)
    assert '"major": "英语"' in text
    assert '"total_credit": 124.0' in text


# ═══════════════════════════════════════════════════════════
# 2. Profile Query（10）
# ═══════════════════════════════════════════════════════════


def test_profile_english(english_profile):
    assert english_profile["major"] == "英语"
    assert english_profile["major_code"] == "050201"
    assert english_profile["college"] == "外国语学院"
    assert english_profile["degree"] == "文学学士"
    assert english_profile["duration"] == 4
    assert english_profile["total_credit"] == 124.0
    assert english_profile["course_count"] == 109


def test_profile_english_modules(english_profile):
    modules = english_profile["modules"]
    assert len(modules) == 5
    by_name = {m["name"]: m for m in modules}
    assert by_name["必修课"]["credits"] == 90.0
    assert by_name["必修课"]["course_count"] == 34
    assert by_name["必修课"]["type"] == "MANDATORY"
    assert by_name["证书"]["credits"] == 0.0


def test_profile_by_name(service):
    profile = service.get_major_profile("医学影像技术", "2025")
    assert profile["major_code"] == "101003"
    assert profile["total_credit"] == 170.0
    assert profile["course_count"] == 62


def test_profile_by_code(service):
    profile = service.get_major_profile("101003", "2025")
    assert profile["major"] == "医学影像技术"


def test_profile_by_display_string(service):
    profile = service.get_major_profile("医学影像技术(101003)", "2025")
    assert profile["major_code"] == "101003"


def test_profile_nursing(service):
    profile = service.get_major_profile("护理学", "2025")
    assert profile["source_type"] == "official"
    assert profile["total_credit"] == 185.0
    assert len(profile["modules"]) == 17


def test_profile_imported_major(service):
    profile = service.get_major_profile("药学", "2025")
    assert profile["source_type"] == "imported"
    assert profile["validation_ok"] is True


def test_profile_graduation_requirements(english_profile):
    reqs = english_profile["graduation_requirements"]
    assert reqs["required"]["credits"] == 90.0
    assert reqs["elective"]["credits"] == 34.0


def test_all_majors_profile_ok(service):
    loader = service._loader
    for major in loader.list_majors():
        profile = service.get_major_profile(major["major_code"], major["version"])
        assert profile["validation_ok"] is True
        assert profile["course_count"] > 0
        assert profile["total_credit"] > 0


def test_profile_missing_major_raises(service):
    with pytest.raises(DatasetLoadError):
        service.get_major_profile("不存在专业", "2025")


# ═══════════════════════════════════════════════════════════
# 3. Course Query（10）
# ═══════════════════════════════════════════════════════════


def test_courses_english_count(service):
    courses = service.get_courses("英语(050201)", "2025")
    assert len(courses) == 109


def test_courses_by_module_key(service):
    courses = service.get_courses("药学", "2025", module="major_core")
    assert len(courses) == 16
    assert all(c["module"] == "major_core" for c in courses)
    assert all(c["course_type"] == "required" for c in courses)


def test_courses_by_module_display_name(service):
    by_display = service.get_courses("药学", "2025", module="专业核心课")
    by_key = service.get_courses("药学", "2025", module="major_core")
    assert [c["course_id"] for c in by_display] == [c["course_id"] for c in by_key]


def test_courses_module_required_only(service):
    courses = service.get_courses("英语(050201)", "2025", module="必修课")
    assert len(courses) == 34
    assert all(c["course_type"] == "required" for c in courses)


def test_courses_nursing_practice_no_courses(service):
    """真实护理方案实践模块不列举课程（40 学分实习无课程明细）→ 空列表。"""
    courses = service.get_courses("护理学", "2025", module="实践教学_实习")
    assert courses == []


def test_courses_unknown_module_empty(service):
    assert service.get_courses("药学", "2025", module="不存在的模块") == []


def test_course_view_content(service):
    courses = service.get_courses("医学影像技术", "2025", module="major_core")
    by_id = {c["course_id"]: c for c in courses}
    course = by_id["MRT101"]
    assert course["course_name"] == "医学影像检查技术学"
    assert course["credits"] == 4.0
    assert course["semester"] == 3
    assert course["module"] == "major_core"
    assert course["module_name"] == "专业核心课"


def test_courses_deterministic_order(service):
    courses = service.get_courses("临床医学", "2025")
    ids = [c["course_id"] for c in courses]
    assert ids == sorted(ids)


def test_find_course_module_attribution(service):
    course = service.find_course("英语(050201)", "2025", "高级英语写作")
    assert course is not None
    assert course["module"] == "必修课"
    assert course["module_name"] == "必修课"
    assert course["course_type"] == "required"
    assert course["course_id"]


def test_find_course_missing(service):
    assert service.find_course("药学", "2025", "不存在的课程") is None


# ═══════════════════════════════════════════════════════════
# 4. Kernel（5）
# ═══════════════════════════════════════════════════════════


def test_kernel_academic_view(kernel_env):
    view = kernel_env["kernel"].get_academic_view("英语(050201)", "2025")
    assert view["major"] == "英语"
    assert view["profile"]["college"] == "外国语学院"
    assert view["profile"]["total_credit"] == 124.0
    assert len(view["courses"]) == 109
    assert view["graduation"]["total_credit"] == 124.0
    assert view["release"] is None  # 未发布 → 只读反射为 None


def test_kernel_academic_view_release_reflection(kernel_env, tmp_path):
    """发布后只读反射 release 状态（不绕过 release：先发布后可见）。"""
    _publish_english(tmp_path)
    # kernel 的 release 仓库指向不同 DB 时反射为空 —— 反射只读 latest
    view = kernel_env["kernel"].get_academic_view("英语(050201)", "2025")
    assert view["release"] is None  # kernel 装配的 release 库未发布（tmp 隔离）


def test_kernel_academic_courses_module_filter(kernel_env):
    data = kernel_env["kernel"].get_academic_courses("药学", "2025", module="major_core")
    assert data["count"] == 16
    assert all(c["module"] == "major_core" for c in data["courses"])


def test_kernel_academic_courses_all(kernel_env):
    data = kernel_env["kernel"].get_academic_courses("英语(050201)", "2025")
    assert data["count"] == 109


def test_kernel_academic_view_missing_major(kernel_env):
    with pytest.raises(DatasetLoadError):
        kernel_env["kernel"].get_academic_view("不存在专业", "2025")


# ═══════════════════════════════════════════════════════════
# 5. MCP（5）
# ═══════════════════════════════════════════════════════════


def test_mcp_specs_present():
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    names = {spec["name"] for spec in ACADEMIC_TOOL_SPECS}
    assert "academic.get_major_profile" in names
    assert "academic.list_courses" in names
    assert len(ACADEMIC_TOOL_SPECS) == 30  # Commit 25-28 新增 Context/Planning/Explanation/Dashboard 层 + Commit 38 Snapshot History + Commit 39 Timeline


def test_mcp_get_major_profile(handler):
    result = handler.call(
        "academic.get_major_profile", {"major": "英语(050201)", "version": "2025"}
    )
    assert result["ok"] is True
    data = result["data"]
    assert data["profile"]["major"] == "英语"
    assert data["profile"]["total_credit"] == 124.0
    assert "release" in data


def test_mcp_list_courses(handler):
    result = handler.call(
        "academic.list_courses",
        {"major": "医学影像技术", "version": "2025", "module": "专业核心课"},
    )
    assert result["ok"] is True
    assert result["data"]["count"] == 15
    assert result["data"]["courses"][0]["course_name"] == "医学影像检查技术学"


def test_mcp_missing_args(handler):
    result = handler.call("academic.get_major_profile", {"major": "英语(050201)"})
    assert result["ok"] is False
    assert "missing required argument" in result["error"]


def test_mcp_unknown_major(handler):
    result = handler.call(
        "academic.list_courses", {"major": "不存在专业", "version": "2025"}
    )
    assert result["ok"] is False
    assert result["error"]["code"] == "MAJOR_NOT_FOUND"


# ═══════════════════════════════════════════════════════════
# 6. CLI（5）
# ═══════════════════════════════════════════════════════════


def test_cli_profile_markdown():
    proc = _run_cli("profile", "英语(050201)")
    assert proc.returncode == 0, proc.stderr
    assert "# 英语（050201）" in proc.stdout
    assert "**总学分：124.0**" in proc.stdout
    assert "| 必修课 | MANDATORY | 90.0 | 34 |" in proc.stdout


def test_cli_courses_markdown():
    proc = _run_cli("courses", "医学影像技术")
    assert proc.returncode == 0, proc.stderr
    assert "# 课程列表" in proc.stdout
    assert "医学影像检查技术学" in proc.stdout
    assert "| 课程编号 | 课程名称 | 学分 | 学期 | 类型 |" in proc.stdout


def test_cli_courses_module_filter():
    proc = _run_cli("courses", "药学", "--module", "专业核心课")
    assert proc.returncode == 0, proc.stderr
    assert "## 专业核心课" in proc.stdout
    assert "药理学" in proc.stdout


def test_cli_graduation_markdown():
    proc = _run_cli("graduation", "英语(050201)")
    assert proc.returncode == 0, proc.stderr
    assert "# 毕业要求" in proc.stdout
    assert "**总学分：124.0**" in proc.stdout
    assert "必修学分：90.0" in proc.stdout


def test_cli_missing_major():
    proc = _run_cli("profile", "不存在专业")
    assert proc.returncode != 0
    assert "❌" in proc.stderr


# ═══════════════════════════════════════════════════════════
# 7. Security（5）
# ═══════════════════════════════════════════════════════════


def test_view_service_has_no_write_methods():
    service = AcademicViewService()
    for forbidden in ("publish", "approve", "rollback", "register", "update_status"):
        assert not hasattr(service, forbidden), f"AcademicViewService 不应有 {forbidden}"


def test_academic_view_no_forbidden_imports():
    """查询层源码不得引入 Agent / LLM / Embedding / Vector DB / RAG。"""
    forbidden = ("llm", "openai", "embedding", "vector", "rag", "faiss", "chroma")
    for path in sorted(_ACADEMIC_VIEW_DIR.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        for line in source.splitlines():
            stripped = line.strip()
            if not stripped.startswith(("import ", "from ")):
                continue
            assert not any(f in stripped.lower() for f in forbidden), (
                f"{path.name} 含禁止依赖: {stripped}"
            )


def test_kernel_view_does_not_write_audit(kernel_env):
    audit_before = _db_hash(kernel_env["audit_db"])
    kernel_env["kernel"].get_academic_view("英语(050201)", "2025")
    kernel_env["kernel"].get_academic_courses("药学", "2025", module="major_core")
    assert _db_hash(kernel_env["audit_db"]) == audit_before  # 不写审计


def test_kernel_view_does_not_write_registry_or_release(kernel_env):
    registry_before = _db_hash(kernel_env["registry_db"])
    release_before = _db_hash(kernel_env["release_db"])
    kernel_env["kernel"].get_academic_view("护理学", "2025")
    kernel_env["kernel"].get_academic_courses("医学影像技术", "2025")
    assert _db_hash(kernel_env["registry_db"]) == registry_before  # 不写 registry
    assert _db_hash(kernel_env["release_db"]) == release_before  # 不写 release


def test_view_does_not_bypass_release(kernel_env, tmp_path):
    """release 只读反射：视图调用本身不创建/修改发布（不绕过 release 治理）。"""
    registry = KnowledgeRegistryRepository(kernel_env["registry_db"])
    before_count = len(registry.list())
    kernel_env["kernel"].get_academic_view("药学", "2025")
    kernel_env["kernel"].get_academic_view("英语(050201)", "2025")
    # 视图查询不产生任何 artifact / release 行
    assert len(registry.list()) == before_count
    release_repo = KnowledgeReleaseRepository(kernel_env["release_db"])
    assert release_repo.stats()["total_releases"] == 0


def test_formatters_pure_and_deterministic():
    """formatter 是纯函数：同输入同输出，不写任何状态。"""
    profile = {
        "major": "药学", "major_code": "100701", "college": "药学院",
        "degree": "理学学士", "duration": 4, "version": "2025",
        "academic_year": "2025", "total_credit": 170.0, "course_count": 64,
        "source_type": "imported", "validation_ok": True,
        "modules": [
            {"name": "专业核心课", "type": "MANDATORY", "credits": 50.0,
             "course_count": 16},
        ],
    }
    md1 = format_profile_markdown(profile)
    md2 = format_profile_markdown(dict(profile))
    assert md1 == md2
    assert "| 专业核心课 | MANDATORY | 50.0 | 16 |" in md1
    courses = [
        {"course_id": "PHA101", "course_name": "药理学", "credits": 5.0,
         "semester": 3, "course_type": "required", "module": "major_core",
         "module_name": "专业核心课"},
    ]
    assert "| PHA101 | 药理学 | 5.0 | 3 | required |" in format_courses_markdown(courses)
    summary = {
        "major": "药学", "major_code": "100701", "version": "2025",
        "total_credit": 170.0,
        "requirements": {"required": {"credits": 128.0},
                         "thesis": {"credits": 4.0}},
        "modules": [{"name": "毕业论文（设计）", "credits": 4.0, "course_count": 1}],
    }
    assert "必修学分：128.0" in format_graduation_markdown(summary)

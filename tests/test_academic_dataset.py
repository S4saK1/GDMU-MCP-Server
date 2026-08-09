"""测试：Academic Knowledge MVP Dataset（Commit 23 修正）。

覆盖（66 项）：
- Dataset 12：10 个专业加载（含 T 代码 / 按名加载）/ 派生真实专业（英语/护理学 official）
  / imported 标记 / 缺失报错 / plan 转换；
- Validator 14：错误数据拒绝（source_type / academic_year / source_note / major_code /
  学分越界 / 模块和漂移 / 引用无效 / 重复 / requirements 不一致 / 版本不一致）；
- Schema 6：三份 JSON Schema 存在合法 / 接受示例 / 拒绝坏文档；
- Registry 8：4 资产登记 / 确定性 / 幂等 / register_missing 保留审批态 / CLI；
- Release 6：end-to-end 发布 / 未审批拒绝 / 闸门前失败 / 发布确定性 / 发布 CLI 全流程；
- Kernel 8：Gate 开启加载（派生真实专业）/ KnowledgeRepository 应答 /
  无 release 拒绝 / get_major_knowledge / RuntimeQuery 四查询；
- MCP 8：schema / 展示接口（major/college/degree/total_credit/modules/course_count）
  / 按名/按代码 / MAJOR_NOT_FOUND / 无 student_hash。

约束：全部使用 tmp 数据库（不触碰 data/*.sqlite）；不修改 registry/release/gate/
ADE 任何逻辑；无 Agent / 无 LLM —— 只有知识运行时。
"""

# ruff: noqa: S101 — pytest 测试以 assert 为断言主体，S101 不适用

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

# 触发 paths.install()（ADE 路径入 sys.path；kernel 编译 / KnowledgeRepository 需要）
from academic_copilot.kernel import CopilotKernel
from academic_copilot.knowledge_dataset import (
    DatasetLoader,
    DatasetLoadError,
    DatasetValidator,
    RuntimeKnowledgeQuery,
    build_artifact_payloads,
    register_missing_package,
    register_package,
)
from academic_copilot.knowledge_dataset.model import (
    GraduationRule,
)
from academic_copilot.knowledge_gate.checker import KnowledgeGateChecker
from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError
from academic_copilot.knowledge_registry.model import (
    ArtifactStatus,
    ArtifactType,
    compute_source_hash,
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
from academic_copilot.mcp import (
    ACADEMIC_TOOL_SPECS,
    AcademicToolHandler,
)

_REPO = Path(__file__).resolve().parents[1]
_DATA_ROOT = _REPO / "academic_copilot" / "data" / "knowledge"
_SCHEMA_DIR = _REPO / "academic_copilot" / "data" / "schema"
_SCRIPTS = _REPO / "scripts"
_SCRIPT_IMPORT = _SCRIPTS / "import_knowledge_dataset.py"
_SCRIPT_RELEASE = _SCRIPTS / "create_knowledge_release.py"
_ENGLISH_PLAN = _REPO / "academic_copilot" / "tests" / "fixtures" / "program" / "english_2023.json"
_NURSING_PLAN = (
    _REPO / "academic-copilot-framework" / "data" / "plans" / "gdmru" / "护理学_2023_v1.json"
)

_MAJOR = "英语(050201)"
_VERSION = "2025"

_EXPECTED_MAJORS = {
    "050201": "英语",
    "080910T": "数据科学与大数据技术",
    "082601": "生物医学工程",
    "100201": "临床医学",
    "100701": "药学",
    "101001": "医学检验技术",
    "101003": "医学影像技术",
    "101011T": "智能医学工程",
    "101101": "护理学",
    "120102": "信息管理与信息系统",
}


# ── 工具 ─────────────────────────────────────────────────


def _registry(tmp_path) -> KnowledgeRegistryRepository:
    return KnowledgeRegistryRepository(tmp_path / "registry.sqlite")


def _release_repo(tmp_path) -> KnowledgeReleaseRepository:
    return KnowledgeReleaseRepository(tmp_path / "release.sqlite")


def _register_and_approve(
    registry: KnowledgeRegistryRepository, package, path_map=None
):
    """登记 4 资产 + 人工审批（模拟 review 步骤；绝不自动审批）。"""
    svc = KnowledgeRegistryService(registry)
    register_package(svc, package, path_map=path_map)
    for artifact in registry.list_by_major(package.major, package.version):
        svc.update_status(artifact.artifact_id, ArtifactStatus.APPROVED)
    return svc


def _publish(tmp_path, package, registry=None):
    """登记 + 审批 + 发布 → release（发布人显式，模拟人工操作）。"""
    registry = registry or _registry(tmp_path)
    _register_and_approve(registry, package)
    svc = KnowledgeReleaseService(
        registry_repository=registry,
        release_repository=_release_repo(tmp_path),
    )
    return svc, svc.publish_release(package.major, package.version, "教务管理员")


def _run_cli(script: Path, *args, timeout=120):
    return subprocess.run(  # noqa: S603 — 固定参数 CLI，无不可信输入
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=str(_REPO),
        check=False,
    )


class _FakeCjTool:
    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {"items": []}}


class _FakeGrxxTool:
    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {}}


# ── fixtures ──────────────────────────────────────────────


@pytest.fixture(scope="module")
def loader():
    return DatasetLoader()


@pytest.fixture(scope="module")
def english_package(loader):
    return loader.load_major("050201", "2025")


@pytest.fixture(scope="module")
def kernel_env(tmp_path_factory):
    """完整链路（Gate 开启）：数据集 → plan → registry(APPROVED) → release → kernel.build。

    用**派生真实专业**（英语，official，124 学分）验证真实数据进入 kernel 运行时。
    """
    loader = DatasetLoader()
    package = loader.load_major("050201", "2025")

    root = tmp_path_factory.mktemp("acd_kernel")
    plans_dir = root / "plans"
    plans_dir.mkdir()
    (plans_dir / "050201_plan.json").write_text(
        json.dumps(package.to_plan_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    seed_file = root / "050201_seed.json"
    seed_file.write_text(
        json.dumps(package.seed_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    registry = KnowledgeRegistryRepository(root / "registry.sqlite")
    _register_and_approve(registry, package, path_map={
        ArtifactType.PLAN: str(plans_dir / "050201_plan.json"),
        ArtifactType.SEMANTIC: str(plans_dir / "050201_plan.json"),
        ArtifactType.SEED: str(seed_file),
    })
    release_svc = KnowledgeReleaseService(
        registry_repository=registry,
        release_repository=KnowledgeReleaseRepository(root / "release.sqlite"),
    )
    release = release_svc.publish_release(package.major, package.version, "教务管理员")

    kernel = CopilotKernel.build(
        plans_dir=str(plans_dir),
        knowledge_db=str(root / "kb.sqlite"),
        ontology_seed=str(seed_file),
        state_db=str(root / "state.sqlite"),
        reconciliation_db=str(root / "recon.sqlite"),
        evaluation_db=str(root / "eval.sqlite"),
        registry_db=str(root / "registry.sqlite"),
        release_db=str(root / "release.sqlite"),
        audit_db=str(root / "audit.sqlite"),
        cj_tool=_FakeCjTool(),
        grxx_tool=_FakeGrxxTool(),
        enforce_knowledge_gate=True,
    )
    return {
        "package": package,
        "kernel": kernel,
        "plans_dir": plans_dir,
        "knowledge_db": str(root / "kb.sqlite"),
        "release": release,
    }


# ═══════════════════════════════════════════════════════════
# 1. Dataset — 10 个专业加载（12）
# ═══════════════════════════════════════════════════════════


def test_list_majors_ten(loader):
    majors = loader.list_majors()
    assert len(majors) == 10


def test_expected_major_codes(loader):
    codes = {m["major_code"] for m in loader.list_majors()}
    assert codes == set(_EXPECTED_MAJORS)


def test_all_majors_load_and_validate(loader):
    for m in loader.list_majors():
        package = loader.load_major(m["major_code"], m["version"])
        assert package.name == _EXPECTED_MAJORS[m["major_code"]]
        assert package.courses  # 课程非空
        assert package.modules  # 模块非空
        report = DatasetValidator().validate(package)
        assert report.ok, (m["major_code"], list(report.errors))


def test_load_english_derived(english_package):
    """英语派生自真实 plan（tests/fixtures/program/english_2023.json）。"""
    assert english_package.source_type == "official"
    assert english_package.total_credits == 124.0
    assert english_package.degree == "文学学士"
    assert len(english_package.modules) == 5
    assert len(english_package.courses) == 109
    assert "english_2023.json" in english_package.source_note


def test_load_nursing_derived(loader):
    """护理学派生自真实 plan（data/plans/gdmru/护理学_2023_v1.json）。"""
    package = loader.load_major("101101", "2025")
    assert package.source_type == "official"
    assert package.total_credits == 185.0
    assert package.degree == "理学学士"
    assert len(package.modules) == 17  # 5 组 × 模块（真实结构）
    assert "护理学_2023_v1.json" in package.source_note


def test_derived_english_has_real_courses(english_package):
    """课程来自真实 plan（不编造）：必修课含思政/综合英语，实践课含毕业论文。"""
    names = {c.name for c in english_package.courses}
    assert "中国近现代史纲要" in names
    assert "综合英语（Ⅰ）" in names
    assert "毕业论文（设计）" in names
    modules = {m.module for m in english_package.modules}
    assert modules == {"必修课", "选修课", "专业方向选修课", "实践课程", "证书"}


def test_imported_majors_marked_imported(loader):
    """非派生专业必须 source_type=imported（不伪造官方声明）。"""
    derived = {"050201", "101101"}
    for m in loader.list_majors():
        package = loader.load_major(m["major_code"], m["version"])
        if m["major_code"] in derived:
            assert package.source_type == "official"
        else:
            assert package.source_type == "imported"
            assert "核验" in package.source_note or "待" in package.source_note


def test_load_by_name(loader):
    package = loader.load_major_by_name("医学影像技术", "2025")
    assert package.major_code == "101003"
    assert package.total_credits == 170.0


def test_load_t_code(loader):
    """特设专业代码（6 位 + T）可加载。"""
    package = loader.load_major("080910T", "2025")
    assert package.name == "数据科学与大数据技术"


def test_load_missing_major_raises(loader):
    with pytest.raises(DatasetLoadError):
        loader.load_major("999999", "2025")


def test_load_missing_version_raises(loader):
    with pytest.raises(DatasetLoadError):
        loader.load_major("050201", "2030")


def test_package_major_display(loader):
    package = loader.load_major("101003", "2025")
    assert package.major == "医学影像技术(101003)"


# ═══════════════════════════════════════════════════════════
# 2. Validator — 错误数据拒绝（14）
# ═══════════════════════════════════════════════════════════


@pytest.fixture(scope="module")
def valid_package(english_package):
    return english_package


def test_validator_rejects_unknown_source_type(valid_package):
    bad = replace(valid_package, source_type="fixture")
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["reality_fields"]


def test_validator_rejects_missing_academic_year(valid_package):
    bad = replace(valid_package, academic_year="")
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["reality_fields"]


def test_validator_rejects_missing_source_note(valid_package):
    bad = replace(valid_package, source_note="")
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["reality_fields"]


def test_validator_rejects_bad_major_code(valid_package):
    bad = replace(valid_package, major_code="12345")
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["major_required_fields"]


def test_validator_accepts_t_code(loader):
    package = loader.load_major("080910T", "2025")
    assert DatasetValidator().validate(package).ok


def test_validator_rejects_course_credit_bound(valid_package):
    """必修课程学分和 > total_credits → 课程完整性拒绝。"""
    bad = replace(valid_package, total_credits=50.0)
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["course_credit_bound"]


def test_validator_rejects_module_sum_drift(valid_package):
    """模块学分和超出容差（> max(1.0, 1%)）→ 拒绝。"""
    modules = tuple(
        replace(m, required_credits=m.required_credits + 5.0)
        for m in valid_package.modules
    )
    bad = replace(valid_package, modules=modules)
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["credit_consistency"]


def test_validator_tolerates_real_plan_drift(loader):
    """护理学真实方案模块和 184 vs total 185（漂移 1.0）→ 容差内放行。"""
    package = loader.load_major("101101", "2025")
    assert abs(package.module_credits_sum() - package.total_credits) == 1.0
    assert DatasetValidator().validate(package).ok


def test_validator_rejects_unknown_module_ref(valid_package):
    course = replace(valid_package.courses[0], module="bogus_module")
    bad = replace(valid_package, courses=(course, *valid_package.courses[1:]))
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["course_reference_valid"]


def test_validator_rejects_duplicate_course_id(valid_package):
    first = valid_package.courses[0]
    dup = replace(first, name="重复课程名占位")
    bad = replace(valid_package, courses=(first, dup, *valid_package.courses[1:]))
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["course_unique_ids"]


def test_validator_rejects_bad_course_type(valid_package):
    course = replace(valid_package.courses[0], type="bogus")
    bad = replace(valid_package, courses=(course, *valid_package.courses[1:]))
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["courses_required_fields"]


def test_validator_rejects_requirements_mismatch(valid_package):
    requirements = dict(valid_package.requirements)
    requirements["required"] = {"credits": 999.0}
    bad = replace(valid_package, requirements=requirements)
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["requirements_consistency"]


def test_validator_rejects_unknown_rule_type(valid_package):
    modules = tuple(
        replace(m, rules=m.rules + (GraduationRule(type="bogus", value=1),))
        if m.module == "必修课"
        else m
        for m in valid_package.modules
    )
    bad = replace(valid_package, modules=modules)
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["rule_types_valid"]


def test_validator_version_mismatch(valid_package):
    file_meta = dict(valid_package.file_meta)
    file_meta["courses"] = dict(file_meta["courses"], version="2024")
    bad = replace(valid_package, file_meta=file_meta)
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["version_consistency"]


def test_validator_major_code_mismatch(valid_package):
    file_meta = dict(valid_package.file_meta)
    file_meta["graduation"] = dict(file_meta["graduation"], major_code="999999")
    bad = replace(valid_package, file_meta=file_meta)
    report = DatasetValidator().validate(bad)
    assert not report.ok
    assert not report.checks["version_consistency"]


# ═══════════════════════════════════════════════════════════
# 3. Schema（6）
# ═══════════════════════════════════════════════════════════


def _schema(name):
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((_SCHEMA_DIR / name).read_text(encoding="utf-8"))
    return jsonschema, schema


def test_schema_files_exist_and_valid_json():
    for name in ("major.schema.json", "course.schema.json", "graduation.schema.json"):
        doc = json.loads((_SCHEMA_DIR / name).read_text(encoding="utf-8"))
        assert doc["$schema"].startswith("http://json-schema.org/draft-07")
        assert doc["type"] == "object"


def test_major_schema_accepts_example():
    jsonschema, schema = _schema("major.schema.json")
    example = {
        "name": "医学影像技术",
        "major_code": "101003",
        "college": "医学技术学院",
        "degree": "理学学士",
        "duration": 4,
        "version": "2025",
        "academic_year": "2025",
        "total_credits": 170.0,
        "source_type": "imported",
        "source_note": "公开资料整理导入，待官方核验",
        "schema_version": "1.0",
    }
    jsonschema.validate(example, schema)  # 不抛异常


def test_major_schema_rejects_unknown_source_type():
    jsonschema, schema = _schema("major.schema.json")
    example = {
        "name": "x", "major_code": "101003", "college": "c", "degree": "d",
        "duration": 4, "version": "2025", "academic_year": "2025",
        "total_credits": 100, "source_type": "fixture", "source_note": "n",
        "schema_version": "1.0",
    }
    with pytest.raises(jsonschema.exceptions.ValidationError):
        jsonschema.validate(example, schema)


def test_course_schema_accepts_example():
    jsonschema, schema = _schema("course.schema.json")
    example = {
        "schema_version": "1.0",
        "major_code": "101003",
        "major_name": "医学影像技术",
        "version": "2025",
        "courses": [
            {
                "id": "MRT001",
                "name": "医学影像解剖学",
                "credits": 3.5,
                "semester": 2,
                "type": "required",
                "module": "major_basic",
            }
        ],
    }
    jsonschema.validate(example, schema)


def test_course_schema_rejects_bad_type():
    jsonschema, schema = _schema("course.schema.json")
    example = {
        "schema_version": "1.0",
        "major_code": "101003",
        "major_name": "x",
        "version": "2025",
        "courses": [
            {"id": "MRT001", "name": "n", "credits": 2, "type": "bogus", "module": "m"}
        ],
    }
    with pytest.raises(jsonschema.exceptions.ValidationError):
        jsonschema.validate(example, schema)


def test_graduation_schema_accepts_example():
    jsonschema, schema = _schema("graduation.schema.json")
    example = {
        "schema_version": "1.0",
        "major_code": "050201",
        "major_name": "英语",
        "version": "2025",
        "total_credits": 124.0,
        "modules": [
            {
                "module": "必修课",
                "name": "必修课",
                "type": "MANDATORY",
                "required_credits": 90.0,
                "rules": [],
            }
        ],
        "requirements": {
            "required": {"credits": 90.0},
            "practice": {"credits": 0.0},
            "thesis": {"credits": 0.0},
        },
    }
    jsonschema.validate(example, schema)


# ═══════════════════════════════════════════════════════════
# 4. Registry — artifact 注册（8）
# ═══════════════════════════════════════════════════════════


def test_register_four_artifacts(tmp_path, english_package):
    registry = _registry(tmp_path)
    _register_and_approve(registry, english_package)
    artifacts = registry.list_by_major(english_package.major, english_package.version)
    types = {a.artifact_type.value for a in artifacts}
    assert types == {"PLAN", "SEMANTIC", "SEED", "COVERAGE"}


def test_artifact_ids_deterministic(tmp_path, english_package):
    r1 = _registry(tmp_path / "a")
    r2 = _registry(tmp_path / "b")
    _register_and_approve(r1, english_package)
    _register_and_approve(r2, english_package)
    ids1 = {a.artifact_id for a in r1.list_by_major(english_package.major, "2025")}
    ids2 = {a.artifact_id for a in r2.list_by_major(english_package.major, "2025")}
    assert ids1 == ids2
    assert all(len(i) == 16 for i in ids1)


def test_source_hash_deterministic(tmp_path, english_package):
    payloads = build_artifact_payloads(english_package)
    for payload in payloads.values():
        assert compute_source_hash(payload) == compute_source_hash(payload)


def test_plan_payload_hash_matches_registry(tmp_path, english_package):
    registry = _registry(tmp_path)
    _register_and_approve(registry, english_package)
    plan = english_package.to_plan_dict()
    artifact = registry.get(
        __import__("academic_copilot.knowledge_registry.model", fromlist=["compute_artifact_id"])
        .compute_artifact_id(english_package.major, "2025", ArtifactType.PLAN)
    )
    assert artifact.source_hash == compute_source_hash(plan)


def test_register_idempotent(tmp_path, english_package):
    registry = _registry(tmp_path)
    svc = KnowledgeRegistryService(registry)
    register_package(svc, english_package)
    register_package(svc, english_package)
    assert len(registry.list_by_major(english_package.major, "2025")) == 4


def test_register_missing_preserves_approved(tmp_path, english_package):
    """重复登记不覆盖人工审批态（APPROVED 保留）。"""
    registry = _registry(tmp_path)
    _register_and_approve(registry, english_package)
    svc = KnowledgeRegistryService(registry)
    register_missing_package(svc, registry, english_package)
    statuses = {
        a.artifact_type.value: a.status.value
        for a in registry.list_by_major(english_package.major, "2025")
    }
    assert statuses == {"PLAN": "APPROVED", "SEMANTIC": "APPROVED",
                        "SEED": "APPROVED", "COVERAGE": "APPROVED"}


def test_validate_version_complete(tmp_path, english_package):
    registry = _registry(tmp_path)
    _register_and_approve(registry, english_package)
    report = KnowledgeRegistryService(registry).validate_version(
        english_package.major, "2025"
    )
    assert report["complete"]
    assert report["missing"] == []


def test_import_cli_success(tmp_path, english_package):
    out = tmp_path / "out"
    proc = _run_cli(
        _SCRIPT_IMPORT, "--major", "101003", "--version", "2025",
        "--registry-db", str(tmp_path / "reg.sqlite"),
        "--out-dir", str(out),
    )
    assert proc.returncode == 0, proc.stderr
    assert "Import successful" in proc.stdout
    assert "Major:" in proc.stdout
    assert "PLAN" in proc.stdout


def test_import_cli_failure_missing_major(tmp_path):
    proc = _run_cli(
        _SCRIPT_IMPORT, "--major", "999999", "--version", "2025",
        "--registry-db", str(tmp_path / "reg.sqlite"),
    )
    assert proc.returncode != 0
    assert "不存在" in (proc.stderr + proc.stdout)


# ═══════════════════════════════════════════════════════════
# 5. Release — 发布流程（6）
# ═══════════════════════════════════════════════════════════


def test_release_end_to_end(tmp_path, english_package):
    svc, release = _publish(tmp_path, english_package)
    assert release.major == english_package.major
    assert release.version == "2025"
    assert release.status.value == "RELEASED"
    assert sorted(release.artifact_hashes) == ["COVERAGE", "PLAN", "SEED", "SEMANTIC"]
    assert svc.validate_release(english_package.major, "2025")["valid"]


def test_publish_requires_approved(tmp_path, english_package):
    registry = _registry(tmp_path)
    register_package(KnowledgeRegistryService(registry), english_package)
    svc = KnowledgeReleaseService(
        registry_repository=registry,
        release_repository=_release_repo(tmp_path),
    )
    with pytest.raises(ValueError):
        svc.publish_release(english_package.major, "2025", "教务管理员")


def test_gate_fails_before_release(tmp_path, english_package):
    checker = KnowledgeGateChecker(
        registry_repository=_registry(tmp_path),
        release_repository=_release_repo(tmp_path),
    )
    result = checker.validate_knowledge_release(english_package.major, "2025")
    assert not result.ok
    assert "release_exists" in result.failed_checks


def test_release_id_deterministic(tmp_path, english_package):
    _, r1 = _publish(tmp_path / "a", english_package)
    _, r2 = _publish(tmp_path / "b", english_package)
    assert r1.release_id == r2.release_id
    assert r1.release_hash == r2.release_hash


def test_release_cli_full_flow(tmp_path, english_package):
    """create_knowledge_release.py：dataset → registry → validation → release → gate → compile。"""
    registry = _registry(tmp_path)
    _register_and_approve(registry, english_package)
    proc = _run_cli(
        _SCRIPT_RELEASE, "--major", "050201", "--version", "2025",
        "--by", "测试管理员",
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
        "--audit-db", str(tmp_path / "audit.sqlite"),
        "--plans-dir", str(tmp_path / "plans"),
        "--db", str(tmp_path / "kb.sqlite"),
    )
    assert proc.returncode == 0, proc.stderr
    assert "Release successful" in proc.stdout
    assert "Knowledge Gate PASSED" in proc.stdout
    assert (tmp_path / "kb.sqlite").exists()


def test_release_cli_refuses_unapproved(tmp_path, english_package):
    registry = _registry(tmp_path)
    register_package(KnowledgeRegistryService(registry), english_package)
    proc = _run_cli(
        _SCRIPT_RELEASE, "--major", "050201", "--version", "2025",
        "--by", "测试管理员",
        "--registry-db", str(tmp_path / "registry.sqlite"),
        "--release-db", str(tmp_path / "release.sqlite"),
        "--audit-db", str(tmp_path / "audit.sqlite"),
    )
    assert proc.returncode != 0
    assert "发布被拒绝" in proc.stdout


# ═══════════════════════════════════════════════════════════
# 6. Kernel — Gate 开启加载（8）
# ═══════════════════════════════════════════════════════════


def test_kernel_build_gate_on(kernel_env):
    kernel = kernel_env["kernel"]
    assert kernel._gate_status["gate_ok"] is True
    assert kernel._gate_status["release_id"] == kernel_env["release"].release_id


def test_kernel_gate_fails_without_release(tmp_path_factory):
    """无 release 的知识版本：kernel.build（Gate 开启）拒绝加载（fail-fast）。"""
    package = DatasetLoader().load_major("050201", "2025")
    root = tmp_path_factory.mktemp("acd_norelease")
    plans_dir = root / "plans"
    plans_dir.mkdir()
    (plans_dir / "plan.json").write_text(
        json.dumps(package.to_plan_dict(), ensure_ascii=False),
        encoding="utf-8",
    )
    with pytest.raises(KnowledgeGateError):
        CopilotKernel.build(
            plans_dir=str(plans_dir),
            knowledge_db=str(root / "kb.sqlite"),
            registry_db=str(root / "registry.sqlite"),
            release_db=str(root / "release.sqlite"),
            audit_db=str(root / "audit.sqlite"),
            state_db=str(root / "state.sqlite"),
            reconciliation_db=str(root / "recon.sqlite"),
            evaluation_db=str(root / "eval.sqlite"),
            cj_tool=_FakeCjTool(),
            grxx_tool=_FakeGrxxTool(),
            enforce_knowledge_gate=True,
        )


def test_kernel_knowledge_repository_answers(kernel_env):
    """KnowledgeRepository 回答专业信息（major / total_credits / course_count）。"""
    from knowledge.repository import KnowledgeRepository

    repo = KnowledgeRepository(kernel_env["knowledge_db"])
    ctx = repo.find_by_major("gdmru", "英语(050201)", "2025")
    assert ctx is not None
    assert ctx.major_name == "英语(050201)"
    assert ctx.total_credits == 124.0
    assert ctx.course_count == 109
    assert ctx.module_count == 5
    assert ctx.college_name == "外国语学院"


def test_kernel_get_major_knowledge(kernel_env):
    """kernel.get_major_knowledge：查询接口（非 Agent），按名/按代码均可。"""
    data = kernel_env["kernel"].get_major_knowledge("英语", "2025")
    assert data["major"] == "英语"
    assert data["major_code"] == "050201"
    assert data["college"] == "外国语学院"
    assert data["degree"] == "文学学士"
    assert data["total_credit"] == 124.0
    assert data["course_count"] == 109
    assert data["modules"] == 5
    assert data["validation_ok"] is True
    by_code = kernel_env["kernel"].get_major_knowledge("101003", "2025")
    assert by_code["major"] == "医学影像技术"


def test_runtime_get_major_info(kernel_env):
    plan = json.loads(
        (kernel_env["plans_dir"] / "050201_plan.json").read_text(encoding="utf-8")
    )
    query = RuntimeKnowledgeQuery(plan, package=kernel_env["package"])
    info = query.get_major_info()
    assert info["major"] == "英语(050201)"
    assert info["total_credits"] == 124.0
    assert info["course_count"] == 109
    assert info["module_count"] == 5


def test_runtime_get_course_list(kernel_env):
    plan = json.loads(
        (kernel_env["plans_dir"] / "050201_plan.json").read_text(encoding="utf-8")
    )
    query = RuntimeKnowledgeQuery(plan, package=kernel_env["package"])
    dataset_names = sorted(c.name for c in kernel_env["package"].courses)
    assert sorted(query.get_course_list() and [c["name"] for c in query.get_course_list()]) == dataset_names
    assert len(query.get_course_list()) == 109


def test_runtime_get_credit_requirement(kernel_env):
    plan = json.loads(
        (kernel_env["plans_dir"] / "050201_plan.json").read_text(encoding="utf-8")
    )
    query = RuntimeKnowledgeQuery(plan, package=kernel_env["package"])
    reqs = query.get_credit_requirement()
    by_name = {r["module"]: r["required_credits"] for r in reqs}
    assert by_name["必修课"] == 90.0
    assert by_name["选修课"] == 34.0
    assert sum(r["required_credits"] for r in reqs) == 124.0


def test_runtime_get_graduation_requirement(kernel_env):
    """毕业要求：来自 graduation.json（必修 90 / 选修 34 / 实践 0 / 论文 0）。"""
    plan = json.loads(
        (kernel_env["plans_dir"] / "050201_plan.json").read_text(encoding="utf-8")
    )
    query = RuntimeKnowledgeQuery(plan, package=kernel_env["package"])
    grad = query.get_graduation_requirement()
    assert grad["total_credits"] == 124.0
    assert grad["requirements"]["required"]["credits"] == 90.0
    assert grad["requirements"]["elective"]["credits"] == 34.0
    assert grad["requirements"]["practice"]["credits"] == 0.0
    assert grad["requirements"]["thesis"]["credits"] == 0.0
    assert len(grad["modules"]) == 5


def test_runtime_query_fallback_without_package(kernel_env):
    """无数据集包时从 plan 推导毕业要求（只读退化路径）。"""
    plan = json.loads(
        (kernel_env["plans_dir"] / "050201_plan.json").read_text(encoding="utf-8")
    )
    query = RuntimeKnowledgeQuery(plan)
    grad = query.get_graduation_requirement()
    assert grad["total_credits"] == 124.0
    assert grad["requirements"]["required"]["credits"] == 90.0


# ═══════════════════════════════════════════════════════════
# 7. MCP — schema / 展示接口（8）
# ═══════════════════════════════════════════════════════════


def test_mcp_spec_present():
    names = {s["name"] for s in ACADEMIC_TOOL_SPECS}
    assert "academic.get_major_knowledge" in names
    spec = next(s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_major_knowledge")
    assert spec["inputSchema"]["required"] == ["major", "version"]
    assert len(names) == 24  # Commit 24 新增 get_major_profile / list_courses + Commit 24 Layer get_student_profile + Commit 25 Context get_academic_context


def test_mcp_get_major_knowledge(kernel_env):
    handler = AcademicToolHandler(kernel_env["kernel"])
    result = handler.call(
        "academic.get_major_knowledge", {"major": "医学影像技术", "version": "2025"}
    )
    assert result["ok"] is True
    data = result["data"]
    assert data["major"] == "医学影像技术"
    assert data["college"] == "医学技术学院"
    assert data["degree"] == "理学学士"
    assert data["total_credit"] == 170.0
    assert data["modules"] == 7
    assert data["course_count"] == 62


def test_mcp_by_code(kernel_env):
    handler = AcademicToolHandler(kernel_env["kernel"])
    result = handler.call("academic.get_major_knowledge", {"major": "101003", "version": "2025"})
    assert result["ok"] is True
    assert result["data"]["major"] == "医学影像技术"


def test_mcp_by_name_english(kernel_env):
    handler = AcademicToolHandler(kernel_env["kernel"])
    result = handler.call("academic.get_major_knowledge", {"major": "英语", "version": "2025"})
    assert result["ok"] is True
    assert result["data"]["degree"] == "文学学士"
    assert result["data"]["total_credit"] == 124.0


def test_mcp_missing_major_clean_error(kernel_env):
    handler = AcademicToolHandler(kernel_env["kernel"])
    result = handler.call(
        "academic.get_major_knowledge", {"major": "不存在的专业", "version": "2025"}
    )
    assert result["ok"] is False
    assert result["error"]["code"] == "MAJOR_NOT_FOUND"


def test_mcp_requires_args(kernel_env):
    handler = AcademicToolHandler(kernel_env["kernel"])
    result = handler.call("academic.get_major_knowledge", {"major": "英语"})
    assert result["ok"] is False


def test_mcp_no_student_hash_needed(kernel_env):
    """展示接口是查询（非 Agent）：无需 student_hash 即可应答。"""
    handler = AcademicToolHandler(kernel_env["kernel"])
    result = handler.call(
        "academic.get_major_knowledge", {"major": "护理学", "version": "2025"}
    )
    assert result["ok"] is True
    assert result["data"]["total_credit"] == 185.0


def test_mcp_query_is_read_only(kernel_env):
    """查询不触发任何状态流转：registry/release 无新写入。"""
    from academic_copilot.knowledge_registry.repository import KnowledgeRegistryRepository

    handler = AcademicToolHandler(kernel_env["kernel"])
    handler.call("academic.get_major_knowledge", {"major": "药学", "version": "2025"})
    registry = kernel_env["kernel"]._registry_repo
    assert isinstance(registry, KnowledgeRegistryRepository)
    assert registry.stats()["total_artifacts"] == 4  # 仅 fixture 登记的 4 条

# ruff: noqa: S101  （pytest 测试天然使用 assert，与既有测试口径一致）
"""测试：Academic Copilot Web UI — Dashboard API View Model（Commit 29 Step 8）。

webui/view.py 只读组合层：
- kernel.get_academic_dashboard → 公开扁平 View Model（19 字段，确定性顺序）；
- identity（major_code / college / degree / course_count / total_credit）
  回声知识数据集（只组合不重算）；
- 错误契约：DashboardAPIError{code, detail, http_status}；
- demo 模式：list_student_fixtures（仅哈希 / 专业 / 代码 / fixture 标签）。

保证：
- 只读：fixture + 知识数据集，零写入；不 import ADE / sqlite / 网络；
- 无 PII：不返回姓名 / 学号 / 身份证 / 手机号 / 数据库路径；
- 确定性：同输入同输出（dashboard_hash 可复现）；
- 前端零计算：全部指标回声既有层。

覆盖（≈21）：A. View Model 契约（12）/ B. 错误契约（4）/ C. Demo 学生
清单（2）/ D. 安全边界（3）。
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

import pytest

from academic_copilot.kernel import CopilotKernel
from academic_copilot.webui.view import (
    VIEW_MODEL_FIELDS,
    DashboardAPIError,
    build_course_view_model,
    build_courses_view_model,
    build_dashboard_view_model,
    build_graduation_view_model,
    build_profile_view_model,
    build_system_view_model,
    list_student_fixtures,
)

_DEMO_HASH = "e3b8bdfe1d68a13a"  # data/students/student_demo.json（确定性哈希）
_COMPLETE_HASH = "0b15863394cc9d1a"


@pytest.fixture(scope="module")
def kernel() -> CopilotKernel:
    """fixture 路径 kernel + tmp 仓库（scripts 同口径，零写入真实 data/）。"""
    from academic_copilot.evaluation.repository import EvaluationRepository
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

    tmp = Path(tempfile.mkdtemp(prefix="webui-view-test-"))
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


# ═══ A. View Model 契约（12）═════════════════════════════


def test_view_model_top_level_fields(kernel):
    model = build_dashboard_view_model(kernel, _DEMO_HASH)
    assert list(model.keys()) == list(VIEW_MODEL_FIELDS)


def test_view_model_echoes_dashboard(kernel):
    """GPA / 风险 / 学分 / 规划 / 解释全部回声 dashboard（零重算）。"""
    model = build_dashboard_view_model(kernel, _DEMO_HASH)
    dashboard = kernel.get_academic_dashboard(_DEMO_HASH)
    assert model["gpa"] == dashboard["gpa"]
    assert model["risk_level"] == dashboard["risk_level"]
    assert model["risk_summary"] == dashboard["risk_summary"]
    assert model["plan_summary"] == dashboard["plan_summary"]
    assert model["academic_status"] == dashboard["academic_status"]
    assert model["credits"] == dashboard["credits"]
    assert model["explanations"] == dashboard["explanations"]
    assert model["recommendations"] == dashboard["recommendations"]
    assert model["dashboard_hash"] == dashboard["dashboard_hash"]


def test_view_model_identity_from_knowledge(kernel):
    """identity 回声知识数据集（英语 050201 2025）。"""
    model = build_dashboard_view_model(kernel, _DEMO_HASH)
    assert model["major"] == "英语"
    assert model["major_code"] == "050201"
    assert model["college"] == "外国语学院"
    assert model["degree"] == "文学学士"
    assert model["course_count"] == 109
    assert model["total_credit"] == 124.0


def test_view_model_version_default(kernel):
    assert build_dashboard_view_model(kernel, _DEMO_HASH)["version"] == "2025"


def test_view_model_version_passthrough(kernel):
    model = build_dashboard_view_model(kernel, _DEMO_HASH, version="2025")
    assert model["version"] == "2025"


def test_view_model_gpa_level_echo(kernel):
    """GPA 分类回声 Commit 23 classify_gpa（2.748 → normal，前端零重算）。"""
    model = build_dashboard_view_model(kernel, _DEMO_HASH)
    assert model["gpa_level"] == "normal"


def test_view_model_completion_rate_echo(kernel):
    """毕业进度回声 context.student.graduation_progress（0-1）。"""
    model = build_dashboard_view_model(kernel, _DEMO_HASH)
    credits = model["credits"]
    expected = round(
        credits["completed_credits"] / credits["required_credits"], 4
    )
    assert model["completion_rate"] == expected
    assert 0.0 <= model["completion_rate"] <= 1.0


def test_view_model_deterministic(kernel):
    a = build_dashboard_view_model(kernel, _DEMO_HASH)
    b = build_dashboard_view_model(kernel, _DEMO_HASH)
    assert a == b
    assert a["dashboard_hash"] == b["dashboard_hash"]


def test_view_model_student_stem(kernel):
    """fixture 文件名 stem 与 student_id 哈希同口径。"""
    by_hash = build_dashboard_view_model(kernel, _DEMO_HASH)
    by_stem = build_dashboard_view_model(kernel, "student_demo")
    assert by_hash == by_stem


def test_view_model_complete_student(kernel):
    model = build_dashboard_view_model(kernel, _COMPLETE_HASH)
    assert model["credits"]["completed_credits"] == 119.0
    assert model["credits"]["remaining_credits"] == 5.0
    assert model["gpa"] is not None


def test_view_model_credits_shape(kernel):
    credits = build_dashboard_view_model(kernel, _DEMO_HASH)["credits"]
    assert set(credits.keys()) == {
        "completed_credits",
        "required_credits",
        "remaining_credits",
    }


def test_view_model_explanations_shape(kernel):
    for item in build_dashboard_view_model(kernel, _DEMO_HASH)["explanations"]:
        assert set(item.keys()) == {
            "type", "title", "description", "evidence", "rule",
        }
        assert isinstance(item["evidence"], dict)


def test_view_model_recommendations_shape(kernel):
    for action in build_dashboard_view_model(kernel, _DEMO_HASH)["recommendations"]:
        assert "type" in action and "text" in action


def test_view_model_gpa_none_preserved():
    """无数值成绩 → gpa=None 如实保留（不伪造）。"""

    class _FakeRegistry:
        def default_name(self):
            return "fixture"

    class _FakeKernel:
        @property
        def student_source_registry(self):
            return _FakeRegistry()

        def get_academic_dashboard(self, student_hash, version="", source=None):
            return {
                "student_hash": _DEMO_HASH,
                "major": "英语",
                "academic_status": "UNKNOWN",
                "credits": {
                    "completed_credits": 80.0,
                    "required_credits": 124.0,
                    "remaining_credits": 44.0,
                },
                "gpa": None,
                "risk_level": "MEDIUM",
                "risk_summary": "风险摘要",
                "plan_summary": "规划摘要",
                "explanations": (),
                "recommendations": (),
                "dashboard_hash": "a" * 64,
            }

        def get_academic_context(self, student, major="", version="", source=None):
            return {
                "student": {
                    "gpa_level": "unknown",
                    "graduation_progress": 80.0 / 124.0,
                },
                "context_hash": "b" * 64,
            }

    model = build_dashboard_view_model(_FakeKernel(), _DEMO_HASH)  # type: ignore[arg-type]
    assert model["gpa"] is None
    assert model["gpa_level"] == "unknown"
    assert model["explanations"] == []
    assert model["recommendations"] == []


# ═══ B. 错误契约（4）═════════════════════════════════════


def test_missing_student_raises(kernel):
    with pytest.raises(DashboardAPIError) as exc:
        build_dashboard_view_model(kernel, "")
    assert exc.value.code == "MISSING_STUDENT"
    assert exc.value.http_status == 400


def test_whitespace_student_raises(kernel):
    with pytest.raises(DashboardAPIError) as exc:
        build_dashboard_view_model(kernel, "   ")
    assert exc.value.code == "MISSING_STUDENT"


def test_unknown_student_raises(kernel):
    with pytest.raises(DashboardAPIError) as exc:
        build_dashboard_view_model(kernel, "no_such_student")
    assert exc.value.code == "STUDENT_NOT_FOUND"
    assert exc.value.http_status == 404


def test_unknown_version_raises(kernel):
    with pytest.raises(DashboardAPIError) as exc:
        build_dashboard_view_model(kernel, _DEMO_HASH, version="1999")
    assert exc.value.code == "MAJOR_NOT_FOUND"
    assert exc.value.http_status == 404


def test_error_to_dict():
    err = DashboardAPIError("STUDENT_NOT_FOUND", "detail text", http_status=404)
    assert err.to_dict() == {"code": "STUDENT_NOT_FOUND", "detail": "detail text"}


# ═══ C. Demo 学生清单（2）════════════════════════════════


def test_list_student_fixtures_shape():
    rows = list_student_fixtures()
    assert len(rows) == 2
    for row in rows:
        assert set(row.keys()) == {
            "student_hash", "major", "major_code", "label",
        }
        assert re.fullmatch(r"[0-9a-f]{16}", row["student_hash"])


def test_list_student_fixtures_sorted():
    rows = list_student_fixtures()
    codes = [row["major_code"] for row in rows]
    assert codes == sorted(codes)
    assert all(row["major"] == "英语" for row in rows)


# ═══ D. 安全边界（3）═════════════════════════════════════


def _walk(obj, path="root"):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield f"{path}.{key}", key, value
            yield from _walk(value, f"{path}.{key}")
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            yield from _walk(value, f"{path}[{index}]")


def test_view_model_no_pii(kernel):
    """View Model 不含姓名 / 学号 / 身份证 / 手机号 / 数据库路径。"""
    model = build_dashboard_view_model(kernel, _DEMO_HASH)
    forbidden_keys = ("student_id", "name", "phone", "id_card", "password",
                      "cookie", "session", "sqlite", "db_path", "file")
    serialized = str(model)
    for full_path, key, _ in _walk(model):
        assert key not in forbidden_keys, full_path
    for marker in ("student_demo.json", ".sqlite", "D:\\", "C:\\"):
        assert marker not in serialized


def test_view_imports_clean():
    """view.py 不 import ADE / sqlite / 网络（只组合，零副作用）。"""
    text = _read_module("view.py")
    assert "sqlite3" not in text
    assert "urllib" not in text
    assert "requests" not in text
    assert "socket" not in text
    assert "http.server" not in text
    bad = re.compile(
        r"^\s*(?:from|import)\s+(ade|copilot|decision|knowledge|student|application)\b",
        re.MULTILINE,
    )
    assert not bad.search(text)


def test_server_imports_clean():
    """server.py 只用 stdlib http.server（零第三方依赖）。"""
    text = _read_module("server.py")
    assert "flask" not in text and "fastapi" not in text and "aiohttp" not in text


# ═══ E. Commit 30 Web Application 视图模型（16）═══════════


def test_profile_view_model_fields(kernel):
    model = build_profile_view_model(kernel, _DEMO_HASH)
    assert set(model.keys()) == {
        "student_hash", "major", "major_code", "college", "degree",
        "duration", "version", "academic_year", "total_credit",
        "course_count", "source_type", "source_note", "modules",
        "requirements",
    }


def test_profile_view_model_values(kernel):
    model = build_profile_view_model(kernel, _DEMO_HASH)
    assert model["major"] == "英语"
    assert model["major_code"] == "050201"
    assert model["college"] == "外国语学院"
    assert model["degree"] == "文学学士"
    assert model["duration"] == 4
    assert model["version"] == "2025"
    assert model["total_credit"] == 124.0
    assert model["course_count"] == 109
    assert model["source_type"] == "official"


def test_profile_modules_real_dataset(kernel):
    """培养模块来自真实 graduation.json（禁止编造模块）。"""
    modules = build_profile_view_model(kernel, _DEMO_HASH)["modules"]
    assert len(modules) == 5
    first = modules[0]
    assert set(first.keys()) == {
        "module", "name", "type", "required_credits", "course_count",
    }
    by_name = {m["name"]: m for m in modules}
    assert by_name["必修课"]["type"] == "MANDATORY"
    assert by_name["必修课"]["required_credits"] == 90.0
    assert by_name["必修课"]["course_count"] == 34
    assert by_name["选修课"]["type"] == "OPTIONAL"
    assert by_name["专业方向选修课"]["course_count"] == 38


def test_profile_requirements_echo(kernel):
    req = build_profile_view_model(kernel, _DEMO_HASH)["requirements"]
    assert req == {
        "elective": {"credits": 34.0},
        "practice": {"credits": 0.0},
        "required": {"credits": 90.0},
        "thesis": {"credits": 0},
    }


def test_profile_student_stem_equivalent(kernel):
    by_hash = build_profile_view_model(kernel, _DEMO_HASH)
    by_stem = build_profile_view_model(kernel, "student_demo")
    assert by_hash == by_stem


def test_courses_view_model(kernel):
    model = build_courses_view_model(kernel, _DEMO_HASH)
    assert model["count"] == 109
    assert model["major"] == "英语"
    assert model["major_code"] == "050201"
    first = model["courses"][0]
    assert set(first.keys()) == {"id", "name", "credits", "semester", "type", "module"}
    assert first["id"] == "ENG001"
    assert first["name"] == "中国文化概要"
    assert first["credits"] == 2.0
    assert first["semester"] is None  # 数据集如实缺失，不猜测


def test_courses_deterministic_sorted(kernel):
    a = build_courses_view_model(kernel, _DEMO_HASH)
    b = build_courses_view_model(kernel, _DEMO_HASH)
    assert a == b
    ids = [c["id"] for c in a["courses"]]
    assert ids == sorted(ids)


def test_course_view_model_found(kernel):
    model = build_course_view_model(kernel, _DEMO_HASH, course_id="ENG001")
    assert model["course"]["name"] == "中国文化概要"
    assert model["course"]["module"] == "必修课"


def test_course_view_model_not_found(kernel):
    with pytest.raises(DashboardAPIError) as exc:
        build_course_view_model(kernel, _DEMO_HASH, course_id="NOPE")
    assert exc.value.code == "COURSE_NOT_FOUND"
    assert exc.value.http_status == 404


def test_course_missing_id(kernel):
    with pytest.raises(DashboardAPIError) as exc:
        build_course_view_model(kernel, _DEMO_HASH, course_id="")
    assert exc.value.code == "INVALID_REQUEST"
    assert exc.value.http_status == 400


def test_graduation_view_model(kernel):
    model = build_graduation_view_model(kernel, _DEMO_HASH)
    assert model["total_credit"] == 124.0
    assert model["requirements"]["required"]["credits"] == 90.0
    assert model["requirements"]["elective"]["credits"] == 34.0
    assert len(model["modules"]) == 5
    assert model["student"]["completed_credits"] == 87.5
    assert model["student"]["required_credits"] == 124.0
    assert model["student"]["remaining_credits"] == 36.5


def test_graduation_modules_shape(kernel):
    from academic_copilot.webui.view import GRADUATION_MODULE_FIELDS

    for module in build_graduation_view_model(kernel, _DEMO_HASH)["modules"]:
        assert tuple(module.keys()) == GRADUATION_MODULE_FIELDS


def test_system_view_model(kernel):
    model = build_system_view_model()
    assert model["service"] == "academic-copilot-webui"
    assert model["version"] == "2025"
    assert model["mode"] == "READ ONLY"
    assert model["agent"] == "DISABLED"
    assert model["llm"] == "DISABLED"
    assert model["rag"] == "DISABLED"
    assert model["vector_db"] == "DISABLED"
    assert "广东医科大学" in model["source_note"]


def test_system_majors_list(kernel):
    majors = build_system_view_model()["majors"]
    assert len(majors) >= 1
    for item in majors:
        assert set(item.keys()) == {"major_code", "major_name", "version"}
        assert "directory" not in item  # 不暴露文件系统路径
    assert majors[0]["major_code"] == "050201"
    assert majors[0]["major_name"] == "英语"


def test_system_no_internal_governance_keys(kernel):
    """system 视图不含 registry / release / audit / gate 任何内容。"""
    serialized = str(build_system_view_model())
    for marker in ("registry", "release", "audit", "gate", "sqlite", "event"):
        assert marker not in serialized.lower()


def test_web_app_views_no_pii(kernel):
    """Commit 30 全部视图模型无敏感键 / 无数据库路径。

    - "name" 除外：课程/模块/专业名称是**公开知识数据**（课程名称非个人姓名）；
    - 个人标识（student_id / 电话 / 身份证 / cookie…）一律禁止。
    """
    builders = [
        lambda: build_profile_view_model(kernel, _DEMO_HASH),
        lambda: build_courses_view_model(kernel, _DEMO_HASH),
        lambda: build_course_view_model(kernel, _DEMO_HASH, course_id="ENG001"),
        lambda: build_graduation_view_model(kernel, _DEMO_HASH),
        build_system_view_model,
    ]
    forbidden = ("student_id", "phone", "id_card", "password",
                 "cookie", "session", "sqlite", "db_path", "file")
    for builder in builders:
        model = builder()
        serialized = str(model)
        for full_path, key, _ in _walk(model):
            assert key not in forbidden, full_path
        assert ".sqlite" not in serialized
        assert "D:\\" not in serialized


def test_web_app_views_error_contract(kernel):
    """profile / courses / graduation：缺参 400，未知学生 404。"""
    for builder in (
        lambda: build_profile_view_model(kernel, ""),
        lambda: build_courses_view_model(kernel, ""),
        lambda: build_graduation_view_model(kernel, ""),
    ):
        with pytest.raises(DashboardAPIError) as exc:
            builder()
        assert exc.value.code == "MISSING_STUDENT"
        assert exc.value.http_status == 400
    for builder in (
        lambda: build_profile_view_model(kernel, "nope"),
        lambda: build_courses_view_model(kernel, "nope"),
        lambda: build_graduation_view_model(kernel, "nope"),
    ):
        with pytest.raises(DashboardAPIError) as exc:
            builder()
        assert exc.value.code == "STUDENT_NOT_FOUND"
        assert exc.value.http_status == 404


def _read_module(name: str) -> str:
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent / "webui"
    return (root / name).read_text(encoding="utf-8")

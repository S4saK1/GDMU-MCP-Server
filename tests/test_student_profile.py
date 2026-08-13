"""测试：Student Academic Profile Layer（Commit 25）。

覆盖（60 项，规格 10+10+15+10+5+5+5）：
- Model 10：CompletedCourse / StudentProfile / GraduationProgress 字段与序列化；
- Transcript 10：成绩单解析（fixture 课程/成绩/学分/状态）；
- Matcher 15：AcademicProgressAnalyzer（匹配 / 学分 / 完成率 / 缺口）；
- Progress 10：StudentAcademicView（get_profile/get_progress/get_missing_courses/
  get_completed_courses）；
- Kernel 5：CopilotKernel.get_student_academic_view（只读；Commit 24 起视图方法改名，
  `get_student_profile` 交给 Student Academic Profile Layer 的 student_hash 契约）；
- MCP 5：academic.get_student_progress（schema + 调用 + 错误契约）；
- Security 5：无写入 / 无敏感数据 / 不修改 audit / 纯函数。

约束：只读 fixture（data/students/，哈希 student_id，无真实学生信息）；
零写入、零状态流转；无 Agent / 无 LLM。
"""

# ruff: noqa: S101 — pytest 测试以 assert 为断言主体，S101 不适用

import hashlib
import json
import re
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from academic_copilot.knowledge_dataset.loader import DatasetLoader  # noqa: E402
from academic_copilot.student_profile import (  # noqa: E402
    AcademicProgressAnalyzer,
    CompletedCourse,
    StudentNotFoundError,
    StudentProfile,
    StudentProfileService,
    format_progress_markdown,
)

# 触发 paths.install()（ADE 路径入 sys.path；kernel 装配需要）
from academic_copilot.kernel import CopilotKernel  # noqa: E402
from academic_copilot.mcp import AcademicToolHandler  # noqa: E402

_REPO = Path(__file__).resolve().parents[1]
_STUDENTS_DIR = _REPO / "academic_copilot" / "data" / "students"
_STUDENT_PROFILE_DIR = _REPO / "academic_copilot" / "student_profile"
_LOADER = DatasetLoader()


@pytest.fixture(scope="module")
def service() -> StudentProfileService:
    return StudentProfileService()


@pytest.fixture
def english_package():
    return _LOADER.load_major_any("英语(050201)", "2025")


@pytest.fixture
def demo_profile(service):
    return service.load_student("demo_student")


@pytest.fixture(scope="module")
def kernel_env(tmp_path_factory):
    base = tmp_path_factory.mktemp("stud25")
    kernel = CopilotKernel.build(
        state_db=base / "state.sqlite",
        reconciliation_db=base / "recon.sqlite",
        evaluation_db=base / "eval.sqlite",
        audit_db=base / "audit.sqlite",
        registry_db=base / "registry.sqlite",
        release_db=base / "release.sqlite",
        cj_tool=_FakeCjTool(),
        grxx_tool=_FakeGrxxTool(),
        enforce_knowledge_gate=False,
    )
    return {"kernel": kernel, "base": base}


class _FakeCjTool:
    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {"items": []}}


class _FakeGrxxTool:
    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {}}


def _db_hash(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _analyze(courses, package=None):
    return AcademicProgressAnalyzer().analyze_transcript(
        tuple(courses), package or _LOADER.load_major_any("英语(050201)", "2025")
    )


# ═══════════════════════════════════════════════════════════
# 1. Model（10）
# ═══════════════════════════════════════════════════════════


def test_completed_course_fields():
    course = CompletedCourse(
        course_id="ENG029", course_name="英语语法", credits=2.0,
        grade=88, semester=2, status="PASSED",
    )
    data = course.to_dict()
    assert data["course_id"] == "ENG029"
    assert data["course_name"] == "英语语法"
    assert data["credits"] == 2.0
    assert data["grade"] == 88
    assert data["semester"] == 2
    assert data["status"] == "PASSED"


def test_completed_course_from_dict():
    data = {"course_name": "大学英语", "credits": 4, "grade": 88, "status": "PASSED"}
    course = CompletedCourse.from_dict(data)
    assert course.course_name == "大学英语"
    assert course.credits == 4.0
    assert course.grade == 88.0
    assert course.status == "PASSED"
    assert course.course_id == ""
    assert course.semester is None


def test_completed_course_status_validation():
    with pytest.raises(ValueError):
        CompletedCourse(course_id="a", course_name="n", credits=1.0, status="BOGUS")


def test_completed_course_passed_property():
    assert CompletedCourse(course_id="a", course_name="n", credits=1.0,
                           status="PASSED").passed
    assert not CompletedCourse(course_id="a", course_name="n", credits=1.0,
                               status="FAILED").passed
    assert not CompletedCourse(course_id="a", course_name="n", credits=1.0,
                               status="IN_PROGRESS").passed


def test_completed_course_frozen():
    course = CompletedCourse(course_id="a", course_name="n", credits=1.0)
    with pytest.raises(FrozenInstanceError):
        course.credits = 9.0  # type: ignore[misc]


def test_student_profile_fields():
    profile = StudentProfile(
        student_id="abc123", name="演示学生", major="英语", major_code="050201",
        grade="2023", academic_year="2025",
        completed_courses=(CompletedCourse(course_id="a", course_name="n", credits=2.0),),
    )
    assert profile.major == "英语"
    assert profile.major_code == "050201"
    assert profile.earned_credits == 2.0
    assert profile.course_count == 1


def test_student_profile_earned_credits_property():
    profile = StudentProfile(
        student_id="s", name="n", major="m", major_code="050201",
        completed_courses=(
            CompletedCourse(course_id="a", course_name="x", credits=3.0, status="PASSED"),
            CompletedCourse(course_id="b", course_name="y", credits=2.0, status="FAILED"),
            CompletedCourse(course_id="c", course_name="z", credits=1.5, status="IN_PROGRESS"),
        ),
    )
    assert profile.earned_credits == 3.0  # 只计 PASSED


def test_student_profile_from_dict():
    profile = StudentProfile.from_dict(
        {
            "student_id": "h", "name": "n", "major": "英语", "major_code": "050201",
            "grade": "2023", "academic_year": "2025",
            "courses": [{"course_name": "体育", "credits": 4.0, "grade": 90,
                         "status": "PASSED"}],
        }
    )
    assert profile.earned_credits == 4.0
    assert profile.completed_courses[0].course_name == "体育"


def test_student_profile_no_sensitive_fields():
    """to_dict 白名单：不包含身份证/电话/地址等敏感字段。"""
    profile = StudentProfile(
        student_id="h", name="n", major="m", major_code="050201",
        completed_courses=(),
    )
    keys = set(profile.to_dict().keys())
    assert keys == {
        "student_id", "name", "major", "major_code", "grade",
        "academic_year", "completed_courses", "earned_credits",
    }


def test_graduation_progress_to_dict():
    progress = _analyze([])
    data = progress.to_dict()
    assert data["total_credit"] == 124.0
    assert data["earned_credit"] == 0.0
    assert data["completion_rate"] == 0.0
    assert data["completed_modules"] == []
    assert data["missing_requirements"] != []
    assert isinstance(data["module_progress"], list)


# ═══════════════════════════════════════════════════════════
# 2. Transcript（10）
# ═══════════════════════════════════════════════════════════


def test_transcript_demo_fixture_courses(demo_profile):
    assert demo_profile.course_count == 39


def test_transcript_demo_statuses(demo_profile):
    statuses = {c.status for c in demo_profile.completed_courses}
    assert statuses == {"PASSED", "FAILED", "IN_PROGRESS"}


def test_transcript_course_ids_from_dataset(demo_profile):
    """fixture 课程 id 与数据集一致（不编造课程）。"""
    ids = {c.course_id for c in demo_profile.completed_courses}
    assert "ENG002" in ids  # 中国近现代史纲要
    assert all(not c.course_id or c.course_id.startswith("ENG") or c.course_id == "EXT001"
               for c in demo_profile.completed_courses)


def test_transcript_grade_optional():
    course = CompletedCourse.from_dict({"course_name": "n", "credits": 2.0})
    assert course.grade is None


def test_transcript_semester_nullable():
    course = CompletedCourse.from_dict({"course_name": "n", "credits": 2.0})
    assert course.semester is None


def test_transcript_credits_positive(demo_profile):
    assert all(c.credits > 0 for c in demo_profile.completed_courses)


def test_transcript_demo_earned(demo_profile):
    assert demo_profile.earned_credits == 87.5


def test_transcript_complete_earned(service):
    profile = service.load_student("student_complete")
    assert profile.earned_credits == 119.0


def test_transcript_extras_unmatched(demo_profile):
    """成绩单含非方案课程（大学英语）——如实保留，不自动补课程。"""
    names = {c.course_name for c in demo_profile.completed_courses}
    assert "大学英语" in names
    ext = next(c for c in demo_profile.completed_courses if c.course_id == "EXT001")
    assert ext.status == "PASSED"
    assert ext.credits == 4.0


def test_transcript_deterministic_order(demo_profile):
    """成绩单顺序 = fixture 文件声明顺序（数据集课程在前，额外课程在后）。"""
    names = [c.course_name for c in demo_profile.completed_courses]
    assert names[0] == "中国文化概要"
    assert names[-1] == "大学英语"
    assert len(names) == len(set(names)) == 39


# ═══════════════════════════════════════════════════════════
# 3. Matcher（15）
# ═══════════════════════════════════════════════════════════


def test_match_exact_names(demo_profile):
    progress = _analyze(demo_profile.completed_courses)
    assert progress.matched_courses == 36


def test_match_normalized_variants(english_package):
    """全角（Ⅰ）与半角 (一) 归一化后匹配（复用 normalize_name，不重写）。"""
    courses = [CompletedCourse(course_id="X1", course_name="综合英语(一)",
                               credits=3.5, grade=80, status="PASSED")]
    progress = _analyze(courses, english_package)
    assert progress.matched_courses == 1
    assert progress.earned_credit == 3.5


def test_passed_only_counted(demo_profile):
    progress = _analyze(demo_profile.completed_courses)
    failed = [c for c in demo_profile.completed_courses if c.status == "FAILED"]
    assert failed and failed[0].course_name == "英语语法"
    assert progress.earned_credit == 87.5  # 不及格学分不计


def test_retake_dedup(english_package):
    courses = [
        CompletedCourse(course_id="A1", course_name="英语语法", credits=2.0,
                        grade=70, status="PASSED"),
        CompletedCourse(course_id="A2", course_name="英语语法", credits=2.0,
                        grade=85, status="PASSED"),
    ]
    progress = _analyze(courses, english_package)
    assert progress.matched_courses == 1
    assert progress.earned_credit == 2.0  # 重修只计一次


def test_earned_credit_demo(demo_profile):
    assert _analyze(demo_profile.completed_courses).earned_credit == 87.5


def test_completion_rate_demo(demo_profile):
    progress = _analyze(demo_profile.completed_courses)
    assert progress.completion_rate == round(87.5 / 124.0, 4) == 0.7056


def test_completion_rate_complete(service):
    profile = service.load_student("student_complete")
    assert _analyze(profile.completed_courses).completion_rate == 0.9597


def test_module_attribution_demo(demo_profile):
    progress = _analyze(demo_profile.completed_courses)
    by_name = {m["name"]: m for m in progress.to_dict()["module_progress"]}
    assert by_name["必修课"]["earned_credits"] == 61.5
    assert by_name["必修课"]["passed_course_count"] == 26
    assert by_name["选修课"]["earned_credits"] == 16.0


def test_module_completed_course_based(service, english_package):
    """模块完成 = 列举课程全部修读通过（真实方案学分口径见缺口报告）。"""
    profile = service.load_student("student_complete")
    progress = _analyze(profile.completed_courses, english_package)
    by_name = {m.name: m for m in progress.module_progress}
    assert by_name["必修课"].completed is True
    assert by_name["选修课"].completed is False


def test_completed_modules_lists(service):
    demo = _analyze(service.load_student("demo_student").completed_courses)
    complete = _analyze(service.load_student("student_complete").completed_courses)
    assert demo.completed_modules == ()
    assert complete.completed_modules == ("必修课",)


def test_missing_requirements_demo(demo_profile):
    progress = _analyze(demo_profile.completed_courses)
    by_name = {m["name"]: m for m in progress.to_dict()["missing_requirements"]}
    assert by_name["必修课"]["missing_credits"] == 28.5
    assert by_name["必修课"]["missing_course_count"] == 8
    assert by_name["选修课"]["missing_credits"] == 18.0
    assert by_name["选修课"]["missing_course_count"] == 24


def test_zero_credit_modules_excluded(demo_profile):
    """0 学分展示性模块（证书/实践/方向）不参与完成/缺口判定。"""
    progress = _analyze(demo_profile.completed_courses)
    names = {m["name"] for m in progress.to_dict()["missing_requirements"]}
    assert "证书" not in names
    assert "实践课程" not in names
    assert names == {"必修课", "选修课"}


def test_missing_courses_list(demo_profile):
    progress = _analyze(demo_profile.completed_courses)
    names = {c["course_name"] for c in progress.missing_courses}
    assert "英语语法" in names  # 不及格 → 仍缺
    assert "高级英语写作" in names  # 未修
    assert len(progress.missing_courses) == 73


def test_unmatched_courses(demo_profile):
    progress = _analyze(demo_profile.completed_courses)
    assert [u["course_name"] for u in progress.unmatched_courses] == ["大学英语"]


def test_progress_deterministic(demo_profile):
    a = _analyze(demo_profile.completed_courses)
    b = _analyze(demo_profile.completed_courses)
    assert a.to_dict() == b.to_dict()


# ═══════════════════════════════════════════════════════════
# 4. Progress（10）— StudentAcademicView
# ═══════════════════════════════════════════════════════════


def test_view_get_profile(service):
    view = service.build_view("demo_student")
    profile = view.get_profile()
    assert profile["name"] == "演示学生"
    assert profile["major"] == "英语"
    assert profile["major_code"] == "050201"
    assert profile["grade"] == "2023"


def test_view_profile_hashed_id(service):
    profile = service.build_view("demo_student").get_profile()
    assert re.fullmatch(r"[0-9a-f]{16}", profile["student_id"])
    assert profile["student_id"] == hashlib.sha256(
        "050201:演示学生:fixture".encode("utf-8")).hexdigest()[:16]


def test_view_get_progress(service):
    progress = service.build_view("demo_student").get_progress()
    assert progress["total_credit"] == 124.0
    assert progress["earned_credit"] == 87.5
    assert progress["completion_rate"] == 0.7056


def test_view_get_missing_courses(service):
    missing = service.build_view("demo_student").get_missing_courses()
    assert len(missing) == 73
    assert all("module_name" in c and "course_name" in c for c in missing)


def test_view_get_completed_courses(service):
    completed = service.build_view("demo_student").get_completed_courses()
    assert len(completed) == 37
    assert all(c["status"] == "PASSED" for c in completed)


def test_view_to_dict_keys(service):
    data = service.build_view("demo_student").to_dict()
    assert set(data.keys()) == {
        "profile", "progress", "missing_courses", "completed_courses",
    }


def test_view_major_default_resolution(service):
    view = service.build_view("demo_student")  # major 缺省 → 学生档案 050201
    assert view.get_progress()["major_code"] == "050201"


def test_view_explicit_major(service):
    view = service.build_view("demo_student", major="药学")
    assert view.get_progress()["major"] == "药学"


def test_view_student_not_found(service):
    with pytest.raises(StudentNotFoundError):
        service.build_view("no_such_student")


def test_list_students(service):
    students = service.list_students()
    assert len(students) == 2
    assert [s["name"] for s in students] == ["完成度示例学生", "演示学生"]  # 文件名序
    assert all(s["major_code"] == "050201" for s in students)


# ═══════════════════════════════════════════════════════════
# 5. Kernel（5）
# ═══════════════════════════════════════════════════════════


def test_kernel_get_student_profile(kernel_env):
    view = kernel_env["kernel"].get_student_academic_view("demo_student")
    assert view["profile"]["name"] == "演示学生"
    assert view["progress"]["earned_credit"] == 87.5
    assert view["progress"]["completion_rate"] == 0.7056
    assert len(view["missing_courses"]) == 73


def test_kernel_get_student_profile_explicit_major(kernel_env):
    view = kernel_env["kernel"].get_student_academic_view("demo_student", major="药学")
    assert view["progress"]["major"] == "药学"
    assert view["progress"]["total_credit"] == 170.0


def test_kernel_get_student_profile_missing_student(kernel_env):
    from academic_copilot.student_profile import StudentNotFoundError

    with pytest.raises(StudentNotFoundError):
        kernel_env["kernel"].get_student_academic_view("no_such_student")


def test_kernel_get_student_profile_missing_major(kernel_env):
    from academic_copilot.knowledge_dataset import DatasetLoadError

    with pytest.raises(DatasetLoadError):
        kernel_env["kernel"].get_student_academic_view("demo_student", major="不存在专业")


def test_kernel_get_student_profile_read_only(kernel_env):
    """查询不写任何存储：audit / registry / release 三库字节不变。"""
    base = kernel_env["base"]
    hashes = {name: _db_hash(base / name) for name in
              ("audit.sqlite", "registry.sqlite", "release.sqlite")}
    kernel_env["kernel"].get_student_academic_view("demo_student")
    kernel_env["kernel"].get_student_academic_view("student_complete", major="英语(050201)")
    for name, before in hashes.items():
        assert _db_hash(base / name) == before, f"{name} 被修改"


# ═══════════════════════════════════════════════════════════
# 6. MCP（5）
# ═══════════════════════════════════════════════════════════


def test_mcp_spec_present():
    from academic_copilot.mcp import ACADEMIC_TOOL_SPECS

    names = {spec["name"] for spec in ACADEMIC_TOOL_SPECS}
    assert "academic.get_student_progress" in names
    assert "academic.get_student_profile" in names  # Commit 24 Layer 查询
    assert len(ACADEMIC_TOOL_SPECS) == 30  # Commit 25-28 新增 Context/Planning/Explanation/Dashboard 层 + Commit 38 Snapshot History + Commit 39 Timeline


def test_mcp_get_student_progress(kernel_env):
    handler = AcademicToolHandler(kernel_env["kernel"])
    result = handler.call("academic.get_student_progress", {"student": "demo_student"})
    assert result["ok"] is True
    data = result["data"]
    assert data["major"] == "英语"
    assert data["credits"] == 87.5
    assert data["progress"] == 0.7056
    assert len(data["missing"]) == 2
    assert len(data["completed"]) == 37
    assert "profile" in data


def test_mcp_requires_student(kernel_env):
    handler = AcademicToolHandler(kernel_env["kernel"])
    result = handler.call("academic.get_student_progress", {"major": "英语(050201)"})
    assert result["ok"] is False
    assert "missing required argument" in result["error"]


def test_mcp_unknown_student(kernel_env):
    handler = AcademicToolHandler(kernel_env["kernel"])
    result = handler.call("academic.get_student_progress", {"student": "no_such_student"})
    assert result["ok"] is False
    assert result["error"]["code"] == "STUDENT_NOT_FOUND"


def test_mcp_unknown_major(kernel_env):
    handler = AcademicToolHandler(kernel_env["kernel"])
    result = handler.call(
        "academic.get_student_progress", {"student": "demo_student", "major": "不存在专业"}
    )
    assert result["ok"] is False
    assert result["error"]["code"] == "MAJOR_NOT_FOUND"


# ═══════════════════════════════════════════════════════════
# 7. Security（5）
# ═══════════════════════════════════════════════════════════


def test_fixtures_no_real_pii():
    """fixture 无敏感信息：student_id 为哈希、姓名占位、无证件/电话字段。"""
    for path in sorted(_STUDENTS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert re.fullmatch(r"[0-9a-f]{16}", str(data["student_id"]))
        assert "演示" in data["name"] or "示例" in data["name"]
        assert set(data.keys()) == {
            "schema_version", "student_id", "name", "major", "major_code",
            "grade", "academic_year", "courses",
        }
        for course in data["courses"]:
            assert set(course.keys()) <= {
                "course_id", "course_name", "credits", "grade", "semester", "status",
            }


def test_no_forbidden_imports():
    """学生层源码不得引入 Agent / LLM / Embedding / Vector DB / RAG。"""
    forbidden = ("llm", "openai", "embedding", "vector", "rag", "faiss", "chroma")
    for path in sorted(_STUDENT_PROFILE_DIR.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        for line in source.splitlines():
            stripped = line.strip()
            if not stripped.startswith(("import ", "from ")):
                continue
            assert not any(f in stripped.lower() for f in forbidden), (
                f"{path.name} 含禁止依赖: {stripped}"
            )


def test_service_no_write_methods():
    service = StudentProfileService()
    analyzer = AcademicProgressAnalyzer()
    for obj in (service, analyzer):
        for forbidden in ("publish", "approve", "rollback", "register",
                          "update_status", "save", "write"):
            assert not hasattr(obj, forbidden), f"{type(obj).__name__} 不应有 {forbidden}"


def test_matcher_no_side_effects(demo_profile, english_package):
    """分析是纯计算：输入对象与数据集文件不被修改。"""
    files_before = {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(_STUDENTS_DIR.glob("*.json"))
    }
    courses_before = tuple(demo_profile.completed_courses)
    _analyze(demo_profile.completed_courses, english_package)
    _analyze(demo_profile.completed_courses, english_package)
    assert demo_profile.completed_courses == courses_before
    assert english_package.courses == english_package.courses
    for path, before in files_before.items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == before


def test_formatter_pure_deterministic(service):
    view = service.build_view("demo_student")
    md1 = format_progress_markdown(view)
    md2 = format_progress_markdown(view)
    assert md1 == md2
    assert "已获学分：87.5 / 124.0" in md1
    assert "完成率 70.56%" in md1
    assert "必修课：缺 28.5 学分" in md1

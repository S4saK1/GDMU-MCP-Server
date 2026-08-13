# ruff: noqa: S101  （pytest 测试天然使用 assert，与既有测试口径一致）
"""测试：Imported Transcript Data Source Layer（Commit 32）。

ImportedTranscriptDataSource —— 第二个具体 StudentDataSource adapter，
证明 Commit 31 的 Source 抽象是真正 source-agnostic 的。

覆盖（≈77，≥60）：
A. Model 兼容（10）   导入 → StudentDataSnapshot（构造 / 课程兼容 / frozen /
                      digest 确定性 / 鸭子别名）
B. JSON 解析（8）     合法 / 坏 JSON / 非对象 / 缺字段 / 不支持的 schema
C. Security（9）      非法 hash / 文件名内容不一致 / PII / 凭据 / 路径穿越 /
                      hex 大小写归一化
D. 课程校验（10）     非法学分 / 非法成绩 / 非法状态 / 重复 ID / 缺字段
E. Source 行为（9）   get_snapshot / list_students / missing / 确定性 / 注入
F. Kernel 集成（9）  注入导入源 / 缺省 fixture 不变 / get_student_snapshot /
                      profile / context / planning / explanation / dashboard
G. Architecture（5） 不 import ADE / student_profile / kernel / MCP / sqlite /
                      网络库；Source ≠ Intelligence；零写入
H. Determinism（6）  同输入 → digest / profile_hash / context_hash / plan_hash /
                      explanation_hash / dashboard_hash 完全一致
I. Read-only（5）     registry / release / audit / state / data/*.json 字节不变
J. 等价性（4）       fixture vs imported：snapshot.digest + 全链路哈希一致
K. WebUI（5）         注入导入源后 /api/dashboard、/api/profile、/api/courses、
                      /api/graduation 正常；fixture kernel 回归

约束：纯只读；零新依赖；导入源不 import ADE / student_profile / kernel /
MCP / sqlite / 网络库；无 GPA / 风险 / 毕业判定 / 规划计算。
"""

from __future__ import annotations

import contextlib
import http.client
import json
import re
import subprocess
import sys
import threading
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from academic_copilot.kernel import CopilotKernel
from academic_copilot.student_source import (
    FixtureStudentDataSource,
    ImportedTranscriptDataSource,
    SourceCourseRecord,
    StudentDataSnapshot,
)
from academic_copilot.student_source.errors import (
    InvalidStudentHashError,
    SourceUnavailableError,
    StudentNotFoundError,
)

_REPO = Path(__file__).resolve().parents[2]
_DATA_DIR = _REPO / "academic_copilot" / "data"
_IMPORT_ROOT = _DATA_DIR / "imports" / "students"
_SOURCE_DIR = _REPO / "academic_copilot" / "student_source"

_DEMO_HASH = "e3b8bdfe1d68a13a"  # data/imports/students/e3b8bdfe1d68a13a.json
_COMPLETE_HASH = "0b15863394cc9d1a"
_DEMO_CREDITS = 87.5


# ═══ 测试辅助 ─────────────────────────────────────────────


def _write_import(root: Path, name: str, data: dict) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / name
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _valid_import(**overrides) -> dict:
    """最小合法导入（schema v1）；overrides 可覆盖/注入字段。"""
    data = {
        "schema_version": 1,
        "student_hash": _DEMO_HASH,
        "major": "英语",
        "major_code": "050201",
        "grade": "2023",
        "academic_year": "2025",
        "credits_earned": 4.0,
        "current_status": "ACTIVE",
        "completed_courses": [
            {
                "course_id": "ENG001",
                "course_name": "综合英语I",
                "credits": 4.0,
                "grade": 86,
                "semester": "2024-2025-1",
                "status": "PASSED",
            }
        ],
    }
    data.update(overrides)
    return data


def _source(tmp_path: Path) -> ImportedTranscriptDataSource:
    return ImportedTranscriptDataSource(import_root=tmp_path)


def _default_source() -> ImportedTranscriptDataSource:
    return ImportedTranscriptDataSource()


@pytest.fixture(scope="module")
def default_source() -> ImportedTranscriptDataSource:
    return _default_source()


def _kernel(source=None) -> CopilotKernel:
    """fixture 路径 kernel（application/state/bridge 全 None，零网络零写入）。"""
    return CopilotKernel(
        application=None,
        state_repo=None,
        cj_source=None,
        grxx_source=None,
        student_source=source,
    )


@contextlib.contextmanager
def _serve(kernel=None):
    """临时端口起服（test_webui_server 同口径；可注入 kernel）。"""
    from academic_copilot.webui.server import create_server

    server = create_server(port=0, kernel=kernel)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _get(host: str, port: int, path: str) -> tuple[int, dict]:
    conn = http.client.HTTPConnection(host, port, timeout=10)
    conn.request("GET", path)
    response = conn.getresponse()
    body = response.read().decode("utf-8", errors="replace")
    conn.close()
    try:
        payload = json.loads(body) if body else {}
    except json.JSONDecodeError:
        payload = {}
    return response.status, payload


def _chain_hashes(snapshot: StudentDataSnapshot) -> dict:
    """snapshot → Context → Plan → Explanation → Dashboard 的确定性哈希链。"""
    from academic_copilot.context.builder import AcademicContextBuilder
    from academic_copilot.dashboard import AcademicDashboardBuilder
    from academic_copilot.explanation import AcademicExplanationBuilder
    from academic_copilot.knowledge_dataset.loader import DatasetLoader
    from academic_copilot.planning import AcademicPlanner

    package = DatasetLoader().load_major_any(
        snapshot.major_code, snapshot.academic_year
    )
    context = AcademicContextBuilder().build(snapshot, package)
    plan = AcademicPlanner().plan(context)
    explanation = AcademicExplanationBuilder().build(plan, context)
    dashboard = AcademicDashboardBuilder().build(
        context.student, context, plan, explanation
    )
    return {
        "profile_hash": context.student.profile_hash,
        "context_hash": context.context_hash,
        "plan_hash": plan.plan_hash,
        "explanation_hash": explanation.explanation_hash,
        "dashboard_hash": dashboard.dashboard_hash,
    }


# ═══ A. Model 兼容（10）═════════════════════════════════


def test_import_produces_snapshot(default_source):
    snap = default_source.get_snapshot(_DEMO_HASH)
    assert isinstance(snap, StudentDataSnapshot)
    assert snap.student_hash == _DEMO_HASH
    assert snap.major == "英语"
    assert snap.credits_earned == _DEMO_CREDITS


def test_import_snapshot_minimal(tmp_path):
    _write_import(tmp_path, f"{_DEMO_HASH}.json", _valid_import())
    snap = _source(tmp_path).get_snapshot(_DEMO_HASH)
    assert snap.major == "英语"
    assert len(snap.completed_courses) == 1
    assert snap.current_status == "ACTIVE"


def test_import_course_compatibility(tmp_path):
    _write_import(tmp_path, f"{_DEMO_HASH}.json", _valid_import())
    course = _source(tmp_path).get_snapshot(_DEMO_HASH).completed_courses[0]
    assert isinstance(course, SourceCourseRecord)
    assert course.course_name == "综合英语I"
    assert course.credits == 4.0
    assert course.grade == 86.0
    assert course.semester == "2024-2025-1"
    assert course.status == "PASSED"


def test_import_snapshot_frozen(tmp_path):
    _write_import(tmp_path, f"{_DEMO_HASH}.json", _valid_import())
    snap = _source(tmp_path).get_snapshot(_DEMO_HASH)
    with pytest.raises(FrozenInstanceError):
        snap.student_hash = "x"  # type: ignore[misc]


def test_import_digest_deterministic(default_source):
    snap = default_source.get_snapshot(_DEMO_HASH)
    assert snap.digest() == snap.digest()
    assert len(snap.digest()) == 64


def test_import_to_dict_deterministic(default_source):
    snap = default_source.get_snapshot(_DEMO_HASH)
    assert snap.to_dict() == snap.to_dict()


def test_import_student_id_hash_alias(default_source):
    snap = default_source.get_snapshot(_DEMO_HASH)
    assert snap.student_id_hash == snap.student_hash


def test_import_course_duck_properties(tmp_path):
    _write_import(
        tmp_path,
        f"{_DEMO_HASH}.json",
        _valid_import(
            completed_courses=[
                {"course_id": "A1", "course_name": "过", "credits": 2.0,
                 "grade": 80, "status": "PASSED"},
                {"course_id": "B1", "course_name": "挂", "credits": 2.0,
                 "grade": 40, "status": "FAILED"},
                {"course_id": "C1", "course_name": "在修", "credits": 2.0,
                 "status": "IN_PROGRESS"},
            ]
        ),
    )
    courses = _source(tmp_path).get_snapshot(_DEMO_HASH).completed_courses
    assert courses[0].passed and courses[0].is_passed
    assert not courses[1].passed and not courses[1].is_passed
    assert not courses[2].passed
    assert courses[0].course_code == "A1"


def test_import_course_order_preserved(tmp_path):
    names = ["第三", "第一", "第二"]
    _write_import(
        tmp_path,
        f"{_DEMO_HASH}.json",
        _valid_import(
            completed_courses=[
                {"course_id": f"C{i}", "course_name": name, "credits": 1.0,
                 "grade": 60 + i, "status": "PASSED"}
                for i, name in enumerate(names)
            ]
        ),
    )
    snap = _source(tmp_path).get_snapshot(_DEMO_HASH)
    assert [c.course_name for c in snap.completed_courses] == names


def test_import_roundtrip(tmp_path):
    _write_import(tmp_path, f"{_DEMO_HASH}.json", _valid_import())
    snap = _source(tmp_path).get_snapshot(_DEMO_HASH)
    restored = StudentDataSnapshot.from_dict(snap.to_dict())
    assert restored.digest() == snap.digest()


# ═══ B. JSON 解析（8）═══════════════════════════════════


def test_parse_malformed_json(tmp_path):
    (tmp_path / f"{_DEMO_HASH}.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_parse_non_object_json(tmp_path):
    (tmp_path / f"{_DEMO_HASH}.json").write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)
    (tmp_path / f"{_DEMO_HASH}.json").write_text('"hello"', encoding="utf-8")
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_parse_missing_student_hash(tmp_path):
    data = _valid_import()
    del data["student_hash"]
    _write_import(tmp_path, f"{_DEMO_HASH}.json", data)
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_parse_missing_major(tmp_path):
    data = _valid_import()
    del data["major"]
    _write_import(tmp_path, f"{_DEMO_HASH}.json", data)
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_parse_missing_completed_courses(tmp_path):
    data = _valid_import()
    del data["completed_courses"]
    _write_import(tmp_path, f"{_DEMO_HASH}.json", data)
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_parse_unsupported_schema_version(tmp_path):
    for bad in (2, "1", 1.0, None, [1]):
        _write_import(
            tmp_path, f"{_DEMO_HASH}.json",
            _valid_import(schema_version=bad),
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_parse_courses_not_list(tmp_path):
    _write_import(
        tmp_path, f"{_DEMO_HASH}.json",
        _valid_import(completed_courses={"ENG001": "x"}),
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_parse_empty_courses_valid(tmp_path):
    _write_import(tmp_path, f"{_DEMO_HASH}.json", _valid_import(completed_courses=[]))
    snap = _source(tmp_path).get_snapshot(_DEMO_HASH)
    assert snap.course_count == 0


# ═══ C. Security（9）═════════════════════════════════════


def test_security_blank_hash(default_source):
    with pytest.raises(InvalidStudentHashError):
        default_source.get_snapshot("")


def test_security_raw_id_hash(default_source):
    with pytest.raises(InvalidStudentHashError):
        default_source.get_snapshot("2023010001")


def test_security_path_traversal(default_source):
    for evil in ("../e3b8bdfe1d68a13a", "..\\e3b8bdfe1d68a13a",
                 "a/b", "e3b8bdfe1d68a13a/../x", ".", ".."):
        with pytest.raises(InvalidStudentHashError):
            default_source.get_snapshot(evil)


def test_security_filename_content_mismatch(tmp_path):
    data = _valid_import(student_hash=_COMPLETE_HASH)
    _write_import(tmp_path, f"{_DEMO_HASH}.json", data)
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_security_content_hash_not_hex(tmp_path):
    _write_import(tmp_path, f"{_DEMO_HASH}.json", _valid_import(student_hash="xyz"))
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_security_pii_top_level_rejected(tmp_path):
    for key in ("name", "student_id", "xm", "xh", "sfzhm", "sjh", "phone",
                "id_card", "birth"):
        _write_import(
            tmp_path, f"{_DEMO_HASH}.json",
            _valid_import(**{key: "任意值"}),
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_security_credentials_rejected(tmp_path):
    for key in ("password", "cookie", "token", "session", "auth", "jw_session"):
        _write_import(
            tmp_path, f"{_DEMO_HASH}.json",
            _valid_import(**{key: "secret"}),
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_security_course_pii_rejected(tmp_path):
    for key in ("student_id", "name", "password"):
        _write_import(
            tmp_path,
            f"{_DEMO_HASH}.json",
            _valid_import(
                completed_courses=[
                    {"course_id": "A", "course_name": "x", "credits": 1.0,
                     "status": "PASSED", key: "pii"}
                ]
            ),
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_security_uppercase_hash_normalized(default_source):
    upper = default_source.get_snapshot(_DEMO_HASH.upper())
    lower = default_source.get_snapshot(_DEMO_HASH)
    assert upper.digest() == lower.digest()
    assert upper.student_hash == _DEMO_HASH


# ═══ D. 课程校验（10）═══════════════════════════════════


def test_course_invalid_credits(tmp_path):
    for bad in ("4.0", None, -1, True):
        _write_import(
            tmp_path,
            f"{_DEMO_HASH}.json",
            _valid_import(
                completed_courses=[
                    {"course_id": "A", "course_name": "x", "credits": bad,
                     "grade": 80, "status": "PASSED"}
                ]
            ),
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_course_nan_credits(tmp_path):
    (tmp_path / f"{_DEMO_HASH}.json").write_text(
        json.dumps(
            _valid_import(
                completed_courses=[
                    {"course_id": "A", "course_name": "x", "credits": float("nan"),
                     "grade": 80, "status": "PASSED"}
                ]
            )
        ),
        encoding="utf-8",
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_course_invalid_grade(tmp_path):
    for bad in ("86", None if False else 150, -1, 101, float("inf")):
        _write_import(
            tmp_path,
            f"{_DEMO_HASH}.json",
            _valid_import(
                completed_courses=[
                    {"course_id": "A", "course_name": "x", "credits": 2.0,
                     "grade": bad, "status": "PASSED"}
                ]
            ),
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_course_null_grade_valid(tmp_path):
    _write_import(
        tmp_path,
        f"{_DEMO_HASH}.json",
        _valid_import(
            completed_courses=[
                {"course_id": "A", "course_name": "在修", "credits": 2.0,
                 "grade": None, "status": "IN_PROGRESS"}
            ]
        ),
    )
    snap = _source(tmp_path).get_snapshot(_DEMO_HASH)
    assert snap.completed_courses[0].grade is None


def test_course_invalid_status(tmp_path):
    for bad in ("F", "PASS", "pending", "", 1):
        _write_import(
            tmp_path,
            f"{_DEMO_HASH}.json",
            _valid_import(
                completed_courses=[
                    {"course_id": "A", "course_name": "x", "credits": 2.0,
                     "grade": 80, "status": bad}
                ]
            ),
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_course_duplicate_id(tmp_path):
    _write_import(
        tmp_path,
        f"{_DEMO_HASH}.json",
        _valid_import(
            completed_courses=[
                {"course_id": "A", "course_name": "一", "credits": 2.0,
                 "grade": 80, "status": "PASSED"},
                {"course_id": "A", "course_name": "二", "credits": 2.0,
                 "grade": 90, "status": "PASSED"},
            ]
        ),
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_course_empty_id_duplicates_allowed(tmp_path):
    _write_import(
        tmp_path,
        f"{_DEMO_HASH}.json",
        _valid_import(
            completed_courses=[
                {"course_id": "", "course_name": "一", "credits": 2.0,
                 "grade": 80, "status": "PASSED"},
                {"course_id": "", "course_name": "二", "credits": 2.0,
                 "grade": 90, "status": "PASSED"},
            ]
        ),
    )
    assert _source(tmp_path).get_snapshot(_DEMO_HASH).course_count == 2


def test_course_missing_name(tmp_path):
    _write_import(
        tmp_path,
        f"{_DEMO_HASH}.json",
        _valid_import(
            completed_courses=[
                {"course_id": "A", "credits": 2.0, "grade": 80,
                 "status": "PASSED"}
            ]
        ),
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_course_not_dict(tmp_path):
    _write_import(
        tmp_path, f"{_DEMO_HASH}.json",
        _valid_import(completed_courses=["综合英语I"]),
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_course_missing_credits(tmp_path):
    _write_import(
        tmp_path,
        f"{_DEMO_HASH}.json",
        _valid_import(
            completed_courses=[
                {"course_id": "A", "course_name": "x", "grade": 80,
                 "status": "PASSED"}
            ]
        ),
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


# ═══ E. Source 行为（9）═════════════════════════════════


def test_source_get_snapshot_default(default_source):
    snap = default_source.get_snapshot(_DEMO_HASH)
    assert snap.major_code == "050201"
    assert snap.grade == "2023"
    assert snap.academic_year == "2025"


def test_source_get_snapshot_complete(default_source):
    snap = default_source.get_snapshot(_COMPLETE_HASH)
    assert snap.grade == "2022"
    assert snap.credits_earned == 119.0
    assert snap.course_count == 49


def test_source_missing_student(tmp_path):
    with pytest.raises(StudentNotFoundError):
        _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_source_missing_root(tmp_path):
    with pytest.raises(StudentNotFoundError):
        _source(tmp_path / "nope").get_snapshot(_DEMO_HASH)


def test_source_list_students_shape(default_source):
    rows = default_source.list_students()
    assert len(rows) == 2
    for row in rows:
        assert set(row.keys()) == {"student_hash", "major", "major_code", "name"}
        assert re.fullmatch(r"[0-9a-f]{16}", row["student_hash"])
        assert row["name"] == ""  # 导入格式无姓名（非 PII）


def test_source_list_no_path_leak(default_source):
    for row in default_source.list_students():
        assert "file" not in row
        assert "path" not in row


def test_source_list_deterministic_order(default_source):
    rows = default_source.list_students()
    hashes = [r["student_hash"] for r in rows]
    assert hashes == sorted(hashes)


def test_source_repeated_calls_identical(default_source):
    a = default_source.get_snapshot(_DEMO_HASH)
    b = default_source.get_snapshot(_DEMO_HASH)
    assert a.to_dict() == b.to_dict()
    assert a.digest() == b.digest()


def test_source_list_skips_invalid(tmp_path):
    _write_import(tmp_path, f"{_DEMO_HASH}.json", _valid_import())
    (tmp_path / "bad.json").write_text("{broken", encoding="utf-8")
    rows = _source(tmp_path).list_students()
    assert [r["student_hash"] for r in rows] == [_DEMO_HASH]


# ═══ F. Kernel 集成（9）═════════════════════════════════


def test_kernel_injected_imported_source():
    kernel = _kernel(ImportedTranscriptDataSource())
    snap = kernel.get_student_snapshot(_DEMO_HASH)
    assert snap["student_hash"] == _DEMO_HASH
    assert snap["credits_earned"] == _DEMO_CREDITS
    assert "password" not in snap


def test_kernel_default_fixture_unchanged():
    kernel = _kernel()
    snap = kernel.get_student_snapshot(_DEMO_HASH)
    assert snap["student_hash"] == _DEMO_HASH


def test_kernel_student_source_public():
    source = ImportedTranscriptDataSource()
    kernel = _kernel(source)
    assert kernel.student_source is source


def test_kernel_profile_via_imported():
    kernel = _kernel(ImportedTranscriptDataSource())
    view = kernel.get_student_profile(_DEMO_HASH)
    assert view["student"]["student_id_hash"] == _DEMO_HASH
    assert view["progress"]["completed_credits"] == _DEMO_CREDITS
    assert len(view["insight"]["insight_hash"]) == 64


def test_kernel_context_via_imported():
    kernel = _kernel(ImportedTranscriptDataSource())
    ctx = kernel.get_academic_context(_DEMO_HASH)
    assert ctx["student_hash"] == _DEMO_HASH
    assert len(ctx["context_hash"]) == 64


def test_kernel_plan_via_imported():
    kernel = _kernel(ImportedTranscriptDataSource())
    plan = kernel.get_academic_plan(_DEMO_HASH)
    assert plan["student_hash"] == _DEMO_HASH
    assert len(plan["plan_hash"]) == 64


def test_kernel_explanation_via_imported():
    kernel = _kernel(ImportedTranscriptDataSource())
    exp = kernel.get_academic_explanation(_DEMO_HASH)
    assert exp["student_hash"] == _DEMO_HASH
    assert len(exp["explanation_hash"]) == 64


def test_kernel_dashboard_via_imported():
    kernel = _kernel(ImportedTranscriptDataSource())
    dash = kernel.get_academic_dashboard(_DEMO_HASH)
    assert dash["student_hash"] == _DEMO_HASH
    assert len(dash["dashboard_hash"]) == 64


def test_kernel_academic_view_via_imported():
    kernel = _kernel(ImportedTranscriptDataSource())
    view = kernel.get_student_academic_view(_DEMO_HASH)
    assert view["profile"]["major_code"] == "050201"
    assert view["progress"]["earned_credit"] == _DEMO_CREDITS


# ═══ G. Architecture（5）═════════════════════════════════


def test_arch_no_forbidden_imports_subprocess():
    """student_source 子进程 sys.modules：无 ADE / kernel / MCP / sqlite / 网络客户端。

    注：urllib.parse 是 pathlib 的 stdlib 依赖（非网络客户端），不在此列；
    网络客户端（requests / urllib.request / socket 等）由源码扫描测试兜底。
    """
    code = (
        "import sys; import academic_copilot.student_source; "
        "bad=[m for m in sys.modules if m.split('.')[0] in "
        "('student','knowledge','copilot','application','decision',"
        "'requests','socket','sqlite3','flask','aiohttp','httpx')]; "
        "assert not bad, bad"
    )
    env = {"PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(  # noqa: S603 —— 固定解释器 + 固定脚本，无可信输入
        [sys.executable, "-c", code], cwd=str(_REPO), capture_output=True,
        text=True, env=env, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stderr


def test_arch_imported_source_scan():
    """imported.py 无 forbidden import（ADE / profile / kernel / MCP / 网络 / sqlite）。"""
    text = (Path(__file__).resolve().parents[1] / "student_source" / "imported.py").read_text(
        encoding="utf-8"
    )
    import_lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith(("import ", "from "))
    ]
    forbidden = ("student.", "student_profile", "kernel", "mcp", "requests",
                 "urllib", "socket", "sqlite3", "http")
    for line in import_lines:
        for token in forbidden:
            assert token not in line, f"forbidden import: {line}"


def test_arch_source_not_intelligence(default_source):
    data = default_source.get_snapshot(_DEMO_HASH).to_dict()
    for key in ("gpa", "gpa_level", "risk_level", "risk_score",
                "graduation_status", "plan", "recommendations", "insight"):
        assert key not in data


def test_arch_snapshot_no_pii(default_source):
    text = json.dumps(default_source.get_snapshot(_DEMO_HASH).to_dict())
    for token in ("password", "cookie", "token", "session", "sfzhm", "sjh",
                  "id_card", "phone", "演示学生"):
        assert token not in text


def test_arch_no_write_operations():
    """Source 层零写入：无 sqlite / 文件写 / upsert / 网络客户端 import。"""
    banned = ("sqlite3", "write_text", "write_bytes", "upsert", "INSERT",
              "CREATE TABLE", "requests", "urlopen", "subprocess", "socket")
    for path in sorted(_SOURCE_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        import_lines = [
            line.strip()
            for line in text.splitlines()
            if line.strip().startswith(("import ", "from "))
        ]
        for token in banned:
            assert not any(token in line for line in import_lines), (
                f"{path.name}: import 了 {token}"
            )


# ═══ H. Determinism（6）══════════════════════════════════


def test_determinism_digest_repeated(default_source):
    s1 = default_source.get_snapshot(_DEMO_HASH)
    s2 = default_source.get_snapshot(_DEMO_HASH)
    assert s1.digest() == s2.digest()


def test_determinism_profile_hash(default_source):
    snap = default_source.get_snapshot(_DEMO_HASH)
    assert _chain_hashes(snap)["profile_hash"] == _chain_hashes(snap)["profile_hash"]


def test_determinism_context_hash(default_source):
    snap = default_source.get_snapshot(_DEMO_HASH)
    assert _chain_hashes(snap)["context_hash"] == _chain_hashes(snap)["context_hash"]


def test_determinism_plan_hash(default_source):
    snap = default_source.get_snapshot(_DEMO_HASH)
    assert _chain_hashes(snap)["plan_hash"] == _chain_hashes(snap)["plan_hash"]


def test_determinism_explanation_hash(default_source):
    snap = default_source.get_snapshot(_DEMO_HASH)
    assert _chain_hashes(snap)["explanation_hash"] == (
        _chain_hashes(snap)["explanation_hash"]
    )


def test_determinism_dashboard_hash(default_source):
    snap = default_source.get_snapshot(_DEMO_HASH)
    assert _chain_hashes(snap)["dashboard_hash"] == (
        _chain_hashes(snap)["dashboard_hash"]
    )


# ═══ I. Read-only（5）════════════════════════════════════


def test_readonly_sqlite_bytes(default_source):
    before = {
        p.name: p.read_bytes()
        for p in sorted(_DATA_DIR.glob("*.sqlite"))
    }
    default_source.get_snapshot(_DEMO_HASH)
    default_source.list_students()
    after = {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}
    assert after == before


def test_readonly_data_json(default_source):
    files = sorted(_DATA_DIR.glob("students/*.json")) + sorted(
        _DATA_DIR.glob("imports/**/*.json")
    )
    before = {str(p): p.read_bytes() for p in files}
    default_source.get_snapshot(_DEMO_HASH)
    default_source.list_students()
    after = {str(p): p.read_bytes() for p in files}
    assert after == before


def test_readonly_kernel_repos():
    """Kernel（注入导入源）查询不写 registry / release / audit。"""
    import tempfile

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

    tmp = Path(tempfile.mkdtemp(prefix="imported-rt-"))
    kernel = CopilotKernel(
        application=None,
        state_repo=None,
        cj_source=None,
        grxx_source=None,
        student_source=ImportedTranscriptDataSource(),
        reconciliation_repo=ReconciliationRepository(tmp / "recon.sqlite"),
        evaluation_repo=EvaluationRepository(tmp / "eval.sqlite"),
        registry_repo=KnowledgeRegistryRepository(tmp / "registry.sqlite"),
        release_repo=KnowledgeReleaseRepository(tmp / "release.sqlite"),
        audit_repo=AuditRepository(tmp / "audit.sqlite"),
    )
    audit_before = kernel._audit_repo.stats()
    registry_before = kernel._registry_repo.stats()
    release_before = kernel._release_repo.stats()
    kernel.get_academic_dashboard(_DEMO_HASH)
    kernel.get_student_snapshot(_DEMO_HASH)
    assert kernel._audit_repo.stats() == audit_before
    assert kernel._registry_repo.stats() == registry_before
    assert kernel._release_repo.stats() == release_before


def test_readonly_import_root_unchanged(tmp_path):
    path = _write_import(tmp_path, f"{_DEMO_HASH}.json", _valid_import())
    before = path.read_bytes()
    src = _source(tmp_path)
    src.get_snapshot(_DEMO_HASH)
    src.list_students()
    assert path.read_bytes() == before


def test_readonly_no_state_db(default_source):
    """导入源不创建任何数据库文件。"""
    import tempfile

    tmp = Path(tempfile.mkdtemp(prefix="imported-db-"))
    source = ImportedTranscriptDataSource(import_root=tmp)
    source.list_students()
    assert list(tmp.iterdir()) == []


# ═══ J. 等价性（4）：fixture vs imported ──────────────────


def test_equivalence_snapshot_digest_demo():
    fixture = FixtureStudentDataSource().get_snapshot(_DEMO_HASH)
    imported = ImportedTranscriptDataSource().get_snapshot(_DEMO_HASH)
    assert imported.digest() == fixture.digest()
    assert imported.to_dict() == fixture.to_dict()


def test_equivalence_snapshot_digest_complete():
    fixture = FixtureStudentDataSource().get_snapshot(_COMPLETE_HASH)
    imported = ImportedTranscriptDataSource().get_snapshot(_COMPLETE_HASH)
    assert imported.digest() == fixture.digest()


def test_equivalence_full_chain_demo():
    """核心架构测试：等价数据 → 全链路确定性哈希完全一致。"""
    fixture = _chain_hashes(
        FixtureStudentDataSource().get_snapshot(_DEMO_HASH)
    )
    imported = _chain_hashes(
        ImportedTranscriptDataSource().get_snapshot(_DEMO_HASH)
    )
    assert imported == fixture


def test_equivalence_full_chain_complete():
    fixture = _chain_hashes(
        FixtureStudentDataSource().get_snapshot(_COMPLETE_HASH)
    )
    imported = _chain_hashes(
        ImportedTranscriptDataSource().get_snapshot(_COMPLETE_HASH)
    )
    assert imported == fixture


# ═══ K. WebUI（5）═══════════════════════════════════════


def test_webui_dashboard_imported_source():
    from academic_copilot.webui.view import build_dashboard_view_model

    kernel = _kernel(ImportedTranscriptDataSource())
    model = build_dashboard_view_model(kernel, _DEMO_HASH)
    assert model["student_hash"] == _DEMO_HASH
    assert len(model["dashboard_hash"]) == 64


def test_webui_profile_imported_source():
    from academic_copilot.webui.view import build_profile_view_model

    kernel = _kernel(ImportedTranscriptDataSource())
    model = build_profile_view_model(kernel, _DEMO_HASH)
    assert model["student_hash"] == _DEMO_HASH
    assert model["major_code"] == "050201"


def test_webui_courses_imported_source():
    from academic_copilot.webui.view import build_courses_view_model

    kernel = _kernel(ImportedTranscriptDataSource())
    model = build_courses_view_model(kernel, _DEMO_HASH)
    assert model["major_code"] == "050201"
    assert model["count"] > 0


def test_webui_graduation_imported_source():
    from academic_copilot.webui.view import build_graduation_view_model

    kernel = _kernel(ImportedTranscriptDataSource())
    model = build_graduation_view_model(kernel, _DEMO_HASH)
    assert model["student"]["completed_credits"] == _DEMO_CREDITS


def test_webui_server_imported_source_endpoint():
    """HTTP 端点：注入导入源的 kernel 经同一边界服务 /api/dashboard。"""
    kernel = _kernel(ImportedTranscriptDataSource())
    with _serve(kernel) as (host, port):
        status, payload = _get(
            host, port, f"/api/dashboard?student={_DEMO_HASH}"
        )
    assert status == 200
    assert payload["ok"] is True
    assert payload["data"]["student_hash"] == _DEMO_HASH

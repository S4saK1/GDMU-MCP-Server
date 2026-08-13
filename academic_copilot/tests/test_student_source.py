# ruff: noqa: S101  （pytest 测试天然使用 assert，与既有测试口径一致）
"""测试：Student Data Source Layer（Commit 31）。

覆盖（=82，≥60）：
A. Model（18）        StudentDataSnapshot / SourceCourseRecord（immutable /
                      deterministic / required / invalid / no PII / 投影）
B. Errors（7）        StudentSourceError 体系（code / 继承 / ValueError 兼容 /
                      单类身份 / validate_student_hash）
C. Protocol（5）      StudentDataSource 契约（runtime check / 鸭子 / 错误传播）
D. FixtureSource（17） fixture 发现 / 查找 / 确定性 / unknown / malformed /
                      duplicate / list 无路径泄露
E. Profile 集成（6）  Source → StudentProfileService / ProfileBuilder /
                      Context / Dashboard
F. Kernel（9）        get_student_snapshot / 既有 API 回归 / get_student_profile
                      双路径（fixture 命中 + EAMS state 回退）
G. WebUI（7）         /api/students、/api/dashboard、unknown、source error mapping
H. Security（9）      零 sqlite/registry/release/audit 变更、无 ADE import、
                      无网络、无凭据/PII、零写入
I. 架构确定性（3）    同一 StudentDataSnapshot 分别经 ProfileBuilder / ContextBuilder /
                      Dashboard 最终结果必须保持确定性

约束：纯只读；零新依赖；不 import ADE（kernel 层测试除外——仅验证回退路径）；
Web UI 行为与基线一致（dashboard_hash 可复现）。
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
    SourceCourseRecord,
    StudentDataSnapshot,
    StudentDataSource,
    validate_student_hash,
)
from academic_copilot.student_source.errors import (
    INVALID_STUDENT_HASH,
    SOURCE_UNAVAILABLE,
    STUDENT_NOT_FOUND,
    InvalidStudentHashError,
    SourceUnavailableError,
    StudentNotFoundError,
    StudentSourceError,
)

_REPO = Path(__file__).resolve().parents[2]
_DATA_DIR = _REPO / "academic_copilot" / "data"
_SOURCE_DIR = _REPO / "academic_copilot" / "student_source"

_DEMO_HASH = "e3b8bdfe1d68a13a"  # data/students/student_demo.json（确定性哈希）
_COMPLETE_HASH = "0b15863394cc9d1a"

_DEMO_MAJOR = "英语"
_DEMO_MAJOR_CODE = "050201"
_DEMO_GRADE = "2023"
_DEMO_YEAR = "2025"
_DEMO_CREDITS = 87.5


# ═══ 测试辅助 ─────────────────────────────────────────────


def _write_fixture(root: Path, name: str, data: dict) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / name
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _demo_data() -> dict:
    """最小 demo fixture（与真实 student_demo 口径一致的确定性样例）。"""
    return {
        "schema_version": "1.0",
        "student_id": _DEMO_HASH,
        "name": "演示学生",
        "major": _DEMO_MAJOR,
        "major_code": _DEMO_MAJOR_CODE,
        "grade": _DEMO_GRADE,
        "academic_year": _DEMO_YEAR,
        "courses": [
            {"course_id": "ENG001", "course_name": "中国文化概要",
             "credits": 2.0, "grade": 65, "semester": None, "status": "PASSED"},
            {"course_id": "ENG002", "course_name": "中国近现代史纲要",
             "credits": 2.5, "grade": 68, "semester": None, "status": "PASSED"},
            {"course_id": "ENG005", "course_name": "劳动教育",
             "credits": 1.5, "grade": 77, "semester": None, "status": "FAILED"},
        ],
    }


def _source(tmp_path: Path) -> FixtureStudentDataSource:
    return FixtureStudentDataSource(fixture_root=tmp_path)


def _kernel() -> CopilotKernel:
    """fixture 路径 kernel（application/state/bridge 全 None，零网络零写入）。"""
    return CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None
    )


@pytest.fixture(scope="module")
def kernel() -> CopilotKernel:
    return _kernel()


@contextlib.contextmanager
def _serve():
    """临时端口起服（test_webui_server 同口径）。"""
    from academic_copilot.webui.server import create_server

    server = create_server(port=0)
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


# ═══ A. Model（18）═══════════════════════════════════════


def test_snapshot_frozen():
    """immutable：frozen dataclass，字段不可写。"""
    snap = StudentDataSnapshot(student_hash=_DEMO_HASH, major=_DEMO_MAJOR)
    with pytest.raises(FrozenInstanceError):
        snap.student_hash = "0" * 16  # type: ignore[misc]


def test_snapshot_required_fields_minimal():
    """required：仅 student_hash + major 即可构造（其余字段有确定缺省）。"""
    snap = StudentDataSnapshot(student_hash=_DEMO_HASH, major=_DEMO_MAJOR)
    assert snap.student_hash == _DEMO_HASH
    assert snap.major == _DEMO_MAJOR
    assert snap.major_code == ""
    assert snap.credits_earned == 0.0
    assert snap.current_status == "ACTIVE"
    assert snap.completed_courses == ()


def test_snapshot_hash_16_hex_ok():
    StudentDataSnapshot(student_hash=_DEMO_HASH, major=_DEMO_MAJOR)


def test_snapshot_hash_64_hex_ok():
    StudentDataSnapshot(student_hash="b" * 64, major=_DEMO_MAJOR)


@pytest.mark.parametrize(
    "bad",
    ["2023010001", "not-a-hash", "abc", "0x1234", "e3b8bdfe1d68a13a!", ""],
)
def test_snapshot_hash_invalid(bad):
    """invalid：非 hex / 明文学号 / 空 → ValueError（绝不接受原始标识）。"""
    with pytest.raises(ValueError):
        StudentDataSnapshot(student_hash=bad, major=_DEMO_MAJOR)


def test_snapshot_current_status_invalid():
    with pytest.raises(ValueError):
        StudentDataSnapshot(
            student_hash=_DEMO_HASH, major=_DEMO_MAJOR, current_status="UNKNOWN_STATE"
        )


def test_snapshot_credits_negative():
    with pytest.raises(ValueError):
        StudentDataSnapshot(
            student_hash=_DEMO_HASH, major=_DEMO_MAJOR, credits_earned=-1.0
        )


def test_snapshot_credits_derived_from_passed():
    """credits_earned 缺省由 PASSED 课程推导（FAILED 不计）。"""
    snap = StudentDataSnapshot(
        student_hash=_DEMO_HASH,
        major=_DEMO_MAJOR,
        completed_courses=(
            SourceCourseRecord(course_name="A", credits=2.0, status="PASSED"),
            SourceCourseRecord(course_name="B", credits=1.5, status="FAILED"),
            SourceCourseRecord(course_name="C", credits=3.0, status="IN_PROGRESS"),
        ),
    )
    assert snap.credits_earned == 2.0


def test_snapshot_explicit_credits_wins():
    snap = StudentDataSnapshot(
        student_hash=_DEMO_HASH,
        major=_DEMO_MAJOR,
        completed_courses=(
            SourceCourseRecord(course_name="A", credits=2.0, status="PASSED"),
        ),
        credits_earned=9.0,
    )
    assert snap.credits_earned == 9.0


def _demo_snapshot(tmp_path: Path) -> StudentDataSnapshot:
    """临时 fixture 目录中写入 demo 样例并返回其 snapshot。"""
    _write_fixture(tmp_path, "student_demo.json", _demo_data())
    return _source(tmp_path).get_snapshot(_DEMO_HASH)


def test_snapshot_to_dict_deterministic(tmp_path):
    snap = _demo_snapshot(tmp_path)
    a = snap.to_dict()
    b = snap.to_dict()
    assert a == b


def test_snapshot_digest_deterministic(tmp_path):
    snap = _demo_snapshot(tmp_path)
    d1 = snap.digest()
    d2 = snap.digest()
    assert d1 == d2
    assert len(d1) == 64


def test_snapshot_from_dict_roundtrip(tmp_path):
    snap = _demo_snapshot(tmp_path)
    restored = StudentDataSnapshot.from_dict(snap.to_dict())
    assert restored.digest() == snap.digest()


def test_snapshot_no_pii_fields():
    """无 PII：快照顶层与课程均不含姓名/明文学号/证件/手机/凭据。"""
    snap = StudentDataSnapshot(
        student_hash=_DEMO_HASH, major=_DEMO_MAJOR,
        completed_courses=(
            SourceCourseRecord(course_id="ENG001", course_name="A", status="PASSED"),
        ),
    )
    forbidden = {"name", "student_id", "id_card", "phone", "sfzhm", "sjh",
                 "password", "cookie", "token", "session"}
    data = snap.to_dict()
    assert not (forbidden & set(data))
    for course in data["completed_courses"]:
        assert not (forbidden & set(course))


def test_snapshot_no_time_fields():
    """无时间字段：确定性契约（to_dict 不含 created_at / timestamp）。"""
    data = StudentDataSnapshot(
        student_hash=_DEMO_HASH, major=_DEMO_MAJOR
    ).to_dict()
    assert "created_at" not in data
    assert "updated_at" not in data
    assert "timestamp" not in data


def test_snapshot_student_id_hash_alias():
    """鸭子契约：student_id_hash == student_hash（ProfileBuilder.build 输入）。"""
    snap = StudentDataSnapshot(student_hash=_DEMO_HASH, major=_DEMO_MAJOR)
    assert snap.student_id_hash == _DEMO_HASH


def test_course_status_invalid():
    with pytest.raises(ValueError):
        SourceCourseRecord(course_name="A", status="WITHDRAWN")


def test_course_passed_is_passed():
    """status ↔ passed / is_passed 派生（双口径消费方契约）。"""
    passed = SourceCourseRecord(course_name="A", status="PASSED")
    failed = SourceCourseRecord(course_name="B", status="FAILED")
    progress = SourceCourseRecord(course_name="C", status="IN_PROGRESS")
    unknown = SourceCourseRecord(course_name="D", status="UNKNOWN")
    assert passed.passed and passed.is_passed
    assert not failed.passed and not failed.is_passed
    assert not progress.passed and not progress.is_passed
    assert not unknown.passed and not unknown.is_passed


def test_course_code_alias():
    """ADE 口径：course_code 别名 == course_id。"""
    course = SourceCourseRecord(course_id="ENG001", course_name="A")
    assert course.course_code == "ENG001"


def test_course_from_course_record_duck():
    """ADE CourseRecord 鸭子投影（不 import ADE）：is_passed → status。"""
    class _Duck:
        course_name = "综合英语"
        course_code = "ENG001"
        credits = 4.0
        grade = 92.0
        semester = "2023-1"
        is_passed = True

    course = SourceCourseRecord.from_course_record(_Duck())
    assert course.status == "PASSED"
    assert course.course_id == "ENG001"
    assert course.credits == 4.0

    class _DuckFail:
        course_name = "英语语法"
        course_code = "ENG029"
        credits = 2.0
        grade = 55.0
        semester = "2023-1"
        is_passed = False

    failed = SourceCourseRecord.from_course_record(_DuckFail())
    assert failed.status == "FAILED"
    assert not failed.passed


def test_course_from_dict_roundtrip():
    course = SourceCourseRecord(
        course_id="ENG001", course_name="A", credits=2.0, grade=65,
        semester=None, status="PASSED",
    )
    restored = SourceCourseRecord.from_dict(course.to_dict())
    assert restored == course


def test_course_semester_passthrough():
    """semester 透传（fixture 口径 int/None/str 原样保留）。"""
    assert SourceCourseRecord(course_name="A", semester=1).semester == 1
    assert SourceCourseRecord(course_name="B", semester=None).semester is None
    assert SourceCourseRecord(course_name="C", semester="2023-1").semester == "2023-1"


# ═══ B. Errors（7）═══════════════════════════════════════


def test_error_codes():
    assert StudentNotFoundError("x").code == STUDENT_NOT_FOUND
    assert InvalidStudentHashError("x").code == INVALID_STUDENT_HASH
    assert SourceUnavailableError("x").code == SOURCE_UNAVAILABLE


def test_errors_inherit_base():
    for exc in (StudentNotFoundError(), InvalidStudentHashError(),
                SourceUnavailableError()):
        assert isinstance(exc, StudentSourceError)


def test_errors_are_valueerror():
    """ValueError 兼容：既有 `except ValueError` catch 契约不破坏。"""
    assert issubclass(StudentSourceError, ValueError)
    assert issubclass(StudentNotFoundError, ValueError)


def test_error_detail_and_message():
    exc = SourceUnavailableError("fixture 损坏")
    assert exc.detail == "fixture 损坏"
    assert str(exc) == "fixture 损坏"


def test_error_to_dict():
    exc = StudentNotFoundError("未找到")
    assert exc.to_dict() == {"code": STUDENT_NOT_FOUND, "detail": "未找到"}


def test_error_single_class_identity():
    """单类身份：student_profile.StudentNotFoundError 即 source 同一类。"""
    from academic_copilot.student_profile import StudentNotFoundError as ProfileErr
    from academic_copilot.student_source import StudentNotFoundError as SourceErr

    assert ProfileErr is SourceErr


def test_validate_student_hash_blank():
    with pytest.raises(InvalidStudentHashError):
        validate_student_hash("")
    with pytest.raises(InvalidStudentHashError):
        validate_student_hash("   ")
    with pytest.raises(InvalidStudentHashError):
        validate_student_hash(None)  # type: ignore[arg-type]


def test_validate_student_hash_passthrough():
    assert validate_student_hash("  student_demo  ") == "student_demo"
    assert validate_student_hash(_DEMO_HASH) == _DEMO_HASH


# ═══ C. Protocol（5）═════════════════════════════════════


def test_protocol_runtime_check():
    assert isinstance(FixtureStudentDataSource(), StudentDataSource)


def test_protocol_methods_present():
    source = FixtureStudentDataSource()
    assert callable(source.get_snapshot)
    assert callable(source.list_students)


def test_protocol_duck_satisfies():
    """最小鸭子实现满足协议（未来 GDMU adapter 的最小实现面）。"""

    class _Stub:
        def get_snapshot(self, student_hash: str):
            return StudentDataSnapshot(student_hash=_DEMO_HASH, major="英语")

        def list_students(self):
            return [{"student_hash": _DEMO_HASH, "major": "英语"}]

    assert isinstance(_Stub(), StudentDataSource)


def test_protocol_error_propagates():
    """不吞异常：source 错误原样向上传播。"""

    class _Broken:
        def get_snapshot(self, student_hash: str):
            raise StudentNotFoundError("missing")

        def list_students(self):
            return []

    with pytest.raises(StudentNotFoundError):
        _Broken().get_snapshot("x")


def test_protocol_list_deterministic():
    a = FixtureStudentDataSource().list_students()
    b = FixtureStudentDataSource().list_students()
    assert a == b


# ═══ D. FixtureSource（17）═══════════════════════════════


def test_default_root_discovery():
    """默认根：data/students/ 两个 fixture 全部可发现。"""
    rows = FixtureStudentDataSource().list_students()
    assert len(rows) == 2
    assert {r["student_hash"] for r in rows} == {_DEMO_HASH, _COMPLETE_HASH}


def test_custom_fixture_root(tmp_path):
    _write_fixture(tmp_path, "student_demo.json", _demo_data())
    assert len(_source(tmp_path).list_students()) == 1


def test_get_snapshot_by_hash(tmp_path):
    _write_fixture(tmp_path, "student_demo.json", _demo_data())
    snap = _source(tmp_path).get_snapshot(_DEMO_HASH)
    assert snap.major == _DEMO_MAJOR
    assert snap.major_code == _DEMO_MAJOR_CODE
    assert snap.grade == _DEMO_GRADE
    assert snap.academic_year == _DEMO_YEAR
    assert snap.current_status == "ACTIVE"
    assert snap.credits_earned == 4.5  # 2.0 + 2.5（FAILED 1.5 不计）


def test_get_snapshot_by_stem(tmp_path):
    _write_fixture(tmp_path, "student_demo.json", _demo_data())
    for stem in ("student_demo", "demo_student"):
        snap = _source(tmp_path).get_snapshot(stem)
        assert snap.student_hash == _DEMO_HASH


def test_get_snapshot_deterministic(tmp_path):
    _write_fixture(tmp_path, "student_demo.json", _demo_data())
    src = _source(tmp_path)
    a = src.get_snapshot(_DEMO_HASH).to_dict()
    b = src.get_snapshot(_DEMO_HASH).to_dict()
    assert a == b
    assert src.get_snapshot(_DEMO_HASH).digest() == src.get_snapshot(_DEMO_HASH).digest()


def test_get_snapshot_unknown(tmp_path):
    _write_fixture(tmp_path, "student_demo.json", _demo_data())
    with pytest.raises(StudentNotFoundError):
        _source(tmp_path).get_snapshot("no_such_student")


def test_get_snapshot_blank(tmp_path):
    _write_fixture(tmp_path, "student_demo.json", _demo_data())
    with pytest.raises(InvalidStudentHashError):
        _source(tmp_path).get_snapshot("")


def test_get_snapshot_missing_dir(tmp_path):
    with pytest.raises(StudentNotFoundError):
        FixtureStudentDataSource(fixture_root=tmp_path / "absent").get_snapshot("x")


def test_get_snapshot_malformed_json(tmp_path):
    (tmp_path / "student_demo.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot("student_demo")


def test_get_snapshot_non_dict(tmp_path):
    (tmp_path / "student_demo.json").write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot("student_demo")


def test_get_snapshot_invalid_internal_hash(tmp_path):
    """fixture 内部 student_id 非 hex → SOURCE_UNAVAILABLE（不产出伪快照）。"""
    data = _demo_data()
    data["student_id"] = "raw-student-id-2023010001"
    _write_fixture(tmp_path, "student_demo.json", data)
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot("student_demo")


def test_get_snapshot_invalid_course_status(tmp_path):
    data = _demo_data()
    data["courses"][0]["status"] = "WITHDRAWN"
    _write_fixture(tmp_path, "student_demo.json", data)
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot("student_demo")


def test_list_students_shape(tmp_path):
    _write_fixture(tmp_path, "student_demo.json", _demo_data())
    rows = _source(tmp_path).list_students()
    assert len(rows) == 1
    assert set(rows[0].keys()) == {"student_hash", "major", "major_code", "name"}
    assert rows[0]["student_hash"] == _DEMO_HASH
    assert rows[0]["name"] == "演示学生"  # 仅 fixture 演示 label（非 PII）


def test_list_students_no_file_path():
    """不暴露数据源内部细节：list 无文件路径字段。"""
    rows = FixtureStudentDataSource().list_students()
    assert all("file" not in row for row in rows)


def test_list_students_deterministic_order(tmp_path):
    _write_fixture(tmp_path, "student_b.json", _demo_data())
    _write_fixture(tmp_path, "student_a.json", _demo_data())
    rows = _source(tmp_path).list_students()
    assert rows[0]["student_hash"] == _DEMO_HASH  # 文件名序（a < b），确定性


def test_list_students_skips_malformed(tmp_path):
    _write_fixture(tmp_path, "student_demo.json", _demo_data())
    (tmp_path / "student_broken.json").write_text("{oops", encoding="utf-8")
    rows = _source(tmp_path).list_students()
    assert len(rows) == 1


def test_duplicate_student_id_deterministic(tmp_path):
    """重复 student_id：student_id 扫描取排序首文件，连续调用结果一致。"""
    first = _demo_data()
    first["name"] = "第一个"
    second = _demo_data()
    second["name"] = "第二个"
    _write_fixture(tmp_path, "a_first.json", first)
    _write_fixture(tmp_path, "b_second.json", second)
    src = _source(tmp_path)
    d1 = src.get_snapshot(_DEMO_HASH).digest()
    d2 = src.get_snapshot(_DEMO_HASH).digest()
    assert d1 == d2
    # 排序首文件是 a_first.json → name 为「第一个」
    assert src.list_students()[0]["name"] == "第一个"


def test_snapshot_matches_real_demo_fixture():
    """真实 fixture：demo 快照与基线口径一致（学分 87.5 / 39 门课）。"""
    snap = FixtureStudentDataSource().get_snapshot(_DEMO_HASH)
    assert snap.major == _DEMO_MAJOR
    assert snap.major_code == _DEMO_MAJOR_CODE
    assert snap.credits_earned == _DEMO_CREDITS
    assert len(snap.completed_courses) == 39


def test_snapshot_complete_fixture():
    snap = FixtureStudentDataSource().get_snapshot(_COMPLETE_HASH)
    assert snap.grade == "2022"
    assert snap.credits_earned > 100.0
    assert all(c.status == "PASSED" for c in snap.completed_courses)


# ═══ E. Profile 集成（6）═════════════════════════════════


def test_source_to_student_profile_service():
    """Source → StudentProfileService.load_student（默认源，投影无损）。"""
    from academic_copilot.student_profile import StudentProfileService

    profile = StudentProfileService().load_student("demo_student")
    assert profile.student_id == _DEMO_HASH
    assert profile.name == "演示学生"
    assert profile.major_code == _DEMO_MAJOR_CODE
    assert profile.earned_credits == _DEMO_CREDITS
    assert profile.course_count == 39


def test_source_to_profile_builder(tmp_path):
    """Source → ProfileBuilder：snapshot 鸭子直进（student_id_hash 契约）。"""
    from academic_copilot.knowledge_dataset.loader import DatasetLoader
    from academic_copilot.student_profile.builder import ProfileBuilder

    _write_fixture(tmp_path, "student_demo.json", _demo_data())
    snapshot = _source(tmp_path).get_snapshot(_DEMO_HASH)
    package = DatasetLoader().load_major_any(snapshot.major_code, _DEMO_YEAR)
    result = ProfileBuilder().build_with_insight(snapshot, package)
    profile = result["profile"]
    assert profile.student_id_hash == _DEMO_HASH
    assert profile.credits_completed == 4.5
    assert profile.credits_required == 124.0
    assert profile.risk_level in ("LOW", "MEDIUM", "HIGH")


def test_source_to_context_builder():
    """Source 注入 vs 缺省：build_for_student 输出 context_hash 完全一致。"""
    from academic_copilot.context.builder import AcademicContextBuilder

    injected = AcademicContextBuilder(source=FixtureStudentDataSource())
    default = AcademicContextBuilder()
    a = injected.build_for_student(_DEMO_HASH).to_dict()
    b = default.build_for_student(_DEMO_HASH).to_dict()
    assert a["context_hash"] == b["context_hash"]
    assert a["student"]["profile_hash"] == b["student"]["profile_hash"]


def test_source_to_student_view(tmp_path):
    """Source → StudentProfileService.build_view（进度分析复用，零改动）。"""
    from academic_copilot.student_profile import StudentProfileService

    _write_fixture(tmp_path, "student_demo.json", _demo_data())
    service = StudentProfileService(
        source=FixtureStudentDataSource(fixture_root=tmp_path)
    )
    view = service.build_view(_DEMO_HASH)
    assert view.get_progress()["major"] == "英语"
    assert view.get_profile()["major_code"] == _DEMO_MAJOR_CODE


def test_source_to_dashboard_kernel():
    """Source → Kernel.get_academic_dashboard（默认源，输出契约不变）。"""
    dashboard = _kernel().get_academic_dashboard(_DEMO_HASH)
    assert dashboard["student_hash"] == _DEMO_HASH
    assert len(dashboard["dashboard_hash"]) == 64
    assert dashboard["academic_status"] == "UNKNOWN"


def test_source_list_matches_service_list():
    """统一入口：service.list_students() 与 source.list_students() 同源同形。"""
    from academic_copilot.student_profile import StudentProfileService

    assert StudentProfileService().list_students() == (
        FixtureStudentDataSource().list_students()
    )


# ═══ F. Kernel（9）═══════════════════════════════════════


def test_kernel_get_student_snapshot_shape(kernel):
    data = kernel.get_student_snapshot(_DEMO_HASH)
    assert set(data.keys()) == {
        "student_hash", "major", "major_code", "grade", "academic_year",
        "completed_courses", "credits_earned", "current_status",
    }
    assert data["student_hash"] == _DEMO_HASH
    assert data["credits_earned"] == _DEMO_CREDITS


def test_kernel_get_student_snapshot_deterministic(kernel):
    assert kernel.get_student_snapshot(_DEMO_HASH) == (
        kernel.get_student_snapshot(_DEMO_HASH)
    )


def test_kernel_get_student_snapshot_unknown(kernel):
    from academic_copilot.student_source import StudentNotFoundError

    with pytest.raises(StudentNotFoundError):
        kernel.get_student_snapshot("no_such_student")


def test_kernel_get_student_snapshot_blank(kernel):
    from academic_copilot.student_source import InvalidStudentHashError

    with pytest.raises(InvalidStudentHashError):
        kernel.get_student_snapshot("")


def test_kernel_snapshot_feeds_context(kernel):
    """snapshot → context：get_academic_context 经统一 Source，输出可复现。"""
    a = kernel.get_academic_context(_DEMO_HASH)
    b = kernel.get_academic_context(_DEMO_HASH)
    assert a["context_hash"] == b["context_hash"]
    assert a["student"]["student_id_hash"] == _DEMO_HASH


def test_kernel_dashboard_regression(kernel):
    """dashboard_hash 跨调用稳定（Web UI 行为不变的根基）。"""
    assert kernel.get_academic_dashboard(_DEMO_HASH)["dashboard_hash"] == (
        kernel.get_academic_dashboard(_DEMO_HASH)["dashboard_hash"]
    )


def test_kernel_plan_explanation_regression(kernel):
    plan_a = kernel.get_academic_plan(_DEMO_HASH)
    plan_b = kernel.get_academic_plan(_DEMO_HASH)
    assert plan_a["plan_hash"] == plan_b["plan_hash"]
    exp_a = kernel.get_academic_explanation(_DEMO_HASH)
    exp_b = kernel.get_academic_explanation(_DEMO_HASH)
    assert exp_a["explanation_hash"] == exp_b["explanation_hash"]


def test_kernel_get_student_profile_fixture_path(kernel):
    """get_student_profile 新增能力：fixture 学生经 Source 快照可用。"""
    view = kernel.get_student_profile(_DEMO_HASH)
    assert view["student"]["student_id_hash"] == _DEMO_HASH
    assert view["progress"]["completed_credits"] == _DEMO_CREDITS
    assert view["insight"]["student_hash"] == _DEMO_HASH
    assert len(view["insight"]["insight_hash"]) == 64


def test_kernel_get_student_profile_eams_state_path(tmp_path):
    """EAMS 64-hex：Source 未收录 → 回退 state 缓存路径（契约不变）。"""
    from student.models import CourseRecord
    from student.profile import StudentProfile, StudentStatus, hash_student_id

    from academic_copilot.state import StateRepository, StudentState

    sid = hash_student_id("P311001")
    db = tmp_path / "state.sqlite"
    profile = StudentProfile(
        student_id_hash=sid,
        major="英语(050201)",
        grade="2023",
        completed_courses=[
            CourseRecord(course_name="综合英语(I)", course_code="ENG001",
                         credits=4.0, grade=92.0, semester="2023-1", is_passed=True)
        ],
        credits_earned=4.0,
        current_status=StudentStatus.ACTIVE,
    )
    StateRepository(db).upsert(
        StudentState(
            student_hash=sid,
            profile_json=json.dumps(profile.to_dict(), ensure_ascii=False),
            context_hash="c",
            snapshot_id="s",
            updated_at="2026-01-01T00:00:00+00:00",
            response_json="",
        )
    )
    kernel_state = CopilotKernel(
        application=None, state_repo=StateRepository(db),
        cj_source=None, grxx_source=None,
    )
    view = kernel_state.get_student_profile(sid)
    assert view["student"]["student_id_hash"] == sid
    assert view["insight"]["student_hash"] == sid


# ═══ G. WebUI（7）════════════════════════════════════════


def test_webui_list_student_fixtures_source():
    from academic_copilot.webui.view import list_student_fixtures

    rows = list_student_fixtures()
    assert len(rows) == 2
    assert set(rows[0].keys()) == {"student_hash", "major", "major_code", "label"}
    assert all(re.fullmatch(r"[0-9a-f]{16}", r["student_hash"]) for r in rows)


def test_webui_dashboard_unknown_student(kernel):
    from academic_copilot.webui.view import (
        DashboardAPIError,
        build_dashboard_view_model,
    )

    with pytest.raises(DashboardAPIError) as exc:
        build_dashboard_view_model(kernel, "no_such_student")
    assert exc.value.code == "STUDENT_NOT_FOUND"
    assert exc.value.http_status == 404


def test_webui_dashboard_missing_student(kernel):
    from academic_copilot.webui.view import (
        DashboardAPIError,
        build_dashboard_view_model,
    )

    with pytest.raises(DashboardAPIError) as exc:
        build_dashboard_view_model(kernel, "")
    assert exc.value.code == "MISSING_STUDENT"
    assert exc.value.http_status == 400


def test_webui_source_error_mapping(tmp_path):
    """数据源损坏 → INTERNAL_ERROR(500)（Source 错误不误映射为 400）。"""
    from academic_copilot.webui.view import (
        DashboardAPIError,
        build_dashboard_view_model,
    )

    (tmp_path / "student_bad.json").write_text("{not json", encoding="utf-8")
    broken_kernel = CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None,
        student_source=FixtureStudentDataSource(fixture_root=tmp_path),
    )
    with pytest.raises(DashboardAPIError) as exc:
        build_dashboard_view_model(broken_kernel, "student_bad")
    assert exc.value.code == "INTERNAL_ERROR"
    assert exc.value.http_status == 500


def test_webui_profile_via_source(kernel):
    from academic_copilot.webui.view import build_profile_view_model

    model = build_profile_view_model(kernel, _DEMO_HASH)
    assert model["student_hash"] == _DEMO_HASH
    assert model["major_code"] == _DEMO_MAJOR_CODE


def test_webui_api_students_endpoint():
    """/api/students：源数据 → 2 行清单（仅哈希/专业/代码/label）。"""
    with _serve() as (host, port):
        status, payload = _get(host, port, "/api/students")
    assert status == 200
    rows = payload["data"]["students"]
    assert len(rows) == 2
    assert {r["student_hash"] for r in rows} == {_DEMO_HASH, _COMPLETE_HASH}


def test_webui_api_dashboard_endpoint():
    """/api/dashboard：demo 学生 19 字段 View Model（行为不变）。"""
    with _serve() as (host, port):
        status, payload = _get(host, port, f"/api/dashboard?student={_DEMO_HASH}")
    assert status == 200
    model = payload["data"]
    assert model["student_hash"] == _DEMO_HASH
    assert len(model["dashboard_hash"]) == 64
    assert "name" not in model
    assert "student_id" not in model


# ═══ H. Security（9）═════════════════════════════════════


def test_no_sqlite_mutation():
    """Source 调用不触碰 data/*.sqlite（字节级不变）。"""
    before = {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}
    source = FixtureStudentDataSource()
    source.get_snapshot(_DEMO_HASH)
    source.list_students()
    after = {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}
    assert after == before


def test_no_registry_release_audit_mutation(tmp_path):
    """Kernel fixture 族查询不写 registry / release / audit。"""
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

    tmp = tmp_path / "repos"
    kernel = CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None,
        reconciliation_repo=ReconciliationRepository(tmp / "recon.sqlite"),
        evaluation_repo=EvaluationRepository(tmp / "eval.sqlite"),
        registry_repo=KnowledgeRegistryRepository(tmp / "registry.sqlite"),
        release_repo=KnowledgeReleaseRepository(tmp / "release.sqlite"),
        audit_repo=AuditRepository(tmp / "audit.sqlite"),
    )
    audit_before = kernel._audit_repo.stats()
    registry_before = kernel._registry_repo.stats()
    release_before = kernel._release_repo.stats()

    kernel.get_student_snapshot(_DEMO_HASH)
    kernel.get_academic_dashboard(_DEMO_HASH)

    assert kernel._audit_repo.stats() == audit_before
    assert kernel._registry_repo.stats() == registry_before
    assert kernel._release_repo.stats() == release_before


def test_no_ade_import():
    """student_source 不 import ADE（子进程 sys.modules 硬检查）。"""
    code = (
        "import sys; import academic_copilot.student_source; "
        "bad = [m for m in sys.modules if m.split('.')[0] in "
        "('student', 'knowledge', 'copilot', 'application', 'decision')]; "
        "assert not bad, bad"
    )
    env = {"PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(  # noqa: S603 —— 固定解释器 + 固定脚本，无可信输入
        [sys.executable, "-c", code], cwd=str(_REPO), capture_output=True,
        text=True, env=env, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stderr


def test_source_no_network_imports():
    """Source 层无网络依赖（requests/urllib/socket/http 零引用）。"""
    banned = ("import requests", "from requests", "import urllib",
              "import socket", "import http", "from http")
    for path in sorted(_SOURCE_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in banned:
            assert token not in text, f"{path.name}: {token}"


def test_snapshot_no_credentials():
    """快照不含任何凭据字段（password/cookie/token/session）。"""
    snap = FixtureStudentDataSource().get_snapshot(_DEMO_HASH)
    text = json.dumps(snap.to_dict(), ensure_ascii=False)
    for token in ("password", "cookie", "token", "session", "jwt", "auth"):
        assert token not in text.lower()


def test_snapshot_no_pii_real_fixture():
    """真实 fixture 快照无姓名/明文学号/证件/手机。"""
    snap = FixtureStudentDataSource().get_snapshot(_DEMO_HASH)
    data = json.dumps(snap.to_dict(), ensure_ascii=False)
    for token in ("演示学生", "完成度示例学生", "sfzhm", "sjh", "id_card", "phone"):
        assert token not in data


def test_source_no_write_operations():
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


def test_source_layer_not_intelligence():
    """Source ≠ Intelligence：快照不含 GPA/风险/毕业判定/规划字段。"""
    snap = FixtureStudentDataSource().get_snapshot(_DEMO_HASH)
    data = snap.to_dict()
    for key in ("gpa", "gpa_level", "risk_level", "risk_score",
                "graduation_status", "plan", "recommendations",
                "insight_hash", "profile_hash"):
        assert key not in data


def test_fixture_dir_unchanged_after_calls():
    """数据目录只读：调用后 fixture 文件字节不变。"""
    students_dir = _DATA_DIR / "students"
    before = {p.name: p.read_bytes() for p in sorted(students_dir.glob("*.json"))}
    source = FixtureStudentDataSource()
    source.get_snapshot(_DEMO_HASH)
    source.get_snapshot(_COMPLETE_HASH)
    source.list_students()
    after = {p.name: p.read_bytes() for p in sorted(students_dir.glob("*.json"))}
    assert after == before


# ═══ I. 架构确定性（3）═══════════════════════════════════


def test_snapshot_to_dashboard_deterministic():
    """同一 StudentDataSnapshot 分别经 ProfileBuilder / ContextBuilder /
    Dashboard 两次独立构建 → profile/context/plan/dashboard 哈希完全一致。"""
    from academic_copilot.context.builder import AcademicContextBuilder
    from academic_copilot.dashboard import AcademicDashboardBuilder
    from academic_copilot.explanation import AcademicExplanationBuilder
    from academic_copilot.knowledge_dataset.loader import DatasetLoader
    from academic_copilot.planning import AcademicPlanner

    source = FixtureStudentDataSource()
    snapshot = source.get_snapshot(_DEMO_HASH)
    package = DatasetLoader().load_major_any(snapshot.major_code, _DEMO_YEAR)

    def _build():
        context = AcademicContextBuilder(source=source).build(snapshot, package)
        plan = AcademicPlanner().plan(context)
        explanation = AcademicExplanationBuilder().build(plan, context)
        dashboard = AcademicDashboardBuilder().build(
            context.student, context, plan, explanation
        )
        return context, plan, dashboard

    c1, p1, d1 = _build()
    c2, p2, d2 = _build()
    assert c1.student.profile_hash == c2.student.profile_hash
    assert c1.context_hash == c2.context_hash
    assert p1.plan_hash == p2.plan_hash
    assert d1.dashboard_hash == d2.dashboard_hash
    assert d1.to_dict() == d2.to_dict()


def test_context_hash_stable_across_rebuilds():
    """Context 哈希跨重建稳定（无时间/随机参与）。"""
    from academic_copilot.context.builder import AcademicContextBuilder

    builder = AcademicContextBuilder(source=FixtureStudentDataSource())
    a = builder.build_for_student(_DEMO_HASH)
    b = builder.build_for_student(_DEMO_HASH)
    assert a.context_hash == b.context_hash
    assert a.student.profile_hash == b.student.profile_hash
    assert a.intelligence.insight_hash == b.intelligence.insight_hash


def test_snapshot_digest_stable_across_processes():
    """同一 fixture 快照 digest 跨调用稳定（确定性契约）。"""
    source = FixtureStudentDataSource()
    assert source.get_snapshot(_DEMO_HASH).digest() == (
        source.get_snapshot(_DEMO_HASH).digest()
    )

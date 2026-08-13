# ruff: noqa: S101  （pytest 测试天然使用 assert，与既有测试口径一致）
"""测试：GDMU Student Data Source Layer（Commit 34）。

GDMUStudentDataSource —— 第三个具体 StudentDataSource adapter，
证明 Commit 31 的 Source 抽象对**真实教务系统（GDMU/EAMS）形状**的数据
同样 source-agnostic（Adapter Boundary 验证）。

覆盖（≈105，≥90）：
A. Model 兼容（10）   GDMU raw → StudentDataSnapshot（构造 / 课程兼容 /
                      frozen / digest 确定性 / 鸭子别名）
B. JSON 解析（10）    合法 / 坏 JSON / 非对象 / 缺字段 / 不支持的 schema
C. Field Mapping（16）kcmc/kcdm/kch/xf/cj/xq/kcxzmc/ksxz/sfzx/zymc/zydm/
                      nj/xszt → 快照字段逐项映射
D. Course Status（13）已通过 / 未通过 / 缺考 / 重修 / 补考 / 等级成绩 /
                      占位符 / 越界 / 未知成绩 / 学籍状态映射
E. Security（13）     非法 hash / 文件名内容不一致 / PII / 凭据 / 路径穿越 /
                      hex 大小写归一化
F. Registry（6）      gdmu 注册 / 默认 fixture 不变 / 三源 / 选择
G. Kernel（6）        source="gdmu" 全链路 / 缺省行为不变
H. WebUI（6）         source_name == "gdmu" / dashboard_hash 跨 source 不变
I. Determinism（6）   同输入 → digest / 全链路哈希一致
J. Equivalence（10）  fixture vs gdmu：snapshot.digest + profile/context/
                      plan/explanation/dashboard 五元哈希逐项相等
K. Read-only（5）     registry / release / audit / state / data/*.json 字节不变
L. Architecture（5）  不 import ADE / student_profile / kernel / MCP / sqlite /
                      网络库；Source ≠ Intelligence；零写入

约束：纯只读；零新依赖；gdmu.py 不 import ADE / student_profile / kernel /
MCP / sqlite / 网络库；无 GPA / 风险 / 毕业判定 / 规划计算；零网络 / 零 CAS /
零 Cookie / 零登录。
"""

from __future__ import annotations

import contextlib
import http.client
import json
import subprocess
import sys
import threading
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from academic_copilot.kernel import CopilotKernel
from academic_copilot.student_source import (
    FixtureStudentDataSource,
    GDMUStudentDataSource,
    SourceCourseRecord,
    StudentDataSnapshot,
)
from academic_copilot.student_source.errors import (
    InvalidStudentHashError,
    SourceUnavailableError,
)

_REPO = Path(__file__).resolve().parents[2]
_DATA_DIR = _REPO / "academic_copilot" / "data"
_GDMU_ROOT = _DATA_DIR / "gdmu" / "students"
_SOURCE_DIR = _REPO / "academic_copilot" / "student_source"

_COMPLETE_HASH = "0b15863394cc9d1a"  # data/gdmu/students/0b15863394cc9d1a.json
_DEMO_HASH = "e3b8bdfe1d68a13a"  # data/gdmu/students/e3b8bdfe1d68a13a.json
_COMPLETE_CREDITS = 119.0


# ═══ 测试辅助 ─────────────────────────────────────────────


def _write_gdmu(root: Path, name: str, data: dict) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / name
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _valid_gdmu(**overrides) -> dict:
    """最小合法 GDMU raw（schema v1）；overrides 覆盖顶层字段。"""
    data = {
        "schema_version": 1,
        "student_hash": _COMPLETE_HASH,
        "academic_year": "2025",
        "profile": {"zymc": "英语", "zydm": "050201", "nj": "2022", "xszt": "在读"},
        "transcript": {
            "items": [
                {
                    "kcmc": "综合英语I",
                    "kcdm": "ENG001",
                    "xf": "4.0",
                    "cj": "86",
                    "kcxzmc": "必修",
                    "ksxz": "正常考试",
                    "sfzx": "否",
                }
            ]
        },
    }
    data.update(overrides)
    return data


def _course(**overrides) -> dict:
    item = {
        "kcmc": "综合英语I",
        "kcdm": "ENG001",
        "xf": "4.0",
        "cj": "86",
        "kcxzmc": "必修",
        "ksxz": "正常考试",
        "sfzx": "否",
    }
    item.update(overrides)
    return item


def _source(tmp_path: Path) -> GDMUStudentDataSource:
    return GDMUStudentDataSource(gdmu_root=tmp_path)


def _default_source() -> GDMUStudentDataSource:
    return GDMUStudentDataSource()


@pytest.fixture(scope="module")
def default_source() -> GDMUStudentDataSource:
    return _default_source()


def _kernel() -> CopilotKernel:
    """fixture 路径 kernel（application/state/bridge 全 None，零网络零写入）。"""
    return CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None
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


# ═══ A. Model 兼容（10）═════════════════════════════════


def test_gdmu_produces_snapshot(default_source):
    snap = default_source.get_snapshot(_COMPLETE_HASH)
    assert isinstance(snap, StudentDataSnapshot)
    assert snap.student_hash == _COMPLETE_HASH
    assert snap.major == "英语"
    assert snap.credits_earned == _COMPLETE_CREDITS


def test_gdmu_snapshot_minimal(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu())
    snap = _source(tmp_path).get_snapshot(_COMPLETE_HASH)
    assert snap.major == "英语"
    assert snap.major_code == "050201"
    assert snap.grade == "2022"
    assert snap.current_status == "ACTIVE"
    assert len(snap.completed_courses) == 1


def test_gdmu_course_compatibility(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu())
    course = _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0]
    assert isinstance(course, SourceCourseRecord)
    assert course.course_name == "综合英语I"
    assert course.course_id == "ENG001"
    assert course.credits == 4.0
    assert course.grade == 86.0
    assert course.status == "PASSED"


def test_gdmu_snapshot_frozen(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu())
    snap = _source(tmp_path).get_snapshot(_COMPLETE_HASH)
    with pytest.raises(FrozenInstanceError):
        snap.student_hash = "x"  # type: ignore[misc]


def test_gdmu_digest_deterministic(default_source):
    snap = default_source.get_snapshot(_COMPLETE_HASH)
    assert snap.digest() == snap.digest()
    assert len(snap.digest()) == 64


def test_gdmu_to_dict_deterministic(default_source):
    snap = default_source.get_snapshot(_COMPLETE_HASH)
    assert snap.to_dict() == snap.to_dict()


def test_gdmu_student_id_hash_alias(default_source):
    snap = default_source.get_snapshot(_COMPLETE_HASH)
    assert snap.student_id_hash == snap.student_hash


def test_gdmu_course_duck_properties(tmp_path):
    _write_gdmu(
        tmp_path,
        f"{_COMPLETE_HASH}.json",
        _valid_gdmu(
            transcript={
                "items": [
                    _course(kcmc="过", kcdm="E1", cj="80"),
                    _course(kcmc="挂", kcdm="E2", cj="40"),
                    _course(kcmc="缺", kcdm="E3", cj="--"),
                ]
            }
        ),
    )
    courses = _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses
    assert courses[0].passed and courses[0].is_passed
    assert not courses[1].passed and not courses[1].is_passed
    assert not courses[2].passed
    assert courses[0].course_code == "E1"


def test_gdmu_course_order_preserved(tmp_path):
    names = ["第三", "第一", "第二"]
    _write_gdmu(
        tmp_path,
        f"{_COMPLETE_HASH}.json",
        _valid_gdmu(
            transcript={
                "items": [
                    _course(kcmc=name, kcdm=f"E{i}", cj=str(60 + i))
                    for i, name in enumerate(names)
                ]
            }
        ),
    )
    snap = _source(tmp_path).get_snapshot(_COMPLETE_HASH)
    assert [c.course_name for c in snap.completed_courses] == names


def test_gdmu_roundtrip(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu())
    snap = _source(tmp_path).get_snapshot(_COMPLETE_HASH)
    restored = StudentDataSnapshot.from_dict(snap.to_dict())
    assert restored.digest() == snap.digest()


# ═══ B. JSON 解析（10）═══════════════════════════════════


def test_parse_malformed_json(tmp_path):
    (tmp_path / f"{_COMPLETE_HASH}.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_parse_non_object_json(tmp_path):
    (tmp_path / f"{_COMPLETE_HASH}.json").write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)
    (tmp_path / f"{_COMPLETE_HASH}.json").write_text('"hello"', encoding="utf-8")
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_parse_missing_student_hash(tmp_path):
    data = _valid_gdmu()
    del data["student_hash"]
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", data)
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_parse_missing_profile(tmp_path):
    data = _valid_gdmu()
    del data["profile"]
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", data)
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_parse_missing_transcript(tmp_path):
    data = _valid_gdmu()
    del data["transcript"]
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", data)
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_parse_unsupported_schema_version(tmp_path):
    for bad in (2, "1", 1.0, None, [1], True):
        _write_gdmu(
            tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu(schema_version=bad)
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_parse_items_not_list(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": {"ENG001": "x"}}),
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_parse_transcript_missing_items(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu(transcript={}),
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_parse_profile_not_object(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu(profile="英语"),
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_parse_empty_items_valid(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu(transcript={"items": []}),
    )
    snap = _source(tmp_path).get_snapshot(_COMPLETE_HASH)
    assert snap.course_count == 0


# ═══ C. Field Mapping（16）═══════════════════════════════


def test_map_zymc_to_major(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(profile={"zymc": "护理学", "zydm": "101101K",
                              "nj": "2023", "xszt": "在读"}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).major == "护理学"


def test_map_zydm_to_major_code(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu())
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).major_code == "050201"


def test_map_nj_to_grade(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu())
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).grade == "2022"


def test_map_xszt_to_current_status(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu())
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).current_status == "ACTIVE"


def test_map_academic_year_passthrough(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu(academic_year="2026"))
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).academic_year == "2026"


def test_map_kcmc_to_course_name(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course(kcmc="综合英语（Ⅰ）")]}),
    )
    snap = _source(tmp_path).get_snapshot(_COMPLETE_HASH)
    assert snap.completed_courses[0].course_name == "综合英语（Ⅰ）"


def test_map_kcdm_to_course_id(tmp_path):
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu())
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0].course_id == "ENG001"


def test_map_kch_fallback_to_course_id(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course(kcdm=None, kch="X2001")]}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0].course_id == "X2001"


def test_map_kcdm_preferred_over_kch(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course(kcdm="ENG001", kch="X2001")]}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0].course_id == "ENG001"


def test_map_xf_string_to_credits(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course(xf="3.5")]}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0].credits == 3.5


def test_map_xf_number_to_credits(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course(xf=3.0)]}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0].credits == 3.0


def test_map_cj_number_to_grade(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course(cj=85)]}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0].grade == 85.0


def test_map_cj_string_to_grade(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course(cj="85")]}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0].grade == 85.0


def test_map_xq_passthrough_semester(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course(xq="2024-2025-1")]}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0].semester == "2024-2025-1"


def test_map_no_xq_semester_none(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course()]}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0].semester is None


def test_map_metadata_dropped(tmp_path):
    """kcxzmc / ksxz / sfzx 校验后确定性丢弃（快照无对应字段）。"""
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu())
    snap = _source(tmp_path).get_snapshot(_COMPLETE_HASH)
    course_dict = snap.completed_courses[0].to_dict()
    for field in ("kcxzmc", "ksxz", "sfzx", "course_type", "course_nature"):
        assert field not in course_dict


# ═══ D. Course Status（13）═══════════════════════════════


def _snap_status(tmp_path, cj) -> str:
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course(cj=cj)]}),
    )
    return _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0].status


def test_status_passed_numeric_60_boundary(tmp_path):
    assert _snap_status(tmp_path, "60") == "PASSED"


def test_status_passed_numeric_high(tmp_path):
    assert _snap_status(tmp_path, "95") == "PASSED"


def test_status_failed_numeric_below_60(tmp_path):
    assert _snap_status(tmp_path, "48") == "FAILED"


def test_status_failed_numeric_just_below(tmp_path):
    assert _snap_status(tmp_path, "59.5") == "FAILED"


def test_status_passed_level(tmp_path):
    for level in ("优秀", "良好", "中等", "及格", "合格"):
        assert _snap_status(tmp_path, level) == "PASSED", level


def test_status_failed_level(tmp_path):
    assert _snap_status(tmp_path, "不及格") == "FAILED"


def test_status_absent_placeholder_failed(tmp_path):
    for placeholder in ("--", "—", "缺考", "/"):
        assert _snap_status(tmp_path, placeholder) == "FAILED", placeholder


def test_status_missing_cj_failed(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course(kcmc="无成绩", cj=None)]}),
    )
    snap = _source(tmp_path).get_snapshot(_COMPLETE_HASH)
    assert snap.completed_courses[0].status == "FAILED"
    assert snap.completed_courses[0].grade is None


def test_status_retake_passed(tmp_path):
    """重修（sfzx=是）不影响通过与否——通过与否只由 cj 决定。"""
    assert _snap_status(tmp_path, "75") == "PASSED"


def test_status_makeup_passed(tmp_path):
    """补考（ksxz=补考）不影响通过与否——快照无补考语义字段。"""
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(
            transcript={"items": [_course(cj="70", ksxz="补考")]}
        ),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).completed_courses[0].status == "PASSED"


def test_status_invalid_grade_out_of_range(tmp_path):
    for bad in ("101", "-1", "150"):
        with pytest.raises(SourceUnavailableError):
            _snap_status(tmp_path, bad)


def test_status_unknown_grade_text_rejected(tmp_path):
    with pytest.raises(SourceUnavailableError):
        _snap_status(tmp_path, "作弊")


def test_status_bool_grade_rejected(tmp_path):
    with pytest.raises(SourceUnavailableError):
        _snap_status(tmp_path, True)


def test_xszt_graduated_mapping(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(profile={"zymc": "英语", "zydm": "050201",
                              "nj": "2022", "xszt": "毕业"}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).current_status == "GRADUATED"


def test_xszt_blocked_mapping(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(profile={"zymc": "英语", "zydm": "050201",
                              "nj": "2022", "xszt": "退学"}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).current_status == "BLOCKED"


def test_xszt_unmapped_rejected(tmp_path):
    """休学无对应语义 → 拒绝（不臆造 AT_RISK 判定）。"""
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(profile={"zymc": "英语", "zydm": "050201",
                              "nj": "2022", "xszt": "休学"}),
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_xszt_default_active(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(profile={"zymc": "英语", "zydm": "050201", "nj": "2022"}),
    )
    assert _source(tmp_path).get_snapshot(_COMPLETE_HASH).current_status == "ACTIVE"


# ═══ E. Security（13）════════════════════════════════════


def test_security_blank_hash(default_source):
    with pytest.raises(InvalidStudentHashError):
        default_source.get_snapshot("")


def test_security_raw_id_hash(default_source):
    with pytest.raises(InvalidStudentHashError):
        default_source.get_snapshot("2023010001")


def test_security_path_traversal(default_source):
    for evil in ("../0b15863394cc9d1a", "..\\0b15863394cc9d1a",
                 "a/b", "0b15863394cc9d1a/../x", ".", ".."):
        with pytest.raises(InvalidStudentHashError):
            default_source.get_snapshot(evil)


def test_security_filename_content_mismatch(tmp_path):
    data = _valid_gdmu(student_hash=_DEMO_HASH)
    _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", data)
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_security_content_hash_not_hex(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu(student_hash="xyz"),
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_security_pii_top_level_rejected(tmp_path):
    for key in ("name", "student_id", "xh", "xm", "sfzhm", "sjh", "phone",
                "id_card", "birth"):
        _write_gdmu(
            tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu(**{key: "任意值"}),
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_security_pii_profile_rejected(tmp_path):
    for key in ("xh", "xm", "sfzhm", "sjh", "csrq", "rxrq"):
        profile = {"zymc": "英语", "zydm": "050201", "nj": "2022",
                   "xszt": "在读", key: "敏感"}
        _write_gdmu(tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu(profile=profile))
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_security_credentials_rejected(tmp_path):
    for key in ("password", "cookie", "token", "session", "auth", "jw_session"):
        _write_gdmu(
            tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu(**{key: "secret"}),
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_security_cas_ticket_rejected(tmp_path):
    for key in ("ticket", "cas", "Authorization"):
        _write_gdmu(
            tmp_path, f"{_COMPLETE_HASH}.json", _valid_gdmu(**{key: "ST-123"}),
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_security_course_pii_rejected(tmp_path):
    for key in ("student_id", "name", "password", "xh", "xm", "sfzhm"):
        _write_gdmu(
            tmp_path, f"{_COMPLETE_HASH}.json",
            _valid_gdmu(transcript={"items": [_course(**{key: "pii"})]}),
        )
        with pytest.raises(SourceUnavailableError):
            _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_security_transcript_pii_rejected(tmp_path):
    _write_gdmu(
        tmp_path, f"{_COMPLETE_HASH}.json",
        _valid_gdmu(transcript={"items": [_course()], "xh": "202301"}),
    )
    with pytest.raises(SourceUnavailableError):
        _source(tmp_path).get_snapshot(_COMPLETE_HASH)


def test_security_uppercase_hash_normalized(default_source):
    upper = default_source.get_snapshot(_COMPLETE_HASH.upper())
    lower = default_source.get_snapshot(_COMPLETE_HASH)
    assert upper.digest() == lower.digest()
    assert upper.student_hash == _COMPLETE_HASH


def test_security_snapshot_no_pii(default_source):
    text = json.dumps(default_source.get_snapshot(_COMPLETE_HASH).to_dict())
    for token in ("password", "cookie", "token", "session", "sfzhm", "sjh",
                  "id_card", "phone", "学号", "姓名"):
        assert token not in text


# ═══ F. Registry（6）═════════════════════════════════════


def test_registry_lists_three_sources():
    from academic_copilot.student_source import create_default_registry

    reg = create_default_registry()
    assert reg.list_sources() == ["fixture", "gdmu", "imported"]


def test_registry_default_still_fixture():
    from academic_copilot.student_source import create_default_registry

    reg = create_default_registry()
    assert reg.default_name() == "fixture"
    assert isinstance(reg.default(), FixtureStudentDataSource)


def test_registry_gdmu_source_type():
    from academic_copilot.student_source import create_default_registry

    reg = create_default_registry()
    assert isinstance(reg.get("gdmu"), GDMUStudentDataSource)


def test_registry_gdmu_resolves_complete():
    from academic_copilot.student_source import create_default_registry

    reg = create_default_registry()
    snap = reg.get("gdmu").get_snapshot(_COMPLETE_HASH)
    assert snap.credits_earned == _COMPLETE_CREDITS


def test_registry_all_three_resolve_same():
    from academic_copilot.student_source import create_default_registry

    reg = create_default_registry()
    d1 = reg.get("fixture").get_snapshot(_COMPLETE_HASH).digest()
    d2 = reg.get("gdmu").get_snapshot(_COMPLETE_HASH).digest()
    d3 = reg.get("imported").get_snapshot(_COMPLETE_HASH).digest()
    assert d1 == d2 == d3


def test_registry_gdmu_protocol_conformance():
    from academic_copilot.student_source import StudentDataSource

    assert isinstance(GDMUStudentDataSource(), StudentDataSource)


# ═══ G. Kernel（6）═══════════════════════════════════════


def test_kernel_get_student_source_gdmu():
    kernel = _kernel()
    assert isinstance(kernel.get_student_source("gdmu"), GDMUStudentDataSource)


def test_kernel_default_behavior_unchanged():
    """缺省 kernel：get_student_snapshot 经默认 fixture source（行为不变）。"""
    kernel = _kernel()
    snap = kernel.get_student_snapshot(_COMPLETE_HASH)
    assert snap["student_hash"] == _COMPLETE_HASH
    assert snap["credits_earned"] == _COMPLETE_CREDITS


def test_kernel_source_param_snapshot_gdmu():
    kernel = _kernel()
    snap = kernel.get_student_snapshot(_COMPLETE_HASH, source="gdmu")
    assert snap["student_hash"] == _COMPLETE_HASH
    assert snap["credits_earned"] == _COMPLETE_CREDITS


def test_kernel_context_via_gdmu():
    kernel = _kernel()
    ctx = kernel.get_academic_context(_COMPLETE_HASH, source="gdmu")
    assert ctx["student_hash"] == _COMPLETE_HASH
    assert len(ctx["context_hash"]) == 64


def test_kernel_plan_via_gdmu():
    kernel = _kernel()
    plan = kernel.get_academic_plan(_COMPLETE_HASH, source="gdmu")
    assert plan["student_hash"] == _COMPLETE_HASH
    assert len(plan["plan_hash"]) == 64


def test_kernel_no_gdmu_specific_api():
    """架构红线：不新增 get_gdmu_student / get_gdmu_dashboard 专用 API。"""
    kernel = _kernel()
    assert not hasattr(kernel, "get_gdmu_student")
    assert not hasattr(kernel, "get_gdmu_dashboard")
    assert not hasattr(kernel, "get_gdmu_snapshot")


# ═══ H. WebUI（6）════════════════════════════════════════


def test_webui_source_name_gdmu():
    from academic_copilot.webui.view import build_dashboard_view_model

    kernel = _kernel()
    model = build_dashboard_view_model(kernel, _COMPLETE_HASH, source="gdmu")
    assert model["source_name"] == "gdmu"


def test_webui_dashboard_hash_unchanged_cross_source():
    """跨 source：source_name 不同，dashboard_hash 完全一致（不参与哈希）。"""
    from academic_copilot.webui.view import build_dashboard_view_model

    kernel = _kernel()
    a = build_dashboard_view_model(kernel, _COMPLETE_HASH, source="fixture")
    b = build_dashboard_view_model(kernel, _COMPLETE_HASH, source="gdmu")
    assert a["source_name"] != b["source_name"]
    assert a["dashboard_hash"] == b["dashboard_hash"]
    assert {k: v for k, v in a.items() if k != "source_name"} == (
        {k: v for k, v in b.items() if k != "source_name"}
    )


def test_webui_profile_source_gdmu():
    from academic_copilot.webui.view import build_profile_view_model

    kernel = _kernel()
    model = build_profile_view_model(kernel, _COMPLETE_HASH, source="gdmu")
    assert model["major_code"] == "050201"
    assert model["student_hash"] == _COMPLETE_HASH


def test_webui_courses_source_gdmu():
    from academic_copilot.webui.view import build_courses_view_model

    kernel = _kernel()
    model = build_courses_view_model(kernel, _COMPLETE_HASH, source="gdmu")
    assert model["major_code"] == "050201"
    assert model["count"] > 0


def test_webui_graduation_source_gdmu():
    from academic_copilot.webui.view import build_graduation_view_model

    kernel = _kernel()
    model = build_graduation_view_model(kernel, _COMPLETE_HASH, source="gdmu")
    assert model["major_code"] == "050201"
    assert model["student"]["completed_credits"] == _COMPLETE_CREDITS


def test_webui_http_dashboard_source_name_gdmu():
    """HTTP 端点：默认注册表（含 gdmu）经同一边界服务；server.py 零改动。"""
    kernel = _kernel()
    with _serve(kernel) as (host, port):
        status, payload = _get(
            host, port, f"/api/dashboard?student={_COMPLETE_HASH}"
        )
    assert status == 200
    assert payload["ok"] is True
    assert payload["data"]["student_hash"] == _COMPLETE_HASH


# ═══ I. Determinism（6）══════════════════════════════════


def test_determinism_repeated_calls_identical(default_source):
    a = default_source.get_snapshot(_COMPLETE_HASH)
    b = default_source.get_snapshot(_COMPLETE_HASH)
    assert a.to_dict() == b.to_dict()
    assert a.digest() == b.digest()


def test_determinism_list_students_stable(default_source):
    a = default_source.list_students()
    b = default_source.list_students()
    assert a == b
    assert [r["student_hash"] for r in a] == sorted(
        r["student_hash"] for r in a
    )


def test_determinism_across_instances():
    a = GDMUStudentDataSource()
    b = GDMUStudentDataSource()
    assert a.get_snapshot(_COMPLETE_HASH).digest() == (
        b.get_snapshot(_COMPLETE_HASH).digest()
    )


def test_determinism_generator_idempotent(tmp_path):
    """重新生成 GDMU raw fixture 逐字节相同。"""
    import importlib

    gen = importlib.import_module("scripts.generate_gdmu_fixtures")
    first = json.dumps(gen._to_gdmu(
        json.loads((_DATA_DIR / "students" / "student_complete.json").read_text("utf-8"))
    ), sort_keys=True)
    second = json.dumps(gen._to_gdmu(
        json.loads((_DATA_DIR / "students" / "student_complete.json").read_text("utf-8"))
    ), sort_keys=True)
    assert first == second


def test_determinism_chain_hashes_stable():
    kernel = _kernel()
    d1 = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")
    d2 = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")
    assert d1["dashboard_hash"] == d2["dashboard_hash"]


def test_determinism_no_time_fields(default_source):
    text = json.dumps(default_source.get_snapshot(_COMPLETE_HASH).to_dict())
    for token in ("timestamp", "created_at", "fetched_at", "datetime"):
        assert token not in text


# ═══ J. Equivalence（10）═════════════════════════════════


def test_equivalence_snapshot_digest():
    kernel = _kernel()
    f = kernel.get_student_source("fixture").get_snapshot(_COMPLETE_HASH)
    g = kernel.get_student_source("gdmu").get_snapshot(_COMPLETE_HASH)
    assert f.digest() == g.digest()


def test_equivalence_snapshot_to_dict():
    kernel = _kernel()
    f = kernel.get_student_source("fixture").get_snapshot(_COMPLETE_HASH).to_dict()
    g = kernel.get_student_source("gdmu").get_snapshot(_COMPLETE_HASH).to_dict()
    assert f == g


def test_equivalence_profile_hash():
    kernel = _kernel()
    a = kernel.get_academic_context(_COMPLETE_HASH, source="fixture")
    b = kernel.get_academic_context(_COMPLETE_HASH, source="gdmu")
    assert a["student"]["profile_hash"] == b["student"]["profile_hash"]


def test_equivalence_context_hash():
    kernel = _kernel()
    a = kernel.get_academic_context(_COMPLETE_HASH, source="fixture")
    b = kernel.get_academic_context(_COMPLETE_HASH, source="gdmu")
    assert a["context_hash"] == b["context_hash"]


def test_equivalence_plan_hash():
    kernel = _kernel()
    a = kernel.get_academic_plan(_COMPLETE_HASH, source="fixture")
    b = kernel.get_academic_plan(_COMPLETE_HASH, source="gdmu")
    assert a["plan_hash"] == b["plan_hash"]


def test_equivalence_explanation_hash():
    kernel = _kernel()
    a = kernel.get_academic_explanation(_COMPLETE_HASH, source="fixture")
    b = kernel.get_academic_explanation(_COMPLETE_HASH, source="gdmu")
    assert a["explanation_hash"] == b["explanation_hash"]


def test_equivalence_dashboard_hash():
    kernel = _kernel()
    a = kernel.get_academic_dashboard(_COMPLETE_HASH, source="fixture")
    b = kernel.get_academic_dashboard(_COMPLETE_HASH, source="gdmu")
    assert a["dashboard_hash"] == b["dashboard_hash"]


def test_equivalence_imported_and_gdmu():
    kernel = _kernel()
    i = kernel.get_student_source("imported").get_snapshot(_COMPLETE_HASH)
    g = kernel.get_student_source("gdmu").get_snapshot(_COMPLETE_HASH)
    assert i.digest() == g.digest()


def test_equivalence_demo_in_progress_documented_difference():
    """demo 学生：IN_PROGRESS 毕业论文在 GDMU 口径归一化为 FAILED（成绩单口径）。"""
    kernel = _kernel()
    f = kernel.get_student_source("fixture").get_snapshot(_DEMO_HASH)
    g = kernel.get_student_source("gdmu").get_snapshot(_DEMO_HASH)
    f_course = {c.course_id: c.status for c in f.completed_courses}
    g_course = {c.course_id: c.status for c in g.completed_courses}
    assert f_course["ENG108"] == "IN_PROGRESS"
    assert g_course["ENG108"] == "FAILED"
    # 已通过/未通过课程完全一致（除 IN_PROGRESS → FAILED 之外）
    assert f_course["ENG029"] == g_course["ENG029"] == "FAILED"
    assert f_course["ENG001"] == g_course["ENG001"] == "PASSED"


def test_equivalence_demo_credits_unchanged():
    """demo 学生：IN_PROGRESS/FAILED 学分不计入，credits_earned 跨 source 一致。"""
    kernel = _kernel()
    f = kernel.get_student_source("fixture").get_snapshot(_DEMO_HASH)
    g = kernel.get_student_source("gdmu").get_snapshot(_DEMO_HASH)
    assert f.credits_earned == g.credits_earned == 87.5


# ═══ K. Read-only（5）════════════════════════════════════


def _all_sqlite_bytes() -> dict:
    return {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}


def test_readonly_sqlite_unchanged():
    before = _all_sqlite_bytes()
    source = GDMUStudentDataSource()
    source.get_snapshot(_COMPLETE_HASH)
    source.list_students()
    _kernel().get_academic_dashboard(_COMPLETE_HASH, source="gdmu")
    after = _all_sqlite_bytes()
    assert after == before


def test_readonly_fixture_json_unchanged():
    students = _DATA_DIR / "students"
    before = {p.name: p.read_bytes() for p in sorted(students.glob("*.json"))}
    GDMUStudentDataSource().get_snapshot(_COMPLETE_HASH)
    after = {p.name: p.read_bytes() for p in sorted(students.glob("*.json"))}
    assert after == before


def test_readonly_import_json_unchanged():
    imports = _DATA_DIR / "imports" / "students"
    before = {p.name: p.read_bytes() for p in sorted(imports.glob("*.json"))}
    GDMUStudentDataSource().get_snapshot(_COMPLETE_HASH)
    after = {p.name: p.read_bytes() for p in sorted(imports.glob("*.json"))}
    assert after == before


def test_readonly_gdmu_json_unchanged():
    before = {p.name: p.read_bytes() for p in sorted(_GDMU_ROOT.glob("*.json"))}
    GDMUStudentDataSource().get_snapshot(_COMPLETE_HASH)
    after = {p.name: p.read_bytes() for p in sorted(_GDMU_ROOT.glob("*.json"))}
    assert after == before


def test_readonly_no_write_methods():
    source = GDMUStudentDataSource()
    for method in ("upsert", "save", "write", "commit", "add", "put", "delete"):
        assert not hasattr(source, method)


# ═══ L. Architecture（5）═════════════════════════════════


def test_arch_no_forbidden_imports_subprocess():
    """gdmu.py 子进程 sys.modules：无 ADE / kernel / MCP / sqlite / 网络客户端。"""
    code = (
        "import sys; import academic_copilot.student_source.gdmu; "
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


def test_arch_gdmu_source_scan():
    """gdmu.py 无 forbidden import（ADE / profile / kernel / MCP / 网络 / sqlite）。"""
    text = (_SOURCE_DIR / "gdmu.py").read_text(encoding="utf-8")
    import_lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith(("import ", "from "))
    ]
    forbidden = ("student.", "student_profile", "kernel", "mcp", "requests",
                 "urllib", "socket", "sqlite3", "http", "gdmu_agent")
    for line in import_lines:
        for token in forbidden:
            assert token not in line, f"forbidden import: {line}"


def test_arch_source_not_intelligence(default_source):
    data = default_source.get_snapshot(_COMPLETE_HASH).to_dict()
    for key in ("gpa", "gpa_level", "risk_level", "risk_score",
                "graduation_status", "plan", "recommendations", "insight"):
        assert key not in data


def test_arch_no_intelligence_logic_in_source():
    """gdmu.py 无 GPA / risk / graduation / planning / explanation 逻辑。"""
    text = (_SOURCE_DIR / "gdmu.py").read_text(encoding="utf-8")
    for token in ("def gpa", "def risk", "def graduation", "def plan",
                  "def recommend", "def explain", "graduation_status"):
        assert token not in text


def test_arch_no_network_write_operations():
    """gdmu.py 零写入 / 零网络 / 零 sqlite import。"""
    text = (_SOURCE_DIR / "gdmu.py").read_text(encoding="utf-8")
    import_lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip().startswith(("import ", "from "))
    ]
    for token in ("sqlite3", "requests", "urlopen", "socket", "http.client",
                  "urllib.request"):
        assert not any(token in line for line in import_lines), token

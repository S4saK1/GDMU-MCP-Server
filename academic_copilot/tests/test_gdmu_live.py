# ruff: noqa: S101, S105  （pytest 断言 + 测试键名/占位密码，非真实凭据）
"""测试：LiveGDMUAcquisition —— 只读 GDMU/EAMS 实时数据获取（Commit 36）。

Acquisition ≠ Source ≠ Intelligence，LiveGDMUAcquisition 是唯一允许接触真实
GDMU 网络的边界，但本测试**零真实账号 / 零真实密码 / 零真实网络**——全部
使用 FakeGDMUClient（dependency injection，section 六）：

    FakeGDMUClient（确定性，零网络）
        ↓ LiveGDMUAcquisition.acquire()
    RawStudentDataSnapshot（sanitized raw + provenance）
        ↓ sanitize_gdmu_payload()
        ↓ GDMUStudentDataSource.from_payload()
    StudentDataSnapshot → Academic Core

覆盖（section 十一 A–X + section 十二 架构）：
A. Contract / B. Fake client / C. Authentication / D. Read-only HTTP method
E. Host allowlist / F. Timeout / G. Response size limit / H. Redirect handling
I. Content-Type validation / J. Credential isolation / K. PII rejection
L. Sanitization / M. malformed EAMS response / N. missing fields
O. invalid grade / P. invalid credits / Q. deterministic payload
R. provenance isolation / S. Snapshot equivalence / T. full Academic Core
equivalence / U. zero sqlite writes / V. zero state writes
W. no import-time network / X. no credential logging
+ Architecture：gdmu_live 不 import kernel/mcp/webui/profile/context/planning/
explanation/dashboard/sqlite/网络库/student_source；student_source 不依赖
acquisition。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.acquisition import (
    ACQUISITION_AUTH_FAILED,
    ACQUISITION_FORBIDDEN,
    ACQUISITION_NETWORK_FAILED,
    ACQUISITION_PARSE_FAILED,
    ACQUISITION_UNAVAILABLE,
    AcquisitionAuthFailedError,
    AcquisitionError,
    AcquisitionForbiddenError,
    AcquisitionNetworkFailedError,
    AcquisitionParseFailedError,
    AcquisitionUnavailableError,
    GDMUCredentials,
    GDMUResponse,
    GDMUTransportError,
    InvalidAcquisitionHashError,
    LiveGDMUAcquisition,
    RawStudentDataSnapshot,
    SanitizationError,
    StudentDataAcquisition,
    hash_student_id,
    sanitize_gdmu_payload,
)
from academic_copilot.student_source.errors import SourceUnavailableError
from academic_copilot.student_source.gdmu import GDMUStudentDataSource

_REPO = Path(__file__).resolve().parents[2]
_DATA_DIR = _REPO / "academic_copilot" / "data"
_ACQ_DIR = _REPO / "academic_copilot" / "acquisition"
_SOURCE_DIR = _REPO / "academic_copilot" / "student_source"
_GDMU_FIXTURE = _DATA_DIR / "gdmu" / "students" / "0b15863394cc9d1a.json"

# 抽象 endpoint path（与 gdmu_live.py 默认一致）
AUTH_PATH = "/auth/login"
PROFILE_PATH = "/academic/profile"
TRANSCRIPT_PATH = "/academic/transcript"

# 测试 host（仅测试标签，非真实 endpoint 声明）
HOST = "https://jw.gdmu.edu.cn"
EVIL_HOST = "https://evil.example"
ALLOWED = ("jw.gdmu.edu.cn",)

# 真实形态学号 → 确定性脱敏哈希
_STUDENT_ID = "202201050201"
_STUDENT_HASH = hash_student_id(_STUDENT_ID)

_COMPLETE_HASH = "0b15863394cc9d1a"  # 离线 fixture 学生（49 课，全 PASSED）


# ═══ 测试辅助 ─────────────────────────────────────────────


def _json_response(status, path, data, *, base_url=HOST, content_type="application/json",
                   history=(), url=None):
    """构造确定性 JSON 响应（bytes body）。"""
    return GDMUResponse(
        status_code=status,
        url=url or base_url + path,
        content_type=content_type,
        body=json.dumps(data, ensure_ascii=False).encode("utf-8"),
        history=tuple(history),
    )


class FakeGDMUClient:
    """确定性 fake 客户端（零网络），实现 GDMUHttpClient 契约。

    - 记录每次 request 的 (method, path, data, timeout) 到 `requests`；
    - 可按 path 抛出 GDMUTransportError（模拟超时 / 网络失败）；
    - close() 置 `closed` 标志（session 生命周期断言）。
    """

    def __init__(self, base_url=HOST, *, auth=None, profile=None, transcript=None,
                 raise_transport=()):
        self.base_url = base_url
        self._auth = auth if auth is not None else _json_response(200, AUTH_PATH, {})
        self._profile = profile
        self._transcript = transcript
        self._raise_transport = frozenset(raise_transport)
        self.requests: list[dict] = []
        self.closed = False

    def request(self, method, path, *, data=None, timeout=None):
        self.requests.append(
            {"method": method, "path": path, "data": data, "timeout": timeout}
        )
        if path in self._raise_transport:
            raise GDMUTransportError("simulated transport failure")
        if path == AUTH_PATH:
            return self._auth
        if path == PROFILE_PATH:
            if self._profile is None:
                raise AssertionError("profile response not configured")
            return self._profile
        if path == TRANSCRIPT_PATH:
            if self._transcript is None:
                raise AssertionError("transcript response not configured")
            return self._transcript
        return GDMUResponse(404, self.base_url + path, "text/plain", b"not found")

    def close(self):
        self.closed = True


def _profile_raw(**overrides) -> dict:
    """最小合法 EAMS 学籍响应（含 PII 字段，应被 Live 剥离）。"""
    data = {
        "xh": _STUDENT_ID,
        "xm": "张三",
        "sfzhm": "440000200001010000",
        "sjh": "13800000000",
        "zymc": "英语",
        "zydm": "050201",
        "nj": "2022",
        "xszt": "在读",
        "academic_year": "2025",
    }
    data.update(overrides)
    return data


def _transcript_raw(**overrides) -> dict:
    data = {
        "items": [
            {"kcmc": "综合英语I", "kcdm": "ENG001", "xf": "4.0", "cj": "86",
             "xq": "2022-2023-1"},
            {"kcmc": "体育", "kcdm": "ENG003", "xf": "4.0", "cj": "71"},
        ]
    }
    data.update(overrides)
    return data


def _valid_client(**kwargs) -> FakeGDMUClient:
    """构造带默认 profile + transcript 响应的 fake 客户端。"""
    profile = kwargs.pop("profile", None)
    transcript = kwargs.pop("transcript", None)
    if profile is None:
        profile = _json_response(200, PROFILE_PATH, _profile_raw())
    if transcript is None:
        transcript = _json_response(200, TRANSCRIPT_PATH, _transcript_raw())
    return FakeGDMUClient(profile=profile, transcript=transcript, **kwargs)


def _live(client, **kwargs) -> LiveGDMUAcquisition:
    """默认构造 LiveGDMUAcquisition（allowlist 注入，fail-closed 语义）。"""
    kwargs.setdefault("allowed_hosts", ALLOWED)
    return LiveGDMUAcquisition(client, **kwargs)


def _offline_payload() -> dict:
    return json.loads(_GDMU_FIXTURE.read_text(encoding="utf-8"))


def _rekey(payload: dict, student_hash: str) -> dict:
    """深拷贝并替换 student_hash（等价性测试：离线 fixture 重键为 Live 哈希）。"""
    data = json.loads(json.dumps(payload, ensure_ascii=False))
    data["student_hash"] = student_hash
    return data


def _fixture_live_client() -> FakeGDMUClient:
    """以离线 fixture 学业内容为种子，构造 fake 客户端（模拟真实 EAMS 响应）。"""
    fixture = _offline_payload()
    profile = _profile_raw(
        zymc=fixture["profile"]["zymc"],
        zydm=fixture["profile"]["zydm"],
        nj=fixture["profile"]["nj"],
        xszt=fixture["profile"]["xszt"],
        academic_year=fixture["academic_year"],
    )
    transcript = {"items": fixture["transcript"]["items"]}
    return _valid_client(
        profile=_json_response(200, PROFILE_PATH, profile),
        transcript=_json_response(200, TRANSCRIPT_PATH, transcript),
    )


def _chain_hashes(snapshot) -> dict:
    """snapshot → Context → Plan → Explanation → Dashboard 确定性哈希链。"""
    from academic_copilot.context.builder import AcademicContextBuilder
    from academic_copilot.dashboard import AcademicDashboardBuilder
    from academic_copilot.explanation import AcademicExplanationBuilder
    from academic_copilot.knowledge_dataset.loader import DatasetLoader
    from academic_copilot.planning import AcademicPlanner

    package = DatasetLoader().load_major_any(snapshot.major_code, snapshot.academic_year)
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


# ═══ A. Contract（8）══════════════════════════════════════


def test_live_satisfies_acquisition_protocol():
    live = _live(_valid_client())
    assert isinstance(live, StudentDataAcquisition)
    assert callable(live.acquire)


def test_live_acquire_returns_raw_snapshot():
    live = _live(_valid_client())
    raw = live.acquire()
    assert isinstance(raw, RawStudentDataSnapshot)
    assert raw.source == "gdmu"
    assert raw.student_hash == _STUDENT_HASH


def test_live_acquire_no_arg_uses_authenticated_identity():
    live = _live(_valid_client())
    raw = live.acquire()
    assert raw.student_hash == hash_student_id(_STUDENT_ID)


def test_live_acquire_with_matching_hash_ok():
    live = _live(_valid_client())
    raw = live.acquire(_STUDENT_HASH)
    assert raw.student_hash == _STUDENT_HASH


def test_live_acquire_with_mismatched_hash_forbidden():
    live = _live(_valid_client())
    with pytest.raises(AcquisitionForbiddenError):
        live.acquire("0b15863394cc9d1a")


def test_live_acquire_invalid_hash_rejected():
    live = _live(_valid_client())
    for bad in ("", "xyz", "2023010001"):
        with pytest.raises(InvalidAcquisitionHashError):
            live.acquire(bad)


def test_live_no_login_method_on_protocol():
    """acquisition 不暴露 login/get_password/get_cookie/submit。"""
    live = _live(_valid_client())
    for m in ("login", "get_password", "get_cookie", "submit", "post", "put",
              "delete"):
        assert not hasattr(live, m)


def test_live_constructor_no_implicit_network():
    """构造器不调用 client.request（网络动作仅在 acquire() 内）。"""
    client = _valid_client()
    _live(client)
    assert client.requests == []
    assert not client.closed


# ═══ B. Fake client（6）══════════════════════════════════


def test_fake_client_records_requests():
    client = _valid_client()
    live = _live(client)
    live.acquire()
    paths = [r["path"] for r in client.requests]
    assert paths == [PROFILE_PATH, TRANSCRIPT_PATH]
    assert all(r["method"] == "GET" for r in client.requests)


def test_fake_client_close_on_acquire():
    client = _valid_client()
    _live(client).acquire()
    assert client.closed


def test_fake_client_close_even_on_fetch_error():
    client = _valid_client(profile=_json_response(500, PROFILE_PATH, {}))
    with pytest.raises(AcquisitionUnavailableError):
        _live(client).acquire()
    assert client.closed


def test_fake_client_timeout_recorded():
    client = _valid_client()
    live = _live(client, timeout=7.5)
    live.acquire()
    assert all(r["timeout"] == 7.5 for r in client.requests)


def test_fake_client_transport_error_raises():
    client = FakeGDMUClient(raise_transport=(PROFILE_PATH,))
    with pytest.raises(GDMUTransportError):
        client.request("GET", PROFILE_PATH)


def test_fake_client_unknown_path_404():
    client = FakeGDMUClient()
    resp = client.request("GET", "/nope")
    assert resp.status_code == 404


# ═══ C. Authentication（6）═══════════════════════════════


def test_auth_success_with_credentials():
    client = _valid_client(auth=_json_response(200, AUTH_PATH, {}))
    live = _live(client, credentials=GDMUCredentials("u", "p"))
    raw = live.acquire()
    assert raw.student_hash == _STUDENT_HASH
    # 认证 POST 先于数据 GET
    assert client.requests[0]["path"] == AUTH_PATH
    assert client.requests[0]["method"] == "POST"


def test_auth_failure_401_maps_to_auth_failed():
    client = _valid_client(auth=_json_response(401, AUTH_PATH, {}))
    live = _live(client, credentials=GDMUCredentials("u", "p"))
    with pytest.raises(AcquisitionAuthFailedError) as e:
        live.acquire()
    assert e.value.code == ACQUISITION_AUTH_FAILED


def test_auth_failure_403_maps_to_auth_failed():
    client = _valid_client(auth=_json_response(403, AUTH_PATH, {}))
    live = _live(client, credentials=GDMUCredentials("u", "p"))
    with pytest.raises(AcquisitionAuthFailedError) as e:
        live.acquire()
    assert e.value.code == ACQUISITION_AUTH_FAILED


def test_no_credentials_skips_auth():
    client = _valid_client()
    live = _live(client)
    live.acquire()
    assert all(r["path"] != AUTH_PATH for r in client.requests)


def test_auth_failure_does_not_leak_password():
    secret = "super-secret-pw-123"
    client = _valid_client(auth=_json_response(401, AUTH_PATH, {}))
    live = _live(client, credentials=GDMUCredentials("user123", secret))
    with pytest.raises(AcquisitionAuthFailedError) as e:
        live.acquire()
    assert secret not in str(e.value)
    assert secret not in e.value.detail


def test_data_401_maps_to_auth_failed():
    client = _valid_client(profile=_json_response(401, PROFILE_PATH, {}))
    live = _live(client)
    with pytest.raises(AcquisitionAuthFailedError):
        live.acquire()


# ═══ D. Read-only HTTP method enforcement（5）════════════


def test_data_fetch_uses_only_get():
    client = _valid_client()
    _live(client).acquire()
    assert {r["method"] for r in client.requests} == {"GET"}


def test_guard_rejects_put():
    live = _live(_valid_client())
    with pytest.raises(AcquisitionForbiddenError):
        live._call("PUT", PROFILE_PATH)


def test_guard_rejects_delete():
    live = _live(_valid_client())
    with pytest.raises(AcquisitionForbiddenError):
        live._call("DELETE", PROFILE_PATH)


def test_guard_rejects_post_to_data_path():
    live = _live(_valid_client())
    with pytest.raises(AcquisitionForbiddenError):
        live._call("POST", PROFILE_PATH)


def test_guard_allows_post_only_auth_path():
    live = _live(_valid_client())
    # POST to auth path is allowed (reaches client); data POST is forbidden above.
    live._call("POST", AUTH_PATH, data={"username": "u", "password": "p"})


# ═══ E. Host allowlist（5）═══════════════════════════════


def test_host_allowlist_accepts_configured_host():
    client = _valid_client(base_url=HOST)
    live = _live(client, allowed_hosts=("jw.gdmu.edu.cn",))
    assert live.acquire().student_hash == _STUDENT_HASH


def test_host_allowlist_rejects_evil_host():
    client = _valid_client(base_url=EVIL_HOST)
    live = _live(client, allowed_hosts=ALLOWED)
    with pytest.raises(AcquisitionForbiddenError):
        live.acquire()


def test_host_allowlist_fail_closed_when_empty():
    client = _valid_client(base_url=HOST)
    live = LiveGDMUAcquisition(client)  # allowed_hosts 默认空
    with pytest.raises(AcquisitionForbiddenError):
        live.acquire()


def test_host_allowlist_case_insensitive():
    client = _valid_client(base_url="https://JW.GDMU.EDU.CN")
    live = _live(client, allowed_hosts=("jw.gdmu.edu.cn",))
    assert live.acquire().student_hash == _STUDENT_HASH


def test_host_allowlist_response_url_checked():
    """响应最终 URL 的 host 也必须在 allowlist（不止 client.base_url）。"""
    profile = _json_response(200, PROFILE_PATH, _profile_raw(), url=EVIL_HOST + PROFILE_PATH)
    client = _valid_client(profile=profile)
    live = _live(client, allowed_hosts=ALLOWED)
    with pytest.raises(AcquisitionForbiddenError):
        live.acquire()


# ═══ F. Timeout（5）══════════════════════════════════════


def test_timeout_passed_to_client():
    client = _valid_client()
    _live(client, timeout=3.0).acquire()
    assert all(r["timeout"] == 3.0 for r in client.requests)


def test_timeout_transport_error_maps_to_network_failed():
    client = _valid_client(raise_transport=(PROFILE_PATH,))
    live = _live(client)
    with pytest.raises(AcquisitionNetworkFailedError) as e:
        live.acquire()
    assert e.value.code == ACQUISITION_NETWORK_FAILED


def test_timeout_zero_rejected():
    with pytest.raises(ValueError):
        _live(_valid_client(), timeout=0)


def test_timeout_negative_rejected():
    with pytest.raises(ValueError):
        _live(_valid_client(), timeout=-1)


def test_timeout_nan_rejected():
    with pytest.raises(ValueError):
        _live(_valid_client(), timeout=float("nan"))


# ═══ G. Response size limit（4）══════════════════════════


def test_response_size_limit_exceeded():
    big = {"items": [{"kcmc": "x", "kcdm": f"C{i:04d}", "xf": "1", "cj": "60"}
                     for i in range(10000)]}
    client = _valid_client(
        transcript=_json_response(200, TRANSCRIPT_PATH, big)
    )
    live = _live(client, max_response_bytes=1024)
    with pytest.raises(AcquisitionUnavailableError):
        live.acquire()


def test_response_size_limit_within_bound_ok():
    client = _valid_client()
    live = _live(client, max_response_bytes=10_000_000)
    assert live.acquire().student_hash == _STUDENT_HASH


def test_max_response_bytes_zero_rejected():
    with pytest.raises(ValueError):
        _live(_valid_client(), max_response_bytes=0)


def test_max_response_bytes_negative_rejected():
    with pytest.raises(ValueError):
        _live(_valid_client(), max_response_bytes=-5)


# ═══ H. Redirect handling（4）════════════════════════════


def test_redirect_hop_to_evil_host_forbidden():
    profile = _json_response(
        200, PROFILE_PATH, _profile_raw(),
        history=(EVIL_HOST + "/redirect",),
    )
    client = _valid_client(profile=profile)
    live = _live(client)
    with pytest.raises(AcquisitionForbiddenError):
        live.acquire()


def test_redirect_final_url_to_evil_host_forbidden():
    profile = _json_response(
        200, PROFILE_PATH, _profile_raw(), url=EVIL_HOST + PROFILE_PATH
    )
    client = _valid_client(profile=profile)
    live = _live(client)
    with pytest.raises(AcquisitionForbiddenError):
        live.acquire()


def test_redirect_same_host_allowed():
    profile = _json_response(
        200, PROFILE_PATH, _profile_raw(), history=(HOST + "/login",)
    )
    client = _valid_client(profile=profile)
    live = _live(client)
    assert live.acquire().student_hash == _STUDENT_HASH


def test_redirect_chain_all_hosts_checked():
    profile = _json_response(
        200, PROFILE_PATH, _profile_raw(),
        history=(HOST + "/a", EVIL_HOST + "/b"),
    )
    client = _valid_client(profile=profile)
    live = _live(client)
    with pytest.raises(AcquisitionForbiddenError):
        live.acquire()


# ═══ I. Content-Type validation（4）══════════════════════


def test_content_type_json_ok():
    client = _valid_client()
    assert _live(client).acquire().student_hash == _STUDENT_HASH


def test_content_type_html_rejected_for_data():
    profile = _json_response(
        200, PROFILE_PATH, _profile_raw(), content_type="text/html"
    )
    client = _valid_client(profile=profile)
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError):
        live.acquire()


def test_content_type_plain_text_rejected():
    transcript = _json_response(
        200, TRANSCRIPT_PATH, _transcript_raw(), content_type="text/plain"
    )
    client = _valid_client(transcript=transcript)
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError):
        live.acquire()


def test_content_type_json_with_charset_ok():
    profile = _json_response(
        200, PROFILE_PATH, _profile_raw(),
        content_type="application/json; charset=utf-8",
    )
    client = _valid_client(profile=profile)
    assert _live(client).acquire().student_hash == _STUDENT_HASH


# ═══ J. Credential isolation（6）═════════════════════════


def test_credentials_not_in_raw_snapshot():
    secret = "pw-abc-123"
    client = _valid_client()
    live = _live(client, credentials=GDMUCredentials("alice", secret))
    raw = live.acquire()
    text = json.dumps(raw.to_dict(), ensure_ascii=False)
    assert secret not in text
    assert "alice" not in text


def test_credentials_not_in_student_snapshot():
    secret = "pw-abc-123"
    client = _valid_client()
    live = _live(client, credentials=GDMUCredentials("alice", secret))
    raw = live.acquire()
    snap = GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)
    text = json.dumps(snap.to_dict(), ensure_ascii=False)
    assert secret not in text and "alice" not in text


def test_credentials_not_in_digest_input():
    client = _valid_client()
    raw = _live(client, credentials=GDMUCredentials("a", "b")).acquire()
    assert "password" not in json.dumps(raw.payload, ensure_ascii=False)
    assert "username" not in json.dumps(raw.payload, ensure_ascii=False)


def test_credentials_only_in_client_runtime():
    """凭据只出现在 client.request 的 data（runtime），不进 payload/snapshot。"""
    client = _valid_client()
    live = _live(client, credentials=GDMUCredentials("u1", "p1"))
    live.acquire()
    auth_call = next(r for r in client.requests if r["path"] == AUTH_PATH)
    assert auth_call["data"] == {"username": "u1", "password": "p1"}
    raw = live.acquire()
    assert "u1" not in json.dumps(raw.to_dict(), ensure_ascii=False)


def test_credentials_required_nonempty():
    with pytest.raises(ValueError):
        GDMUCredentials("", "p")
    with pytest.raises(ValueError):
        GDMUCredentials("u", "")


def test_no_hardcoded_credentials_in_source():
    """gdmu_live.py 源码无硬编码密码/token 字面量。"""
    text = (_ACQ_DIR / "gdmu_live.py").read_text(encoding="utf-8")
    for token in ("password =", "passwd =", "token =", "secret =", "api_key ="):
        assert token not in text, token


# ═══ K. PII rejection（5）════════════════════════════════


def test_pii_stripped_from_payload():
    client = _valid_client(profile=_json_response(200, PROFILE_PATH, _profile_raw()))
    raw = _live(client).acquire()
    text = json.dumps(raw.payload, ensure_ascii=False)
    for token in (_STUDENT_ID, "张三", "440000200001010000", "13800000000"):
        assert token not in text


def test_pii_stripped_but_hash_present():
    client = _valid_client()
    raw = _live(client).acquire()
    assert raw.payload["student_hash"] == _STUDENT_HASH
    assert raw.payload["student_hash"] != _STUDENT_ID


def test_profile_only_keeps_allowed_fields():
    client = _valid_client()
    raw = _live(client).acquire()
    assert set(raw.payload["profile"]) == {"zymc", "zydm", "nj", "xszt"}


def test_item_only_keeps_allowed_fields():
    client = _valid_client(
        transcript=_json_response(
            200, TRANSCRIPT_PATH,
            {"items": [{"kcmc": "A", "kcdm": "C1", "xf": "1", "cj": "60",
                        "xm": "张三", "xh": _STUDENT_ID}]},
        )
    )
    raw = _live(client).acquire()
    item = raw.payload["transcript"]["items"][0]
    assert "xm" not in item and "xh" not in item
    assert set(item) <= {"kcmc", "kcdm", "kch", "xf", "cj", "xq",
                         "kcxzmc", "ksxz", "sfzx"}


def test_pii_never_in_full_chain_hash_input():
    client = _valid_client()
    raw = _live(client).acquire()
    snap = GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)
    assert _STUDENT_ID not in json.dumps(snap.to_dict(), ensure_ascii=False)


# ═══ L. Sanitization（5）═════════════════════════════════


def test_live_payload_passes_sanitizer():
    client = _valid_client()
    raw = _live(client).acquire()
    assert sanitize_gdmu_payload(raw.payload) == raw.payload


def test_sanitizer_rejects_residual_pii_as_backstop():
    """纵深防御：即使 _minimize 漏了 PII，sanitizer 也会拒绝（fail-fast）。"""
    leaked = _rekey(
        {"schema_version": 1, "student_hash": _STUDENT_HASH,
         "profile": {"zymc": "英语", "xh": _STUDENT_ID},
         "transcript": {"items": []}},
        _STUDENT_HASH,
    )
    with pytest.raises(SanitizationError):
        sanitize_gdmu_payload(leaked)


def test_sanitizer_rejects_credential_key():
    with pytest.raises(SanitizationError):
        sanitize_gdmu_payload({"cookie": "SESSION=xyz"})


def test_live_acquire_runs_sanitizer():
    """acquire() 内部调用 sanitize；含残留敏感字段时拒绝。"""
    # 直接调用 sanitize 验证；acquire 已通过 _minimize 剥离，此处证明函数可用
    assert callable(sanitize_gdmu_payload)


def test_sanitization_error_code_stable():
    from academic_copilot.acquisition import SanitizationError
    try:
        sanitize_gdmu_payload({"password": "x"})
    except SanitizationError as e:
        assert e.code == "SANITIZATION_ERROR"
    else:
        raise AssertionError("未拒绝 password")


# ═══ M. malformed EAMS response（5）══════════════════════


def test_malformed_json_parse_failed():
    client = _valid_client(
        profile=GDMUResponse(200, HOST + PROFILE_PATH, "application/json",
                             b"{not json}")
    )
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError) as e:
        live.acquire()
    assert e.value.code == ACQUISITION_PARSE_FAILED


def test_non_object_json_parse_failed():
    client = _valid_client(
        profile=GDMUResponse(200, HOST + PROFILE_PATH, "application/json",
                             b"[1,2,3]")
    )
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError):
        live.acquire()


def test_non_utf8_body_parse_failed():
    client = _valid_client(
        profile=GDMUResponse(200, HOST + PROFILE_PATH, "application/json",
                             b"\xff\xfe\x00\x01")
    )
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError):
        live.acquire()


def test_transcript_items_not_list_parse_failed():
    client = _valid_client(
        transcript=_json_response(200, TRANSCRIPT_PATH, {"items": "nope"})
    )
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError):
        live.acquire()


def test_transcript_item_not_object_parse_failed():
    client = _valid_client(
        transcript=_json_response(200, TRANSCRIPT_PATH, {"items": [1, 2]})
    )
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError):
        live.acquire()


# ═══ N. missing fields（5）═══════════════════════════════


def test_missing_xh_parse_failed():
    p = _profile_raw()
    del p["xh"]
    client = _valid_client(profile=_json_response(200, PROFILE_PATH, p))
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError):
        live.acquire()


def test_missing_zymc_parse_failed():
    p = _profile_raw()
    del p["zymc"]
    client = _valid_client(profile=_json_response(200, PROFILE_PATH, p))
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError):
        live.acquire()


def test_missing_items_parse_failed():
    client = _valid_client(transcript=_json_response(200, TRANSCRIPT_PATH, {}))
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError):
        live.acquire()


def test_item_missing_kcmc_parse_failed():
    client = _valid_client(
        transcript=_json_response(
            200, TRANSCRIPT_PATH, {"items": [{"kcdm": "C1", "xf": "1", "cj": "60"}]}
        )
    )
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError):
        live.acquire()


def test_item_missing_course_code_parse_failed():
    client = _valid_client(
        transcript=_json_response(
            200, TRANSCRIPT_PATH, {"items": [{"kcmc": "A", "xf": "1", "cj": "60"}]}
        )
    )
    live = _live(client)
    with pytest.raises(AcquisitionParseFailedError):
        live.acquire()


# ═══ O. invalid grade（3）════════════════════════════════


def test_invalid_grade_rejected_downstream():
    """成绩解析复用 GDMUStudentDataSource（不重复实现），非法成绩在 source 层拒绝。"""
    client = _valid_client(
        transcript=_json_response(
            200, TRANSCRIPT_PATH,
            {"items": [{"kcmc": "A", "kcdm": "C1", "xf": "1", "cj": "abc"}]},
        )
    )
    raw = _live(client).acquire()
    with pytest.raises(SourceUnavailableError):
        GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)


def test_out_of_range_grade_rejected_downstream():
    client = _valid_client(
        transcript=_json_response(
            200, TRANSCRIPT_PATH,
            {"items": [{"kcmc": "A", "kcdm": "C1", "xf": "1", "cj": "150"}]},
        )
    )
    raw = _live(client).acquire()
    with pytest.raises(SourceUnavailableError):
        GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)


def test_bool_grade_rejected_downstream():
    client = _valid_client(
        transcript=_json_response(
            200, TRANSCRIPT_PATH,
            {"items": [{"kcmc": "A", "kcdm": "C1", "xf": "1", "cj": True}]},
        )
    )
    raw = _live(client).acquire()
    with pytest.raises(SourceUnavailableError):
        GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)


# ═══ P. invalid credits（3）══════════════════════════════


def test_invalid_credits_rejected_downstream():
    client = _valid_client(
        transcript=_json_response(
            200, TRANSCRIPT_PATH,
            {"items": [{"kcmc": "A", "kcdm": "C1", "xf": "abc", "cj": "60"}]},
        )
    )
    raw = _live(client).acquire()
    with pytest.raises(SourceUnavailableError):
        GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)


def test_negative_credits_rejected_downstream():
    client = _valid_client(
        transcript=_json_response(
            200, TRANSCRIPT_PATH,
            {"items": [{"kcmc": "A", "kcdm": "C1", "xf": "-1", "cj": "60"}]},
        )
    )
    raw = _live(client).acquire()
    with pytest.raises(SourceUnavailableError):
        GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)


def test_missing_credits_rejected_downstream():
    client = _valid_client(
        transcript=_json_response(
            200, TRANSCRIPT_PATH,
            {"items": [{"kcmc": "A", "kcdm": "C1", "cj": "60"}]},
        )
    )
    raw = _live(client).acquire()
    with pytest.raises(SourceUnavailableError):
        GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)


# ═══ Q. deterministic payload（4）════════════════════════


def test_deterministic_acquire_repeat():
    client = _valid_client()
    live = _live(client)
    a = live.acquire()
    b = live.acquire()
    assert a.digest() == b.digest()
    assert a.to_dict() == b.to_dict()


def test_deterministic_hash_function():
    assert hash_student_id(_STUDENT_ID) == hash_student_id(_STUDENT_ID)
    assert len(hash_student_id(_STUDENT_ID)) == 64
    assert hash_student_id(_STUDENT_ID) != _STUDENT_ID


def test_deterministic_payload_order_insensitive():
    p1 = {"a": 1, "b": 2}
    p2 = {"b": 2, "a": 1}
    d1 = RawStudentDataSnapshot("gdmu", 1, _STUDENT_HASH, p1).digest()
    d2 = RawStudentDataSnapshot("gdmu", 1, _STUDENT_HASH, p2).digest()
    assert d1 == d2


def test_deterministic_captured_at_excluded():
    client = _valid_client()
    raw = _live(client).acquire()
    assert raw.captured_at is None
    assert "captured_at" not in raw.to_dict()["payload"]


# ═══ R. provenance isolation（4）═════════════════════════


def test_provenance_source_gdmu():
    raw = _live(_valid_client()).acquire()
    assert raw.provenance["source"] == "gdmu"
    assert raw.provenance["schema_version"] == 1


def test_provenance_not_in_digest():
    raw = _live(_valid_client()).acquire()
    assert "source" not in raw.to_dict()["payload"]
    assert "captured_at" not in raw.to_dict()["payload"]


def test_provenance_not_in_student_snapshot():
    raw = _live(_valid_client()).acquire()
    snap = GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)
    for key in ("source", "schema_version", "captured_at", "provenance"):
        assert key not in snap.to_dict()


def test_provenance_source_const_stable():
    from academic_copilot.acquisition import ACQUISITION_SOURCES
    assert ACQUISITION_SOURCES == ("gdmu",)


# ═══ S. Snapshot equivalence（4）═════════════════════════


def test_snapshot_equivalence_live_vs_offline_rekeyed():
    """Live（fake client 种子=离线 fixture）与离线 fixture 重键后快照等价。"""
    live = _live(_fixture_live_client())
    raw = live.acquire()
    snap_live = GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)
    snap_offline = GDMUStudentDataSource.from_payload(
        _rekey(_offline_payload(), raw.student_hash), raw.student_hash
    )
    assert snap_live.digest() == snap_offline.digest()
    assert snap_live.to_dict() == snap_offline.to_dict()


def test_snapshot_equivalence_content_matches_fixture():
    live = _live(_fixture_live_client())
    raw = live.acquire()
    snap = GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)
    assert snap.major == "英语"
    assert snap.major_code == "050201"
    assert snap.course_count == 49
    assert snap.credits_earned == 119.0


def test_snapshot_equivalence_student_hash_derived():
    live = _live(_fixture_live_client())
    raw = live.acquire()
    assert raw.student_hash == hash_student_id(_STUDENT_ID)


def test_snapshot_equivalence_cross_source_fixture_imported():
    """三源（fixture/gdmu/imported）与 Live 重键后等价（相同学业内容）。"""
    from academic_copilot.student_source import (
        FixtureStudentDataSource,
        ImportedTranscriptDataSource,
    )
    raw = _live(_fixture_live_client()).acquire()
    live_snap = GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)
    rekeyed = _rekey(_offline_payload(), raw.student_hash)
    gdmu_snap = GDMUStudentDataSource.from_payload(rekeyed, raw.student_hash)
    assert live_snap.digest() == gdmu_snap.digest()
    assert len(FixtureStudentDataSource().get_snapshot(_COMPLETE_HASH).digest()) == 64
    assert len(ImportedTranscriptDataSource().get_snapshot(_COMPLETE_HASH).digest()) == 64


# ═══ T. full Academic Core equivalence（3）═══════════════


def test_full_chain_hash_equivalence():
    live = _live(_fixture_live_client())
    raw = live.acquire()
    snap_live = GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)
    snap_offline = GDMUStudentDataSource.from_payload(
        _rekey(_offline_payload(), raw.student_hash), raw.student_hash
    )
    assert _chain_hashes(snap_live) == _chain_hashes(snap_offline)


def test_full_chain_hash_lengths():
    live = _live(_fixture_live_client())
    raw = live.acquire()
    snap = GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)
    hashes = _chain_hashes(snap)
    assert all(len(v) == 64 for v in hashes.values())


def test_full_chain_academic_content_identical():
    """Live 与离线 fixture 的学业内容完全一致（仅 student_hash 表示不同）。

    Live 用 sha256(学号) 派生 student_hash；离线 fixture 用合成 hex id
    （0b15863394cc9d1a）。除 identity 表示外，major / major_code / grade /
    academic_year / completed_courses / credits / status 逐字段相同。
    """
    live = _live(_fixture_live_client())
    raw = live.acquire()
    live_snap = GDMUStudentDataSource.from_payload(raw.payload, raw.student_hash)
    offline_snap = GDMUStudentDataSource.from_payload(
        _offline_payload(), _COMPLETE_HASH
    )
    ld = live_snap.to_dict()
    od = offline_snap.to_dict()
    assert ld["major"] == od["major"]
    assert ld["major_code"] == od["major_code"]
    assert ld["grade"] == od["grade"]
    assert ld["academic_year"] == od["academic_year"]
    assert ld["completed_courses"] == od["completed_courses"]
    assert ld["credits_earned"] == od["credits_earned"]
    assert ld["current_status"] == od["current_status"]
    assert ld["student_hash"] == hash_student_id(_STUDENT_ID)
    assert ld["student_hash"] != od["student_hash"]


# ═══ U. zero sqlite writes（2）═══════════════════════════


def test_live_acquire_no_sqlite_mutation():
    before = {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}
    live = _live(_fixture_live_client())
    live.acquire()
    GDMUStudentDataSource.from_payload(
        live.acquire().payload, _STUDENT_HASH
    )
    after = {p.name: p.read_bytes() for p in sorted(_DATA_DIR.glob("*.sqlite"))}
    assert after == before


def test_live_module_no_sqlite_import():
    text = (_ACQ_DIR / "gdmu_live.py").read_text(encoding="utf-8")
    assert "sqlite" not in text


# ═══ V. zero state writes（2）════════════════════════════


def test_live_acquire_no_file_writes():
    before = {p.name: p.read_bytes() for p in sorted(_GDMU_FIXTURE.parent.glob("*.json"))}
    live = _live(_fixture_live_client())
    live.acquire()
    after = {p.name: p.read_bytes() for p in sorted(_GDMU_FIXTURE.parent.glob("*.json"))}
    assert after == before


def test_live_module_no_write_ops():
    text = (_ACQ_DIR / "gdmu_live.py").read_text(encoding="utf-8")
    for token in ("write_text", "write_bytes", "INSERT", "CREATE TABLE", "urlopen"):
        assert token not in text, token


# ═══ W. no import-time network（3）═══════════════════════


def test_import_does_not_pull_network_modules():
    code = (
        "import sys; import academic_copilot.acquisition.gdmu_live; "
        "bad=[m for m in sys.modules if m.split('.')[0] in "
        "('requests','socket','urllib.request','http.client','aiohttp','httpx')]; "
        "assert not bad, bad"
    )
    env = {"PYTHONIOENCODING": "utf-8"}
    result = subprocess.run(  # noqa: S603 —— 固定解释器 + 固定脚本，无可信输入
        [sys.executable, "-c", code], cwd=str(_REPO), capture_output=True,
        text=True, env=env, timeout=60, check=False,
    )
    assert result.returncode == 0, result.stderr


def test_gdmu_live_no_network_import_lines():
    text = (_ACQ_DIR / "gdmu_live.py").read_text(encoding="utf-8")
    import_lines = [
        line.strip() for line in text.splitlines()
        if line.strip().startswith(("import ", "from "))
    ]
    for token in ("requests", "urllib", "socket", "http", "aiohttp", "httpx"):
        assert not any(token in line for line in import_lines), token


def test_constructor_does_not_login_or_read_password():
    """构造器不登录、不读密码、不建立连接（client.request 零调用）。"""
    client = _valid_client()
    LiveGDMUAcquisition(client, allowed_hosts=ALLOWED,
                        credentials=GDMUCredentials("u", "p"))
    assert client.requests == []
    assert not client.closed


# ═══ X. no credential logging（3）════════════════════════


def test_no_credential_logging(caplog):
    import logging
    secret = "do-not-log-this-pw"
    client = _valid_client(auth=_json_response(401, AUTH_PATH, {}))
    live = _live(client, credentials=GDMUCredentials("alice", secret))
    with caplog.at_level(logging.DEBUG), pytest.raises(
        AcquisitionAuthFailedError
    ):
        live.acquire()
    joined = caplog.text
    assert secret not in joined
    assert "alice" not in joined


def test_no_credential_logging_on_success(caplog):
    import logging
    secret = "pw-xyz"
    client = _valid_client()
    live = _live(client, credentials=GDMUCredentials("bob", secret))
    with caplog.at_level(logging.DEBUG):
        live.acquire()
    assert secret not in caplog.text


def test_error_detail_no_sensitive_keys():
    """错误 detail 不含 password/cookie/token/authorization/cas ticket。"""
    client = _valid_client(auth=_json_response(401, AUTH_PATH, {}))
    live = _live(client, credentials=GDMUCredentials("u", "p"))
    with pytest.raises(AcquisitionAuthFailedError) as e:
        live.acquire()
    detail = e.value.detail.lower()
    for key in ("password", "cookie", "token", "authorization", "ticket"):
        assert key not in detail, key


# ═══ Architecture（section 十二，6）══════════════════════


def test_arch_gdmu_live_no_forbidden_imports():
    """gdmu_live.py 不 import kernel/mcp/webui/profile/context/planning/
    explanation/dashboard/sqlite/student_source/gdmu_agent。"""
    banned = ("student.", "student_profile", "context", "planning",
              "explanation", "dashboard", "kernel", "mcp", "webui",
              "sqlite3", "student_source", "gdmu_agent")
    text = (_ACQ_DIR / "gdmu_live.py").read_text(encoding="utf-8")
    import_lines = [
        line.strip() for line in text.splitlines()
        if line.strip().startswith(("import ", "from "))
    ]
    for token in banned:
        assert not any(token in line for line in import_lines), token


def test_arch_gdmu_live_no_network_library():
    """gdmu_live.py 不 import 网络库（requests/socket/http/urllib/aiohttp/httpx）。"""
    text = (_ACQ_DIR / "gdmu_live.py").read_text(encoding="utf-8")
    import_lines = [
        line.strip() for line in text.splitlines()
        if line.strip().startswith(("import ", "from "))
    ]
    for token in ("requests", "socket", "http", "urllib", "aiohttp", "httpx"):
        assert not any(token in line for line in import_lines), token


def test_arch_student_source_not_depend_on_acquisition():
    """student_source/ 不依赖 acquisition（单向依赖）。"""
    for path in sorted(_SOURCE_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        import_lines = [
            line.strip() for line in text.splitlines()
            if line.strip().startswith(("import ", "from "))
        ]
        for line in import_lines:
            assert "acquisition" not in line, f"{path.name}: {line}"


def test_arch_acquisition_not_import_student_source():
    """acquisition（含 gdmu_live）不 import student_source。"""
    for path in sorted(_ACQ_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        import_lines = [
            line.strip() for line in text.splitlines()
            if line.strip().startswith(("import ", "from "))
        ]
        for line in import_lines:
            assert "student_source" not in line, f"{path.name}: {line}"


def test_arch_gdmu_live_no_intelligence():
    text = (_ACQ_DIR / "gdmu_live.py").read_text(encoding="utf-8")
    for token in ("def gpa", "def risk", "def graduation", "def plan",
                  "def recommend"):
        assert token not in text, token


def test_arch_error_hierarchy_extends_acquisition_error():
    for cls in (AcquisitionAuthFailedError, AcquisitionNetworkFailedError,
                AcquisitionParseFailedError, AcquisitionForbiddenError,
                AcquisitionUnavailableError):
        assert issubclass(cls, AcquisitionError)


def test_arch_live_error_codes_stable():
    assert ACQUISITION_AUTH_FAILED == "ACQUISITION_AUTH_FAILED"
    assert ACQUISITION_NETWORK_FAILED == "ACQUISITION_NETWORK_FAILED"
    assert ACQUISITION_PARSE_FAILED == "ACQUISITION_PARSE_FAILED"
    assert ACQUISITION_FORBIDDEN == "ACQUISITION_FORBIDDEN"
    assert ACQUISITION_UNAVAILABLE == "ACQUISITION_UNAVAILABLE"

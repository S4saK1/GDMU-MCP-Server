"""LiveGDMUAcquisition —— 只读 GDMU/EAMS 实时数据获取（Commit 36）。

Acquisition ≠ Source ≠ Intelligence 单向依赖链条的「唯一允许接触真实
GDMU 网络」的边界：

    External GDMU/EAMS（CAS / HTTP，未来真实接入）
        ↓ 注入的 client（GDMUHttpClient Protocol）
    LiveGDMUAcquisition（认证 + 只读抓取 + 请求安全 + PII 剥离 + 哈希）
        ↓
    RawStudentDataSnapshot（sanitized raw + provenance）
        ↓ sanitize_gdmu_payload()（最后一道防线）
        ↓ GDMUStudentDataSource.from_payload()
    StudentDataSnapshot → Academic Core

第一原则：**READ-ONLY**。

允许：CAS 登录、建立只读 session、获取当前用户自己的教务数据、GET 请求、
认证用途的登录 POST、Cookie/session 管理、EAMS 数据解析、数据脱敏、
数据标准化。

禁止：自动选课 / 抢课 / 退选 / 改成绩 / 改资料 / 改密码 / 提交教务表单 /
任何课程注册写操作 / 高频轮询 / 后台持续运行 / Agent 自主调用。
任何非认证用途的 POST/PUT/PATCH/DELETE 默认拒绝。

依赖注入（section 六）：本模块**不 import 任何网络库**（requests / urllib /
socket / http / aiohttp / httpx）。网络客户端由构造器显式注入：

    FakeGDMUClient（测试，零网络）  ─┐
    RealClient（未来，真实 HTTP）     ─┤
                                      └→ LiveGDMUAcquisition(client=...) → Raw

这样测试可完全使用 Fake client 覆盖绝大多数用例，无需真实登录 / 真实网络。

请求安全（section 八）集中在 LiveGDMUAcquisition：timeout、最大响应大小、
允许的 HTTP method、host allowlist、redirect policy、content-type 校验。
**禁止任意 URL**：client 只暴露固定 `base_url` + 相对 endpoint path，
LiveGDMUAcquisition 校验 base_url 与最终/中间 URL 的 host 都在 allowlist 内
（`allowed_hosts` 默认空 = fail-closed，由调用方注入，不内置真实 host）。

真实 endpoint 契约未验证（section 十六）：本模块使用抽象 endpoint path 常量，
**不内置任何真实 GDMU host / path / 参数 / 加密算法 / API response schema**。
真实 CAS 行为无法从当前仓库可靠确认，因此本 Commit 停止在 Fake Client +
adapter 层，不猜测 endpoint。

学号脱敏：`_hash_student_id()` 用 `sha256(学号)` 派生确定性 hex 哈希（与
ADE `student.profile.hash_student_id` 同口径，不 import ADE），明文学号 /
姓名 / 证件 / 手机等 PII 在 minimalization 阶段剥离，绝不进入 payload。

session 生命周期（section 十）：create → authenticate → fetch → close，
短生命周期、内存存在、acquire 完成后释放；无 daemon / scheduler / 后台刷新 /
持久 cookie store。

凭据边界（section 五）：凭据只能存在于 Acquisition runtime（构造器注入的
`credentials`），绝不硬编码、绝不进入 RawStudentDataSnapshot /
StudentDataSnapshot / dashboard / Academic hash；日志 / 错误 detail 不含
password / cookie / token / session / Authorization / CAS ticket 等敏感值。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from academic_copilot.acquisition.errors import (
    AcquisitionAuthFailedError,
    AcquisitionForbiddenError,
    AcquisitionNetworkFailedError,
    AcquisitionParseFailedError,
    AcquisitionUnavailableError,
    InvalidAcquisitionHashError,
)
from academic_copilot.acquisition.model import (
    SCHEMA_VERSION,
    RawStudentDataSnapshot,
)
from academic_copilot.acquisition.sanitizer import sanitize_gdmu_payload

__all__ = [
    "GDMUCredentials",
    "GDMUHttpClient",
    "GDMUResponse",
    "GDMUTransportError",
    "LiveGDMUAcquisition",
    "hash_student_id",
]

# 本 acquisition 的数据源名（provenance，与 OfflineGDMUAcquisition 一致）
_SOURCE_NAME = "gdmu"

# student_hash 形态：确定性 hex（16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

# host 提取：https?://host[:port]（忽略 query / fragment / path）
_HOST_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://([^/:?#]+)")

# 允许的 HTTP method（只读 + 认证 POST）
_ALLOWED_METHODS = frozenset({"GET", "POST"})

# 抽象 endpoint path 契约（真实 EAMS endpoint 未验证，不猜测）
_DEFAULT_AUTH_PATH = "/auth/login"
_DEFAULT_PROFILE_PATH = "/academic/profile"
_DEFAULT_TRANSCRIPT_PATH = "/academic/transcript"

# 最小化学籍字段白名单（EAMS 学籍 → schema v1 profile）
_PROFILE_FIELDS = ("zymc", "zydm", "nj", "xszt")

# 最小化课程字段白名单（EAMS 成绩 item → schema v1 item；
# 与 GDMUStudentDataSource._ALLOWED_ITEM_KEYS 完全一致）
_ITEM_FIELDS = (
    "kcmc",
    "kcdm",
    "kch",
    "xf",
    "cj",
    "xq",
    "kcxzmc",
    "ksxz",
    "sfzx",
)


def hash_student_id(student_id: str) -> str:
    """明文学号 → 确定性脱敏哈希（sha256，64 hex，PII-free）。

    与 ADE `student.profile.hash_student_id` 同口径
    （`hashlib.sha256(student_id.encode("utf-8")).hexdigest()`），
    但不 import ADE（acquisition 层红线）。明文学号绝不出现在结果中。
    """
    return hashlib.sha256(student_id.encode("utf-8")).hexdigest()


def _extract_host(url: Any) -> str:
    """URL 字符串 → 小写 host（含 port，去尾随点）；非法 → ACQUISITION_FORBIDDEN。

    只取 host 部分（截断于 path / query / fragment），因此绝不把 query 中
    可能携带的 ticket / token 等敏感值带入错误信息或校验结果。
    """
    if not isinstance(url, str):
        raise AcquisitionForbiddenError("非法 URL（非字符串）")
    m = _HOST_RE.match(url.strip())
    if not m:
        raise AcquisitionForbiddenError("非法 URL（无法提取 host）")
    return m.group(1).lower().rstrip(".")


@dataclass(frozen=True)
class GDMUCredentials:
    """CAS 登录凭据（仅存在于 Acquisition runtime，绝不落盘 / 进 payload）。"""

    username: str
    password: str

    def __post_init__(self):
        if not isinstance(self.username, str) or not self.username:
            raise ValueError("username 必须为非空字符串")
        if not isinstance(self.password, str) or not self.password:
            raise ValueError("password 必须为非空字符串")


class GDMUTransportError(Exception):
    """客户端传输层异常（超时 / 连接失败 / DNS）。

    由注入的 client 在 `request()` 内抛出；LiveGDMUAcquisition 将其
    映射为 ACQUISITION_NETWORK_FAILED（确定性，不吞异常）。
    """


@dataclass(frozen=True)
class GDMUResponse:
    """注入 client 返回的只读 HTTP 响应（transport-agnostic）。

    Attributes:
        status_code: HTTP 状态码。
        url: 最终 URL（重定向后）。
        content_type: Content-Type 头（如 "application/json"）。
        body: 原始响应体（bytes）。
        history: 重定向跳转链（中间 URL 元组，无重定向时为空）。
    """

    status_code: int
    url: str
    content_type: str
    body: bytes
    history: tuple = ()

    def __post_init__(self):
        if not isinstance(self.status_code, int) or isinstance(
            self.status_code, bool
        ):
            raise TypeError("status_code 必须为 int")
        if not isinstance(self.url, str):
            raise TypeError("url 必须为字符串")
        if not isinstance(self.content_type, str):
            raise TypeError("content_type 必须为字符串")
        if not isinstance(self.body, bytes):
            raise TypeError("body 必须为 bytes")
        object.__setattr__(self, "history", tuple(self.history))

    @property
    def text(self) -> str:
        """body → UTF-8 文本（替换解码，仅用于解析失败兜底展示）。"""
        return self.body.decode("utf-8", "replace")


@runtime_checkable
class GDMUHttpClient(Protocol):
    """只读 GDMU HTTP 客户端契约（注入对象，transport 无关）。

    - `base_url`：固定 host（LiveGDMUAcquisition 校验其 host 在 allowlist）；
    - `request(method, path, *, data, timeout)`：单次请求；transport 失败
      抛 `GDMUTransportError`（不抛 HTTP 错误——HTTP 错误以 status_code 返回）；
    - `close()`：释放 session（best-effort，短生命周期）。
    """

    base_url: str

    def request(
        self,
        method: str,
        path: str,
        *,
        data: dict | None = None,
        timeout: float | None = None,
    ) -> GDMUResponse: ...

    def close(self) -> None: ...


class LiveGDMUAcquisition:
    """只读 GDMU/EAMS 实时数据获取（认证 + 抓取 + 脱敏 + 标准化 → Raw）。

    通过注入的 `client`（GDMUHttpClient）接触网络；本类本身不 import 任何
    网络库。构造器**不建立连接、不登录、不读密码**——所有网络动作发生在
    `acquire()` 调用时。

    Args:
        client: 注入的只读 HTTP 客户端（transport 无关）。
        allowed_hosts: host allowlist（小写 host，可含 port）。默认空 =
            fail-closed，任何 host 都被拒绝；由调用方注入真实 allowlist。
        timeout: 单次请求超时（秒，正有限数）。
        max_response_bytes: 单响应最大字节数。
        credentials: 可选 CAS 凭据；为 None 时跳过认证（假定 client 已认证）。
        profile_path / transcript_path / auth_path: 抽象 endpoint path。
    """

    def __init__(
        self,
        client: GDMUHttpClient,
        *,
        allowed_hosts: tuple[str, ...] = (),
        timeout: float = 10.0,
        max_response_bytes: int = 1_000_000,
        credentials: GDMUCredentials | None = None,
        profile_path: str = _DEFAULT_PROFILE_PATH,
        transcript_path: str = _DEFAULT_TRANSCRIPT_PATH,
        auth_path: str = _DEFAULT_AUTH_PATH,
    ) -> None:
        self._client = client
        self._allowed_hosts = frozenset(
            h.lower().rstrip(".") for h in allowed_hosts
        )
        self._timeout = _validate_timeout(timeout)
        self._max_response_bytes = _validate_max_bytes(max_response_bytes)
        self._credentials = credentials
        self._profile_path = profile_path
        self._transcript_path = transcript_path
        self._auth_path = auth_path

    # ── 只读获取 ─────────────────────────────────────────

    def acquire(
        self, student_hash: str | None = None
    ) -> RawStudentDataSnapshot:
        """认证 + 抓取当前登录用户自己的教务数据 → RawStudentDataSnapshot。

        - `student_hash` 为 None：取当前登录用户自己的数据；
        - 传入 student_hash：派生哈希必须与之一致，否则 ACQUISITION_FORBIDDEN
          （禁止请求他人数据）；
        - 全程只读：仅 GET（数据）+ 认证 POST（登录）；
        - session 短生命周期：acquire 结束后释放（finally close）。

        错误契约（section 七，deterministic、不泄露凭据/响应体）：
            ACQUISITION_AUTH_FAILED / NETWORK_FAILED / PARSE_FAILED /
            FORBIDDEN / UNAVAILABLE / SANITIZATION_ERROR。
        """
        key = self._normalize_optional_hash(student_hash)
        try:
            if self._credentials is not None:
                self._authenticate()
            profile_raw = self._fetch_json(self._profile_path)
            transcript_raw = self._fetch_json(self._transcript_path)
        finally:
            self._close()
        raw = self._minimize(profile_raw, transcript_raw)
        if key is not None and raw["student_hash"] != key:
            raise AcquisitionForbiddenError(
                "student_hash 与登录用户不一致（禁止请求他人数据）"
            )
        payload = sanitize_gdmu_payload(raw)
        return RawStudentDataSnapshot(
            source=_SOURCE_NAME,
            schema_version=SCHEMA_VERSION,
            student_hash=raw["student_hash"],
            payload=payload,
            captured_at=None,  # 确定性：provenance 不进 digest（与离线一致）
        )

    # ── 认证 / 抓取 ──────────────────────────────────────

    def _authenticate(self) -> None:
        """CAS 登录（认证用途的 POST，仅对 auth_path 放行）。

        - 401 / 403 → ACQUISITION_AUTH_FAILED（detail 不含凭据）；
        - 2xx / 3xx → 视为认证成功（不解析 CAS 响应体，避免臆造 CAS 契约）。
        """
        creds = self._credentials
        resp = self._call(
            "POST",
            self._auth_path,
            data={"username": creds.username, "password": creds.password},
        )
        if resp.status_code in (401, 403):
            raise AcquisitionAuthFailedError("CAS 认证失败（凭据无效或会话失效）")

    def _fetch_json(self, path: str) -> dict:
        """GET 抓取 JSON 端点：校验 status / content-type / 大小，解析为 dict。"""
        resp = self._call("GET", path)
        self._check_data_status(resp)
        if not _is_json_content_type(resp.content_type):
            raise AcquisitionParseFailedError(
                f"端点返回非 JSON 内容类型: {_safe_content_type(resp.content_type)}"
            )
        return self._parse_json(resp)

    def _call(
        self, method: str, path: str, *, data: dict | None = None
    ) -> GDMUResponse:
        """统一请求入口：method 白名单 + host allowlist + transport 映射 +
        响应 envelope（大小 / 最终 host / 重定向链）校验。"""
        self._guard_method(method, path)
        self._guard_host()
        try:
            resp = self._client.request(
                method, path, data=data, timeout=self._timeout
            )
        except GDMUTransportError as e:
            raise AcquisitionNetworkFailedError(
                f"网络失败: {_safe_error(e)}"
            ) from e
        self._validate_response_envelope(resp)
        return resp

    # ── 请求安全（section 八）────────────────────────────

    def _guard_method(self, method: str, path: str) -> None:
        """允许的 HTTP method：GET（数据）+ POST（仅认证流程）。"""
        m = str(method).upper()
        if m not in _ALLOWED_METHODS:
            raise AcquisitionForbiddenError(
                f"禁止的 HTTP method（只读）: {m}"
            )
        if m == "POST" and path != self._auth_path:
            raise AcquisitionForbiddenError(
                "POST 仅限认证流程（非认证用途写操作拒绝）"
            )

    def _guard_host(self) -> None:
        """client 固定 base_url 的 host 必须在 allowlist（fail-closed）。"""
        host = _extract_host(self._client.base_url)
        if host not in self._allowed_hosts:
            raise AcquisitionForbiddenError(
                f"client host 不在 allowlist: {host}"
            )

    def _validate_response_envelope(self, resp: GDMUResponse) -> None:
        """响应 envelope 校验：最大大小 + 最终 host + 重定向链 host。"""
        if len(resp.body) > self._max_response_bytes:
            raise AcquisitionUnavailableError(
                f"响应超过最大大小限制（{self._max_response_bytes} bytes）"
            )
        final_host = _extract_host(resp.url)
        if final_host not in self._allowed_hosts:
            raise AcquisitionForbiddenError(
                f"响应最终 host 不在 allowlist: {final_host}"
            )
        for hop in resp.history:
            hop_host = _extract_host(hop)
            if hop_host not in self._allowed_hosts:
                raise AcquisitionForbiddenError(
                    f"重定向 host 不在 allowlist: {hop_host}"
                )

    def _check_data_status(self, resp: GDMUResponse) -> None:
        code = resp.status_code
        if 200 <= code < 300:
            return
        if code == 401:
            raise AcquisitionAuthFailedError("会话失效，需重新认证")
        if code == 403:
            raise AcquisitionForbiddenError("无权访问该数据")
        raise AcquisitionUnavailableError(f"数据端点返回 HTTP {code}")

    def _parse_json(self, resp: GDMUResponse) -> dict:
        try:
            text = resp.body.decode("utf-8")
        except UnicodeDecodeError as e:
            raise AcquisitionParseFailedError("响应非 UTF-8") from e
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise AcquisitionParseFailedError("响应非合法 JSON") from e
        if not isinstance(data, dict):
            raise AcquisitionParseFailedError("JSON 顶层非对象")
        return data

    # ── 数据最小化 + PII 剥离（section 九）────────────────

    def _minimize(self, profile_raw: dict, transcript_raw: dict) -> dict:
        """EAMS 学籍 + 成绩 → schema v1 raw payload（最小化 + PII 剥离）。

        - 学号（xh）→ sha256 哈希 → student_hash；明文学号 / 姓名 / 证件 /
          手机等 PII 字段**不进入** payload；
        - 学籍仅保留 zymc / zydm / nj / xszt；
        - 课程仅保留 _ITEM_FIELDS 白名单（成绩/学分/专业解析交由
          GDMUStudentDataSource.from_payload，此处不重复实现）。
        """
        xh = str(profile_raw.get("xh") or "").strip()
        if not xh:
            raise AcquisitionParseFailedError("学籍响应缺少 xh（学号）")
        student_hash = hash_student_id(xh)

        profile = {k: profile_raw.get(k) for k in _PROFILE_FIELDS}
        if not str(profile.get("zymc") or "").strip():
            raise AcquisitionParseFailedError("学籍响应缺少 zymc（专业名称）")

        items_raw = transcript_raw.get("items")
        if not isinstance(items_raw, list):
            raise AcquisitionParseFailedError("成绩响应缺少 items 数组")
        items: list[dict] = []
        for idx, item in enumerate(items_raw):
            if not isinstance(item, dict):
                raise AcquisitionParseFailedError(f"课程 #{idx} 非对象")
            minimized = {k: item[k] for k in _ITEM_FIELDS if k in item}
            if not str(minimized.get("kcmc") or "").strip():
                raise AcquisitionParseFailedError(f"课程 #{idx} 缺少 kcmc")
            if not (
                str(minimized.get("kcdm") or "").strip()
                or str(minimized.get("kch") or "").strip()
            ):
                raise AcquisitionParseFailedError(
                    f"课程 #{idx} 缺少 kcdm/kch"
                )
            items.append(minimized)

        academic_year = str(
            profile_raw.get("academic_year") or ""
        ).strip()
        return {
            "schema_version": SCHEMA_VERSION,
            "student_hash": student_hash,
            "academic_year": academic_year,
            "profile": profile,
            "transcript": {"items": items},
        }

    # ── session 释放 ─────────────────────────────────────

    def _close(self) -> None:
        """释放注入 client 的 session（best-effort；不掩盖主异常）。

        短生命周期、内存存在；close 失败不改变 acquire 结果（auth/network/
        parse 异常已按契约向上传播）。
        """
        close = getattr(self._client, "close", None)
        if not callable(close):
            return
        try:
            close()
        except Exception:  # noqa: BLE001 —— 释放失败不掩盖主流程异常
            return

    # ── 校验 / 归一化 ────────────────────────────────────

    @staticmethod
    def _normalize_optional_hash(student_hash: str | None) -> str | None:
        """可选 student_hash 校验：None → None；非法 → INVALID_ACQUISITION_HASH。"""
        if student_hash is None:
            return None
        key = str(student_hash or "").strip()
        if not key:
            raise InvalidAcquisitionHashError("student identifier is empty")
        if not _HEX_HASH.fullmatch(key):
            raise InvalidAcquisitionHashError(
                "student_hash must be a deterministic hex hash "
                f"(16-64 hex), got: {key!r}"
            )
        return key.lower()


# ── 配置校验（构造器，编程错误用 ValueError）───────────────


def _validate_timeout(timeout: float) -> float:
    t = float(timeout)
    if not math.isfinite(t) or t <= 0.0:
        raise ValueError("timeout 必须为正有限数")
    return t


def _validate_max_bytes(n: int) -> int:
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        raise ValueError("max_response_bytes 必须为正整数")
    return n


def _is_json_content_type(content_type: str) -> bool:
    ct = content_type.strip().lower()
    return ct.startswith("application/json") or ct.startswith(
        "application/vnd."
    ) and "json" in ct


def _safe_content_type(content_type: str) -> str:
    """截断 content-type，避免异常回显超长 / 带敏感信息的头。"""
    return (content_type or "").strip()[:64]


def _safe_error(exc: Exception) -> str:
    """transport 异常 → 安全短描述（截断，不泄露 URL 参数 / 凭据 / body）。"""
    text = str(exc).strip().replace("\r", " ").replace("\n", " ")
    return text[:128] or exc.__class__.__name__

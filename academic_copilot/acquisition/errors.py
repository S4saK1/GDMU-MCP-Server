"""Acquisition 层错误契约（Commit 35）。

独立于 student_source 错误体系（acquisition ≠ source 层）。
统一错误携带稳定 code 向上传播，不吞异常。

    AcquisitionError（基类）
    ├── AcquisitionNotFoundError      ACQUISITION_NOT_FOUND      学生不存在
    ├── InvalidAcquisitionHashError   INVALID_ACQUISITION_HASH   标识非法
    ├── AcquisitionUnavailableError   ACQUISITION_UNAVAILABLE    数据不可用/损坏
    ├── AcquisitionAuthFailedError    ACQUISITION_AUTH_FAILED    CAS/认证失败
    ├── AcquisitionNetworkFailedError ACQUISITION_NETWORK_FAILED 网络失败/超时
    ├── AcquisitionParseFailedError   ACQUISITION_PARSE_FAILED   解析失败（malformed EAMS）
    ├── AcquisitionForbiddenError     ACQUISITION_FORBIDDEN      越权/非只读写/非法 host
    └── SanitizationError             SANITIZATION_ERROR         脱敏拒绝（credential/PII）
"""

from __future__ import annotations

__all__ = [
    "ACQUISITION_AUTH_FAILED",
    "ACQUISITION_FORBIDDEN",
    "ACQUISITION_NETWORK_FAILED",
    "ACQUISITION_NOT_FOUND",
    "ACQUISITION_PARSE_FAILED",
    "ACQUISITION_UNAVAILABLE",
    "INVALID_ACQUISITION_HASH",
    "SANITIZATION_ERROR",
    "AcquisitionAuthFailedError",
    "AcquisitionError",
    "AcquisitionForbiddenError",
    "AcquisitionNetworkFailedError",
    "AcquisitionNotFoundError",
    "AcquisitionParseFailedError",
    "AcquisitionUnavailableError",
    "InvalidAcquisitionHashError",
    "SanitizationError",
]

ACQUISITION_NOT_FOUND = "ACQUISITION_NOT_FOUND"
INVALID_ACQUISITION_HASH = "INVALID_ACQUISITION_HASH"
ACQUISITION_UNAVAILABLE = "ACQUISITION_UNAVAILABLE"
ACQUISITION_AUTH_FAILED = "ACQUISITION_AUTH_FAILED"
ACQUISITION_NETWORK_FAILED = "ACQUISITION_NETWORK_FAILED"
ACQUISITION_PARSE_FAILED = "ACQUISITION_PARSE_FAILED"
ACQUISITION_FORBIDDEN = "ACQUISITION_FORBIDDEN"
SANITIZATION_ERROR = "SANITIZATION_ERROR"


class AcquisitionError(Exception):
    """Acquisition 层错误基类。"""

    code = "ACQUISITION_ERROR"

    def __init__(self, detail: str = ""):
        super().__init__(detail)
        self.detail = str(detail)

    def to_dict(self) -> dict:
        return {"code": self.code, "detail": self.detail}


class AcquisitionNotFoundError(AcquisitionError):
    """学生不存在（acquisition 未收录该 student_hash / 标识）。"""

    code = ACQUISITION_NOT_FOUND


class InvalidAcquisitionHashError(AcquisitionError):
    """学生标识非法（空白 / 非 hex）。"""

    code = INVALID_ACQUISITION_HASH


class AcquisitionUnavailableError(AcquisitionError):
    """数据不可用或损坏（读取失败 / 结构非法 / schema 版本不支持 / 哈希不一致）。"""

    code = ACQUISITION_UNAVAILABLE


class AcquisitionAuthFailedError(AcquisitionError):
    """CAS / 认证失败（凭据无效 / 会话失效 / 登录被拒绝）。

    detail 只描述失败类别，绝不包含 password / cookie / token / session /
    Authorization / CAS ticket 等敏感值。
    """

    code = ACQUISITION_AUTH_FAILED


class AcquisitionNetworkFailedError(AcquisitionError):
    """网络失败 / 超时（连接不可达 / DNS / 超时 / 传输层异常）。

    detail 不含 URL 查询参数 / 凭据 / cookie / Authorization。
    """

    code = ACQUISITION_NETWORK_FAILED


class AcquisitionParseFailedError(AcquisitionError):
    """解析失败（malformed EAMS 响应 / 缺字段 / 非法内容类型 / 非法 JSON）。

    detail 不泄露完整 response body（只含字段级错误定位）。
    """

    code = ACQUISITION_PARSE_FAILED


class AcquisitionForbiddenError(AcquisitionError):
    """越权 / 非只读写操作 / 非法 host / 跨域重定向 / 请求他人数据。

    认证用途之外的 POST/PUT/PATCH/DELETE、非 allowlist host、跨 host 重定向、
    请求的 student_hash 与登录用户不符 → 全部映射到本错误。
    """

    code = ACQUISITION_FORBIDDEN


class SanitizationError(AcquisitionError):
    """脱敏拒绝（payload 含 credential / PII 字段，默认 REJECT）。"""

    code = SANITIZATION_ERROR

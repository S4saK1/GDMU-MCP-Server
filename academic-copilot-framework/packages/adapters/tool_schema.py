"""
Unified Tool Response Schema — M1

Wraps all 19 MCP Tool outputs into the standard ToolResponse format.
This is applied at the MCP Server call_tool handler level.
"""

from __future__ import annotations
import uuid
from datetime import datetime, timezone
from typing import Optional, Any
from dataclasses import dataclass, field


@dataclass
class ToolMetadata:
    tool_name: str
    tool_version: str = "2.0.0"
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    data_source: str = ""
    cache_hit: bool = False
    execution_time_ms: int = 0
    data_freshness: dict = field(default_factory=dict)


@dataclass
class ToolWarning:
    code: str
    message: str
    severity: str = "LOW"  # LOW | MEDIUM | HIGH


@dataclass
class ToolError:
    code: str
    message: str
    detail: str = ""
    retryable: bool = False


@dataclass
class ToolResponse:
    status: str                  # SUCCESS | PARTIAL | ERROR
    metadata: ToolMetadata
    data: Optional[dict] = field(default=None)
    warnings: list = field(default_factory=list)
    _error: Optional[ToolError] = field(default=None, repr=False)

    @property
    def error(self) -> Optional[ToolError]:
        return self._error

    def to_dict(self) -> dict:
        result = {
            "status": self.status,
            "metadata": {
                "tool_name": self.metadata.tool_name,
                "tool_version": self.metadata.tool_version,
                "timestamp": self.metadata.timestamp,
                "request_id": self.metadata.request_id,
                "data_source": self.metadata.data_source,
                "cache_hit": self.metadata.cache_hit,
                "execution_time_ms": self.metadata.execution_time_ms,
                "data_freshness": self.metadata.data_freshness,
            },
        }
        if self.data is not None:
            result["data"] = self.data
        if self.warnings:
            result["warnings"] = [
                {"code": w.code, "message": w.message, "severity": w.severity}
                for w in self.warnings
            ]
        if self._error is not None:
            result["error"] = {
                "code": self._error.code,
                "message": self._error.message,
                "detail": self._error.detail,
                "retryable": self._error.retryable,
            }
        return result

    @classmethod
    def success(cls, tool_name: str, data: dict, **meta_kwargs) -> "ToolResponse":
        return cls(
            status="SUCCESS",
            metadata=ToolMetadata(tool_name=tool_name, **meta_kwargs),
            data=data,
        )

    @classmethod
    def partial(cls, tool_name: str, data: dict, warnings: list, **meta_kwargs) -> "ToolResponse":
        return cls(
            status="PARTIAL",
            metadata=ToolMetadata(tool_name=tool_name, **meta_kwargs),
            data=data,
            warnings=[ToolWarning(**w) if isinstance(w, dict) else w for w in warnings],
        )

    @classmethod
    def error_response(cls, tool_name: str, code: str, message: str, detail: str = "", retryable: bool = False, **meta_kwargs) -> "ToolResponse":
        return cls(
            status="ERROR",
            metadata=ToolMetadata(tool_name=tool_name, **meta_kwargs),
            _error=ToolError(code=code, message=message, detail=detail, retryable=retryable),
        )


# ============================================================
# Error code registry
# ============================================================

ERROR_CODES = {
    "AUTH_EXPIRED":      ("登录已过期，请重新登录", True),
    "AUTH_FAILED":       ("登录失败，请检查账号密码", True),
    "NETWORK_ERROR":     ("教务系统暂时无法连接，请稍后重试", True),
    "UPSTREAM_ERROR":    ("教务系统繁忙，请稍后重试", True),
    "RATE_LIMITED":      ("请求过于频繁，请等待片刻", True),
    "DATA_NOT_FOUND":    ("未找到相关数据", False),
    "INVALID_PARAM":     ("查询参数有误", False),
    "TOOL_INTERNAL":     ("系统内部错误，请联系管理员", False),
    "TIMEOUT":           ("请求超时，请重试", True),
    "KB_NOT_FOUND":      ("该专业培养方案暂未收录", False),
    "VALIDATION_FAILED": ("数据校验失败", False),
}


def wrap_tool_response(
    tool_name: str,
    raw_result: dict,
    data_source: str = "",
    execution_time_ms: int = 0,
) -> ToolResponse:
    """
    Wrap a raw tool result into the standard ToolResponse format.

    If the raw result already contains {"status": "ERROR", ...},
    it will be wrapped as ToolResponse.error().
    Otherwise, it is treated as ToolResponse.success().
    """
    meta_kwargs = {
        "data_source": data_source,
        "execution_time_ms": execution_time_ms,
        "data_freshness": {
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "stale_after_seconds": 86400,
        },
    }

    # Check if raw result indicates an error
    if isinstance(raw_result, dict) and raw_result.get("status") == "ERROR":
        err = raw_result.get("error", {})
        return ToolResponse.error_response(
            tool_name=tool_name,
            code=err.get("code", "TOOL_INTERNAL"),
            message=err.get("message", "未知错误"),
            detail=err.get("detail", ""),
            retryable=err.get("retryable", False),
            **meta_kwargs,
        )

    # Check for partial / warnings
    if isinstance(raw_result, dict) and raw_result.get("status") == "PARTIAL":
        return ToolResponse.partial(
            tool_name=tool_name,
            data=raw_result.get("data", raw_result),
            warnings=raw_result.get("warnings", []),
            **meta_kwargs,
        )

    return ToolResponse.success(
        tool_name=tool_name,
        data=raw_result if isinstance(raw_result, dict) else {"raw": raw_result},
        **meta_kwargs,
    )

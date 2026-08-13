"""Acquisition 层只读数据模型（Commit 35）。

RawStudentDataSnapshot —— 数据获取结果（External Source → Raw Data），
**不是** Academic Intelligence。

provenance（source / schema_version / captured_at）与 payload 严格分离：
任何 provenance 字段都不进入 Academic hash（StudentDataSnapshot.digest /
profile_hash / context_hash / plan_hash / explanation_hash / dashboard_hash）。

- `payload` 是 sanitized 后的 raw 数据（EAMS 原始词汇 dict）；
- `source` / `schema_version` / `captured_at` 是 provenance 元数据，
  仅供只读追踪与展示（WebUI 未来可显示 "DATA SOURCE GDMU"，但绝不显示
  账号 / 学号 / Cookie / CAS / 内部路径）；
- `digest()` 只 hash `payload`（不含 provenance），保证确定性。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

__all__ = [
    "ACQUISITION_SOURCES",
    "SCHEMA_VERSION",
    "RawStudentDataSnapshot",
]

# 支持的数据源（acquisition provenance）
ACQUISITION_SOURCES = ("gdmu",)

# 当前支持的 raw schema 版本（未来 v2 可独立升级，source 层不猜版本）
SCHEMA_VERSION = 1

# student_hash 形态：确定性 hex（16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")


def _canonical_json(value: Any) -> str:
    """确定性 JSON：sort_keys + ensure_ascii=False。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True)
class RawStudentDataSnapshot:
    """数据获取结果快照（frozen，只读）。

    Attributes:
        source: 数据源（"gdmu"）——provenance，不进 digest。
        schema_version: raw schema 版本（int，非 bool）。
        student_hash: 确定性脱敏哈希（16-64 hex）。
        payload: sanitized 后的 raw payload（EAMS 词汇 dict）。
        captured_at: 采集时间戳（ISO-8601 str | None）——纯 provenance，
            不进 digest（离线 acquisition 恒为 None，确定性）。

    保证：
    - immutable：frozen dataclass，无写入方法；
    - deterministic：digest() 只 hash payload，不含 provenance；
    - PII-free：payload 由 sanitizer 保证不含 credential / PII。
    """

    source: str
    schema_version: int
    student_hash: str
    payload: dict
    captured_at: str | None = None

    def __post_init__(self):
        if self.source not in ACQUISITION_SOURCES:
            raise ValueError(
                f"未知数据源: {self.source!r}（{ACQUISITION_SOURCES}）"
            )
        if not isinstance(self.schema_version, int) or isinstance(
            self.schema_version, bool
        ):
            raise ValueError(  # noqa: TRY004
                f"schema_version 必须为 int（非 bool）: "
                f"{self.schema_version!r}"
            )
        if not _HEX_HASH.match(str(self.student_hash or "")):
            raise ValueError(
                "student_hash must be a deterministic hex hash "
                "(16-64 hex), never a raw student id / PII"
            )
        if not isinstance(self.payload, dict):
            raise TypeError("payload 必须是 dict")
        if self.captured_at is not None and not isinstance(
            self.captured_at, str
        ):
            raise TypeError("captured_at 必须为字符串或 None")

    # ── provenance 只读视图 ──────────────────────────────

    @property
    def provenance(self) -> dict:
        """provenance 元数据（只读，不进 digest）。"""
        return {
            "source": self.source,
            "schema_version": self.schema_version,
            "captured_at": self.captured_at,
        }

    # ── 序列化 / 哈希 ────────────────────────────────────

    def digest(self) -> str:
        """确定性内容哈希：只基于 payload（不含 provenance）。

        同 payload 任意时刻 → 同 digest（无时间戳 / 无随机）。
        """
        content = _canonical_json(self.payload)
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        """确定性输出（provenance 与 payload 分离）。"""
        return {
            "source": self.source,
            "schema_version": self.schema_version,
            "student_hash": self.student_hash,
            "captured_at": self.captured_at,
            "payload": dict(self.payload),
        }

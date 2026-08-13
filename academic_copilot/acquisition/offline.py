"""OfflineGDMUAcquisition —— 离线 GDMU 数据获取（Commit 35）。

模拟未来 Live GDMU Acquisition，但**零网络**：只读
`data/gdmu/students/<student_hash>.json`（Commit 34 的 raw fixture）。

    OfflineGDMUAcquisition（读文件 + schema 版本校验 + sanitize + provenance）
        ↓
    RawStudentDataSnapshot
        ↓
    GDMUStudentDataSource.from_payload（source normalization）
        ↓
    StudentDataSnapshot

职责（仅此而已）：
- 读取 raw JSON（获取）；
- 严格校验 schema_version（unsupported / bool / float / missing /
  malformed 全部拒绝，不猜版本）；
- 校验 student_hash（hex，且 == 文件名，防 A 文件伪装 B 学生）；
- sanitize（拒绝 credential / PII）；
- 组装 RawStudentDataSnapshot（provenance 与 payload 分离）。

明确不做：零网络、零 CAS、零 Cookie、零登录；不计算 GPA / 风险 /
毕业判定 / 规划；不 import ADE / student_profile / kernel / mcp / webui。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from academic_copilot.acquisition.errors import (
    AcquisitionError,
    AcquisitionNotFoundError,
    AcquisitionUnavailableError,
    InvalidAcquisitionHashError,
)
from academic_copilot.acquisition.model import (
    SCHEMA_VERSION,
    RawStudentDataSnapshot,
)
from academic_copilot.acquisition.sanitizer import sanitize_gdmu_payload

__all__ = ["DEFAULT_ACQUISITION_ROOT", "OfflineGDMUAcquisition"]

# 默认 acquisition raw 根：academic_copilot/data/gdmu/students
DEFAULT_ACQUISITION_ROOT = (
    Path(__file__).resolve().parents[1] / "data" / "gdmu" / "students"
)

# 本 acquisition 的数据源名（provenance）
_SOURCE_NAME = "gdmu"

# student_hash 形态：确定性 hex（16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")


class OfflineGDMUAcquisition:
    """离线 GDMU 数据获取（本地 raw JSON → RawStudentDataSnapshot，只读确定性）。"""

    def __init__(self, gdmu_root: str | Path | None = None):
        self._root = (
            Path(gdmu_root) if gdmu_root is not None else DEFAULT_ACQUISITION_ROOT
        )

    @property
    def gdmu_root(self) -> Path:
        return self._root

    # ── 获取 ─────────────────────────────────────────────

    def acquire(self, student_hash: str) -> RawStudentDataSnapshot:
        """student_hash → RawStudentDataSnapshot（<hash>.json，只读）。

        - 标识空白 / 非 hex → InvalidAcquisitionHashError；
        - 文件不存在 → AcquisitionNotFoundError；
        - 内容非法（schema / 哈希不一致 / 敏感字段）→ AcquisitionUnavailableError
          或 SanitizationError。
        """
        key = self._normalize_key(student_hash)
        path = self._root / f"{key}.json"
        if not path.exists():
            raise AcquisitionNotFoundError(f"学生档案不存在: {key}")
        data = self._read_file(path)
        return self._snapshot_from_raw(
            data, expected_hash=key, origin=path.name
        )

    # ── 清单（只读元数据）────────────────────────────────

    def list_students(self) -> list[str]:
        """学生哈希清单（确定性排序；损坏/敏感/不一致文件跳过）。"""
        if not self._root.exists():
            return []
        keys: list[str] = []
        for path in sorted(self._root.glob("*.json")):
            try:
                data = self._read_file(path)
                raw = self._snapshot_from_raw(
                    data, expected_hash=path.stem.lower(), origin=path.name
                )
            except AcquisitionError:
                continue
            keys.append(raw.student_hash)
        return keys

    # ── 校验 / 归一化 ────────────────────────────────────

    @staticmethod
    def _normalize_key(student_hash: str) -> str:
        """标识校验 + 归一化：空白 / 非 hex → INVALID_ACQUISITION_HASH。"""
        key = str(student_hash or "").strip()
        if not key:
            raise InvalidAcquisitionHashError("student identifier is empty")
        if not _HEX_HASH.match(key):
            raise InvalidAcquisitionHashError(
                "student_hash must be a deterministic hex hash "
                f"(16-64 hex), got: {key!r}"
            )
        return key.lower()

    @staticmethod
    def _read_file(path: Path) -> dict:
        """读取并校验 JSON 结构；坏数据 → ACQUISITION_UNAVAILABLE。"""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise AcquisitionUnavailableError(
                f"GDMU 文件读取失败: {path.name}: {e}"
            ) from e
        if not isinstance(data, dict):
            raise AcquisitionUnavailableError(
                f"GDMU 文件结构异常（非对象）: {path.name}"
            )
        return data

    @classmethod
    def _snapshot_from_raw(
        cls, data: dict, *, expected_hash: str, origin: str
    ) -> RawStudentDataSnapshot:
        """raw dict → RawStudentDataSnapshot（fail-fast）。

        顺序：
        1) schema_version 严格校验（int 且 == SCHEMA_VERSION，非 bool）；
        2) student_hash 必须 hex 且与 expected_hash（文件名）一致；
        3) sanitize（拒绝 credential / PII）；
        4) 组装 RawStudentDataSnapshot（provenance 分离）。
        """
        version = data.get("schema_version")
        if not (
            isinstance(version, int)
            and not isinstance(version, bool)
            and version == SCHEMA_VERSION
        ):
            raise AcquisitionUnavailableError(
                f"不支持的 schema_version: {version!r}"
                f"（仅支持 {SCHEMA_VERSION}）: {origin}"
            )
        raw_hash = str(data.get("student_hash") or "")
        if not _HEX_HASH.match(raw_hash):
            raise AcquisitionUnavailableError(
                f"student_hash 非法（非 hex 哈希）: {raw_hash!r}: {origin}"
            )
        content_hash = raw_hash.lower()
        if content_hash != expected_hash:
            raise AcquisitionUnavailableError(
                f"student_hash 与文件标识不一致: {content_hash} != "
                f"{expected_hash}: {origin}"
            )
        payload = sanitize_gdmu_payload(data)
        return RawStudentDataSnapshot(
            source=_SOURCE_NAME,
            schema_version=version,
            student_hash=content_hash,
            payload=payload,
            captured_at=None,  # 离线确定性：无采集时间戳
        )

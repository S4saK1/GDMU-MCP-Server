"""ImportedTranscriptDataSource — 导入成绩单数据源（Commit 32）。

本地、确定性、只读 adapter：把导入的 JSON 成绩单（schema_version 1）转换为
StudentDataSnapshot，**证明 StudentDataSource 抽象是真正 source-agnostic 的**：

    FixtureStudentDataSource / ImportedTranscriptDataSource
        │
        ▼
    StudentDataSnapshot
        │
        ▼
    ProfileBuilder / Context / Planning / Explanation / Dashboard / WebUI

布局：import_root/<student_hash>.json（默认 academic_copilot/data/imports/students）。

设计（本模块只做「读取 + 严格校验 + 确定性归一化」）：
- **严格校验，不静默修复**：坏 JSON / 非对象 / 不支持的 schema_version /
  非法 student_hash / 文件名与内容不一致 / 缺必填字段 / 非法课程结构 /
  非法学分 / 非法成绩 / 非法状态 / 重复课程 ID / 未知（PII/凭据）字段
  → 全部映射到既有 StudentSourceError 体系（SOURCE_UNAVAILABLE /
  INVALID_STUDENT_HASH），不吞异常；
- **确定性归一化**：hex 标识小写化（跨平台一致）、类型归一化、保持
  文件课程顺序——同输入任意时刻 → 同 snapshot / digest（无时间戳、无随机）；
- **零业务计算**：不计算 GPA / 风险 / 毕业判定 / 规划 / 推荐；
- **纯净数据 adapter**：不 import ADE / student_profile / kernel / MCP /
  web 框架 / requests / urllib / socket / sqlite；零写入、零网络。

只读：不创建/修改数据库，不触碰 Registry / Release / Audit / Gate / state。
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from academic_copilot.student_source.errors import (
    InvalidStudentHashError,
    SourceUnavailableError,
    StudentNotFoundError,
)
from academic_copilot.student_source.model import (
    COURSE_STATUSES,
    CURRENT_STATUSES,
    StudentDataSnapshot,
)
from academic_copilot.student_source.source import validate_student_hash

__all__ = ["DEFAULT_IMPORT_ROOT", "ImportedTranscriptDataSource"]

# 默认导入根：academic_copilot/data/imports/students
DEFAULT_IMPORT_ROOT = (
    Path(__file__).resolve().parents[1] / "data" / "imports" / "students"
)

# 当前支持的导入 schema 版本（docs/IMPORTED_TRANSCRIPT_SOURCE.md）
SCHEMA_VERSION = 1

# student_hash 形态：确定性 hex（16 位 fixture 哈希或 64 位 SHA-256）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

# schema v1 允许的顶层字段（未知字段——含 PII/凭据/拼写错误——一律拒绝）
_ALLOWED_TOP_KEYS = frozenset(
    {
        "schema_version",
        "student_hash",
        "major",
        "major_code",
        "grade",
        "academic_year",
        "credits_earned",
        "current_status",
        "completed_courses",
    }
)

# schema v1 允许的课程字段
_ALLOWED_COURSE_KEYS = frozenset(
    {"course_id", "course_name", "credits", "grade", "semester", "status"}
)

# 必填字段（顶层）
_REQUIRED_TOP_KEYS = ("student_hash", "major", "completed_courses")


def _is_finite_number(value: Any) -> bool:
    """真数字（int/float，非 bool，有限）。JSON 可携带 NaN/Infinity，必须拒绝。"""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


class ImportedTranscriptDataSource:
    """导入成绩单数据源（本地 JSON → StudentDataSnapshot，只读确定性）。"""

    def __init__(self, import_root: str | Path | None = None):
        self._root = (
            Path(import_root) if import_root is not None else DEFAULT_IMPORT_ROOT
        )

    @property
    def import_root(self) -> Path:
        return self._root

    # ── 单学生查找 ───────────────────────────────────────

    def get_snapshot(self, student_hash: str) -> StudentDataSnapshot:
        """student_hash → StudentDataSnapshot（<hash>.json，只读）。

        - 标识空白 / 非 16-64 hex → InvalidStudentHashError
          （**仅接受确定性脱敏哈希**——hex 形态天然拒绝路径穿越输入）；
        - 文件不存在 → StudentNotFoundError；
        - 内容非法（含文件名/内容哈希不一致）→ SourceUnavailableError。
        """
        key = self._normalize_key(student_hash)
        path = self._root / f"{key}.json"
        if not path.exists():
            raise StudentNotFoundError(f"学生档案不存在: {key}")
        data = self._read_file(path)
        return self._snapshot_from_import(data, expected_hash=key, path=path)

    # ── 学生清单（只读元数据）────────────────────────────

    def list_students(self) -> list[dict]:
        """导入学生清单（确定性排序；损坏/不一致文件跳过）。

        每行 {student_hash, major, major_code, name}——name 恒为空串
        （导入格式无姓名；真实 adapter 禁止携带 PII）；不含文件路径。
        """
        rows: list[dict] = []
        if not self._root.exists():
            return rows
        for path in sorted(self._root.glob("*.json")):
            try:
                data = self._read_file(path)
                snapshot = self._snapshot_from_import(
                    data, expected_hash=path.stem.lower(), path=path
                )
            except SourceUnavailableError:
                continue
            rows.append(
                {
                    "student_hash": snapshot.student_hash,
                    "major": snapshot.major,
                    "major_code": snapshot.major_code,
                    "name": "",
                }
            )
        return rows

    # ── 校验 / 归一化 ────────────────────────────────────

    @staticmethod
    def _normalize_key(student_hash: str) -> str:
        """标识校验 + 归一化：空白/非 hex → INVALID_STUDENT_HASH。

        仅接受确定性脱敏哈希（hex）；hex 大小写归一化为小写，保证
        跨平台（大小写敏感文件系统）查找与内容比对确定性一致。
        """
        key = validate_student_hash(student_hash)
        if not _HEX_HASH.match(key):
            raise InvalidStudentHashError(
                "student_hash must be a deterministic hex hash "
                f"(16-64 hex), got: {key!r}"
            )
        return key.lower()

    @staticmethod
    def _read_file(path: Path) -> dict:
        """读取并校验 JSON 结构；坏数据 → SOURCE_UNAVAILABLE。"""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise SourceUnavailableError(
                f"导入文件读取失败: {path.name}: {e}"
            ) from e
        if not isinstance(data, dict):
            raise SourceUnavailableError(
                f"导入文件结构异常（非对象）: {path.name}"
            )
        return data

    @classmethod
    def _snapshot_from_import(
        cls, data: dict, *, expected_hash: str, path: Path
    ) -> StudentDataSnapshot:
        """schema v1 严格校验 → StudentDataSnapshot（任何不合法 → SOURCE_UNAVAILABLE）。

        校验顺序（fail-fast）：
        1) schema_version 必须为 SCHEMA_VERSION；
        2) 顶层键白名单（未知键 = PII/凭据/拼写错误，拒绝）；
        3) 必填字段（student_hash / major / completed_courses）；
        4) student_hash 必须为 hex 且与 expected_hash（请求键或文件名）一致；
        5) 可空字符串字段类型 / credits_earned / current_status；
        6) 课程结构逐个校验（学分 / 成绩 / 状态 / 重复 ID / 未知字段）；
        7) StudentDataSnapshot 模型再校验（兜底，ValueError → SOURCE_UNAVAILABLE）。
        """
        if not (
            isinstance(data.get("schema_version"), int)
            and not isinstance(data.get("schema_version"), bool)
            and data.get("schema_version") == SCHEMA_VERSION
        ):
            raise SourceUnavailableError(
                f"不支持的 schema_version: {data.get('schema_version')!r}"
                f"（仅支持 {SCHEMA_VERSION}）: {path.name}"
            )
        unknown = set(data) - _ALLOWED_TOP_KEYS
        if unknown:
            raise SourceUnavailableError(
                f"未知顶层字段（可能含 PII/凭据）: {sorted(unknown)}: {path.name}"
            )
        for field in _REQUIRED_TOP_KEYS:
            if field not in data:
                raise SourceUnavailableError(
                    f"缺少必填字段: {field}: {path.name}"
                )
        raw_hash = str(data["student_hash"] or "")
        if not _HEX_HASH.match(raw_hash):
            raise SourceUnavailableError(
                f"student_hash 非法（非 hex 哈希）: {raw_hash!r}: {path.name}"
            )
        content_hash = raw_hash.lower()
        if content_hash != expected_hash:
            raise SourceUnavailableError(
                f"student_hash 与文件标识不一致: {content_hash} != {expected_hash}: "
                f"{path.name}"
            )
        major = str(data["major"] or "").strip()
        if not major:
            raise SourceUnavailableError(f"major 为空: {path.name}")
        for field in ("major_code", "grade", "academic_year"):
            if field in data and not isinstance(data[field], str):
                raise SourceUnavailableError(
                    f"{field} 必须为字符串: {path.name}"
                )
        credits = data.get("credits_earned")
        if credits is not None and (
            not _is_finite_number(credits) or float(credits) < 0.0
        ):
            raise SourceUnavailableError(
                f"credits_earned 非法: {credits!r}: {path.name}"
            )
        status = data.get("current_status")
        if status is not None and str(status) not in CURRENT_STATUSES:
            raise SourceUnavailableError(
                f"current_status 非法: {status!r}: {path.name}"
            )
        courses = cls._validate_courses(data["completed_courses"], path)
        try:
            return StudentDataSnapshot.from_dict(
                {
                    "student_hash": content_hash,
                    "major": major,
                    "major_code": str(data.get("major_code") or ""),
                    "grade": str(data.get("grade") or ""),
                    "academic_year": str(data.get("academic_year") or ""),
                    "completed_courses": courses,
                    "credits_earned": (
                        float(credits) if credits is not None else 0.0
                    ),
                    "current_status": str(status or "ACTIVE"),
                }
            )
        except (TypeError, ValueError) as e:
            raise SourceUnavailableError(
                f"导入数据不合法: {e}: {path.name}"
            ) from e

    @classmethod
    def _validate_courses(cls, raw: Any, path: Path) -> list[dict]:
        """课程数组严格校验 → 归一化 dict 列表（保持文件顺序）。"""
        if not isinstance(raw, list):
            raise SourceUnavailableError(
                f"completed_courses 必须为数组: {path.name}"
            )
        seen_ids: set[str] = set()
        normalized: list[dict] = []
        for idx, item in enumerate(raw):
            if not isinstance(item, dict):
                raise SourceUnavailableError(
                    f"课程 #{idx} 必须为对象: {path.name}"
                )
            unknown = set(item) - _ALLOWED_COURSE_KEYS
            if unknown:
                raise SourceUnavailableError(
                    f"课程 #{idx} 未知字段: {sorted(unknown)}: {path.name}"
                )
            name = str(item.get("course_name") or "").strip()
            if not name:
                raise SourceUnavailableError(
                    f"课程 #{idx} 缺少 course_name: {path.name}"
                )
            credits = item.get("credits")
            if not _is_finite_number(credits) or float(credits) < 0.0:
                raise SourceUnavailableError(
                    f"课程 #{idx} credits 非法: {credits!r}: {path.name}"
                )
            grade = item.get("grade")
            if grade is not None and (
                not _is_finite_number(grade)
                or not 0.0 <= float(grade) <= 100.0
            ):
                raise SourceUnavailableError(
                    f"课程 #{idx} grade 非法（0-100）: {grade!r}: {path.name}"
                )
            status = str(item.get("status") or "")
            if status not in COURSE_STATUSES:
                raise SourceUnavailableError(
                    f"课程 #{idx} status 非法: {status!r}: {path.name}"
                )
            semester = item.get("semester")
            if semester is not None and not isinstance(
                semester, (str, int, float)
            ):
                raise SourceUnavailableError(
                    f"课程 #{idx} semester 非法: {semester!r}: {path.name}"
                )
            course_id = str(item.get("course_id") or "").strip()
            if course_id:
                if course_id in seen_ids:
                    raise SourceUnavailableError(
                        f"课程 #{idx} course_id 重复: {course_id}: {path.name}"
                    )
                seen_ids.add(course_id)
            normalized.append(
                {
                    "course_id": course_id,
                    "course_name": name,
                    "credits": float(credits),
                    "grade": float(grade) if grade is not None else None,
                    "semester": semester,
                    "status": status,
                }
            )
        return normalized

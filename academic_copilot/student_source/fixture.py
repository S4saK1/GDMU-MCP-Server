"""FixtureStudentDataSource — fixture 学生数据源（Commit 31）。

`data/students/*.json` → StudentDataSnapshot 的**唯一入口**。

从 StudentProfileService 移植加载逻辑（stem 候选 + student_id 匹配），
保证 Commit 25 既有查找语义逐字节不变；同时：
- 解析 / 校验在 Source 层完成：坏 JSON / 非对象 / 内部哈希非法 /
  课程状态非法 → SourceUnavailableError（fail-fast，不静默补全）；
- 不暴露文件路径：list_students() 无 file 字段（修复 service.list_students
  的路径泄露）；
- 确定性：同 student_hash 连续调用 → 同 snapshot / digest；
- 零写入：只读目录扫描与 JSON 解析；不创建 / 修改任何数据库。

只读：不触碰 Registry / Release / Audit / Gate / state；无网络；
无 Agent / 无 LLM；不 import ADE / student_profile（鸭子契约）。
"""

from __future__ import annotations

import json
from pathlib import Path

from academic_copilot.student_source.errors import (
    SourceUnavailableError,
    StudentNotFoundError,
)
from academic_copilot.student_source.model import StudentDataSnapshot
from academic_copilot.student_source.source import validate_student_hash

__all__ = ["FixtureStudentDataSource"]

# 默认 fixture 根：academic_copilot/data/students
DEFAULT_FIXTURE_ROOT = Path(__file__).resolve().parents[1] / "data" / "students"


class FixtureStudentDataSource:
    """data/students/*.json → StudentDataSnapshot（只读，确定性）。"""

    def __init__(self, fixture_root: str | Path | None = None):
        self._root = (
            Path(fixture_root) if fixture_root is not None else DEFAULT_FIXTURE_ROOT
        )

    @property
    def fixture_root(self) -> Path:
        return self._root

    # ── 单学生查找 ───────────────────────────────────────

    def get_snapshot(self, student_hash: str) -> StudentDataSnapshot:
        """学生标识 → StudentDataSnapshot（stem 或 student_hash，只读）。

        - 标识空白 → InvalidStudentHashError；
        - 未收录 → StudentNotFoundError；
        - fixture 读取失败 / 结构非法 / 字段不合法 → SourceUnavailableError。
        """
        key = validate_student_hash(student_hash)
        path = self._resolve_path(key)
        data = self._read_fixture(path)
        return self._snapshot_from_data(data)

    def _resolve_path(self, key: str) -> Path:
        """stem 候选解析（与 StudentProfileService.load_student 同口径）。

        stem 候选：原始 key / 去 student_ 前缀 / 去 _student 后缀 /
        student_ 前缀补全；未命中 → student_id 字段匹配（排序首文件）。
        全部确定性（sorted 遍历）。
        """
        if not self._root.exists():
            raise StudentNotFoundError(
                f"学生数据目录不存在: {self._root}"
            )
        stems = {key}
        if key.startswith("student_"):
            stems.add(key[len("student_"):])
        if key.endswith("_student"):
            stems.add(key[:-len("_student")])
        stems.add(f"student_{key}")
        candidates = [
            p
            for stem in sorted(stems)
            for p in (self._root / f"{stem}.json",
                      self._root / f"student_{stem}.json")
            if p.exists()
        ]
        if not candidates:
            # 兜底：student_id 字段匹配（文件损坏 → 视为不匹配，同既有语义）
            candidates = [
                p for p in sorted(self._root.glob("*.json"))
                if self._student_id_of(p) == key
            ]
        if not candidates:
            raise StudentNotFoundError(f"学生档案不存在: {key}")
        return candidates[0]

    @staticmethod
    def _student_id_of(path: Path) -> str:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return str(data.get("student_id") or "")
        except (OSError, json.JSONDecodeError):
            return ""

    def _read_fixture(self, path: Path) -> dict:
        """读取并校验 fixture 结构；坏数据 → SourceUnavailableError。"""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise SourceUnavailableError(
                f"fixture 读取失败: {path.name}: {e}"
            ) from e
        if not isinstance(data, dict):
            raise SourceUnavailableError(
                f"fixture 结构异常（非对象）: {path.name}"
            )
        return data

    def _snapshot_from_data(self, data: dict) -> StudentDataSnapshot:
        """fixture dict → StudentDataSnapshot（字段不合法 → SOURCE_UNAVAILABLE）。

        - student_id → student_hash（校验 hex 形态；非法 → SourceUnavailableError）；
        - courses（fixture 口径：course_id/status）→ SourceCourseRecord；
        - current_status 缺省 ACTIVE；credits_earned 缺省由课程推导。
        """
        try:
            return StudentDataSnapshot.from_dict(
                {
                    "student_hash": str(data.get("student_id") or ""),
                    "major": str(data.get("major") or ""),
                    "major_code": str(data.get("major_code") or ""),
                    "grade": str(data.get("grade") or ""),
                    "academic_year": str(data.get("academic_year") or ""),
                    "completed_courses": data.get("courses") or (),
                    "credits_earned": data.get("credits_earned") or 0.0,
                    "current_status": str(
                        data.get("current_status") or "ACTIVE"
                    ),
                }
            )
        except (TypeError, ValueError) as e:
            raise SourceUnavailableError(f"fixture 数据不合法: {e}") from e

    # ── 学生清单（只读元数据）────────────────────────────

    def list_students(self) -> list[dict]:
        """fixture 学生清单（确定性排序；损坏 fixture 跳过）。

        每行 {student_hash, major, major_code, name}：
        - name 为 fixture 演示 label（非 PII；真实 adapter 必须留空）；
        - **不含文件路径**（不暴露数据源内部细节）。
        """
        rows: list[dict] = []
        if not self._root.exists():
            return rows
        for path in sorted(self._root.glob("*.json")):
            try:
                data = self._read_fixture(path)
                snapshot = self._snapshot_from_data(data)
            except SourceUnavailableError:
                continue
            rows.append(
                {
                    "student_hash": snapshot.student_hash,
                    "major": snapshot.major,
                    "major_code": snapshot.major_code,
                    "name": str(data.get("name") or ""),
                }
            )
        return rows

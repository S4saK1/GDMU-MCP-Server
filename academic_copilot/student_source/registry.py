"""StudentSourceRegistry — 学生数据源注册表（Commit 33）。

统一管理多个 StudentDataSource 实现，按名称调度：

    Source Adapter（fixture / imported / Future gdmu / Future other）
        ↓
    StudentSourceRegistry（register / get / default / set_default / list_sources）
        ↓
    Kernel.get_student_source(name=None) → StudentDataSource
        ↓
    StudentDataSnapshot → Academic Core

职责（仅此而已）：
- 注册 Source（名称归一化：strip + lowercase；重复注册 → SourceRegistryError）；
- 按名称获取 Source（未知 → SourceRegistryError）；
- 设置 / 返回默认 Source（首个注册自动成为默认，可显式 set_default）；
- 列出可用 Source（确定性排序）。

明确不做：
- **不保存学生数据 / snapshot**（不持有任何学生信息）；
- **不做缓存**（get 返回注册的同一对象，无快照缓存）；
- **不做业务逻辑**（无 GPA / 风险 / 毕业判定 / 规划）；
- 零写入、零网络、零数据库；不 import ADE / student_profile / kernel。

纯注册表：只做名称 → 数据源实现的映射。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.student_source.source import StudentDataSource

__all__ = ["SourceRegistryError", "StudentSourceRegistry"]


class SourceRegistryError(Exception):
    """Source Registry 错误（重复注册 / 未知 source / 空 registry 等）。

    不继承 StudentSourceError（非学生数据错误，是配置/调度错误）；
    由上层（kernel / webui）显式映射（未知 source → INVALID_REQUEST 400）。
    """

    code = "SOURCE_REGISTRY_ERROR"

    def __init__(self, detail: str = ""):
        super().__init__(detail)
        self.detail = str(detail)

    def to_dict(self) -> dict:
        return {"code": self.code, "detail": self.detail}


class StudentSourceRegistry:
    """名称 → StudentDataSource 的只读调度注册表（无业务逻辑）。"""

    def __init__(self) -> None:
        self._sources: dict[str, Any] = {}
        self._default_name: str | None = None

    # ── 注册 ─────────────────────────────────────────────

    def register(self, name: str, source: StudentDataSource) -> None:
        """注册一个数据源（名称归一化；重复注册 → SourceRegistryError）。

        - 首个注册的 source 自动成为默认（可随后 set_default 显式覆盖）；
        - source 必须满足 StudentDataSource 鸭子契约（get_snapshot +
          list_students），否则拒绝。
        """
        key = self._normalize_name(name)
        if key in self._sources:
            raise SourceRegistryError(f"source 已注册: {key}")
        if not (
            callable(getattr(source, "get_snapshot", None))
            and callable(getattr(source, "list_students", None))
        ):
            raise SourceRegistryError(
                f"source 不满足 StudentDataSource 契约（get_snapshot / "
                f"list_students）: {name}"
            )
        self._sources[key] = source
        if self._default_name is None:
            self._default_name = key

    # ── 获取 ─────────────────────────────────────────────

    def get(self, name: str) -> Any:
        """按名称获取数据源；未知 → SourceRegistryError。"""
        key = self._normalize_name(name)
        try:
            return self._sources[key]
        except KeyError:
            raise SourceRegistryError(f"未知 source: {name}") from None

    # ── 默认 ─────────────────────────────────────────────

    def default(self) -> Any:
        """返回默认数据源（首个注册或 set_default 指定的）。"""
        if self._default_name is None:
            raise SourceRegistryError("registry 为空，无默认 source")
        return self._sources[self._default_name]

    def default_name(self) -> str:
        """返回默认数据源名称（WebUI source_name 回声用）。"""
        if self._default_name is None:
            raise SourceRegistryError("registry 为空，无默认 source")
        return self._default_name

    def set_default(self, name: str) -> None:
        """显式设置默认数据源；未知 → SourceRegistryError。"""
        key = self._normalize_name(name)
        if key not in self._sources:
            raise SourceRegistryError(f"未知 source: {name}")
        self._default_name = key

    # ── 列举 ─────────────────────────────────────────────

    def list_sources(self) -> list[str]:
        """可用数据源名称（确定性排序）。"""
        return sorted(self._sources)

    # ── 内部 ─────────────────────────────────────────────

    @staticmethod
    def _normalize_name(name: str) -> str:
        """名称归一化：strip + lowercase（注册 / 获取 / 设置默认同口径）。"""
        key = str(name or "").strip().lower()
        if not key:
            raise SourceRegistryError("source 名称不能为空")
        return key

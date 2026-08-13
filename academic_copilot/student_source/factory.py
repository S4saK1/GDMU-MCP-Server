"""StudentSourceRegistry Factory — 默认注册表装配（Commit 33/34）。

create_default_registry()：注册三个具体数据源：

    {
        "fixture":  FixtureStudentDataSource(),      # 默认
        "gdmu":     GDMUStudentDataSource(),         # Commit 34（离线 raw）
        "imported": ImportedTranscriptDataSource(),
    }

默认 source：fixture（与 Commit 31 之前的单源行为完全一致；
新增 gdmu 不改变默认行为）。

本模块只装配注册表，不保存学生数据、不做业务逻辑、零写入零网络。
"""

from __future__ import annotations

from academic_copilot.student_source.fixture import FixtureStudentDataSource
from academic_copilot.student_source.gdmu import GDMUStudentDataSource
from academic_copilot.student_source.imported import ImportedTranscriptDataSource
from academic_copilot.student_source.registry import StudentSourceRegistry

__all__ = ["DEFAULT_SOURCE_NAME", "create_default_registry"]

# 默认 source 名称（WebUI source_name 回声 / 缺省行为契约）
DEFAULT_SOURCE_NAME = "fixture"


def create_default_registry() -> StudentSourceRegistry:
    """默认注册表：fixture（默认）+ gdmu + imported（确定性注册顺序）。"""
    registry = StudentSourceRegistry()
    registry.register(DEFAULT_SOURCE_NAME, FixtureStudentDataSource())
    registry.register("gdmu", GDMUStudentDataSource())
    registry.register("imported", ImportedTranscriptDataSource())
    registry.set_default(DEFAULT_SOURCE_NAME)
    return registry

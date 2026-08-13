"""Acquisition Protocol（Commit 35）。

StudentDataAcquisition —— External Source → Raw Data 的最小契约。

核心职责是「外部源 → 原始数据」，**不是**「外部源 → 学术决策」。
因此契约只暴露 acquire()，绝不暴露 login() / get_password() /
get_cookie() / submit() 等认证 / 写语义。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from academic_copilot.acquisition.model import RawStudentDataSnapshot

__all__ = ["StudentDataAcquisition"]


@runtime_checkable
class StudentDataAcquisition(Protocol):
    """只读数据获取协议（External Source → RawStudentDataSnapshot）。

    实现（Offline / 未来 Live）必须：
    - acquire(student_hash) -> RawStudentDataSnapshot：获取 + sanitize +
      provenance，只读；
    - 错误按 AcquisitionError 体系（NOT_FOUND / INVALID_HASH /
      UNAVAILABLE / SANITIZATION）向上传播；
    - 零写入、零网络（offline）、零 CAS / 零 Cookie / 零登录（本 Commit）；
    - 不计算 GPA / 风险 / 毕业判定 / 规划（那属于 Academic Core）。
    """

    def acquire(self, student_hash: str) -> RawStudentDataSnapshot:
        """student_hash → RawStudentDataSnapshot（只读；错误按 code 契约传播）。"""
        ...

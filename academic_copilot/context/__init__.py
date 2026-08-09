"""Academic Copilot Context Layer（Commit 25 — Academic Copilot Context Layer）。

把三层只读资产组合为**稳定、只读、确定性**的 AcademicCopilotContext：

    Student Profile      （student_profile 层：StudentAcademicProfile）
  + Academic Knowledge   （knowledge_dataset + academic_view 层：
                          AcademicProfile 只读视图）
  + Academic Intelligence（intelligence 层：AcademicInsight）
  → AcademicCopilotContext（frozen；context_hash 时间无关、可复现）

- model.py     AcademicCopilotContext（不可变）+ compute_context_hash
- builder.py   AcademicContextBuilder（build / build_for_student，
               复用 ProfileBuilder + AcademicViewService，不重写规则）

定位：**只读上下文组合层**。零写入、零状态流转：不修改成绩 / 培养方案 /
registry / release / audit / ADE；无 Agent / 无 LLM / 无 RAG / 无向量数据库；
不 import ADE（鸭子类型输入）。上层（kernel / mcp）组合本层做上下文查询。
"""

from academic_copilot.context.builder import AcademicContextBuilder
from academic_copilot.context.model import (
    AcademicCopilotContext,
    compute_context_hash,
)

__all__ = [
    "AcademicContextBuilder",
    "AcademicCopilotContext",
    "compute_context_hash",
]

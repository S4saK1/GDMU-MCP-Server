"""Academic Intelligence Layer（Commit 23）。

- model.py     AcademicRiskLevel / GpaClass / AcademicInsight（确定性输出 +
               时间无关 insight_hash；纯数据契约）
- analyzer.py  AcademicAnalyzer / KnowledgeContext（第一版确定性规则引擎：
               GPA 分类 + 毕业风险（必修学分 / 核心课程 / GPA 异常下降）；
               禁止 LLM、禁止自动修改数据、禁止自动选课）

定位：面向学生的**只读**学业智能层——输入 student profile + knowledge
context，输出 AcademicInsight；零写入、零状态流转、不触碰 ADE、不参与
毕业判定（毕业状态只回声 ADE 判定）。
"""

__version__ = "1.0.0"

from academic_copilot.intelligence.analyzer import (
    AcademicAnalyzer,
    KnowledgeContext,
    classify_gpa,
    compute_gpa,
)
from academic_copilot.intelligence.model import (
    AcademicInsight,
    AcademicRiskLevel,
    GpaClass,
    compute_insight_hash,
)

__all__ = [
    "AcademicAnalyzer",
    "AcademicInsight",
    "AcademicRiskLevel",
    "GpaClass",
    "KnowledgeContext",
    "classify_gpa",
    "compute_gpa",
    "compute_insight_hash",
]

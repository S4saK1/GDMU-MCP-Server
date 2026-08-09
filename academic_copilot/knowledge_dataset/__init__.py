"""Academic Knowledge Dataset 层（Commit 23）。

结构化学术知识包：数据（data/knowledge）→ 模型（model）→ 加载（loader）
→ 校验（validator）→ 运行时查询（query）。

定位：**知识数据层**——只读数据集 + 校验 + 转换；不修改 registry / release /
gate / ADE 的任何逻辑，不参与任何毕业判定。上层（scripts / tests）组合
本层与既有治理层（Registry → Release → Gate → Compile → Kernel）。
"""

from academic_copilot.knowledge_dataset.loader import DatasetLoader, DatasetLoadError
from academic_copilot.knowledge_dataset.model import (
    KNOWN_RULE_TYPES,
    Course,
    GraduationModule,
    GraduationRule,
    MajorKnowledgePackage,
)
from academic_copilot.knowledge_dataset.query import RuntimeKnowledgeQuery
from academic_copilot.knowledge_dataset.registry import (
    REQUIRED_ARTIFACT_TYPES,
    build_artifact_payloads,
    register_missing_package,
    register_package,
)
from academic_copilot.knowledge_dataset.validator import (
    DatasetValidator,
    ValidationReport,
)

__all__ = [
    "KNOWN_RULE_TYPES",
    "REQUIRED_ARTIFACT_TYPES",
    "Course",
    "DatasetLoadError",
    "DatasetLoader",
    "DatasetValidator",
    "GraduationModule",
    "GraduationRule",
    "MajorKnowledgePackage",
    "RuntimeKnowledgeQuery",
    "ValidationReport",
    "build_artifact_payloads",
    "register_missing_package",
    "register_package",
]

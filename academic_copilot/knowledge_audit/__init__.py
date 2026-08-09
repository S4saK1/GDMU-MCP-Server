"""Knowledge Audit — 知识审计层（Commit 18 / Commit 22）。

- model.py       AuditEventType / AuditEvent（确定性 event_id +
                 success 归一化；不可变事件模型）
- repository.py  AuditRepository（SQLite knowledge_audit.sqlite：
                 **只追加**，禁止 update/delete，不可变审计日志）
- service.py     KnowledgeAuditService（record_gate_result /
                 record_accuracy_report / record_release_event /
                 record_compile_gate / record_artifact_status /
                 record_release_supersede / record_release_rollback /
                 get_history）
- provenance.py  KnowledgeProvenanceService（Commit 22：**只读聚合**
                 Audit Event Stream → Knowledge Provenance Graph，
                 确定性 provenance_hash，零写入）

定位：治理层**观察者**——记录 Gate 执行历史 / Release 使用审计 /
Accuracy 质量登记；只追加、只读查询，**绝不反向影响 Gate / Accuracy /
Release，不参与任何毕业判定、不触碰 ADE**。
"""

__version__ = "1.0.0"

from academic_copilot.knowledge_audit.model import (
    AuditEvent,
    AuditEventType,
    compute_event_id,
    event_from_dict,
)
from academic_copilot.knowledge_audit.provenance import (
    KnowledgeProvenance,
    KnowledgeProvenanceService,
    compute_provenance_hash,
)
from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_audit.service import KnowledgeAuditService

__all__ = [
    "AuditEvent",
    "AuditEventType",
    "AuditRepository",
    "KnowledgeAuditService",
    "KnowledgeProvenance",
    "KnowledgeProvenanceService",
    "compute_event_id",
    "compute_provenance_hash",
    "event_from_dict",
]

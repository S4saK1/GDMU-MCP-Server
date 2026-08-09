"""Knowledge Governance Layer（Commit 13 / 14）。

- model.py             KnowledgeArtifact / ArtifactType(PLAN/SEMANTIC/SEED/COVERAGE/ACCURACY)
                       / ArtifactStatus(DRAFT/REVIEWING/APPROVED/DEPRECATED) + 确定性哈希
- repository.py        SQLite 知识资产仓库（knowledge_registry.sqlite）
- service.py           登记 / manifest / 版本校验
- release.py           KnowledgeRelease / ReleaseStatus(RELEASED/ROLLED_BACK)（Commit 14）
- release_repository.py SQLite 知识发布仓库（knowledge_release.sqlite）
- release_service.py   发布校验 / publish / rollback（Commit 14）

定位：知识资产版本治理 + 发布管理。只登记与审计 pipeline + accuracy 产物、
打包已 APPROVED 资产为发布；**不修改产物内容、不参与任何毕业判定、
不自动批准任何资产、不自动发布**。
"""

__version__ = "1.1.0"

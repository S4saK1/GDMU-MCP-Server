# ADR-0019: Audit Snapshot Contract

- **Status**: Accepted
- **Date**: 2026-08-05
- **Deciders**: ACF 架构组
- **Supersedes**: ADR-0008 (Snapshot Contract — extended)
- **Related**: ADR-0017 (Decision Context), ADR-0018 (Evaluation Architecture)

---

## Context

Decision Engine 能回答"是否满足规则"，但毕业审核需要回答"为什么满足/不满足？缺什么？风险在哪？下一步做什么？"。

Audit Snapshot 是这种解释能力的载体——类似 Git commit，冻结某一次审核的全部上下文和结论。

## Decision

### AuditSnapshot 模型

```python
@dataclass(frozen=True)
class AuditSnapshot:
    snapshot_id: str           # SHA256 of all content
    context_hash: str          # links to DecisionContext
    program_id: str
    student_id: str

    # Coverage
    coverage: CoverageReport

    # Evidence graph
    evidence_chain: list[EvidenceLink]

    # Risk
    risk_level: str            # LOW | MEDIUM | HIGH | CRITICAL
    risk_factors: list[str]

    # Metadata
    audit_version: str = "1.0"
    created_at: str
```

### Immutable — 审核结果不可修改

AuditSnapshot 一旦生成，永不修改。新的审核 = 新的 Snapshot。这和 Compiler 的 Reproducible Build 原则一致。

### Audit Replay

```python
def replay(snapshot: AuditSnapshot) -> DecisionResult:
    """从 AuditSnapshot 重建原始 DecisionResult — 验证一致性."""
```

### Non-goal

AuditSnapshot 不包含：
- 毕业建议（"可以毕业/不可以毕业"）——那是 Copilot 的职责
- 学生个人信息（姓名、班级等）——只引用 student_id

## Consequences

**正面**：
- "为什么去年缺两门课现在又通过？" → replay 两个 Snapshot，比较差异
- 审核历史不可变 → 可审计、可追溯
- 与 Git commit 概念一致 → 工程团队容易理解

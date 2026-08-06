# ADR-0017: Decision Context Contract

- **Status**: Accepted
- **Date**: 2026-08-05
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0008 (Snapshot Contract), ADR-0016 (Compiled Rule Model)

---

## Context

ADE 三条知识链已完整：`PDF→Compiler→TrainingProgram`、`CEL→Compiler→CompiledRule`、`Transcript→?→Snapshot`。但第三条缺少一个关键层：学生事实、培养方案、规则三者的汇合点。

如果 Rule Engine 直接访问 Repository、查询数据库、解析 CEL——它将成为新的泥球。这和 Compiler 不做增量、Matcher 不解析规则的原因一致。

## Decision

### 核心原则

> **Rule Engine 接收 DecisionContext，不访问任何外部资源。**

```python
@dataclass(frozen=True)
class DecisionContext:
    """Frozen input for Rule Engine — NEVER query DB, parse CEL, or load PDF."""

    student_id: str
    program_id: str

    transcript: TranscriptSnapshot     # student fact
    training_program: ProgramContext   # program requirement
    rules: RuleBundle                  # compiled rules

    context_hash: str                  # SHA256 of all inputs
```

### Rule Engine 契约

```python
class RuleEngine:
    """Evaluates compiled rules against a decision context.

    PROHIBITED:
      - import sqlite3
      - query database
      - parse CEL text
      - load PDF/JSON from filesystem
    """
    def evaluate(self, context: DecisionContext) -> DecisionResult:
        ...
```

### Transcript — 第三条管线

```
教务成绩 → TranscriptLoader → TranscriptSnapshot → Repository
              ↑ 纯函数
```

Transcript 模型与 TrainingProgram 对齐——字段冻结、不可变、版本可追溯。

### 三条管线汇合点

```
TrainingProgram (Repository) ───┐
                                  │
CompiledRule (RuleRepository) ───┼──→ DecisionContext → RuleEngine → DecisionResult
                                  │
Transcript (TranscriptRepo) ─────┘
```

## Consequences

**正面**：
- Rule Engine 永远不碰外部资源——可测试、可缓存、可版本锁定
- DecisionContext 是纯数据聚合——换数据源（API/DB/文件）不改 Engine
- 三条管线最终汇入一个确定性上下文——架构对称性完成
- context_hash 提供全量输入的可追溯身份

**负面**：
- 每次评估需要显式聚合所有输入——增加调用复杂度
- Transcript 模型需要独立维护

## References

- [ADR-0008: Snapshot Contract](./ADR-0008-snapshot-contract.md)
- [ADR-0016: Compiled Rule Model](./ADR-0016-compiled-rule-model.md)

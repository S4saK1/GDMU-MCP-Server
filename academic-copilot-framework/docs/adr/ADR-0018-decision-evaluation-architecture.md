# ADR-0018: Decision Evaluation Architecture

- **Status**: Accepted
- **Date**: 2026-08-05
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0016 (Compiled Rule), ADR-0017 (Decision Context)

---

## Context

DecisionContext 已经汇聚三条管线。下一步是实现 RuleEngine——但它不应该成为新的大泥球。

如果将学分判断、课程匹配、模块计算、特殊要求全部塞进 RuleEngine.evaluate()，结果和当初 Compiler 不做分层一样——一个巨大的不可测试函数。

## Decision

### 核心原则

> **RuleEngine 负责调度，不负责领域计算。**

```
DecisionContext
     ↓
RuleEngine (调度器)
     │
     ├── CreditEvaluator    ← 学分规则
     ├── CourseEvaluator    ← 课程匹配
     └── ModuleEvaluator    ← 模块要求
     ↓
DecisionResult + Evidence
```

### RuleEngine 契约

```python
class RuleEngine:
    """Evaluates all rules in a DecisionContext.

    SCHEDULING ONLY — dispatches to domain evaluators.
    Never contains credit math, course matching, or module logic.
    """
    def evaluate(self, context: DecisionContext) -> DecisionResult: ...
```

### Evaluator 契约

```python
class CreditEvaluator:
    """Evaluates credit-related rules (totalCredits >= N, module[X].credits >= N)."""
    def evaluate(self, rule: CompiledRule, context: DecisionContext) -> RuleResult: ...
```

每个 Evaluator 只处理一种规则类别，纯函数，不访问外部资源。

### RuleResult + Evidence

```python
@dataclass(frozen=True)
class RuleResult:
    rule_id: str       # which CompiledRule was evaluated
    status: str        # PASS | FAIL
    expected: float    # what the rule requires
    actual: float      # what the transcript has
    evidence: list[Evidence]  # supporting data

@dataclass(frozen=True)
class Evidence:
    evidence_type: str          # COURSE | CREDIT | MODULE
    description: str
    value: dict                 # {course: ..., credits: ..., grade: ...}
```

### v0.1 范围

第一阶段仅支持三种规则类型：Credit Requirements, Course Requirements, Module Requirements。

方向选择、替代课程、复杂先修关系保留到 M4.4 Course Ontology。

## Consequences

**正面**：
- RuleEngine 永不膨胀——新增规则类型只需新增 Evaluator
- 每个 Evaluator 独立可测——输入 Rule + Context，输出 RuleResult
- Evidence 与决策同步生成——Audit 不需要重新计算
- 和 Compiler 的分层设计一致——架构内部对称

**负面**：
- Evaluator 的规则分发依赖 CompiledRule.category，分类错误会导致规则未评估
- 多 Evaluator 联合评估（如方向选择）需要后续扩展

## References

- [ADR-0016: Compiled Rule Model](./ADR-0016-compiled-rule-model.md)
- [ADR-0017: Decision Context Contract](./ADR-0017-decision-context-contract.md)

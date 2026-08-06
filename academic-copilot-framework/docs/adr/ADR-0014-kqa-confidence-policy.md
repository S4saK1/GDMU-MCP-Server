# ADR-0014: KQA Confidence Policy & Quality Gates

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0012 (Knowledge Quality Assurance)

---

## Context

ADR-0012 定义了 KQA 评分机制（0-100，≥90 高置信度、70-89 中置信度、<70 低置信度）。但评分阈值本身也是可配置的——如果未来调整阈值（如从 70 提高到 80），历史已入库的 TrainingProgram 会出现"昨天能进 Rule Engine，今天不能进"的漂移问题。

更本质的问题：**KQA score 是动态计算的，但 quality_status 应该是持久化的状态迁移，不是每次查询时重新评判。**

这类似于 CI/CD 中的 Quality Gate——一旦通过，状态锁定；阈值变更不影响已通过的构建。

## Decision

### 1. Quality Gate 阈值 ADR 化

以下阈值冻结为 ADR，不再随配置浮动：

```yaml
quality_gates:
  READY:
    score_min: 90
    blocking_issues: 0       # 不能有 severity=error 的 issue
    description: "可直接进入 Rule Engine"

  ACCEPT_WITH_WARNING:
    score_min: 70
    score_max: 89
    description: "可入库但 Rule Engine 需标记置信度"

  REVIEW_REQUIRED:
    score_max: 69
    description: "需人工复核，不可进入 Rule Engine"
```

### 2. quality_status 持久化，不动态计算

```python
# ❌ 错误：每次都重新算
if kqa_score >= 70:
    allow_audit = True

# ✅ 正确：状态迁移后持久化
if entry.quality_status == QualityStatus.READY:
    allow_audit = True
```

Registry 中的每个 ProgramEntry 在通过 KQA 后，`quality_status` 写入并锁定。后续阈值调整不影响历史数据。

### 3. Knowledge Promotion Gate（状态迁移）

AD-0012 的 Pipeline 中增加明确的 Promotion Gate：

```
Compiler → Knowledge Intake → Identity → Layout → KQA → Promotion → Registry
```

Promotion 是一个显式的状态迁移步骤：

```
COMPILED          ← Compiler 输出 JSON
    ↓
VALIDATED         ← Validator 通过
    ↓
KQA_COMPLETED     ← KQA 评分完成
    ↓
PROMOTED          ← Promotion Gate 判定通过
    ↓
RULE_ENGINE_READY ← 可进入 Rule Engine
```

状态机不允许跳级，也不允许降级（除非手动触发 Re-evaluation）。

### 4. KQAResult 输出 quality_status

`knowledge_quality.json` 增加 `quality_status` 字段：

```json
{
  "knowledge_quality": {
    "score": 96,
    "quality_status": "READY",
    "confidence_level": "high",
    "issues": [...]
  }
}
```

`quality_status` 由 Gate 判定，不是由 `confidence_level` 映射（两者可能不一致——例如 score=85 是 medium confidence 但 quality_status 是 ACCEPT_WITH_WARNING）。

### 5. 阈值变更走 RFC

任何 Quality Gate 阈值的变更必须通过 RFC 提案，包含：
- 变更原因
- 对历史已入库程序的影响分析
- 是否需要重新评估所有已 PROMOTED 条目

## Consequences

**正面**：
- 阈值冻结 → 历史数据不会因为配置变更而"漂移"
- quality_status 持久化 → Registry 可以直接过滤 `WHERE quality_status='READY'`
- Promotion Gate 显式化 → 状态迁移可审计、可追溯
- 与 CI/CD Quality Gate 概念一致 → 工程团队容易理解

**负面**：
- 阈值变更需要 RFC 流程 → 降低了灵活性
- 需要维护 Promotion 状态机 → 增加代码复杂度
- quality_status 和 confidence_level 可能不一致 → 需要文档说明区别

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 阈值作为可配置参数 | 历史数据漂移风险——今天 READY 明天 REVIEW_REQUIRED |
| quality_status = confidence_level | confidence_level 是连续值的离散化（high/medium/low），quality_status 是 Gate 判定（READY/ACCEPT/REVIEW）。两者粒度不同 |
| 不设 Promotion Gate | 无 Promotion 则无显式状态迁移——无法回答"这个程序什么时候被认定可以进入 Rule Engine" |

## References

- [ADR-0012: Knowledge Quality Assurance](./ADR-0012-knowledge-quality-assurance.md)
- [ADR-0013: Program Identity Lifecycle](./ADR-0013-program-identity-lifecycle.md)

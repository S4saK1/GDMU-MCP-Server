# ADR-0003: Validation 必须在 Analysis 之前

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None

---

## Context

数据从教务系统获取后，是直接交给 Analysis Engine 分析，还是先经过校验？

两种模式：
1. **先分析，后校验**：Analyzer 消费原始数据，输出结果时附带校验警告
2. **先校验，后分析**：Validation Layer 先检查数据质量，通过后才进入 Analyzer

## Decision

**Validation 必须在 Analysis 之前。校验不通过 → 终止分析，不传播脏数据。**

```
MCP Tool → Validation Layer → [通过] → Snapshot Builder → Analysis Engine
                              [不通过] → Fail Engine → 终止 + 告知用户
```

理由：
- 学分总和不一致（成绩累加 148 ≠ 教务系统 150）→ 所有后续分析都是错的
- 课程重复 → 学分重复计算 → 误判"已满足毕业条件"
- 必填字段缺失 → Analyzer 可能崩溃或输出不确定结果
- 脏数据进入分析引擎后，溯源困难——不知道是数据问题还是算法问题

## Consequences

**正面**：
- 数据质量在入口处保证，Analyzer 可以假设输入总是合法的
- 减少 Analyzer 中的防御代码——不需要在每个 Analyzer 中重复校验
- 失败原因明确——是数据问题而非算法问题

**负面**：
- 校验过于严格可能导致"过度拒绝"——合法但非预期的数据被拦截
- 新增校验规则需要同步更新阻断策略

**缓解**：
- 校验分三级：P0 阻断（学分不一致、字段缺失、重复课程）、P1 警告（方案过期、格式异常）、P2 提示（学期缺失）
- P1/P2 不阻断流程，仅降 confidence

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| Analyzer 内部校验 | 每个 Analyzer 重复校验代码；部分 Analyzer 可能遗漏 |
| 不校验，依赖教务系统数据质量 | 教务系统数据存在已知质量问题（字段缺失、学分不一致） |
| 异步校验 | 校验是同步阻断操作，异步无意义——脏数据不可进入分析 |

## References

- 架构设计文档 §10 Validation Layer
- 架构设计文档 §23 Failure Strategy

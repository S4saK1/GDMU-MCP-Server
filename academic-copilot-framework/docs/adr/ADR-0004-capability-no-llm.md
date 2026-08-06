# ADR-0004: Capability Layer 不直接调用 LLM

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None

---

## Context

Capability Layer 封装了原子业务能力（GetTranscript、MatchCourse、CalculateCredit 等）。问题是：这些 Capability 应该直接调用 LLM 来增强效果吗？

例如：`MatchCourse` 中，如果课程代码和名称都无法精确匹配，是否应该调用 LLM 来做模糊语义匹配？

## Decision

**Capability Layer 不直接调用 LLM。所有 Capability 必须是不依赖 LLM 的纯函数或确定性程序。**

理由：
- Capability 是可组合的积木——如果其中一个积木依赖 LLM，整个链条的行为不确定
- 不同 LLM 对同一输入可能产生不同输出——破坏"相同输入→相同输出"原则
- Capability 被 Planner、Analyzer、Snapshot Builder 等多处复用——LLM 调用成本会被放大
- 模糊匹配由 Curriculum Parser 的别名表 + 规则引擎处理，不依赖 LLM

## Consequences

**正面**：
- Capability 100% 可测试——单元测试不依赖外部模型
- Capability 行为可预测——给定相同输入，永远返回相同输出
- 成本可控——不产生额外的 LLM token 消耗

**负面**：
- 某些"常识性"匹配（如"高数"= "高等数学"）需要人工维护别名表
- 无法利用 LLM 的语义理解能力处理边缘情况

**缓解**：
- 别名表渐进式完善——每次 unmatched 反馈 → 人工补充 → 下次自动匹配
- Curriculum Parser 的模糊匹配 + 学分校验可覆盖大部分场景
- Policy Layer 确保低匹配率时降低 confidence 并醒目提示

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| Capability 调用 LLM 做模糊匹配 | 相同输入不同模型输出不同，破坏可复现性；token 成本不可控 |
| 混合模式：精确匹配用程序，模糊用 LLM | 边界模糊，何时"降级到 LLM"难以定义；LLM 输出不可靠 |

## References

- 架构设计文档 §7 Capability Layer
- 架构设计文档 §11 Curriculum Parser
- 架构设计文档 §16 Policy Layer

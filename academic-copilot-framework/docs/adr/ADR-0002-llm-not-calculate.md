# ADR-0002: LLM 不负责业务计算

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None

---

## Context

在 Agent 系统中，LLM 可以承担多种角色：计算者、规划者、解释者、交互者。需要明确 LLM 在 ACF 中的边界。

核心问题：LLM 应该参与学分统计、GPA 计算、毕业资格判定吗？

## Decision

**LLM 不参与任何业务计算。LLM 的角色严格限定为：规划者（通过 Planner 编排任务）+ 解释者（通过 Explain Engine 的结果转述）+ 交互者（自然语言对话）。**

所有计算——学分统计、GPA、课程匹配、毕业判定、风险评估——由确定性程序完成。LLM 接收结构化 JSON，转述为自然语言。

```
❌ 错误模式：LLM 收到成绩列表 → LLM 自行累加学分 → LLM 输出"你还差 26 学分"
✅ 正确模式：LLM 调用 CreditAnalyzer → 收到 { missing: 26 } → LLM 输出"你还差 26 学分"
```

## Consequences

**正面**：
- 消除 LLM 计算幻觉风险——数学计算永远由程序执行
- 不同模型（GPT/Claude/Gemini）行为一致——都不参与计算
- 即使没有 AI，Graduation Analyzer 依然可以独立运行并输出结果
- LLM 可替换——换模型不影响分析结果

**负面**：
- 需要多一层 Planner 编排
- 简单查询也要走 Analyzer 而非 LLM 直接回答

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| LLM 参与计算 + Prompt 约束 | 不同模型 Prompt 执行能力不同，不可靠 |
| LLM 计算 + 结果校验 | 校验只能发现错误，不能防止错误 |
| LLM 直接调用 Tool 并分析 | Tool 返回格式不统一，LLM 解读可能出错 |

## References

- 架构设计文档 §2 层间隔离原则
- 架构设计文档 §20 幻觉防御体系

# ADR-0005: Academic Decision Engine 的身份与边界

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None

---

## Context

在经历三轮架构评审后，原"培养方案知识库"的设计范围不断扩大——加入 Compiler、Matcher、Audit、Knowledge Graph、Execution Graph、Validation Pipeline 等 14 个模块。它已经不是一个"知识库"，而是一个完整的学业决策引擎。需要正式定义其身份、边界和 v0.1 的最小范围。

## Decision

**将项目正式命名为 Academic Decision Engine (ADE)**，并定义以下边界：

### ADE 是什么

```
ADE 是一个确定性计算引擎。
输入：Transcript（成绩单）+ TrainingProgram（培养方案）+ GraduationRules（毕业规则）
输出：StudentSnapshot（学生学业快照，含 reason + evidence + provenance）

核心契约：
  - 所有输出值均可追溯到输入数据源
  - 相同输入 → 相同输出（纯函数语义）
  - 不确定时输出 UNKNOWN，不猜测
```

### ADE 不是什么

| ❌ 不是 | ✅ 实际是 |
|---------|----------|
| 知识库（Knowledge Base） | 决策引擎（Decision Engine）——计算 > 存储 |
| AI 项目 | 确定性系统 + AI 交互层——AI 只做语言 |
| 毕业审核工具 | 学业评估平台——支撑毕业/考研/保研/转专业等多场景 |
| MCP 的替代品 | MCP 的上游——MCP 获取数据，ADE 基于数据决策 |

### 三层架构边界

```
┌──────────────────────────────────────┐
│  Layer 3:  Academic Copilot (LLM)    │
│  职责: 自然语言交互 · 总结 · 建议      │
│  输入: StudentSnapshot (只读)         │
│  禁止: 计算 · 猜测 · 构造数据          │
├──────────────────────────────────────┤
│  Layer 2:  Academic Decision Engine   │
│  职责: 确定性学业决策                  │
│  输入: 原始数据 (from MCP + Compiler)  │
│  输出: StudentSnapshot               │
│  性质: 纯函数管道                      │
├──────────────────────────────────────┤
│  Layer 1:  MCP / Compiler (Data)      │
│  职责: 获取真实数据                    │
│  输出: 结构化原始数据 (Transcript 等)   │
│  性质: I/O 层                         │
└──────────────────────────────────────┘
```

### v0.1 最小范围：六个模块

```
Phase A:  Compiler MVP        → PDF → 第一份 JSON
Phase B:  Knowledge Database  → JSON + SQLite
Phase C:  Schema Validator    → V-S01~V-S06
Phase D:  Matcher             → P1→P5
Phase E:  Audit Engine        → Module→Credit→CEL→Special
Phase F:  Snapshot Builder    → reason + evidence + provenance
```

v0.1 不包含：Knowledge Graph、Execution Graph、Typed Capability、Capability Cache、MCP Adapter。这些留到 v0.2~v0.4。

### v0.1 目标

> "准确判断一个学生是否满足毕业要求——基于临床医学 2023 版培养方案。"

验收标准：
- 1 个专业（临床医学）完整培养方案录入
- 10 个模拟学生成绩单（覆盖：正常毕业/缺学分/挂科/替代课/重修通过 等场景）
- 10/10 人工验证一致

## Consequences

**正面**：
- 明确 ADE 的身份不是"知识库"，避免开发者误解其职责
- 三层边界清晰：MCP 获取数据，ADE 计算决策，LLM 做语言交互
- v0.1 只有 6 个模块，可在一个迭代周期内交付

**负面**：
- 项目重命名需要更新已有文档和代码中的引用
- 三层边界需要被所有开发者理解和遵守

## References

- [ADE 架构设计文档 v3.0](../../../../docs/training-program-kb-architecture.md)
- [ACF v3.1 Final 架构文档](../../../../docs/architecture-design.md)
- RFC-0001: Domain Entities

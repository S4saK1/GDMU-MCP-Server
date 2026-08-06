# ADE 待办清单（当前阶段）

> 当前阶段：**M4.6 Production Hardening**（仓库边界 / 运行时确定性 / 性能基线 / 快照回放）
>
> 已达成基线：M4.5 Rule Integration 完成 —— Matcher 已接入 Decision Engine，Rule Accuracy 46% → 90%。

| Priority | Epic | 任务 | 目标 | 状态 |
|---|---|---|---|---|
| P0 | Production Hardening | Repository Boundary Audit | 禁止业务层直接访问 SQLite/JSON | ☐ |
| P0 | Production Hardening | Runtime Determinism Audit（ADR-0026） | 消除所有非确定性来源 | ☐ |
| P0 | Production Hardening | Performance Benchmark | 建立性能基线 | ☐ |
| P0 | Production Hardening | Snapshot Replay Engine | 支持历史审核结果回放 | ☐ |
| P0 | Production Hardening | AuditSnapshot Diff | 输出两个快照之间的差异 | ☐ |
| P1 | Rule Quality | Rule Coverage Analyzer | 找出未覆盖和低覆盖规则 | ☐ |
| P1 | Rule Quality | Explainability（RuleTrace） | 增强规则解释能力 | ☐ |
| P1 | Multi-major | 临床医学完整接入 | 第二专业端到端验证 | ☐ |
| P1 | Multi-major | 医学检验/影像/口腔逐步接入 | 扩大知识覆盖面 | ☐ |
| P2 | Release Engineering | ade doctor 健康检查命令 | 一键检查系统状态 | ☐ |
| P2 | Release Engineering | CI Benchmark Pipeline | 自动运行验证、Benchmark 和报告 | ☐ |
| P2 | Release Engineering | Release Candidate（RC1） | 形成可发布版本 | ☐ |

---

### 使用约定

- 每次对话开始时查看本文件，优先处理 P0。
- 任务完成后把对应行状态改为 ✅ 并简述结果。
- 新增阶段任务时在此追加，保持 Priority / Epic / 任务 / 目标四列完整。

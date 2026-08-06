# ADR-0030: Academic Copilot Interface

- **Status**: Accepted
- **Date**: 2026-08-06
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0019 (Audit Snapshot), ADR-0026 (Deterministic Runtime), ADR-0027 (Student Academic State Model), ADR-0028 (What-if Simulation), ADR-0029 (Academic Recovery Planner)

---

## Context

学生智能层已具备：状态模型（5.1）、风险（5.2）、模拟（5.3）、补救规划（5.4）。现在需要一个统一查询层，把自然语言式问题路由到这些能力，并保证：

1. Copilot 不拥有业务逻辑（不算学分、不判毕业、不生成规则）。
2. 所有回答 Evidence-backed，可追溯到具体引擎产物。
3. LLM 只能负责表达，不负责判断。
4. 保持 ADE 的确定性传统：同一学生 + 同一查询 + 同一上下文，10 次运行 response_hash 一致。

## Decision

### 1. 包结构

```
packages/ade/copilot/
├── models.py    # CopilotQuery（frozen + query_hash）
├── intent.py    # QueryIntent（6 种固定意图）+ 确定性关键词映射
├── context.py   # CopilotContext + CopilotContextBuilder（调用决策/审计引擎）
├── service.py   # AcademicCopilot.answer(query, context)
├── response.py  # CopilotResponse（facts/evidence/actions/sources/decision + response_hash）
└── explain.py   # 确定性模板渲染（人类语言）
```

### 2. Query -> Intent（第一版固定六种）

| 意图 | 示例问题 |
|------|----------|
| `GRADUATION_STATUS` | 我还能毕业吗？ |
| `RISK_EXPLANATION` | 为什么风险高？ |
| `MISSING_REQUIREMENTS` | 我还缺什么？ |
| `WHAT_IF_ANALYSIS` | 补医学统计学会怎样？ |
| `RECOVERY_PLAN` | 我应该先修什么？ |
| `PROGRESS_SUMMARY` | 我现在进度如何？ |

`detect_intent()` 是确定性的关键词映射（表达层）；LLM 未来可替换映射器，但永远不能替换意图背后的域逻辑。

### 3. Context Builder（Task 2）

`CopilotContextBuilder.build(...)` 显式调用：

- `run_decision`（DecisionEngine）→ `run_audit`（AuditEngine）→ `AuditSnapshot`
- 复用 MatcherService + ProgressBuilder（5.1）+ RiskAnalyzer（5.2）
- 可选 `include_plans=True` 时调用 `RecoveryPlanner`（5.4）

输出 `CopilotContext`：frozen，`context_hash` 确定性，组合 StudentProfile / AcademicProgress / RiskAssessment / AuditSnapshot / transcript / plans。不存原始学号。

### 4. Service（Task 3）

`AcademicCopilot.answer(query, context) -> CopilotResponse`：

- `GRADUATION_STATUS` / `RISK_EXPLANATION` / `MISSING_REQUIREMENTS` / `PROGRESS_SUMMARY`：只读取预计算域对象，**不自行判断**。
- `WHAT_IF_ANALYSIS`：必须调用 `WhatIfSimulator`（5.3）。
- `RECOVERY_PLAN`：必须调用 `RecoveryPlanner`（5.4）。

禁止：自己计算学分、自己判断毕业、自己生成规则。

### 5. Response（Task 4）

```json
{
  "type": "GRADUATION_STATUS",
  "summary": "当前无法毕业",
  "facts": ["缺少毕业实习", "缺少2学分"],
  "evidence": ["audit_snapshot:...", "risk_assessment:..."],
  "actions": [],
  "sources": [{"kind": "audit_snapshot", "id": "..."}],
  "decision": {"status": "FAIL", "snapshot_id": "..."},
  "response_hash": "..."
}
```

所有回答必须携带 Evidence + Source + Decision；`response_hash` 为规范化 JSON 的 SHA-256。

### 6. Explain Renderer（Task 5）

确定性模板：风险等级映射「高/中/低」，证据类型映射「缺少课程 / 学分缺口 / 要求未满足 / 未安排」，动作映射「补修 / 重修 / 安排」。LLM 只允许在此基础上改善表达。

### 7. 冻结原则

| 规则 | 含义 |
|------|------|
| Copilot 不拥有业务逻辑 | 所有判断来自 Decision/Audit/Simulation/Planner 产物 |
| Copilot 不修改 ADE Domain | 输入冻结对象全程不可变 |
| 所有回答必须 Evidence-backed | evidence + sources + decision 恒非空 |
| LLM 只能负责表达 | intent 映射与渲染可被 LLM 改善，判定不可被 LLM 替代 |
| Query → Intent → Domain Service | 固定路由，无隐式分支 |

### 8. 架构边界

`copilot/` 内禁止：`import sqlite3`、`import RuleCompiler`、直接读取 JSON（`json.load` / `read_text`）、直接计算毕业。

### 9. Benchmark

`validation/benchmarks/copilot_v1/`：10 个案例覆盖六种意图（含毕业 FAIL/PASS、风险高/低、What-if 补课/删实习、规划/带期限规划），`run.py` 输出 `metrics.json` / `report.md` / `response_hashes.txt`；`validation/tests/test_copilot_benchmark.py` 固化案例与架构边界检查。

## Consequences

### 正面

- 查询层零业务逻辑：可审计、可测试、可确定。
- 所有回答带证据与来源，可追溯回引擎产物。
- 确定性由 response_hash 锁定（同学生 + 同查询 + 同上下文 10 次一致）。

### 负面

- 关键词意图映射对未收录的措辞会落到默认意图，需要维护关键词表。
- What-if / 规划意图每次回答都会重跑模拟/规划（结果确定性但非零成本）。
- 模板渲染是硬编码中文表达，多语言需要额外渲染层。

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| Copilot 直接算学分/判毕业 | 违反「不拥有业务逻辑」，不可审计 |
| 用 LLM 直接生成回答 | 判定不可确定、不可解释 |
| Copilot 直接读 JSON/SQLite | 违反 Repository 边界（ADR-0026） |
| 每个意图自建数据通路 | 违反复用既有引擎 |

## References

- [ADR-0026: Deterministic Runtime](./ADR-0026-deterministic-runtime.md)
- [ADR-0027: Student Academic State Model](./ADR-0027-student-academic-state-model.md)
- [ADR-0028: What-if Simulation](./ADR-0028-what-if-simulation.md)
- [ADR-0029: Academic Recovery Planner](./ADR-0029-academic-recovery-planner.md)
- Benchmark: `validation/benchmarks/copilot_v1/`

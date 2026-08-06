# ADR-0029: Academic Recovery Planner

- **Status**: Accepted
- **Date**: 2026-08-06
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0019 (Audit Snapshot), ADR-0026 (Deterministic Runtime), ADR-0027 (Student Academic State Model), ADR-0028 (What-if Simulation)

---

## Context

有了学生状态（ADR-0027）与模拟引擎（ADR-0028）之后，需要自动找出「最优补救路径」。ADE 的核心原则始终是 Compiler First、Evidence First、Deterministic First，因此第一版不做 AI 推荐、不做时间预测、不做成本优化——它是一个 **Constraint Search Engine**：枚举候选动作组合，全部通过模拟验证，再按冻结规则排序。

## Decision

### 1. 包结构

```
packages/ade/planner/
├── models.py     # RecoveryGoal / RecoveryPlan（均 frozen + 哈希）
├── actions.py    # AddCourseAction / RetakeCourseAction / ScheduleAction
├── evaluator.py  # 候选动作生成（AuditSnapshot.coverage -> actions）
├── planner.py    # RecoveryPlanner.generate / plan + rank_plans
└── result.py     # PlannerResult + NO_FEASIBLE_PLAN / PLANS_FOUND
```

### 2. 动作模型（第一版三种）

| 动作 | 映射的 SimulationOperation | 语义 |
|------|---------------------------|------|
| `ADD_COURSE` | ADD_COURSE | 补修一门课程（含学分） |
| `RETAKE_COURSE` | UPDATE_COURSE_STATUS(is_passed=True) | 重修已修但未通过的课程 |
| `SCHEDULE_INTERNSHIP` | ADD_COURSE(毕业实习) | 安排毕业实习 |

禁止：AI 生成、时间预测、成本优化。全部为确定性纯函数。

### 3. 候选生成（evaluator.py）

输入 `AuditSnapshot + CoverageReport`（可选：匹配器给出的缺失课程、失败课程），输出确定性动作元组：

- 含「实习」的要求 -> `ScheduleAction`
- 含「论文」的要求 -> `AddCourseAction(毕业论文（设计）)`
- 其余学分/模块缺口 -> 优先取该模块的缺失课程（`missing_by_module`），否则取第一个缺失课程；无可加课程则跳过
- 成绩单中未通过的课程 -> `RetakeCourseAction`

### 4. 规划流程（planner.py）

```
Current Snapshot
    -> 分析缺失要求（AuditSnapshot.coverage + MatcherService）
    -> 生成候选动作（evaluator）
    -> 按组合规模 1..max_actions 枚举（itertools.combinations）
    -> 每个组合 build_scenario 后调用 WhatIfSimulator.simulate
    -> 过滤 projected_snapshot.status == PASS
    -> rank_plans 排序 -> list[RecoveryPlan]
```

`max_actions` 来自 `RecoveryGoal.constraints`（如 `max_actions:3`），默认 4——这是「约束搜索」里唯一的剪枝参数，完全确定。

### 5. 排序规则（冻结）

1. 是否达到 PASS（不合格方案一律不返回）
2. 缺口减少数量（降序）
3. 新增学分最少（升序）
4. Action 数量最少（升序）
5. 并列时按 plan_hash 兜底，保证全序

禁止：随机、LLM、黑盒评分。

### 6. 冻结原则（不可谈判）

| 规则 | 含义 |
|------|------|
| Planner 不修改 Transcript | 输入快照与真实成绩单全程不可变 |
| Planner 只产生 Scenario | 每个候选 = `SimulationScenario`，通过 `WhatIfSimulator` 投影 |
| Planner 必须调用 Simulation | 任何 PASS 结论都来自一次真实模拟，绝不自行判定 |
| 每个 Plan 必须有 Evidence | `status_change` / `risk_change` / `simulation_hash` / `requirement_satisfied` |
| 排序规则确定性 | 固定 key 序列 + plan_hash 兜底 |

### 7. 哈希

- `RecoveryGoal.goal_hash` = SHA256(target_status, deadline, constraints)
- `RecoveryPlan.plan_hash` = SHA256(base_snapshot_hash, actions, final_simulation_hash, expected_result, evidence)；`plan_id` = 前 16 位
- `PlannerResult.plan_hash` = SHA256(base_snapshot_hash, goal, outcome, plans)

同一快照 + 同一目标运行 10 次，plan_hash 必须一致。

### 8. Benchmark

`validation/benchmarks/planner_v1/`：10 个案例（补修 1 门课、3 动作多模块、约束内无解、补论文、排实习、重修、模块课程映射、学分缺口、实习+论文、稀疏成绩单 4 动作），`run.py` 输出 `metrics.json` / `report.md` / `plan_hashes.txt`；`validation/tests/test_planner_benchmark.py` 把案例固化为回归测试。

## Consequences

### 正面

- 完全确定性、可解释：每个方案都附模拟哈希与证据链，可逐条追溯。
- 零绕过：Planner 不直接调用 Decision/Audit/Replay，任何结论都必须经过 Simulation Engine。
- 约束搜索可审计：动作集合、组合枚举、排序 key 都是显式代码。

### 负面

- 组合枚举随候选动作数指数增长，依赖 `max_actions` 剪枝（默认 4），超过后不保证覆盖全部组合。
- 候选动作只覆盖三种类型，模块课程映射依赖本体匹配结果；无法补救的模块会如实返回 `NO_FEASIBLE_PLAN`。
- 不含时间预测与成本，跨学期可行性不在第一版范围内。

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 用 LLM 生成推荐方案 | 违反确定性、可解释性（ADE 核心原则） |
| 启发式打分/黑盒评分 | 排序不可审计 |
| Planner 直接调用 Decision/Audit 引擎 | 违反「必须经过 Simulation」；绕过会导致结论与模拟不一致 |
| 时间预测/成本优化 | 第一版范围外，留待后续阶段 |

## References

- [ADR-0026: Deterministic Runtime](./ADR-0026-deterministic-runtime.md)
- [ADR-0027: Student Academic State Model](./ADR-0027-student-academic-state-model.md)
- [ADR-0028: What-if Simulation](./ADR-0028-what-if-simulation.md)
- Benchmark: `validation/benchmarks/planner_v1/`

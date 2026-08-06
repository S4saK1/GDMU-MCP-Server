# ADR-0028: What-if Simulation

- **Status**: Accepted
- **Date**: 2026-08-06
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0019 (Audit Snapshot), ADR-0020 (Evidence Provenance), ADR-0025 (Academic Matching), ADR-0026 (Deterministic Runtime), ADR-0027 (Student Academic State Model)

---

## Context

学生想知道「如果我这学期不修 XX 会怎样」。模拟必须在不修改真实 Transcript、Program、Rule 的前提下，创建临时 Academic State，跑通既有决策管线，得到「投影后的审计 + 风险 + 差异」，并解释为什么模拟后会通过（或失败）。

硬约束：

1. 真实状态 immutable：Simulation = 新 Snapshot，禁止修改原数据。
2. 复用 ReplayEngine（`audit/replay.py`）做 diff，不重写。
3. 同一个 scenario 运行 10 次，simulation_hash 必须一致。
4. 不改动冻结模块（Compiler / Knowledge / Rule / Matcher / DecisionEngine / AuditEngine）。

## Decision

### 1. 冻结语义（不可谈判）

| 规则 | 含义 |
|------|------|
| Simulation 不修改 Source of Truth | Transcript / Program / Rule / AuditSnapshot 全程不可变，只克隆课程列表 |
| Simulation 不产生真实成绩 | 虚拟 transcript 的 `source` 标记为 `simulation`，不写入任何成绩库 |
| Simulation 结果必须可 replay | `scenario_hash` + `simulation_hash` 双重哈希，可跨进程复现 |
| Scenario 必须 hash | `scenario_hash = SHA256(base_snapshot_hash + operations)`，绑定唯一基准快照 |
| Decision Engine 无感知 | 模拟器只构造一个普通 `TranscriptSnapshot` 走 `run_decision` / `run_audit` 原管线 |

### 2. 包结构

```
packages/ade/simulation/
├── models.py      # SimulationOperation / SimulationScenario + 哈希
├── scenario.py    # add_course / remove_course / update_course_status / build_scenario
├── simulator.py   # SimulationContext + WhatIfSimulator
└── result.py      # SimulationResult + build_explanation
```

第一版只支持三种操作：

- `ADD_COURSE`：向虚拟 transcript 追加一门已通过课程
- `REMOVE_COURSE`：按课程名（可选课程代码）移除课程
- `UPDATE_COURSE_STATUS`：修改第一门匹配课程的 is_passed / grade / credits

### 3. 架构

```
Current Snapshot (AuditSnapshot A)
        |
        v
WhatIfSimulator（虚拟 Transcript + 冻结 Decision Pipeline）
        |
        v
Projected Audit (AuditSnapshot B)
        |
        v
ReplayEngine.diff(A, B)  ->  SimulationResult（含解释）
```

`simulate()` 额外做一致性校验：用 `SimulationContext.transcript` 重建基准审计，若 `snapshot_id` 与传入快照不一致立即报错，防止「场景绑定错误快照」。

### 4. 哈希契约

- `SimulationOperation.digest()`：操作规范 JSON 的 SHA-256。
- `SimulationScenario.scenario_hash`：`SHA256({base_snapshot_hash, operations})`；`scenario_id` 取哈希前 12 位。
- `SimulationResult.simulation_hash`：`SHA256({scenario_hash, snapshot_a, snapshot_b, decision_status, diff, risk_a, risk_b})`。

全部基于 `sort_keys` 规范 JSON，无运行时时钟、无随机、无进程级哈希依赖（延续 ADR-0026）。

### 5. Benchmark

`validation/benchmarks/what_if_v1/`：

- `rules.json`：紧凑规则集（总学分 ≥ 185、实习 ≥ 40、毕业论文 ≥ 8），保证模拟可判定。
- `cases/case_01.json` … `case_10.json`：10 个案例，覆盖三种操作、双向状态变化（FAIL→PASS / PASS→FAIL / FAIL→FAIL）。
- `generate_cases.py`：确定性生成器（可重跑）。
- `run.py`：运行全部案例并输出 `metrics.json` / `report.md` / `replay_hash.txt`。
- `validation/tests/test_what_if_benchmark.py`：把 10 个案例作为回归测试（状态变化、replay hash、快照不可变、diff 可解释）。

## Consequences

### 正面

- 零侵入：真实数据与冻结引擎完全不被触碰，模拟只是「再造一个 transcript 再跑一遍原管线」。
- 可审计：每个结果都带场景哈希、模拟哈希、diff 与解释。
- 可回归：10 个 benchmark 案例进测试，任何规则/评估器变更都会显式暴露。

### 负面

- 模拟器需要 `SimulationContext` 提供真实 transcript / 知识库 / 匹配器，调用方必须持有上下文才能离线重放。
- 风险模型仍是证据优先（低年级/稀疏 transcript 天然 HIGH），模拟中的风险变化只是该模型的确定性投影，不代表真实学业后果。
- 虚拟 transcript 不校验「课程是否真的存在」，操作语义由匹配器与规则决定。

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 直接修改 Transcript 再跑管线 | 违反真实状态 immutable |
| 为 simulation 单独实现决策/审计 | 违反「复用既有管线」且结果不可与真实审计对比 |
| 场景/结果带运行时时间戳或随机 id | 违反 ADR-0026 确定性，replay 失效 |
| 把模拟逻辑塞进 Decision Engine | 决策引擎必须对 simulation 无感知 |

## References

- [ADR-0019: Audit Snapshot Contract](./ADR-0019-audit-snapshot-contract.md)
- [ADR-0026: Deterministic Runtime](./ADR-0026-deterministic-runtime.md)
- [ADR-0027: Student Academic State Model](./ADR-0027-student-academic-state-model.md)
- ReplayEngine: `packages/ade/audit/replay.py`
- Benchmark: `validation/benchmarks/what_if_v1/`

# ADR-0023: Production Validation Environment

- **Status**: Accepted
- **Date**: 2026-08-06
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0015 (Knowledge DB), ADR-0019 (Audit Snapshot), ADR-0020 (Evidence Provenance), ADR-0021 (Validation Protocol), ADR-0022 (Release Gate)

---

## Context

ADR-0021 定义了 Golden Dataset 与 Benchmark 协议，ADR-0022 定义了 Release Gate 阈值。但此前 ADR-0022 Benchmark 运行在 **Mock Pipeline** 上：mock 决策结果直接取人工预期，因此 accuracy 恒为 100%，无法回答"真实 ADE 管线能否通过 Release Gate"。

缺口：

1. **无真实管线基准**：Mock Benchmark 验证的是比较器与报告框架，不是 ADE 本身。
2. **无知识库构建 CLI**：SQLite 投影只能通过测试代码构建，缺少可复现的运维入口。
3. **规则名不对齐**：RuleCompiler 生成的规则名与 Golden 规则词汇不一致，Comparator 按规则名匹配时全部 MISSING。
4. **审计产物未落盘**：AuditSnapshot 与 evidence chain 只存在于内存，无法审计追溯。

本 ADR 建立 **Production Validation Environment**：真实 ADE 管线驱动的 Benchmark 运行环境与产物布局。

---

## Decision

### 1. 真实验证管线拓扑

```
GoldenCase
   ↓ TranscriptAdapter      raw transcript -> TranscriptSnapshot
   ↓ KnowledgeRepository    TrainingProgram（唯一 DB 入口）
   ↓ RuleRepository         compile + register（唯一规则入口）
   ↓ DecisionEngine         DecisionContext -> RuleEngine -> DecisionResult
   ↓ AuditSnapshot          SnapshotBuilder -> AuditSnapshot + evidence chain
   ↓ Comparator             AuditComparator vs manual findings -> BenchmarkResult
```

约束：

- 所有模块通过 Repository 访问数据；禁止在管线代码中直接操作 SQLite。
- Compiler、Rule Engine、Decision Engine 保持冻结，不被本验证环境修改。

### 2. CLI 契约

```bash
# 知识库构建：loader -> mapper -> writer -> builder
ade knowledge build --json-root packages/ade/data/plans --db data/ade.sqlite

# 真实验证 Benchmark
ade validate --mode real --db data/ade.sqlite --output validation/benchmarks
```

`knowledge build` 禁止直接 SQLite 操作；写入只经 `loader -> mapper -> writer -> builder`，
读取只经 `KnowledgeRepository`。`validate --mode real` 在显式 `--db` 缺失时快速失败，
不静默回退 mock。

### 3. Benchmark 产物布局

```
benchmarks/bm-real-nursing-v1/
  manifest.json          Benchmark identity（mode=real）
  metrics.json           AggregateMetrics
  audit_snapshots/       Per-case AuditSnapshot（ADR-0019）
  evidence/              Per-case evidence chain（ADR-0020）
  report.md              人类可读报告
  replay_hash.txt        Replay 校验
```

同一 DB + 同一 cases + 同一 rules 必须产出相同 replay_hash（确定性 Benchmark）。

### 4. 规则名对齐

真实验证使用 `validation/cases/nursing/nursing_2023_rules_real.json`：

- 规则名与 `nursing_2023_rule_golden.json` / canonical case 的 `manual_findings` 词汇一致
  （总学分要求、通识公共课学分、专业基础课学分、专业课学分、选修课学分、实习学分、
  毕业论文学分、军事训练学分、第二课堂成绩单、艺术类选修学分）。
- Comparator 按规则名匹配时产生真实对比，而非全部 MISSING 的伪结果。

### 5. 结果语义

真实 Benchmark 如实反映当前引擎水平，不要求一次达标：

- 当前真实结果（bm-real-nursing-v1）：Overall Accuracy 60%，Rule Accuracy 46%，
  ADR-0022 Gate FAIL。
- 该结果说明 Course Matcher / Evaluator 仍需迭代（M4.4 延迟项），在达标前 Release
  保持 Blocked，符合 ADR-0022 渐进式实施。

---

## Consequences

### 正面

- **Benchmark 真实化**：accuracy 来自真实管线，Gate 判定有业务含义。
- **可运维构建**：知识库通过 CLI 一键构建，删除即重建，投影 hash 可复现。
- **可审计**：AuditSnapshot 与 evidence chain 落盘，任何结论可追溯到规则与课程证据。
- **防伪匹配**：规则名对齐后，MISSING/SKIPPED 不再是默认状态，结果可信。

### 负面

- **真实准确率低**：当前引擎对模块学分的课程匹配为关键字级，rule accuracy 显著低于
  mock 的 100%；这是真实差距，不是回归。
- **规则文件双份维护**：fixtures 规则（编译器演示）与 real 规则（验证）需保持语义同步。
- **环境依赖**：真实模式依赖已构建的 SQLite 投影，未构建时无法运行。

---

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 继续用 Mock Benchmark 作为 Release Gate | 恒为 100%，无判别力，无法暴露引擎缺陷 |
| 在验证管线中直接读写 SQLite | 违反 ADR-0015 Repository 唯一入口约束 |
| 用 fixtures 规则名做字符串替换 | 隐藏真实规则语义，结果不可信 |
| 修改 Rule Compiler 统一命名 | 超出本阶段冻结边界，命名策略应由规则域单独决策 |

---

## References

- [ADR-0015: Knowledge Database Persistence Model](./ADR-0015-knowledge-database-persistence-model.md)
- [ADR-0019: Audit Snapshot Contract](./ADR-0019-audit-snapshot-contract.md)
- [ADR-0020: Evidence Provenance Model](./ADR-0020-evidence-provenance-model.md)
- [ADR-0021: Real Data Validation Protocol](./ADR-0021-real-data-validation-protocol.md)
- [ADR-0022: Real Validation Release Gate](./ADR-0022-real-validation-release-gate.md)
- Implementation: `packages/ade/knowledge/cli.py`、`validation/cli.py`、`validation/runner.py`

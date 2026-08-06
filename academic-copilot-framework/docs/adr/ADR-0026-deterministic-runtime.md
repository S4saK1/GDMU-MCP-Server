# ADR-0026: Deterministic Runtime

- **Status**: Accepted
- **Date**: 2026-08-06
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0019 (Audit Snapshot), ADR-0022 (Release Gate), ADR-0025 (Academic Matching Architecture)

---

## Context

M4.5 之后，Matcher 已接入 Decision Engine，Rule Accuracy 提升到 90%。下一步要
保证 **同样的输入永远产生同样的输出**：Benchmark 可复现、Snapshot 可 Replay、
性能可对比。扫描发现运行期存在非确定调用：

- `datetime.now()`：AuditSnapshot.created_at、PipelineResult.executed_at、
  ComparisonResult.compared_at、BenchmarkIdentity.generated_at 等。
- 元数据时间戳：knowledge 投影行（created_at/updated_at/graded_at/approved_at）、
  Rule compiled_at、审核/报告工具时间戳。

同时完成最后一次 **Repository Boundary Audit**：除 knowledge/、rule/ 外，
decision/、audit/、matcher/、validation/、planner/ 不得直接访问数据。

---

## Decision

### 1. 确定性运行时契约

**核心判定管线**（Matcher resolve -> Decision -> Audit -> Benchmark metrics /
replay hash / audit snapshots）禁止任何运行期非确定调用：

- 禁止：`datetime.now()`、`uuid.uuid4()`、`random.*`、`time.time()`、`os.listdir()`
- 允许：SHA256、`sorted()`、纯函数
- 修复项（本 ADR 落地）：
  - `AuditSnapshot.created_at` = `""`（无运行时时间戳）
  - `PipelineResult.executed_at` = `""`
  - `ComparisonResult.compared_at` = `""`
  - `BenchmarkIdentity.generated_at` = `""`

验证：两次运行 `ade validate --mode real` 的 `metrics.json` 与
`audit_snapshots/*.json` 字节级一致。

### 2. 记录在案的例外（不进判定哈希）

| 例外 | 位置 | 原因 |
|------|------|------|
| 知识层持久化时间戳 | knowledge/ (mapper/builder) | 审计元数据，projection_hash 已排除 TS 列 |
| 规则编译元数据 | rule/ (compiled_at) | bundle_hash 已排除 |
| CLI 展示时间 | validation/cli.py | 仅打印，不进判定 |
| 审核/报告工具时间戳 | golden/review.py、reporter | 人工工作流记录 |
| 性能基准计时 | benchmark/performance.py | 工具目的，perf_counter |

这些字段不参与任何确定性哈希，也不影响判定输出。

### 3. Repository Boundary（最后一次审计）

```
L0 数据访问层  knowledge/（含 ontology）、rule/
                 └─ 唯一允许直接读 JSON / SQLite
L1 领域层      decision/ audit/ matcher/ planner/
                 └─ 零数据访问，只消费 Domain Object
L2 IO 边界     *cli.py 入口、golden/dataset.py 加载器、adapter 工厂
                 └─ 解析输入文件、写入产物
```

审计结果：`docs/audit/repository-boundary-audit.md`。

---

## Consequences

### 正面

- Benchmark 产物字节级可复现，Snapshot Replay 可信。
- Repository 边界冻结：领域层未来改动不得引入数据访问。
- 性能基准可跨版本对比。

### 负面

- 判定产物不再携带时间戳，时间信息需由外层（CLI/报告）附加。
- 例外清单需要维护，防止新代码把时间戳混入判定哈希。

---

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 保留时间戳并做字段级 strip | 每个产物都要维护 strip 逻辑，易漏 |
| 运行期用固定假时间 | 掩盖真实审计时间，无意义 |
| 允许领域层直接访问数据 | 违反 Repository 唯一入口原则 |

---

## References

- [ADR-0025: Academic Matching Architecture](./ADR-0025-academic-matching-architecture.md)
- Repository Boundary Audit: `docs/audit/repository-boundary-audit.md`
- Performance Benchmark: `validation/benchmarks/performance.md`

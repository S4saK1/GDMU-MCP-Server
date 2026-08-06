# ADR-0022: Real Validation Release Gate

- **Status**: Accepted
- **Date**: 2026-08-05
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0014 (Quality Gates), ADR-0021 (Validation Protocol)

---

## Context

ADR-0021 定义了 Validation Protocol 的五个核心决策（Golden Dataset 生命周期、人工审核规则、数据脱敏、Benchmark 版本管理、Accuracy 指标冻结）。但缺少一个关键环节：

> **什么条件下 ADE 可以被 Release？**

目前 ADE 的开发流程是：编译 → 质量检查 → 建库 → 写规则 → 决策引擎 → 审计。每个阶段有自己的验收标准，但没有一个统一的 Release Gate 来回答"这个版本是否可以部署？"。

我们需要一个与 ADR-0014 Quality Gate 对等的 Release Gate——前者管"数据能不能进 Rule Engine"，后者管"系统能不能交付"。

## Decision

### 1. Release Gate 定义

ADE 版本的 Release 必须通过 **Real Validation Benchmark**。Gate 冻结如下：

```yaml
release_gate:
  # Quantitative thresholds
  overall_accuracy:
    min: 0.95
    description: "ADE 总体判定与人工审核一致的案例占比"

  false_positive_rate:
    max: 0.01
    description: "FP / Total — 不该毕业的被判可以毕业（最危险）"
    zero_target: true  # 目标为 0

  false_negative_rate:
    max: 0.05
    description: "FN / Total — 应该毕业的被误判（次危险）"

  # Dataset requirements
  canonical_case_minimum: 10
  cross_major_minimum: 2
  description: "至少 10 个 CANONICAL 案例，跨至少 2 个专业"

  # Regression requirement
  no_regression: true
  description: "不得有回归——任何指标不得差于上一版本"
```

### 2. Gate 判定逻辑

```
Release Gate = (
    overall_accuracy >= 0.95
    AND false_positive_rate < 0.01
    AND false_negative_rate < 0.05
    AND canonical_cases >= 10
    AND cross_majors >= 2
    AND no_regression_from_baseline
)
```

任一条件不满足 → **Release Blocked**。

### 3. 双层 Gate 架构

```
                   ┌──────────────┐
  TrainingProgram  │  KQA Gate    │  ADR-0014
  ─────────────────│  (数据质量)   │  score≥90, no blocking issues
                   └──────┬───────┘
                          │ PASS
                   ┌──────▼───────┐
                   │ Rule Engine  │
                   └──────┬───────┘
                          │
                   ┌──────▼───────┐
  ADE Release      │ Release Gate │  ADR-0022
  ─────────────────│  (判定正确性)  │  accuracy≥95%, FP<1%, FN<5%
                   └──────────────┘
```

双层 Gate 的关系：
- **KQA Gate**（ADR-0014）：个体级别——"这个培养方案的数据可信吗？"
- **Release Gate**（ADR-0022）：系统级别——"这个版本的 ADE 判定可信吗？"

两者独立运行，互不替代。KQA Gate 通过是 Release Gate 运行的前提（Rule Engine 需要 READY 状态的培养方案），但 KQA Gate 通过不保证 Release Gate 通过。

### 4. Benchmark 作为 Gate 的执行机制

Release Gate 的执行 = 运行一次完整的 Benchmark：

```python
def check_release_gate(benchmark_result: BenchmarkResult) -> GateResult:
    m = benchmark_result.metrics
    identity = benchmark_result.identity

    checks = {
        "overall_accuracy": m.overall_accuracy >= 0.95,
        "false_positive_rate": (
            (m.false_positive / m.total_cases) < 0.01
            if m.total_cases > 0 else False
        ),
        "false_negative_rate": (
            (m.false_negative / m.total_cases) < 0.05
            if m.total_cases > 0 else False
        ),
        "canonical_cases": identity.canonical_count >= 10,
        "cross_majors": _count_majors(benchmark_result) >= 2,
        "no_regression": _check_no_regression(benchmark_result),
    }

    return GateResult(
        passed=all(checks.values()),
        checks=checks,
        benchmark_id=identity.benchmark_id,
    )
```

### 5. 渐进式实施

Gate 的生效是渐进的，不是建了就扣：

| 阶段 | 条件 | Gate 行为 |
|------|------|----------|
| **Phase 3 (当前)** | Case 全为 DRAFT，< 10 CANONICAL | Gate **WARNING ONLY** — 报告指标但不禁 Release |
| **Phase 4** | ≥ 10 CANONICAL，≥ 2 majors | Gate **ENFORCED** — 不通过禁 Release |
| **Production** | ≥ 50 CANONICAL，≥ 5 majors | Gate **HARD ENFORCED** — 自动化 CI/CD 阻断 |

### 6. Gate 结果的可审计性

每次 Gate Check 的结果写入 Benchmark 目录：

```
benchmarks/{benchmark_id}/
  gate_result.json    ← GateResult with per-check pass/fail
```

Gate Result 格式：

```json
{
  "benchmark_id": "bm-2026.08-nursing-v1",
  "gate_passed": false,
  "checked_at": "2026-08-05T16:00:00",
  "phase": "WARNING_ONLY",
  "checks": {
    "overall_accuracy": {"passed": true, "value": 0.98, "threshold": 0.95},
    "false_positive_rate": {"passed": true, "value": 0.0, "threshold": 0.01},
    "false_negative_rate": {"passed": true, "value": 0.0, "threshold": 0.05},
    "canonical_cases": {"passed": false, "value": 5, "threshold": 10},
    "cross_majors": {"passed": false, "value": 1, "threshold": 2},
    "no_regression": {"passed": true}
  },
  "blocking_checks": ["canonical_cases", "cross_majors"]
}
```

## Consequences

### 正面

- **Release 可量化**：从"我觉得差不多可以发了"变成"Accuracy 96%、FP 0%、FN 0%，Gate 全部通过"
- **防回归**：任何新版本必须与上一版本比较 Benchmark 结果
- **渐进安全**：Phase 3 阶段不强制阻断，允许在积累数据的同时开发迭代
- **CI/CD 就绪**：Gate Check 是纯函数——输入 BenchmarkResult，输出 GateResult
- **与行业实践对齐**：ML 模型发布前的 Test Set Evaluation → ADE 版本发布前的 Benchmark Evaluation

### 负面

- **初始阶段无法正式 Release**：Phase 3 到 Phase 4 需要积累 CANONICAL Case（需要教务人员参与审核）
- **跨专业覆盖需要时间**：至少 2 个专业的培养方案需要完整的编译 → KQA → 规则 → 案例流程
- **维护成本**：每个 Release 都需要运行全量 Benchmark

---

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 无 Release Gate，仅靠 Code Review | 无法量化"ADE 是否在变好"——代码 Review 只能检查逻辑，不能检查实际判定 |
| Gate 仅检查准确性，不做回归 | 无回归检测则可能"修好一个 Bug 引入两个新 Bug"——看似 Accuracy 不变，实则错误分布改变 |
| 用自动化测试替代 Benchmark | 单元测试验证内部一致性，Benchmark 验证外部正确性——两者互补而非替代 |
| Gate 要求 100% Accuracy | 不现实——人工审核本身有模糊地带（边缘案例）。95% 是务实阈值 |
| 不分阶段，直接强 Gate | Phase 3 只有 DRAFT Case，Cannonical=0，直接强 Gate 会永久阻断所有 Release |

---

## References

- [ADR-0014: KQA Confidence Policy & Quality Gates](./ADR-0014-kqa-confidence-policy.md) — 双层 Gate 的第一层
- [ADR-0021: Real Data Validation Protocol](./ADR-0021-real-data-validation-protocol.md) — Golden Dataset + Benchmark 定义
- Benchmark Implementation: `validation/benchmark/__init__.py`
- CLI Entry: `validation/cli.py`

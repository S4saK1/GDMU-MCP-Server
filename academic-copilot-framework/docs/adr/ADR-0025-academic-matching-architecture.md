# ADR-0025: Academic Matching Architecture

- **Status**: Accepted
- **Date**: 2026-08-06
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0022 (Release Gate), ADR-0024 (Academic Ontology), ADR-0020 (Evidence Provenance)

---

## Context

Academic Ontology（ADR-0024）建立了课程数据层，但还需要一个确定性的匹配管线
把 transcript 课程名解析到 canonical 课程，并为每次匹配输出证据。同时 M4.4
硬指标要求 Benchmark 报告新增一页（Rule / Matcher / Alias / Equivalent /
Unmatched），替代"只统计 Overall Accuracy"。

约束：全部纯函数、确定性、Repository 唯一入口；不得修改 Compiler / Decision
Engine / Rule Engine / Audit Engine。

---

## Decision

### 1. 匹配管线

```
Normalize
    ↓
Alias
    ↓
Equivalent
    ↓
Dependency
    ↓
Alternative
    ↓
Match
    ↓
MatchEvidence
```

`AcademicMatcher.match(query, repository)` 纯函数，同一输入永远输出同一结果：

| 阶段 | 行为 |
|------|------|
| Normalize | 规范化课程名（ADR-0024 normalizer） |
| Alias | 别名规则命中 -> canonical（验证 canonical 存在） |
| Equivalent | 等价组命中 -> 主 canonical |
| Dependency | 为已解析课程附加先修依赖元数据 |
| Alternative | 替代课程命中 -> 原课程 canonical |
| Match | canonical 精确命中兜底，综合判定 matched |
| MatchEvidence | 输出完整证据对象 |

### 2. 匹配证据（每次匹配必出）

```
matched_by         哪个阶段命中（CANONICAL/ALIAS/EQUIVALENT/ALTERNATIVE/NONE）
confidence         置信度（canonical=1.0，规则取自身 confidence）
canonical_course   解析到的规范课程
reason             人工可读原因
source             规则来源（manual / training_program / rule.direction）
stage_trace        全管线阶段痕迹
```

### 3. 指标定义（冻结）

Benchmark 新增 M4.4 硬指标页，指标口径固定：

| 指标 | 定义 | 目标 |
|------|------|------|
| Rule Accuracy | ADE 真实管线规则判定准确率 | ≥ 95% |
| Matcher Accuracy | 成功匹配课程出现次数 / 总出现次数 | ≥ 98% |
| Alias Match Rate | alias 规则触发后的成功解析率 | ≥ 95% |
| Equivalent Match Rate | 等价规则触发后的成功解析率 | ≥ 95% |
| Unmatched Courses | 未匹配课程列表 | 趋于 0 |

辅助诊断（不上硬指标页）：

- Alias Coverage / Equivalent Coverage：各机制解析的课程占非精确匹配的比例。
- Non-exact Resolution Rate：非精确匹配中经 alias/equiv/alternative 解析的合计比例。

### 4. Benchmark 产物

```
validation/benchmarks/bm-matcher-nursing-v1/
  matcher_metrics.json   Matcher Accuracy / Alias / Equivalent / Unmatched
  unmatched_report.json  未匹配课程明细
  matcher_report.md      报告（含 M4.4 硬指标页）
```

`bm-real-nursing-v1/report.md` 追加同一硬指标页（幂等，重复运行只保留最新一页）。

### 5. 与 Decision Engine 的关系

Matcher 是独立评测层，当前不替换 Decision Engine 内部匹配（冻结约束）。后续解除
冻结后，可把 Matcher 作为 Evaluator 的课程解析服务，届时 Rule Accuracy 有望随
匹配质量提升。

---

## Consequences

### 正面

- 每次匹配可解释、可审计，证据链完整（ADR-0020）。
- 硬指标页替代单一 Overall Accuracy，问题定位到匹配层。
- 全部纯函数、确定性，基准可复现。

### 负面

- Decision Engine 冻结期间，Rule Accuracy（46%）不因 Matcher 提升，硬指标页
  如实显示 FAIL。
- 指标口径多（Match Rate vs Coverage），需按本 ADR 口径解读，防止口径漂移。

---

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 修改 Decision Evaluator 直接使用 Matcher | 违反冻结约束（M4.5 再解冻） |
| 只报 Overall Accuracy | 无法定位匹配层问题（用户明确否决） |
| 把 Alias/Equivalent 当 Coverage 报成 Match Rate | 口径混淆，达标判定失真 |

---

## References

- [ADR-0022: Real Validation Release Gate](./ADR-0022-real-validation-release-gate.md)
- [ADR-0024: Academic Ontology](./ADR-0024-academic-ontology.md)
- Implementation: `packages/ade/matcher/`

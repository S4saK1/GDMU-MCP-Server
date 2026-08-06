# ADR-0021: Real Data Validation Protocol

- **Status**: Accepted
- **Date**: 2026-08-05
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0014 (Quality Gates), ADR-0019 (Audit Snapshot), ADR-0020 (Evidence Provenance)

---

## Context

### 之前的 ADR 在定义什么

ADR-0001 到 ADR-0020 全部围绕一个主题：

> **系统如何正确运行。**
>
> 编译器如何解析 → Knowledge 如何存储 → Rule 如何编译 → Decision 如何评估 → Audit 如何冻结。

这是"架构正确性"——内部一致性、确定性、可追溯性。

### 当前缺口

架构正确 ≠ 业务可信。  

可以有一个确定性编译器、不可变快照、五级证据链——但如果 Rule Engine 对真实学生的毕业判定与人工审核结果不一致，系统仍是不可信的。

更具体的问题：

1. **没有 Ground Truth**：没有一套"已知正确答案"的测试集来验证 ADE 输出。所有测试数据都是构造的（fixtures/golden），这些数据本身可能编码了错误的假设。
2. **没有人工审核对照**：没有机制将 ADE 的判定与人工审核结果进行系统性比较。
3. **没有 Benchmark**：没有版本化的基准数据集来追踪"ADE 是否在变好"。
4. **没有 Accuracy 定义**：没有冻结的指标定义来回答"ADE 的正确率是多少"。
5. **可能有真实学生数据的风险**：一旦引入真实成绩单，数据脱敏、存储、访问控制必须明确定义。

### 目标

通过此 ADR 建立 **Real Data Validation Protocol**——将 ADE 从"架构正确"推进到"业务可信"。

---

## Decision

### 1. Golden Dataset 定义

**Golden Dataset = 一组 GoldenCase 的版本化集合。**

每个 GoldenCase 包含：

```
GoldenCase
├── case_id                # 唯一标识（如 nursing_2023_case_001）
├── student_id             # 脱敏后的学生标识（非真实学号）
├── description            # 案例描述
├── expected_overall       # 人工判定的总体结论 (PASS | FAIL)
├── raw_transcript         # 脱敏后的成绩单（JSON）
├── manual_findings        # 人工逐规则审核结论
│   ├── rule_name          # 对应规则名
│   ├── expected_status    # 该规则预期判定 (PASS | FAIL)
│   ├── expected_value     # 预期数值（可选）
│   └── notes              # 审核备注
├── program_id             # 关联的培养方案
├── rules_file             # 关联的规则文件
└── tags                   # 分类标签
```

#### 1.1 Dataset 生命周期

```
                     ┌──────────────┐
                     │   DRAFT      │  ← 初次创建，未有人工审核
                     └──────┬───────┘
                            │ 人工审核完成
                     ┌──────▼───────┐
                     │  REVIEWED    │  ← 至少 1 位审核人确认
                     └──────┬───────┘
                            │ 至少 2 人一致
                     ┌──────▼───────┐
                     │  CANONICAL   │  ← 进入 Benchmark，不可修改内容
                     └──────┬───────┘
                            │ ADE 版本更新或规则变更
                     ┌──────▼───────┐
                     │  DEPRECATED  │  ← 标记但仍保留，用于回归
                     └──────┬───────┘
                            │ 不再适用于任何当前规则
                     ┌──────▼───────┐
                     │  RETIRED     │  ← 归档，不参与 Benchmark 计算
                     └──────────────┘
```

状态迁移规则：

| 状态 | 允许操作 | 约束 |
|------|---------|------|
| DRAFT | 修改内容 | 不参与 Benchmark |
| REVIEWED | 修改 manual_findings | 仅审核人可修改 |
| CANONICAL | 只读 | 参与 Benchmark 计算 |
| DEPRECATED | 只读 | 参与历史回归，不参与当前指标 |
| RETIRED | 只读（归档） | 不参与任何计算 |

#### 1.2 Canonical 锁定规则

一旦 Case 进入 CANONICAL 状态：

- `raw_transcript` 不可修改（成绩事实不可变）
- `manual_findings` 不可修改（人工判定不可变）
- `expected_overall` 不可修改
- 任何修改需要创建新 Case（新 case_id），旧 Case 标记为 DEPRECATED
- 所有 CANONICAL Case 的 hash 写入 `benchmark_manifest.json`，变更可检测

### 2. 人工审核作为 Ground Truth 的规则

#### 2.1 审核人资质

"人工审核"必须是：

- **领域专家**（如护理学院教务员 / 专业负责人），**绝非** ADE 开发者
- 审核必须基于**培养方案原文**和**成绩单原始数据**，不得参考 ADE 输出
- 审核人在审核时不接触 ADE 代码

**强制约束**：ADE 开发者不得充当 Gold Standard 审核人。这类似于 ML 中测试集标注者不能是模型开发者。

#### 2.2 双重审核 (Dual Review)

每个 CANONICAL Case 至少需要**两位独立审核人**达成一致：

- 两人独立审核，分别填写 `manual_findings`
- 两人的 `expected_overall` 一致 → Case 进入 CANONICAL
- 两人不一致 → 标记为 DISPUTED，需要第三人仲裁
- 仲裁后的结论为最终结论

#### 2.3 审核记录

每个 Case 的审核过程必须记录：

```json
{
  "review_history": [
    {
      "reviewer_id": "R001",
      "reviewed_at": "2026-08-01T10:00:00",
      "verdict": "PASS",
      "findings": [...]
    },
    {
      "reviewer_id": "R002",
      "reviewed_at": "2026-08-02T14:00:00",
      "verdict": "PASS",
      "findings": [...]
    }
  ],
  "arbitration": null
}
```

审核人身份通过 `reviewer_id` 匿名化——仅内部管理可追溯到真实身份。

### 3. 数据脱敏要求

#### 3.1 绝对禁止存储的数据

以下数据**不得以任何形式**出现在 Git 仓库、文档、测试数据中：

| 数据类型 | 示例 |
|---------|------|
| 真实姓名 | 张三、Zhang San |
| 真实学号 | 20230101001 |
| 身份证号 | 440XXXXXXXXXXXXXXX |
| 联系方式 | 手机号、邮箱 |
| 班级信息 | 护理学 2023 级 1 班 |
| 照片 / 头像 | 任何可识别图像 |

#### 3.2 允许存储的数据

| 数据类型 | 格式要求 | 示例 |
|---------|---------|------|
| 脱敏学生 ID | `{MAJOR}{YEAR}{SEQ:04d}` | `NUR2023001` |
| 课程名称 | 保持原文 | `内科护理学` |
| 学分 | 数值 | 7.5 |
| 成绩 | 数值 (0-100) 或等级 | 85 / 优秀 |
| 学期 | `YYYY-N` | 2025-1 |
| 课程类型 | 必修 / 选修 / 实践 | 必修 |
| 是否通过 | boolean | true |

#### 3.3 数据隔离

- 真实成绩单**仅**存储在本地加密目录（`.data/transcripts/`），不进入 Git
- Golden Case JSON 使用脱敏后的 `student_id`，不包含真实学号的映射表
- `student_id` 到真实学号的映射表存储在 `.data/mapping.json.gpg`（GPG 加密）
- Benchmark 数据中不得出现任何可追溯到具体个人身份的路径

#### 3.4 合规声明

所有验证数据的使用必须遵守：
- 《个人信息保护法》
- 广东医科大学教务数据管理规定
- 仅用于 ADE 系统验证，不得用于其他目的

### 4. Benchmark 版本管理

#### 4.1 Benchmark 定义

```
Benchmark = {GoldenDataset} + {ADE Version} + {Rules Version} + {Program Version}
```

四个维度的版本共同构成一次 Benchmark 运行的身份。

#### 4.2 版本号规范

```yaml
benchmark_version: "2026.08-v1"
  # YYYY.MM-vN 格式
  # YYYY.MM: 数据集发布日期
  # vN: 该月第 N 个版本

manifest:
  benchmark_id: "bm-2026.08-nursing-v1"
  ade_version: "Stage 4.5"
  dataset_version: "2026.08.001"
  rules_version: "nursing_2023_rules-v1"
  program_version: "nursing_2023-v1"
  case_count: 5
  canonical_cases: 0
  reviewed_cases: 0
  draft_cases: 5
```

#### 4.3 Benchmark 结果存储

每次 Benchmark 运行产生不可变的结果快照：

```
benchmarks/
  bm-2026.08-nursing-v1/
    manifest.json           ← 上述 manifest
    results.json            ← AggregateMetrics 完整输出
    per_case/
      nursing_case_001.json ← 单案例 ComparisonResult
      ...
    report.md               ← 人类可读报告
```

#### 4.4 版本间比较

```python
def compare_benchmarks(b1: BenchmarkResult, b2: BenchmarkResult) -> BenchmarkDiff:
    """比较两个 Benchmark 运行——追踪 ADE 是否在变好."""
    return BenchmarkDiff(
        accuracy_delta=b2.accuracy - b1.accuracy,
        fp_delta=b2.false_positive - b1.false_positive,
        fn_delta=b2.false_negative - b1.false_negative,
        regressions=[...],   # 之前 PASS 现在 FAIL 的 Case
        improvements=[...],  # 之前 FAIL 现在 PASS 的 Case
    )
```

每个 ADE 版本必须随附一份与上一版本的 Benchmark Diff 报告。

### 5. Accuracy 指标冻结

以下指标定义冻结于本 ADR，变更需 RFC。

#### 5.1 一级指标（对外报告）

| 指标 | 公式 | 含义 |
|------|------|------|
| **Overall Accuracy** | (TP + TN) / Total | ADE 总体判定与人工审核一致的案例占比 |
| **Precision (精确率)** | TP / (TP + FP) | ADE 判定 PASS 的案例中，确实应该 PASS 的占比 |
| **Recall (召回率)** | TP / (TP + FN) | 应该 PASS 的案例中，ADE 正确判定 PASS 的占比 |
| **F1 Score** | 2 × P × R / (P + R) | Precision 和 Recall 的调和平均 |

其中混淆矩阵定义为：

|  | ADE: PASS | ADE: FAIL |
|--|-----------|-----------|
| **Manual: PASS** | TP | FP |
| **Manual: FAIL** | FN | TN |

关键语义：
- **False Positive (FP)**：ADE 判定 PASS 但人工判定 FAIL —— 最危险的错误类型（不该毕业的被判定可以毕业）
- **False Negative (FN)**：ADE 判定 FAIL 但人工判定 PASS —— 次危险的错误（应该毕业的被误判）

#### 5.2 二级指标（内部分析）

| 指标 | 含义 |
|------|------|
| **Rule-level Accuracy** | 逐规则比对匹配数 / 总规则比对数 |
| **Per-module Accuracy** | 按模块维度拆分的准确率 |
| **FP Rate** | FP / Total，目标 < 1% |
| **FN Rate** | FN / Total，目标 < 5% |

#### 5.3 验收门禁 (Acceptance Gate)

ADE 版本升级的**强制门禁**：

| 条件 | 要求 |
|------|------|
| Overall Accuracy | ≥ 95% |
| False Positive Rate | < 1%（0% 优先） |
| False Negative Rate | < 5% |
| Canonical Case Count | ≥ 10（跨至少 2 个专业） |

**不满足任何一条 → 新版本不可 Release。**

此门禁与 ADR-0014 的 KQA Quality Gate（培养方案级）构成**双层门禁**：
- KQA Gate：培养方案能否进入 Rule Engine（数据质量）
- Validation Gate：ADE 整体能否 Release（判定正确性）

#### 5.4 Regression Test

每次 ADE 变更必须运行全量 Benchmark：

```python
def regression_test(new_metrics: AggregateMetrics, baseline: AggregateMetrics) -> bool:
    """回归检测——新版本不能比旧版本差."""
    if new_metrics.overall_accuracy < baseline.overall_accuracy - 0.01:
        return False  # 准确率下降超过 1%
    if new_metrics.false_positive > baseline.false_positive:
        return False  # 假阳性增加
    return True
```

---

## Consequences

### 正面

- **ADE 从"架构正确"进入"业务可信"**：有量化的正确率指标，有 Ground Truth，有版本化追踪
- **可审计**：每个 Benchmark 结果不可变，任何人都可以复现
- **安全**：数据脱敏规则明确，真实学生数据不进入 Git
- **渐进式**：从 5 个 DRAFT Case 起步 → 逐步积累 CANONICAL Case → 门禁生效
- **与 ML 工程最佳实践对齐**：Golden Dataset + Benchmark + Train/Test Split 的概念映射到毕业审核场景

### 负面

- **需要教务人员参与**：人工审核需要领域专家投入时间
- **初期速度受限**：Case 从 DRAFT → CANONICAL 需要双人审核流程
- **维护成本**：ADE 规则变更时，已有 Case 的 manual_findings 可能需要更新
- **人数依赖**：至少需要 2 位独立审核人才能产出 CANONICAL Case

### 操作指引

| 阶段 | 行动 |
|------|------|
| **Phase 1 (当前)** | 5 个护理学 DRAFT Case，框架就绪，等待人工审核 |
| **Phase 2** | 至少 2 位审核人完成 5 个 Case 审核 → 产出一批 REVIEWED Case |
| **Phase 3** | 双重审核通过 → CANONICAL Case → 首次 Benchmark 运行 |
| **Phase 4** | 扩展到第 2 个专业（如临床医学）、≥10 CANONICAL Case → 门禁生效 |

---

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 不设 Golden Dataset，直接在生产环境验证 | 无法量化正确率；无法做回归测试；真实学生数据无法用于自动化测试 |
| 仅用构造数据（fixtures）验证 | 构造数据可能编码与 ADE 相同的假设错误——系统性地对同样的问题"判断一致"但两者都错 |
| 不做数据脱敏 | 法律风险——《个人信息保护法》禁止未经脱敏的个人信息进入非授权系统 |
| 不设门禁，Accuracy 仅作参考 | 无门禁则无压力——Accuracy 指标变成"仅供参考的统计数字"而非"必须达标的 Release 条件" |
| 用自动化方式生成 Ground Truth | 如果用 ADE 自身输出 + 规则修正作为 Ground Truth，等于用系统验证系统——循环论证 |
| 单人审核即可进入 CANONICAL | 单人可能存在偏差（知识盲区、疏忽）——双重审核降低系统性错误风险 |

---

## References

- [ADR-0014: KQA Confidence Policy & Quality Gates](./ADR-0014-kqa-confidence-policy.md) — 知识质量门禁（双层门禁的第一层）
- [ADR-0019: Audit Snapshot Contract](./ADR-0019-audit-snapshot-contract.md) — 审核结果冻结模型
- [ADR-0020: Evidence Provenance Model](./ADR-0020-evidence-provenance-model.md) — 证据追溯链
- Validation Workspace: `academic-copilot-framework/validation/` — 本 ADR 对应的工程实现

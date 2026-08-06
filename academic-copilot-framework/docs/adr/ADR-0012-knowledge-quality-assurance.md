# ADR-0012: Knowledge Quality Assurance

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0006 (Compiler MVP), ADR-0011 (Program Identity), ADR-0003 (Validation First)

---

## Context

Compiler + Validator 链路已经可以生成合法的 TrainingProgram JSON——Schema 正确、字段完整、学分数值通过阈值检查。

但 M4.0 audit 暴露了一个更深的问题：**Schema-valid ≠ Business-correct**。

考虑以下场景：

```
"内科学" 被 Parser 放入了 "公共基础" 模块。
```

Validator 的视角：模块名非空 ✅、学分数值合法 ✅、课程字段完整 ✅ → **PASS**。

学术规则的视角：内科学是临床核心课程 → **业务错误**。

另一个场景：

```
"护理学基础" 在 course list 中出现了两次。
一次是理论课 (3 学分)，一次是实验课 (1.5 学分)。
是正常拆分还是 Parser 重复？
```

Validator 无法区分。

再一个场景：

```
护理学培养方案的 "公共基础" 模块只有 1 学分。
这可能意味着 Parser 只解析出了模块标题行，没解析出课程行。
```

Schema 合法，但业务上不可信。

**核心矛盾：Validation 检查形式正确性，不检查语义可信度。**

## Decision

### 新增 Knowledge Quality Assurance (KQA) 层

KQA 在 Identity 登记之后、Knowledge DB 入库之前执行。它不替代 Validation，而是在 Validation 通过后追问一个更深的问题：

> "这个 TrainingProgram 的数据足以支撑毕业审核决策吗？"

### KQA 四个维度

#### ① Semantic QA — 课程-模块归属合理性

检查课程名称与所属模块的语义一致性。

```
规则示例:
  "内科学" ∈ 公共基础 → anomaly (临床课程不应在通识模块)
  "高等数学" ∈ 专业核心 → 可能合理 (取决于专业)
  "体育 I"  ∈ 专业核心 → anomaly
```

实现方式：基于课程名称关键词匹配 + 模块类型分类规则，不做 LLM 猜测。

#### ② Duplicate QA — 重名课程检测

检测同名课程是否合法重复。

```
规则:
  同一模块内出现同名课程 → 标记为 DUPLICATE_SAME_MODULE
  跨模块出现同名课程 → 标记为 DUPLICATE_CROSS_MODULE
  学科+实验对 (如"护理学基础 理论3+实验1.5") → 标记为 LIKELY_SPLIT (非异常)
```

#### ③ Credit Distribution QA — 学分分布异常检测

检测模块学分分配的统计异常。

```
规则:
  某模块总学分 < 1.0 → LOW_CREDIT_MODULE (可能未完整解析)
  某模块总学分 / 总学分 > 60% → DOMINANT_MODULE (结构异常)
  某模块课程数 = 0 → EMPTY_MODULE
  某模块课程数 = 1 且学分 = 0.5 → SUSPICIOUS_SINGLETON
```

#### ④ Module Completeness QA — 模块完整性检查

检测培养方案的模块结构是否符合该专业类型预期。

```
护理学预期模块: 公共基础 + 专业基础 + 专业核心 + 实践 + 选修
实际解析模块: 仅 "公共基础"

→ 判定: MODULE_COVERAGE_LOW (Parser 可能只解析了部分模块)
```

预期模块集合通过 Layout Profile 或专业类型预设。

### KQA 输出格式

```json
{
  "knowledge_quality": {
    "score": 92,
    "max": 100,
    "graded_at": "2026-08-04T...",
    "program_id": "nursing_2023",
    "issues": [
      {
        "type": "duplicate_course",
        "severity": "warning",
        "module": "专业核心",
        "course": "护理学基础",
        "detail": "跨模块出现 2 次: 专业核心(3.0) + 专业实践(1.5) — 可能为理论+实验拆分",
        "deduction": 0
      },
      {
        "type": "unexpected_module_assignment",
        "severity": "warning",
        "module": "公共基础",
        "course": "医学统计学",
        "detail": "医学类专业课程出现在公共基础模块 — 可能正常(统计方法课), 需人工确认",
        "deduction": 2
      }
    ],
    "warnings": [],
    "confidence_level": "high"
  }
}
```

### 评分规则

```
基准分: 100
每个 issue 根据 severity 扣分:
  error:   -10
  warning: -2  (可标记 deduction=0 如果确认为正常)
  info:    -0

confidence_level:
  score >= 90 → high      (可直接进入 Audit Engine)
  70 <= score < 90 → medium  (建议人工复核)
  score < 70 → low       (不可进入 Audit Engine)
```

### KQA 在 Pipeline 中的位置

```
Compiler
  ↓
Knowledge Intake (JSON 生成)
  ↓
Identity Management (去重)
  ↓
Layout Coverage (Parser Profile 匹配)
  ↓
Knowledge QA ← 新增      ← 语义可信度检查
  ↓
Knowledge DB (SQLite)    ← 只有 score ≥ 70 的入库
  ↓
Rule Engine
  ↓
Matcher
```

### 与 Validation 的关系

| 维度 | Validation (ADR-0006 §6) | KQA (新增) |
|------|--------------------------|------------|
| 检查对象 | Schema 合法性 | 业务可信度 |
| 检查方式 | 规则引擎 (YAML 阈值) | 统计 + 关键词 + 领域知识 |
| 失败后果 | BLOCK (不生成 JSON) | 降分 + 标记 (JSON 可生成但不可直接用于 Audit) |
| 典型错误 | 学分缺失 50%、模块数=0 | 课程放错模块、学分分布异常 |
| 是否可以自动化 | 100% 自动化 | 可自动化 + 人工复核标记 |

### Non-goal

KQA 不负责：
- 判断培养方案是否符合教育部门规定（那是 Accreditation Audit）
- 判断培养方案质量好坏（那是 Curriculum Review）
- 替代人工复核（KQA 标记可疑项，人工最终确认）

## Consequences

**正面**：
- Audit Engine 可以直接引用 `knowledge_quality.score` 判断输入可信度，而非重新推理
- 防止 "Schema-valid but business-wrong" 的数据进入决策管道
- 为后续 Rule Engine 提供 `confidence` 元数据——低置信度输入可以拒绝匹配或降级为"建议人工审核"
- 模块完整性检查可以反向发现 Parser 的 Layout Coverage 盲区

**负面**：
- 增加 Pipeline 步骤——每个 TrainingProgram 入库前多一次 QA 扫描
- 语义检查规则需要维护——不同专业的关键词分类可能不同
- 误报风险：KQA 可能标记正常课程为异常（需人工确认机制缓解）

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 把 KQA 逻辑并入 Validator | Validation 和 QA 职责不同：一是形式正确性（硬阻断），二是业务可信度（软评分）。合并会让 Validator 边界模糊 |
| 不做 KQA，依赖 Rule Engine 发现异常 | Rule Engine 处理毕业规则，不是数据质量。等到 Audit 阶段才发现"内科学在公共基础里面"，修复成本太高 |
| 用 LLM 做语义检查 | 违反 ADR-0002 (LLM 不参与计算)。关键词+规则的方法可解释、可审计、可复现 |

## References

- [ADR-0002: LLM 不参与计算](./ADR-0002-llm-not-calculate.md)
- [ADR-0003: Validation First](./ADR-0003-validation-before-analysis.md)
- [ADR-0006: Compiler MVP §6 Validator](./ADR-0006-compiler-mvp.md)
- [ADR-0011: Program Identity & Dedup](./ADR-0011-training-program-identity-dedup.md)

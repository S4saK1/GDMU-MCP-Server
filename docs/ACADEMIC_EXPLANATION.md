# ACADEMIC_EXPLANATION — Academic Explanation Layer

> Commit 27（Academic Explanation Layer）：在 Commit 26 AcademicPlan +
> Commit 25 AcademicContext 之上，构建 **Academic Copilot 的确定性解释层**
> ——把规划结果解释为结构化、可追溯的 ExplanationItem 清单与一段话总结。
>
> 解释必须：**deterministic / structured / explainable / read-only**。
> 本 Commit 不引入 Agent / LLM / RAG / Vector Database——全部是确定性
> 规则模板生成。

---

## 1. Explanation Architecture

```
 AcademicContext（Commit 25）
   │  AcademicPlanner（Commit 26）
   ▼
 AcademicPlan{remaining_credits, missing_courses, risk_level, ...}
   │  + AcademicContext（intelligence 段：gpa / 必修缺口）
   │  AcademicExplanationBuilder.build(plan, context)   ← 只读规则装配
   ▼
 AcademicExplanation{student_hash, major, risk_level,
                     explanations[ExplanationItem...],
                     summary, explanation_hash}
```

完整调用链（`kernel.get_academic_explanation(student_hash)`）：

```
 CopilotKernel.get_academic_explanation(student_hash)   ← 只读组合根
   │  AcademicContextBuilder.build_for_student（Commit 25）
   │  AcademicPlanner.plan（Commit 26）
   ▼
 AcademicExplanationBuilder.build(plan, context)        ← 解释层（本 Commit）
   │  rules.explain_*（CREDIT_GAP / CORE_COURSE_MISSING /
   │                  GPA_RISK / MANDATORY_COURSE_MISSING / KEEP_PACE）
   │  rules.build_summary（确定性模板）
   ▼
 AcademicExplanation.to_dict()                          ← 确定性输出
```

模块（`academic_copilot/explanation/`，**不 import ADE、不 import 任何仓库**）：

| 文件 | 内容 |
|---|---|
| `model.py` | `ExplanationItem`（type/title/description/evidence/rule）+ `AcademicExplanation`（6 字段）+ `compute_explanation_hash`（SHA256 稳定字段，**禁止 timestamp / random / PII**） |
| `rules.py` | 确定性解释规则（纯函数）：`explain_credit_gap` / `explain_core_course_missing` / `explain_gpa_risk` / `explain_mandatory_course_missing` / `build_explanations` / `build_summary` |
| `builder.py` | `AcademicExplanationBuilder.build(plan, context)`（鸭子输入，零副作用） |

## 2. ExplanationItem（结构化解释契约）

`ExplanationItem`（frozen dataclass）：

| 字段 | 说明 |
|---|---|
| `type` | 解释类型（CREDIT_GAP / CORE_COURSE_MISSING / GPA_RISK / MANDATORY_COURSE_MISSING / KEEP_PACE） |
| `title` | 标题（规则模板，如「剩余学分超过风险阈值」） |
| `description` | 描述（含具体数字/清单，可解释） |
| `evidence` | 结构化证据 dict（如 {required_credit, completed_credit, remaining_credit} 或 {gpa, threshold}）——上层可直接消费 |
| `rule` | 规则标识（如 `explanation.rules:credit_gap`），可追溯 |

## 3. AcademicExplanation（字段契约）

`AcademicExplanation`（frozen dataclass，**immutable**）：

| 字段 | 说明 |
|---|---|
| `student_hash` | 学生标识——**确定性脱敏哈希**（16-64 hex），拒绝明文学号 |
| `major` | 专业名（知识数据集口径） |
| `risk_level` | 风险分级（回声 AcademicPlan，LOW/MEDIUM/HIGH） |
| `explanations` | 解释项元组（确定性排序；无触发 → 单条 KEEP_PACE） |
| `summary` | 一段话总结（确定性模板：风险等级 + 解释项清单） |
| `explanation_hash` | SHA256(全部稳定字段)——**无时间 / 随机 / PII** |

### Deterministic Guarantee

- 同输入 → **同 explanation_hash / 同输出**（时间无关、可复现）；
- 模型无时间戳字段，`to_dict()` 无任何时间键；
- 只保留 student_id_hash，**无姓名 / 明文学号 / 身份证**（PII 检查）；
- 全部文本由规则模板生成（无 LLM、无随机数）。

## 4. Rule Mapping（Step 4 规格）

| type | 输入（builder 从 plan/context 提取） | 触发条件 | title |
|---|---|---|---|
| CREDIT_GAP | required / completed / remaining | remaining ≥ 20（复用 planning 常量） | 剩余学分超过风险阈值 |
| CORE_COURSE_MISSING | missing_courses | 非空 | 缺失核心课程 |
| GPA_RISK | gpa（context.intelligence.gpa） | gpa 非 None 且 < 2.5（与 Commit 23 同阈值） | GPA 风险原因 |
| MANDATORY_COURSE_MISSING | shortfall（复用 planning.rules.extract_mandatory_shortfall） | > 0 | 必修课程缺失 |
| KEEP_PACE | — | 无任何触发（兜底） | 学业状态良好 |

- 阈值**复用既有常量**（planning.rules.HIGH_REMAINING_CREDITS = 20；
  GPA 2.5 与 Commit 23 GPA_BELOW_THRESHOLD 同口径），不重写规则；
- summary 模板：`学业风险等级 {X}。共识别 {N} 项需关注：{T1}、{T2}…`；
  无解释项 → `当前学业状态良好，无显著风险缺口。`

## 5. Builder

`AcademicExplanationBuilder.build(plan, context)` → `AcademicExplanation`：

- student_hash / major / risk_level：回声 plan（口径一致）；
- required / completed / remaining / missing_courses：plan 段；
- gpa：context.intelligence.gpa（无数值成绩 → None，不触发 GPA_RISK）；
- mandatory_shortfall：context.intelligence 段（MANDATORY_CREDITS risk，
  **复用** planning.rules 提取，不重写）；
- explanations / summary：rules 生成（固定顺序 + KEEP_PACE 兜底）。

输入鸭子类型（plan 对象 + context 对象或 dict），不 import ADE；
零副作用：不写任何仓库、不修改输入、不自动选课。

## 6. Kernel / MCP 暴露

| 层 | 接口 |
|---|---|
| Kernel | `CopilotKernel.get_academic_explanation(student_hash)` → AcademicExplanation dict（**只读**：仅读 fixture + 知识数据集，**禁止写** state / registry / release / audit / gate / evaluation；不 import ADE、不调用 answer 链路） |
| MCP | `academic.get_academic_explanation`（inputSchema：student_hash 必填）——**查询接口，非 Agent** |

## 7. Tests

`academic_copilot/tests/test_academic_explanation.py`（83 个，≥60）覆盖：

| 区 | 数量 | 内容 |
|---|---|---|
| A. Model | 18 | ExplanationItem 契约 / frozen / hex 校验 / hash 64hex / 确定性 / **无时间字段** / 五敏感性 / JSON 往返 / to_dict 契约 / PII 检查 / dict 归一化 |
| B. Rules | 20 | 四个规则各触发与不触发边界（20 / 19.99 / 2.5 / 2.4 / None / 0）/ evidence·rule 字段 / 排序去重 / 聚合顺序 / KEEP_PACE 兜底 / summary 模板 |
| C. Builder | 14 | 字段回声 / 全触发顺序 / gpa 来源（对象与 dict）/ gpa None 与高 GPA 不触发 / KEEP_PACE 场景 / 同输入同 hash·同输出 / 不修改输入 / 真实 plan+context / 鸭子输入 |
| D. Kernel | 8 | 六键契约 / hash 存在 / 确定性 / student_hash 定位 / StudentNotFoundError / 轻量构造 / 与 builder 直调一致 |
| E. MCP | 11 | spec 注册 / student_hash 必填 / 非 Agent 参数 / handler / dispatch / 缺参 / STUDENT_NOT_FOUND / MAJOR_NOT_FOUND / kernel_server 注册 / 无重复 |
| F. Security | 12 | **查询前后 registry / release / audit / state sqlite 哈希不变** + **knowledge 数据集 json 哈希不变** / explanation_hash·plan_hash·context_hash 跨调用不变 / explanation 包无 ADE·sqlite·网络·LLM import / 无写语句 / frozen / 输出无 PII 键 |

## 8. Quality Gate

| 项 | 命令 | 结果 |
|---|---|---|
| pytest | `python -m pytest academic_copilot/tests` | 1029 passed（基线 946 + 新增 83） |
| pytest（根） | `python -m pytest tests` | 213 passed（工具数计数断言 25→26 同步） |
| compileall | `python -m compileall -q academic_copilot` | 通过 |
| ruff | `ruff check academic_copilot/explanation academic_copilot/kernel.py academic_copilot/mcp.py` | 零告警 |
| Zero Change | `git diff` | `server.py` / `gdmu_mcp/` / `packages/ade/` 零改动 |

## 9. No LLM

- 解释全部由**确定性规则模板**生成（文本、数字、清单均来自结构化输入）；
- 无网络调用、无模型推理、无随机数——同输入任意时刻重建 → 同解释；
- 未来 LLM 扩展（如自然语言化描述）只能作为 explanation_hash 覆盖之外的
  增强展示，绝不改变解释事实（与 Commit 23 §6 同风格）。

## 10. 禁止事项

本 Commit 明确不引入：**Agent**（查询接口，非 Agent）、**LLM**（纯规则
模板）、**RAG / Vector Database**（无检索、无向量）、**timestamp /
random / PII**（hash 与输出均不含）、**修改数据库 / 成绩**（零写入）、
**自动选课**、**自动毕业审核**（毕业判定只回声 ADE）。

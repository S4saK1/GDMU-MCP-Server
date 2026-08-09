# ACADEMIC_INTELLIGENCE — Academic Intelligence Layer

> Commit 23：在 Knowledge Registry / Gate / Audit / Provenance（Commit 13-22）
> 之上，建设**面向学生的 Academic Copilot Intelligence Layer**——把
> student profile + 只读知识上下文聚合为一次**确定性、时间无关**的
> AcademicInsight（GPA + 学分进度 + 毕业风险 + 建议）。
> 原则：**不破坏既有治理链路；只读；无 LLM；无自动修改数据；无自动选课；
> 毕业判定只回声 ADE；一切通过现有 Kernel/MCP 暴露。**

---

## 1. Architecture

```
 MCP academic.analyze_academic_state（student_hash）
   │
   ▼
 CopilotKernel.analyze_academic_state(student_hash)      ← 只读组合根
   │  _resolve_profile()            （state 缓存 / bridge 抓取，只读）
   │  context_for(profile)          （ADE 只读上下文：progress / snapshot 回声）
   │  _semantic_completion()        （语义层只读聚合，Commit 7.2）
   ▼
 KnowledgeContext（只读知识上下文）
   │  total_required_credits        ← ADE AcademicProgress 回声
   │  mandatory_required/completed  ← 语义层 MANDATORY 模块
   │  core_courses                  ← 必修模块课程清单（ADE normalizer 规范化）
   │  graduation_status             ← ADE 判定回声（PASS/FAIL/UNKNOWN）
   ▼
 AcademicAnalyzer.analyze(profile, context)               ← 确定性规则引擎
   │  compute_gpa / classify_gpa
   │  _build_risks / _build_recommendations
   ▼
 AcademicInsight {student_hash, gpa, gpa_class, credit_progress,
                  graduation_status, risks, recommendations,
                  risk_level, insight_hash}
```

模块（`academic_copilot/intelligence/`，**不 import ADE、不 import 任何仓库**）：

| 文件 | 内容 |
|---|---|
| `model.py` | `AcademicRiskLevel`（LOW/MEDIUM/HIGH）、`GpaClass`、`AcademicInsight`（frozen）+ `compute_insight_hash` |
| `analyzer.py` | `KnowledgeContext`（只读输入契约）+ `AcademicAnalyzer` + `compute_gpa`/`classify_gpa` |

## 2. Rule Engine（第一版，确定性）

### GPA（4.0 标尺，学分加权）

百分制 → 绩点分段表：`>=90→4.0, 85-89→3.7, 82-84→3.3, 78-81→3.0,
75-77→2.7, 72-74→2.3, 68-71→2.0, 64-67→1.5, 60-63→1.0, <60→0.0`。

- 只统计有数值成绩（grade 非 None）的课程；**不及格课程绩点 0.0，参与加权**；
- 无数值成绩 → `gpa=None`（不伪造数字）；
- 结果 `round(…, 4)`，保证哈希可复现。

分类阈值：`>=3.5 excellent / >=3.0 good / >=2.5 normal / <2.5 risk`（None → unknown）。

### 毕业风险（v1 规则表）

| 风险类型 | 触发条件 | 级别 |
|---|---|---|
| `MANDATORY_CREDITS` | 必修学分缺口 > 0 | MEDIUM |
| `MANDATORY_CREDITS` | 缺口 >= 15 学分 | HIGH |
| `CORE_COURSE_MISSING` | 核心课程（必修模块课程）未通过 | HIGH |
| `GPA_BELOW_THRESHOLD` | GPA < 2.5 | HIGH |
| `GPA_DROP` | 最近学期 GPA 低于先前学期均值 > 0.5 | MEDIUM |
| `GPA_DROP` | 同上且 > 1.0 | HIGH |

- 核心课程匹配：课程名规范化（全角→半角、CJK 罗马数字→ASCII、空白折叠，
  与 ADE normalizer 语义一致，**纯 stdlib**）+ 别名映射；
- `risk_level`（整体）= risks 中最高级别；无风险 → LOW；
- risks 按 type 升序输出（确定性）。

### 建议（由风险触发，确定性）

`IMPROVE_GPA`（GPA<3.0）· `COMPLETE_MANDATORY`（必修缺口）·
`COMPLETE_CORE`（核心课程缺失）· `WATCH_TREND`（GPA 下降）·
无风险时 `KEEP_PACE`。

### 禁止

**不使用 LLM**（纯规则，无网络调用）；**不自动修改数据**（analyzer 零写入，
不 import 仓库/sqlite）；**不自动选课**（只输出建议，不产生任何教务动作）。

## 3. Graduation Status（毕业判定边界）

`graduation_status.status` 是 **ADE 判定的只读回声**（`context.snapshot.status`，
缺省 UNKNOWN）——本层**不独立判定毕业**。本层只补充确定性缺口数字：
`missing_required_credits / missing_mandatory_credits / missing_core_courses`。

## 4. Deterministic Hash

```
insight_hash = SHA256(
    student_hash, gpa, gpa_class, credit_progress,
    graduation_status, risks, recommendations
)   # sort_keys 序列化 → 64 hex；不含任何时间
```

同输入任意时刻重建 → 同哈希（与 event_id / release_hash / gate_hash /
provenance_hash 同风格）；`to_dict()` 输出无时间戳。

## 5. Kernel / MCP 暴露

| 层 | 接口 |
|---|---|
| Kernel | `CopilotKernel.analyze_academic_state(student_hash, refresh=False, session=None)` → dict（只读：不写 state/registry/release/audit，不绕过 gate，不加载知识） |
| MCP | `academic.analyze_academic_state`（inputSchema：student_hash 必填 + refresh 可选） |

## 6. Future LLM Extension

第一版是**纯规则引擎**（确定性、可回归、可审计）。未来 LLM 扩展的接入点
（不改变现有契约）：

- **不改规则**：`AcademicInsight` 字段结构冻结；LLM 只能作为
  `recommendations` 的**增强生成**（如自然语言化建议），且必须
  `insight_hash` 覆盖其输出保持可复现；
- **只读边界不变**：LLM 永远不写数据、不自动选课、不改变毕业判定
  （毕业判定仍是 ADE 的唯一职责）；
- **可插拔**：`AcademicAnalyzer` 保持无状态；未来可加 `AnalyzerExtension`
  协议（规则 → LLM 摘要），由 Kernel 装配，缺省关闭；
- **治理约束**：任何 LLM 路径都必须过 Audit observer（留痕）且不产生
  bypass。

## 7. Tests

`tests/test_academic_intelligence.py`（68 个，≥50）覆盖：A. model hash
（确定性/64hex/五元敏感性/无时间参数/自动 hash 一致/to_dict 契约/JSON 往返/
frozen）/ B. GPA（分段表/加权/不及格 0 分/无成绩 None/分类阈值/四舍五入稳定）/
C. 风险规则（GPA 阈值/必修缺口 MEDIUM·HIGH/核心缺失 HIGH/别名命中/异常下降
MEDIUM·HIGH/整体风险取最高）/ D. graduation（ADE 回声/缺口数字/UNKNOWN）/
E. recommendations（各触发 + KEEP_PACE）/ F. determinism（重复分析一致/
risks 排序/输出无时间）/ G. no mutation（无 LLM/网络/sqlite import；鸭子类型
profile 证明 ADE-free；上下文 frozen）/ H. kernel（八项：字段齐全/ADE 回声/
语义层必修/核心派生/GPA 一致性/确定性/只读（audit·registry·release·state
前后不变）/不绕过 gate）/ I. MCP（spec/handler/缺参/dispatch/refresh 透传）。

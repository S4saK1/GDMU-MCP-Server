# ACADEMIC_DASHBOARD — Academic Dashboard View Layer

> Commit 28（Academic Dashboard View Layer）：基于 Commit 25 Academic
> Context + Commit 26 Academic Planning + Commit 27 Academic Explanation，
> 构建 **Academic Copilot 第一版用户展示层**——组合 StudentProfile +
> AcademicContext + AcademicPlan + AcademicExplanation 为稳定的
> `AcademicDashboard`（学生视角综合学业状态展示），并输出 Markdown。
>
> 定位：**Academic Copilot Presentation Layer**（View Model / Read Model /
> Formatter / Dashboard Query），**不是 AI Agent Layer**。
> 本 Commit 不引入 Agent / LLM / RAG / Vector Database / 自动决策 /
> 自动修改成绩 / 自动选课 / 自动毕业审核。

---

## 1. Capability

| 能力 | 说明 |
|---|---|
| View Model | `AcademicDashboard`（frozen，11 字段，确定性 dashboard_hash） |
| Read Model | `AcademicDashboardBuilder`（只组合不重算，鸭子输入） |
| Formatter | `format_dashboard_markdown`（纯函数，复用 academic_view 风格） |
| Dashboard Query | Kernel `get_academic_dashboard` / MCP `academic.get_dashboard` / CLI `scripts/academic_dashboard.py` |

## 2. Architecture

```
 AcademicContext（Commit 25）
   │  AcademicPlanner（Commit 26）
   ▼
 AcademicPlan
   │  AcademicExplanationBuilder（Commit 27）
   ▼
 AcademicExplanation
   │  + StudentProfile（context.student，profile_hash）
   │  AcademicDashboardBuilder.build(student_profile, context, plan, explanation)
   ▼
 AcademicDashboard{student_hash, major, academic_status, credits, gpa,
                   risk_level, risk_summary, plan_summary, explanations,
                   recommendations, dashboard_hash}
   │  formatter（纯函数）→ Markdown
   ▼
 MCP academic.get_dashboard / CLI scripts/academic_dashboard.py
```

完整调用链（`kernel.get_academic_dashboard(student_hash)`）：

```
 CopilotKernel.get_academic_dashboard(student_hash, refresh=False, version="")
   │  AcademicContextBuilder.build_for_student（Commit 25）
   │  AcademicPlanner.plan（Commit 26）
   │  AcademicExplanationBuilder.build（Commit 27）
   ▼
 AcademicDashboardBuilder.build(context.student, context, plan, explanation)
   ▼
 AcademicDashboard.to_dict()
```

模块（`academic_copilot/dashboard/`，**不 import ADE / sqlite / 网络 / LLM**）：

| 文件 | 内容 |
|---|---|
| `model.py` | `AcademicDashboard`（frozen，11 字段）+ `compute_dashboard_hash` |
| `builder.py` | `AcademicDashboardBuilder`（只组合不重算，鸭子输入） |
| `formatter.py` | `format_dashboard_markdown`（纯函数） |

## 3. AcademicDashboard（字段契约）

`AcademicDashboard`（frozen dataclass，**immutable**）：

| 字段 | 来源（回声，不重算） |
|---|---|
| `student_hash` | 确定性脱敏哈希（16-64 hex），拒绝明文学号 |
| `major` | plan 回声（知识数据集口径） |
| `academic_status` | context.intelligence.graduation_status.status（无 ADE 回声 → UNKNOWN，不伪造毕业判定） |
| `credits` | plan 回声 `{completed_credits, required_credits, remaining_credits}` |
| `gpa` | context.intelligence.gpa（无数值成绩 → None） |
| `risk_level` | plan.risk_level 回声（LOW/MEDIUM/HIGH） |
| `risk_summary` | explanation.summary 复用（确定性文本） |
| `plan_summary` | builder 确定性模板（剩余学分 / 缺失课程 / 建议数，不重算指标） |
| `explanations` | explanation.explanations 回声 |
| `recommendations` | plan.recommended_actions 回声（只读建议） |
| `dashboard_hash` | SHA256(student_hash, profile_hash, context_hash, plan_hash, explanation_hash) |

### Deterministic Guarantee

- dashboard_hash = SHA256(**五元组既有哈希**)，**禁止 timestamp / random / PII**；
- 同输入 → 同 hash / 同输出（时间无关、可复现）；
- 模型无时间戳字段，`to_dict()` 无任何时间键；
- 只保留 student_id_hash，无姓名 / 明文学号 / 身份证。

## 4. Dashboard Builder（只组合不重算）

`AcademicDashboardBuilder.build(student_profile, context, plan, explanation)`：

- 指标全部**回声既有层**（GPA / 风险 / 毕业状态已在 Commit 23-27 计算）；
- plan_summary 为确定性组织文本（剩余学分 / 缺失核心课程门数 / 建议条数）；
- risk_summary 复用 explanation.summary（不重写）；
- 输入鸭子类型（对象或 dict 均可），不 import ADE；
- 零副作用：不写任何仓库、不修改输入、不自动决策 / 选课 / 改成绩。

## 5. Dashboard Formatter（纯函数）

`format_dashboard_markdown(dashboard) → str`：

```
# Academic Copilot Dashboard

## 基本信息
- 专业：英语
- 学业状态：UNKNOWN

## 学业进度
- 已完成学分：87.5 / 总学分：124.0 / 剩余学分：36.5

## GPA
2.75

## 风险等级
- HIGH
- 学业风险等级 HIGH。共识别 3 项需关注：…

## 当前问题
- **缺失核心课程**：有 20 门核心课程尚未修读通过：…

## 建议
- 尚缺 36.5 学分（要求 124.0，已完成 87.5），建议按培养方案补修
```

风格复用 academic_view/formatter.py（`#` 标题 + `-` 列表 + 表格 + 空行 +
结尾换行），**不重复创建 formatter 规范**；gpa None → 如实标注；空列表 → （无）。

## 6. Kernel / MCP / CLI 暴露

| 层 | 接口 |
|---|---|
| Kernel | `CopilotKernel.get_academic_dashboard(student_hash, refresh=False, version="")` → AcademicDashboard dict（**只读**：仅读 fixture + 知识数据集，**禁止写** registry / release / audit / sqlite / state；不 import ADE；refresh 兼容保留，fixture 路径无缓存语义） |
| MCP | `academic.get_dashboard`（student_hash 必填 + version 可选）→ `{major, credits, gpa, risk, summary, recommendations}`——**查询接口，非 Agent Tool** |
| CLI | `python scripts/academic_dashboard.py <student_hash>` → Markdown Dashboard（MVP Demo，零网络） |

## 7. Tests

`academic_copilot/tests/test_academic_dashboard.py`（64 个，≥60）覆盖：

| 区 | 数量 | 内容 |
|---|---|---|
| A. Model | 10 | frozen / 拒绝明文学号 / dashboard_hash 必填 64hex / 五元组 / 确定性 / 四哈希敏感性 / to_dict 十一键（无时间戳）/ JSON 往返 / 无 PII 键 |
| B. Builder | 15 | 字段回声（student_hash/major/risk/credits/gpa/status）/ risk_summary 复用 / plan_summary 模板 / 确定性 / 不修改输入 / 鸭子输入（dict）/ LOW 场景 / 真实链路 |
| C. Formatter | 10 | 纯函数 / 区块标题 / 字段 / GPA（含 None）/ 解释与建议 / 空列表（无）/ hash 尾注 / dict 输入 |
| D. Kernel | 10 | 十一键契约 / hash / 确定性 / student_hash 定位 / 值正确 / UNKNOWN 回声 / version 透传 / 错误传播 / 轻量构造 / 与 builder 一致 |
| E. MCP | 10 | spec（student_hash 必填 + version）/ 非 Agent 参数 / handler / dispatch / version 透传 / 缺参 / STUDENT_NOT_FOUND / MAJOR_NOT_FOUND / 工具数 27 / kernel_server 注册 |
| F. Security | 9 | **查询前后 registry / release / audit / state sqlite 哈希不变** + knowledge json 不变 / state 不创建 / hash 跨调用不变 / dashboard 包无 ADE·sqlite·网络·LLM import / 无写语句 |

## 8. Quality Gate

| 项 | 命令 | 结果 |
|---|---|---|
| pytest | `python -m pytest academic_copilot/tests` | 1093 passed（基线 1029 + 新增 64） |
| pytest（根） | `python -m pytest tests` | 213 passed（工具数计数断言 26→27 同步） |
| compileall | `python -m compileall -q academic_copilot` | 通过 |
| ruff | `ruff check academic_copilot/dashboard academic_copilot/kernel.py academic_copilot/mcp.py` | 零告警 |
| Zero Change | `git diff` | `server.py` / `gdmu_mcp/` / `packages/ade/` 零改动；Registry / Release / Audit lifecycle 零改动 |

## 9. 禁止事项

本 Commit 明确不引入：**Agent**（查询接口，非 Agent Tool）、**LLM**、
**RAG / Vector Database**、**自动决策**、**自动修改成绩**、**自动选课**、
**自动毕业审核**（academic_status 只回声既有层，毕业判定只回声 ADE）。

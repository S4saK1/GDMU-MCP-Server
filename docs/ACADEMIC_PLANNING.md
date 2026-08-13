# ACADEMIC_PLANNING — Academic Planning Layer

> Commit 26（Academic Planning Layer）：在 Commit 25 Academic Copilot Context
> 之上，构建 **Academic Copilot 的确定性学业规划层**——把 Context 的只读
> 分析结果装配为可解释的 AcademicPlan（学分缺口 / 缺失课程 / 风险分级 /
> 建议，确定性 plan_hash）。
>
> 定位：**Structured Academic Intelligence System**。本 Commit 不引入
> Agent / LLM / RAG / Vector Database——全部是结构化、确定性、只读的
> 规则装配。规划必须：**deterministic / read-only / explainable**。

---

## 1. Architecture

```
 AcademicContext（AcademicCopilotContext，Commit 25）
   │  student 段：credits_completed / credits_required
   │  knowledge 段：major（数据集口径）
   │  intelligence 段：缺失核心课程 / 必修缺口（Commit 23 规则输出）
   ▼
 AcademicPlanner.plan(context)        ← 纯规则装配（rules.py），零写入
   │  credit gap / mandatory missing / core missing / risk / actions
   ▼
 AcademicPlan{student_hash, major, completed_credits, required_credits,
              remaining_credits, missing_courses, risk_level,
              recommended_actions, plan_hash}
```

完整调用链（`kernel.get_academic_plan(student_hash)`）：

```
 CopilotKernel.get_academic_plan(student_hash)      ← 只读组合根
   │  AcademicContextBuilder.build_for_student      （Commit 25，fixture 路径）
   ▼
 AcademicPlanner.plan(context)                      ← 规划层（本 Commit）
   │  rules.credit_gap / classify_risk / build_actions
   ▼
 AcademicPlan.to_dict()                             ← 确定性输出
```

模块（`academic_copilot/planning/`，**不 import ADE、不 import 任何仓库**）：

| 文件 | 内容 |
|---|---|
| `model.py` | `AcademicPlan`（frozen，9 字段）+ `compute_plan_hash`（SHA256 全部稳定字段，**禁止时间字段**） |
| `rules.py` | 确定性规则表（纯函数）：`credit_gap` / `extract_missing_core` / `extract_mandatory_shortfall` / `classify_risk` / `build_actions` |
| `planner.py` | `AcademicPlanner.plan(context)`（鸭子类型输入，零副作用） |

## 2. AcademicPlan（字段契约）

`AcademicPlan`（frozen dataclass，**immutable**）：

| 字段 | 说明 |
|---|---|
| `student_hash` | 学生标识——**确定性脱敏哈希**（16-64 hex），拒绝明文学号 |
| `major` | 专业名（知识数据集口径，如 英语） |
| `completed_credits` | 已获学分（PASSED 课程学分之和，round 2） |
| `required_credits` | 毕业要求学分（知识包 total_credits） |
| `remaining_credits` | 剩余学分缺口 = max(0, required − completed)，clamp 0 |
| `missing_courses` | 缺失课程清单（核心课程未通过，规范化名，排序去重） |
| `risk_level` | 规划风险分级（LOW / MEDIUM / HIGH，**本层规则**计算） |
| `recommended_actions` | 建议行动 `[{type, text, ...}]`——确定性排序、**只读建议** |
| `plan_hash` | 确定性哈希——SHA256(全部稳定字段)，时间无关 |

### 保证

- **immutable**：frozen dataclass，无任何写入方法；
- **deterministic**：同输入 → 同输出（plan_hash 可复现）；
- **禁止时间字段**：模型无 created_at，plan_hash 不覆盖任何时间戳
  （与 profile_hash / insight_hash / context_hash 同风格）；
- **不保存敏感信息**：只保留 student_id_hash，无姓名 / 明文学号 / 身份证；
- **不参与毕业判定**：本层只输出规划建议，毕业判定仍只回声 ADE。

## 3. Deterministic Hash

```
plan_hash = SHA256(
    student_hash,          # 脱敏学生标识
    major,                 # 专业名
    completed_credits,     # 已获学分（round 4）
    required_credits,      # 要求学分（round 4）
    remaining_credits,     # 剩余缺口（round 4）
    missing_courses,       # 缺失课程（排序去重）
    risk_level,            # 风险分级
    recommended_actions,   # 建议（逐项 dict）
)   # sort_keys 序列化 → 64 hex；不含任何时间
```

## 4. Planning Rules（Step 4 规格）

| 规则 | 输入 | 输出 |
|---|---|---|
| Credit Gap | required / completed | `remaining_credits = max(0, required − completed)` |
| Mandatory Missing | intelligence 段 MANDATORY_CREDITS risk | 必修模块缺口 shortfall（>0 有缺失） |
| Core Missing | intelligence 段 graduation_status | 缺失核心课程清单（排序去重） |
| Risk Classification | remaining + missing_core | 见下表 |

### Risk Classification（本层规则）

| 条件 | 级别 |
|---|---|
| 缺失核心课程 **或** remaining ≥ 20 | HIGH |
| 10 ≤ remaining < 20 | MEDIUM |
| remaining < 10 | LOW |

> 注意：这是**规划层独立规则**，与 Commit 23 intelligence 段整体风险
> （MANDATORY_CREDITS / CORE_COURSE_MISSING / GPA_BELOW_THRESHOLD /
> GPA_DROP 规则表）口径不同——planner 用它计算 plan.risk_level。

### Recommended Actions（只读建议，确定性）

`COMPLETE_CREDITS`（剩余学分>0）· `COMPLETE_MANDATORY`（必修缺口>0）·
`COMPLETE_CORE`（逐门缺失核心课程，按课程名排序）· 无缺口 → `KEEP_PACE`。

**只读建议**：不自动选课、不修改成绩、不写任何存储。

## 5. Planner

`AcademicPlanner.plan(context)` → `AcademicPlan`：

- completed / required：student 段（Commit 24 画像层聚合）；
- remaining：`credit_gap`（clamp 0）；
- missing_courses：intelligence 段缺失核心课程；
- risk_level：`classify_risk`（**本层规则**）；
- recommended_actions：`build_actions`（确定性）。

输入鸭子类型（.student_hash / .student / .intelligence / .knowledge），
**不 import ADE**；零副作用：不写任何仓库、不触发状态流转、不调外部服务。

## 6. Kernel / MCP 暴露

| 层 | 接口 |
|---|---|
| Kernel | `CopilotKernel.get_academic_plan(student_hash)` → AcademicPlan dict（**只读**：仅读 fixture + 知识数据集，不写 state / registry / release / audit / gate / evaluation；不 import ADE、不调用 answer 链路） |
| MCP | `academic.get_academic_plan`（inputSchema：student_hash 必填）——**查询接口，非 Agent** |

## 7. Tests

`academic_copilot/tests/test_academic_planning.py`（78 个，≥60）覆盖：

| 区 | 数量 | 内容 |
|---|---|---|
| A. Model | 17 | frozen / hex 校验（16 & 64 / 拒绝明文学号）/ plan_hash 64hex / 确定性 / **无时间字段**（模型无 created_at、to_dict 无时间戳）/ 六敏感性 / to_dict 契约 / JSON 往返 / 负学分拒绝 |
| B. Rules | 19 | classify_risk 边界（20 / 10 / 0 / 缺核心必 HIGH）/ credit_gap（含 clamp / round 2）/ 缺失提取（dict 与对象、排序去重、兜底）/ build_actions 全触发与 KEEP_PACE |
| C. Planner | 14 | 字段来源 / remaining 计算 / 本层风险规则（intelligence 无风险但 remaining≥20 → HIGH）/ actions / 确定性 / 不修改 context / 鸭子输入 / major 来源 |
| D. Kernel | 8 | 九键契约 / hash 存在 / 确定性 / **student_hash 定位**（哈希非 stem）/ StudentNotFoundError / 轻量构造（无 ADE app/state）/ 与 planner 直调一致 / 值正确 |
| E. MCP | 11 | spec 注册 / student_hash 必填 / 非 Agent 参数 / handler / dispatch / 缺参 / STUDENT_NOT_FOUND / MAJOR_NOT_FOUND / kernel_server 注册 / 无重复 |
| F. Security | 9 | **查询前后 registry / release / audit / state sqlite 哈希不变** / plan_hash·context_hash 跨调用不变 / 数据集文件不变 / planning 包无 ADE·sqlite·网络·LLM import / 无写语句 / frozen |

## 8. Quality Gate

| 项 | 命令 | 结果 |
|---|---|---|
| pytest | `python -m pytest academic_copilot/tests` | 946 passed（基线 868 + 新增 78） |
| pytest（根） | `python -m pytest tests` | 213 passed（工具数计数断言 24→25 同步） |
| compileall | `python -m compileall -q academic_copilot` | 通过 |
| ruff | `ruff check academic_copilot/planning academic_copilot/kernel.py academic_copilot/mcp.py` | 零告警 |
| Zero Change | `git diff` | `server.py` / `gdmu_mcp/` / `packages/ade/` 零改动 |

## 9. 禁止事项

本 Commit 明确不引入：**Agent**（查询接口，非 Agent）、**LLM**（纯结构化
规则）、**RAG / Vector Database**（无检索、无向量）、**修改数据库**
（零写入）、**修改成绩**（只读输入）、**自动选课**（建议只读，不产生
任何教务动作）、**自动毕业审核**（毕业判定只回声 ADE）。

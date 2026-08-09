# Academic Context 与 State 分析

## 1. 当前是否存在 Student Context？

存在，但是“进程内、按请求重建、不持久化”的 Student Context，且存在两套互不相通的上下文。

### 1.1 ADE 侧：CopilotContext

- 位置：`academic-copilot-framework/packages/ade/copilot/context.py`。
- 内容：`student_hash`、`profile`、`program`、`transcript`、`progress`、`risk`、`snapshot`（AuditSnapshot）、`plans`、`context_hash`。
- 构建：`CopilotContextBuilder.build()/build_from_profile()`，每次请求都重新执行“决策 → 审计 → 匹配 → 进度 → 风险（→ 计划）”全流程。
- 特征：frozen dataclass；`context_hash` 内容寻址；只存在于调用栈内。

### 1.2 gdmu_agent 侧：无显式 Context

- 没有统一的 Student Context 对象；各工具独立拉取原始数据（成绩/课表/学籍），分析类工具（`profile.py`、`warning.py`）在调用时临时组装。
- `packages/domain/entities.py:AgentContext`（ACF 定义）只在 mock 层被构造，没有运行时实例。

## 2. Context 从哪里来？

| 路径 | 来源 |
|---|---|
| ADE | 调用方传入 `StudentProfile`（demo JSON 或代码构造）；`build_from_profile` 内部由 `TranscriptSnapshot` 生成 |
| gdmu_agent | 工具内实时抓取正方教务（`cj_tool`、`xsxyqk_tool`、`grxx_tool` 等） |
| MCP 侧 | 没有“拉数据 → 建 Context”的步骤；MCP 调用是工具级原子操作 |

关键缺口：没有任何代码把 gdmu_agent 抓到的教务数据转换为 ADE 的 `StudentProfile` 或 `TranscriptSnapshot`。

## 3. Context 是否持久化？

未实现。

- `CopilotContext`、`AuditSnapshot`、`AcademicProgress` 均为内存对象；`data/ade.sqlite` 只存培养方案知识库（`program_identity`、`training_program`、`artifact`、`quality_report`、`promotion_event`），不存学生快照。
- 没有任何按 student_hash 存储/读取 Context 的仓库代码。
- gdmu_agent 侧仅 `.cache/`（xsxyqk 结果 1h）与 Scheduler 配置 JSON 落盘，均非学业 Context。

## 4. Session 与 Context 如何区分？

当前区分是“契约级”的（`packages/ade/application/session.py`）：

- `StudentSession` 是绑定关系（student_hash + snapshot_hash + context_hash + created_from），不含业务数据。
- `CopilotContext` 是业务状态本体。
- 校验规则：`answer_session()` 要求 session 与 profile/context 的哈希一致，否则拒绝。

局限：

- Session 无存储（每次 `create_session()` 生成新对象，`session_id` 是内容哈希前 16 位）。
- 无过期/续期逻辑（注释里提到 TTL，代码无字段）。
- MCP 侧根本没有 Session 概念（工具级调用，无状态）。

## 5. Agent 是否可以获得统一 Academic State？

当前不能。

- 没有统一 State 服务或 API；没有“学生 → 最新成绩/进度/风险/毕业状态”的聚合读取点。
- 两套模型（ADE `StudentProfile`/`TranscriptSnapshot` vs gdmu_agent 原始 JSON vs ACF `AgentContext`）字段不同、无转换器。
- 即使在 ADE 内部，`context_for()` 每次全量重算，也没有“增量/缓存后的 State 视图”。

## 6. 当前是否存在 Memory？

不存在（无任何形式的记忆）。

- 无向量库/语义记忆。
- 无历史对话/历史快照/历史计划存储（`AuditSnapshot` 虽可哈希比较，但没有仓库落盘）。
- 无长期用户画像（`metrics.log` 只记录路由与调用计数，不记录学业状态）。
- Scheduler 持久化的是任务配置，不是学业记忆。

## 7. 缺失点清单

| 缺失项 | 现状证据 | 影响 |
|---|---|---|
| Student Context 持久化 | 无 snapshot 仓库 | 重启即丢；无法做历史对比（ReplayEngine 有 diff 能力但无数据可回放） |
| 数据 → Context 转换器 | capability 为 mock、无 adapter 接线 | 决策引擎无法消费真实教务数据 |
| 统一 Academic State API | 无 get_state(student) 服务 | Agent 每次自行拼装；无法做一致视图 |
| Session 存储/过期 | StudentSession 纯内存 | 无法支撑多轮产品会话 |
| Memory | 无 | 无法做个性化/连续对话/趋势提醒 |
| 事件与增量更新 | event_bus.py 存在但无订阅方 | 成绩更新无法触发状态刷新 |
| 快照历史 | ReplayEngine 存在但无存储 | “为什么去年没过今年过了”无法回答 |

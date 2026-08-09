# 向 Academic Copilot 演进的路线图

> 从当前代码出发：先补“断点”，再做“产品化”。每一阶段给出目标、需修改的核心模块、新增模块、架构变化与验证方式。

## 前置判断

当前代码的可复用资产：

- 决策引擎（ADE `decision/audit/rule/matcher/risk/simulation/planner`）——学校无关、确定性、带证据，接近产品级。
- 知识编译流水线（PDF→JSON→SQLite + KQA）——可用。
- 19 个教务数据工具——GDMU 专用但功能完整。
- 会话/调度/通知/度量基础设施——雏形可用。

最大断点（按顺序）：

1. ADE 决策引擎与真实教务数据之间没有转换层（capability 是 mock）。
2. ADE 的 Copilot 能力没有真实对外服务（MCP/REST 均未接线）。
3. 没有学生状态持久化与统一 Academic State。
4. 没有工作流引擎与记忆。
5. 学校适配层（SchoolProvider）未接线，且工具层硬编码。

---

## Phase 0：打通“数据 → 决策”断点（当前缺口最小、价值最高）

**目标**：让 ADE 能消费 gdmu_agent 抓取的真实数据，产出一条可演示的端到端毕业判定链路。

**需修改的核心模块**：
- `academic-copilot-framework/packages/capability/implementations.py`：把 mock 换成真实数据源调用（通过新 Adapter）。
- `gdmu_agent/tools/`：增加标准输出（在保留原 `{ok,data}` 前提下）或新增转换函数。
- `academic-copilot-framework/packages/ade/student/`：确认 `TranscriptSnapshot` 为标准输入模型。

**新增模块**：
- `academic_data_bridge`（仓库内）：`gdmu_agent` 原始 JSON → `CourseRecord[]/TranscriptSnapshot/StudentProfile` 的转换器 + 校验（复用 `packages/validation/engine.py` 的 V001–V005 思路）。
- Adapter 接线：让 `GDMUProvider.map_fields()` 成为转换器第一环。

**架构变化**：
- 数据核 → 转换层 → 决策核的显式依赖出现；`capability` 层从 mock 变为真实现。

**验证方式**：
- 用真实 `jw_session.json`（本机）跑：`xsxyqk + cj` → StudentProfile → `get_student_status`，与 `graduation_analyzer` 结果人工对账。
- 新增 1 个集成测试（数据桥 + ADE），CI 覆盖。

## Phase 1：Academic Context 与统一 State

**目标**：把“按请求重建”改为“持久化、可增量刷新、可回放的 Student Academic State”。

**需修改的核心模块**：
- `packages/ade/application/`：`AcademicCopilotApplication` 增加 state 读取路径（不再每次全量重建）。
- `packages/ade/copilot/context.py`：Context 构建支持“已有快照 + 增量数据”。
- `gdmu_mcp/server.py`：增加会话入口（如 `academic.get_state`）或保留工具级调用。

**新增模块**：
- `SnapshotRepository`：按 `student_hash` 存 `AuditSnapshot`/`CopilotContext`（SQLite 扩展或独立库）。
- `AcademicStateService`：`get_state(student)` → 最新 transcript/进度/风险/毕业状态；支持版本与 `data_freshness`。
- `SessionStore`：`StudentSession` 持久化 + TTL。

**架构变化**：
- 状态从“无状态函数式”变为“有状态的聚合服务”；`ReplayEngine` 有数据可回放。
- 事件总线（`packages/domain/event_bus.py`）接入：成绩更新事件 → 状态失效/重建。

**验证方式**：
- 两次查询返回同一 `state_hash`，数据变化后 hash 变化；
- 快照回放测试：`ReplayEngine.diff(snapshot_v1, snapshot_v2)` 给出“今年为什么能毕业”；
- 多轮会话测试（create_session → 多次 answer_session → 状态刷新）。

## Phase 2：Copilot 对外服务 + Workflow Engine + Notification

**目标**：ADE 能力成为可被产品调用的服务，并具备多步流程与主动触达。

**需修改的核心模块**：
- `packages/ade/adapters/mcp/tools.py`：`MCPToolset` 接入真实服务器（新增 `academic_mcp_server.py`，或并入 `gdmu_mcp/server.py` 统一暴露 `academic.*` 工具）。
- `packages/ade/api/`：基于 `ApiRequest/ApiResponse` 实现 REST 层（FastAPI），契约已具备。
- `gdmu_agent/infra/scheduler.py` + `notify.py`：从“任务调度”升级为“事件驱动通知”。

**新增模块**：
- `WorkflowEngine`（轻量状态机）：步骤定义（拉取→校验→决策→规划→通知）、持久化执行状态、重试/超时/补偿。
- `NotificationService`：在现有终端/日志通道外增加 Webhook/App 通道（`plugins/` 已有 `NotificationPlugin` 契约）。
- `RiskMonitor`：周期任务（复用 Scheduler）在风险等级变化时触发通知。

**架构变化**：
- 统一的对外面：MCP（数据 + 决策工具）+ REST；
- 从“工具原子调用”到“可编排流程”；
- ADE 决策结果与 gdmu_agent 数据工具的契约对齐（`ToolResponse` 统一包装）。

**验证方式**：
- MCP 客户端可同时调用 `cj_tool` 与 `academic.get_status`；
- 端到端 workflow 测试：状态变化 → 模拟 → 计划 → 通知回执；
- 通知幂等与重试测试。

## Phase 3：University Adapter + 产品化加固

**目标**：学校无关化，支撑多校部署与产品上线。

**需修改的核心模块**：
- `gdmu_agent` 工具层：HTTP/解析逻辑抽为 `ZhengFangTransport`，工具只依赖接口。
- `gdmu_mcp/server.py`：按 school config 装配（域名/端点/认证方式来自 `SchoolConfig`），移除硬编码默认。
- `packages/adapters/school_provider.py`：`SchoolProvider` 成为运行时契约（会话、抓取、映射三接口）。

**新增模块**：
- `UniversityRegistry`（school_code → provider/transport/auth）。
- `AuthProvider` 接口：Cookie/CAS/OAuth 实现。
- 第二所学校验证包（SZU demo provider + 数据桥配置）。

**架构变化**：
- Core/Adapter 正式分层（见 `ADAPTER_ARCHITECTURE.md` 推荐图）；
- 安全加固：cookie 加密存储、用户身份与会话隔离、写操作审计服务化。

**验证方式**：
- 用配置切换学校后，同一套 ADE + MCP 代码跑通第二所学校的查询与毕业判定；
- 安全审计测试：无 cookie 文件、过期 cookie、越权写操作均被拒。

---

## 阶段依赖关系

```mermaid
flowchart LR
    P0[Phase 0<br/>数据→决策桥] --> P1[Phase 1<br/>State + Context 持久化]
    P1 --> P2[Phase 2<br/>服务化 + Workflow + 通知]
    P2 --> P3[Phase 3<br/>University Adapter + 加固]
```

## 各演进主题的落点

| 主题 | 现状 | 目标阶段 |
|---|---|---|
| Academic Context | 内存、按请求重建 | Phase 1 |
| Academic Intelligence | ADE 引擎已具备（意图路由、证据回答） | Phase 2 服务化 |
| Graduation Engine | ADE 已具备；gdmu_agent 另有并行实现 | Phase 0 统一口径、Phase 1 持久化 |
| Planning Engine | ADE `RecoveryPlanner` + gdmu_agent `planner.py` 两套 | Phase 1 收敛到 ADE |
| Risk Detection | 两套评分（ADE rules / gdmu_agent risk.py） | Phase 0 对账、Phase 1 统一 |
| Workflow Engine | 不存在（仅单轮分发 + 定时器） | Phase 2 |
| Memory | 不存在 | Phase 1 快照历史起步，Phase 2 对话记忆 |
| Notification | 终端/日志 | Phase 2 |
| University Adapter | 接口存在未接线 | Phase 0 先接线 GDMU，Phase 3 多校 |
| MCP Layer | 数据工具已暴露；决策工具未接线 | Phase 2 |

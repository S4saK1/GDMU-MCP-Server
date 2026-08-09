# Workflow / Orchestration 架构分析

## 1. 结论先行

**当前不存在“Workflow / orchestration 引擎”**（无状态机、无多步流程定义、无持久化任务流、无中断/恢复）。
存在的只是两类轻量机制：

1. 单轮意图分发器：`gdmu_agent/orchestrator.py`。
2. 定时任务调度器：`gdmu_agent/infra/scheduler.py`（仅被抢课功能使用）。

以下逐项对照现状。

## 2. 当前 workflow

### 2.1 `Orchestrator`（单轮分发，非工作流）

- 位置：`gdmu_reverse/src/gdmu_agent/orchestrator.py`。
- Entry point：`Orchestrator.process(user_input)`（CLI 调用）。
- Steps：
  1. `_match_keyword(user_input)`：在 `_KEYWORD_ROUTING`（约 22 条路由）中做子串匹配。
  2. 命中 → `_dispatch("fast_path", tool, params)`。
  3. 未命中 → `_call_llm(user_input, tool_schemas)` 选工具 → `_dispatch("llm", ...)`。
  4. `_execute_tool`：`ensure_session()` → `tool.execute(session, **params)` → `render_result()` → 返回文本。
- 状态管理：无（无状态；每次调用独立）。
- 错误处理：`SessionExpired` → 提示重登；`GDMUError` → 返回错误串；兜底 `Exception` → 日志 + 错误串。
- 重试：无（仅 `config.max_retries` 字段存在，`metrics.py` 明确注释“未接线”）。
- 中断/恢复：无。
- Tool orchestration：单工具调用；**无“多工具链式/并行”编排**。

### 2.2 `Scheduler`（定时触发，非工作流引擎）

- 位置：`gdmu_reverse/src/gdmu_agent/infra/scheduler.py`。
- Entry point：`get_scheduler()` → `register(name, fn, interval_minutes)` / `start()`。
- Steps：后台线程每 60s `_check_and_run()` → 到点 → 独立线程 `_execute_task()`（先 `session_alive` 校验，再执行 `fn()`）。
- 状态管理：`_TaskInfo`（name/interval/enabled/last_run_ts），持久化到 `~/.gdmu_agent_scheduler.json`。
- 错误处理：任务内异常仅日志；会话失效则跳过并告警。
- 重试：任务函数内部自定义（抢课用 `retry` 参数）。
- 中断/恢复：无持久化执行记录；重启后只能恢复“配置”，不能恢复“正在执行的步骤”。
- Tool orchestration：`auto_grab_tool` 用它周期触发选课提交；无通用工作流。

### 2.3 ADE “编排”

- `AcademicCopilotApplication.answer()` 按 `QueryIntent` 分发到 6 个 handler（`copilot/service.py`），是**函数级路由**，无流程状态。
- `CopilotContextBuilder.build()` 是“决策→审计→进度→风险→计划”的固定顺序流水线（`copilot/context.py`），可视为隐式 workflow（无显式定义、无持久化、无断点）。

## 3. 对照表

| 维度 | 现状 |
|---|---|
| 当前 workflow | 不存在（仅 1 个单轮分发器 + 1 个定时调度器） |
| workflow entry point | `Orchestrator.process()`；`Scheduler._execute_task()` |
| workflow steps | 关键词/LLM 路由 → 单工具执行 → 渲染；定时：轮询 → 会话校验 → 执行 |
| 状态管理 | 无（调度器仅存任务配置与 last_run_ts） |
| 错误处理 | 单层 try/except，异常转文本或日志 |
| 重试 | 未接线（`max_retries` 未使用；抢课任务内部有自定义重试） |
| 中断/恢复 | 不存在 |
| Tool orchestration | 不存在（单轮单工具；无组合/条件/并行/回滚） |

## 4. 与 Academic Copilot 的差距

要支撑“会话 → 拉取学业状态 → 决策 → 规划 → 通知”的产品级流程，需要在当前两个机制之上新增：

- 显式 Workflow 定义（步骤、依赖、超时、重试、补偿）；
- 持久化执行状态（DB/队列）与中断恢复；
- 多工具/多引擎组合（如：`xsxyqk+cj → StudentProfile → ADE audit → planner → notify`）；
- 事件驱动（`packages/domain/event_bus.py` 已有内存版 EventBus，但未接入任何流程）。

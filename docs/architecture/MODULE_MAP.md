# 模块地图

> 遍历当前源码（仓库根 + `academic-copilot-framework` + 工作区外部依赖 `gdmu_reverse/src/gdmu_agent`）。每个核心模块给出：职责、入口、依赖、被谁调用、调用了谁、是否属于核心抽象、是否与 GDMU 强耦合。
>
> 说明：`gdmu_agent` 的源码不在本仓库内（`gdmu_mcp`），但通过 `pip install -e ..`（父目录）作为外部依赖运行，因此 `server.py` 的 19 个工具行为取决于它；本地图将其一并纳入分析。

## A. MCP 桥（仓库根）

### A1. `server.py`（仓库根，等价入口 `gdmu_mcp/server.py`）

- 职责：MCP Server 外壳。工具注册、会话懒加载、stdout 捕获、统一 JSON 返回。
- 入口：`server.py:main()`；console script `gdmu-mcp`。
- 依赖：`mcp`、`gdmu_agent`（外部包）、`requests`。
- 被谁调用：MCP 客户端（LLM 宿主）；`gdmu_mcp/__main__.py`、`gdmu_mcp/server.py` 转发。
- 调用了谁：`gdmu_agent.tools.*`（19 个工具）、`gdmu_agent.config.Config`、`requests.Session`。
- 是否属于核心抽象：否，是协议适配壳。
- 是否与 GDMU 强耦合：是（`Config` 默认域名为 `jw.gdmu.edu.cn`/`authserver.gdmu.edu.cn`）。

### A2. `browser_login.py`

- 职责：Playwright 浏览器 CAS+MFA 登录，导出 cookie 到 `jw_session.json`。
- 入口：`python browser_login.py`。
- 依赖：`playwright`。
- 被谁调用：人工/运维；无代码调用方。
- 调用了谁：CAS 认证页、教务首页。
- 是否属于核心抽象：否。
- 是否与 GDMU 强耦合：是（CAS 地址、`/sso/jziotlogin`、教务页面 URL 判断）。

### A3. `tests/`（仓库根）

- 职责：`server.py` 单元/冒烟测试（37 个测试函数，覆盖 Config、SessionProxy、create_server、main、stdout 捕获）。
- 入口：`pytest tests`。
- 依赖：`pytest`、`pytest-mock`、`requests-mock`、可选 `mcp`、可选 `gdmu_agent`。
- 被谁调用：CI（`.github/workflows/pytest.yml`）。
- 是否与 GDMU 强耦合：否（全部 mock，不发真实网络请求）。

## B. gdmu_agent（外部依赖，`gdmu_reverse/src/gdmu_agent/`）

### B1. `tools/` —— 工具实现层（19+2 个）

- 职责：把正方教务能力封装为统一 `ToolProtocol`。
- 入口：`tools/base.py:ToolProtocol`；实例由 `build_registry()`（`gdmu_mcp/server.py` 与 `gdmu_agent/mcp/server.py` 各一份）注册。
- 依赖：`config.py`、`session.py`、`normalize.py`、`analytics/*`、`rules/*`、遗留脚本 `gdmu_self`（部分工具）。
- 被谁调用：`gdmu_mcp/server.py`、`gdmu_agent/mcp/server.py`、`gdmu_agent/orchestrator.py`。
- 调用了谁：正方教务 HTTP 接口（`jw.gdmu.edu.cn`）、Playwright、`analytics/*`、`rules/*`。
- 是否属于核心抽象：是（`ToolProtocol` 是本侧唯一稳定抽象）。
- 是否与 GDMU 强耦合：是（端点、学期编码、字段名、页面 DOM）。

### B2. `analytics/` —— 分析引擎（纯函数）

- 职责：GPA 趋势、课表冲突、考试倒计时、学业预警、学业画像、毕业审核、毕业规划、学分模拟、抢课调度、选课闸门。
- 入口：各模块顶层函数（如 `gpa.py:analyze_gpa_trend`、`simulator.py:simulate`、`planner.py:plan_graduation`、`profile.py:build_profile`、`course_select.py:run_all_gates`、`auto_grab.py:AutoGrab`）。
- 依赖：`rules/curriculum.py`、`rules/risk.py`、`config.py`、`session.py`、`infra/*`。
- 被谁调用：对应 `tools/*`。
- 调用了谁：无网络（除 `course_select`/`auto_grab` 提交选课）；读取培养方案 JSON 文件树。
- 是否属于核心抽象：部分（分析逻辑与学校解耦，但参数常量 GDMU 化）。
- 是否与 GDMU 强耦合：中等（`MAX_SEM_CREDITS=25`、学期标签从 2026 硬编码、绩点映射表）。

### B3. `rules/` —— 培养方案与风险规则

- 职责：模块学分判定（`curriculum.py`）、毕业风险评分（`risk.py`）。
- 入口：`build_summary_from_plan_file` / `build_summary_from_xsxyqk`、`compute_risk`。
- 依赖：`training_programs/` JSON 文件树（GDMU 数据）。
- 被谁调用：`tools/graduation_analyzer_tool.py`、`tools/academic_profile_tool.py`、`analytics/*`。
- 调用了谁：文件系统。
- 是否属于核心抽象：否（规则数据硬编码路径与格式）。
- 是否与 GDMU 强耦合：是。

### B4. `session.py` / `network/atrust.py`

- 职责：cookie 加载、会话存活校验、aTrust 代理检测。
- 入口：`ensure_session()`、`session_alive()`、`_detect_atrust_proxies()`。
- 依赖：`requests`、`config.py`。
- 被谁调用：所有工具、`infra/scheduler.py`、MCP `SessionProxy`。
- 是否与 GDMU 强耦合：是（校验目标 `index_initMenu.html`、探测目标 `jw.gdmu.edu.cn`）。

### B5. `infra/` —— 调度与通知

- 职责：60s 粒度后台调度（JSON 持久化）、终端/日志通知。
- 入口：`Scheduler`、`notify()`。
- 依赖：`rich`、`session.py`。
- 被谁调用：`auto_grab_tool`（调度）、`warning_tool`（通知）。
- 是否属于核心抽象：是（学校无关基础设施）。
- 是否与 GDMU 强耦合：否。

### B6. `llm/` —— LLM 工具选择

- 职责：Ollama/Anthropic/OpenAI provider，输入自然语言选择工具。
- 入口：`create_provider()`、`LLMProvider.select_tool()`。
- 被谁调用：`orchestrator.py`。
- 是否与 GDMU 强耦合：否（但系统提示词写死“广东医科大学教务系统助手”）。

### B7. `orchestrator.py` —— 单轮意图分发

- 职责：关键词快路径 → 命中工具；否则 LLM 选择；统一渲染结果。
- 入口：`Orchestrator.process(user_input)`。
- 依赖：全部工具注册表、`session.py`、`llm/*`、`ui/render.py`、`metrics.py`。
- 被谁调用：`cli.py`。
- 是否属于核心抽象：是（当前唯一“Agent 循环”雏形）。
- 是否与 GDMU 强耦合：是（路由关键词全部为 GDMU 语境，如“课表/成绩/教务”）。

### B8. `metrics.py` / `compliance.py` / `normalize.py` / `onboarding.py`

- 职责：度量采集（JSONL 日志）、敏感信息合规自检、参数归一化（学期/学年中文→编码）、交互式登录向导。
- 被谁调用：orchestrator / CLI / 工具。
- 是否与 GDMU 强耦合：`normalize.py` 是（学期映射/校名剥离），其余否。

## C. academic-copilot-framework（ADE）

### C1. `packages/ade/application/` —— 应用门面

- 职责：`AcademicCopilotApplication`（无状态编排）、`AcademicCopilotFacade`（会话感知）、`StudentSession`（哈希会话）。
- 入口：`AcademicCopilotFacade`（`facade.py`）。
- 依赖：`copilot/*`、`planner/*`、`simulation/*`。
- 被谁调用：示例、测试、`adapters/mcp/tools.py`。
- 是否属于核心抽象：是（业务唯一入口）。
- 是否与 GDMU 强耦合：否。

### C2. `packages/ade/copilot/` —— 意图与回答

- 职责：6 意图关键词识别、`AcademicCopilot.answer()` 分发、响应模型、解释渲染。
- 入口：`AcademicCopilot`、`detect_intent()`。
- 依赖：`decision/`、`audit/`、`risk/`、`simulation/`、`planner/`。
- 是否属于核心抽象：是。
- 是否与 GDMU 强耦合：否。

### C3. `packages/ade/decision/` + `rule/` —— 决策与规则

- 职责：`RuleCompiler`（CEL→`CompiledRule`）、`RuleEngine` 调度、三个 Evaluator 求值、`DecisionContext` 冻结输入。
- 入口：`run_decision()`（`decision/pipeline.py`）。
- 依赖：`knowledge/repository.py`、`matcher/`、`student/models.py`。
- 被谁调用：`copilot/context.py`、`simulation/simulator.py`。
- 是否属于核心抽象：是。
- 是否与 GDMU 强耦合：否（规则数据来自知识库/JSON）。

### C4. `packages/ade/audit/` —— 审计

- 职责：覆盖分析（`CoverageAnalyzer`）、五层证据链（`EvidenceGraphBuilder`）、快照（`SnapshotBuilder`）、回放与 diff（`ReplayEngine`）、`RuleTrace`。
- 入口：`run_audit()`（`audit/pipeline.py`）。
- 被谁调用：`copilot/context.py`、`simulation/simulator.py`。
- 是否属于核心抽象：是。

### C5. `packages/ade/matcher/` + `knowledge/ontology/`

- 职责：课程名确定性匹配（规范化→别名→等价→依赖→替代→精确），本体由 seed JSON 加载。
- 入口：`AcademicMatcher.match()`、`build_program_match()`、`OntologyRepository.from_compiled_json()`。
- 被谁调用：`decision/`、`copilot/context.py`。
- 是否与 GDMU 强耦合：否（seed 数据当前以 GDMU 五个专业为样例）。

### C6. `packages/ade/knowledge/`

- 职责：`KnowledgeRepository`（唯一读入口）、`ProgramContext`、迁移/写入/构建/身份/质量门禁。
- 入口：`KnowledgeRepository(db_path)`。
- 依赖：`sqlite.py`（唯一 sqlite 入口）。
- 被谁调用：`decision/`、`copilot/`、CLI。
- 是否属于核心抽象：是。

### C7. `packages/ade/compiler/`

- 职责：PDF/Word 培养方案 → 结构化 JSON（extract→sections→courses→AST→IR→validate→seal→JSON）。
- 入口：`compiler/cli.py`、`compile_document()`。
- 依赖：pdfplumber、python-docx（脚本环境）。
- 被谁调用：`scripts/compile_plan.py`、CI。
- 是否属于核心抽象：是。

### C8. `packages/ade/{student,risk,simulation,planner}/`

- 职责：`StudentProfile`（PII-free 哈希身份）、`AcademicProgress`、`AcademicTimeline`、`RiskAnalyzer`（5 条固定规则）、`WhatIfSimulator`、`RecoveryPlanner`（组合搜索）。
- 入口：`ProgressBuilder.build()`、`RiskAnalyzer.analyze()`、`WhatIfSimulator.simulate()`、`RecoveryPlanner.plan()`。
- 被谁调用：`copilot/*`、`application/*`。
- 是否属于核心抽象：是。

### C9. `packages/ade/adapters/mcp/`

- 职责：ADE 决策工具的契约（`academic.get_status/check_risk/what_if/plan_recovery/explain_decision`）。
- 入口：`MCPToolset(application)`。
- 被谁调用：仅 `packages/ade/tests/test_mcp_adapter.py`、示例文档（无服务器接线）。
- 是否属于核心抽象：是（契约），但**未被任何运行时消费**。

### C10. `packages/capability/`、`packages/analyzer/`、`packages/domain/`、`packages/validation/`、`packages/adapters/`、`packages/planner/`、`packages/policy/`、`packages/explain/`、`packages/sdk/`

- `domain/`：ACF 冻结实体（`Student/Transcript/TrainingProgram/AgentContext` 等）+ `event_bus.py`（内存事件总线）+ `serialization.py`。被 `capability`、`analyzer`、`validation` 引用。
- `capability/`：14 个能力契约 + **mock 实现**（返回 `_MOCK_*`），`cache_manager.py` 三级别内存缓存。被 `domain/tests` 引用；无运行时调用方。
- `analyzer/`：7 个分析契约 + 占位实现（学分按 50%/30%/20% 固定比例拆分）。无运行时调用方。
- `validation/`：CEL 求值器（简化实现）、课程归一化别名表、数据校验（V001–V005）。被 `analyzer` 引用；ADE 主引擎不依赖它（ADE 用 `rule/`+`decision/`）。
- `adapters/`：`SchoolProvider`/`GDMUProvider`（定义完整但无调用方）、统一 `ToolResponse` 包装契约（`tool_schema.py`，无调用方）。
- `planner/`、`policy/`、`explain/`、`sdk/`：均为空包（仅 `__init__.py`）。

## D. 交叉引用速查

| 模块 | 核心抽象 | GDMU 强耦合 | 运行时接线 |
|---|---|---|---|
| `gdmu_mcp/server.py` | 否 | 是 | 是 |
| `gdmu_agent/tools` | 是 | 是 | 是 |
| `gdmu_agent/analytics` | 部分 | 中 | 是 |
| `gdmu_agent/rules` | 否 | 是 | 是 |
| `gdmu_agent/infra` | 是 | 否 | 部分（抢课/预警） |
| `ade/application` | 是 | 否 | 仅示例/测试 |
| `ade/copilot` | 是 | 否 | 仅示例/测试 |
| `ade/{decision,audit,rule,matcher,risk,simulation,planner}` | 是 | 否 | 仅示例/测试 |
| `ade/knowledge` | 是 | 否 | 是（CLI/示例） |
| `ade/compiler` | 是 | 否 | 是（CLI/CI） |
| `ade/adapters/mcp` | 是 | 否 | 否 |
| `packages/capability` | 是 | 否 | 否（mock） |
| `packages/analyzer` | 是 | 否 | 否（占位） |
| `packages/adapters` | 是 | GDMUProvider 是 | 否 |
| `packages/domain` | 是 | 否 | 被 mock 层引用 |
| `packages/{planner,policy,explain,sdk}` | 是（空壳） | 否 | 否 |

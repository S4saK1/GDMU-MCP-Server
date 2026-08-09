# 当前限制与问题清单

> 不美化，全部基于源码。每条标注 P0（阻塞产品化）/ P1（高优先改进）/ P2（可后置）。

## 1. 架构

| 问题 | 证据 | 级别 |
|---|---|---|
| 双核断裂：数据核（gdmu_agent）与决策核（ADE）之间无集成层 | `packages/capability/implementations.py` 返回 `_MOCK_*`；无任何转换器 | P0 |
| MCP 外壳只暴露数据工具，ADE 决策工具（`MCPToolset`）无服务器 | `adapters/mcp/tools.py` 仅被测试/示例引用；`rg MCPToolset` 无运行时接线 | P0 |
| MCP Server 双实现重复 | `server.py:build_registry()` 与 `src/gdmu_agent/mcp/server.py:_build_registry()` 高度重复 | P1 |
| 契约层文档大于实现（REST/SDK/Playground 多为文档或示例） | `docs/api/openapi.json` 存在但无 FastAPI；`packages/sdk` 为空包 | P1 |
| `decision/models.py` 与 `decision/result.py` 各定义一个 `DecisionResult`（后者被使用，前者疑似遗留） | `decision/engine.py` import 自 `result.py`；`models.py` 内同名类未被引用 | P2 |

## 2. 可扩展性

| 问题 | 证据 | 级别 |
|---|---|---|
| 新增学校 = 复制工具层 | 19 个工具的 URL/参数/字段全部硬编码；`SchoolProvider` 无调用方 | P0 |
| 自动学期探测硬编码 2023–2026 | `cj_tool.py`/`ks_tool.py:_AUTO_SEMESTERS` | P1 |
| 规划/模拟常量 GDMU 化 | `MAX_SEM_CREDITS=25`、`_SEMESTER_LABELS` 从 2026 起、绩点映射表（`analytics/planner.py`、`simulator.py`） | P1 |
| 单进程单会话，无法水平扩展 | 全局 cookie、内存注册表、内存事件总线 | P1 |

## 3. GDMU Coupling

| 问题 | 证据 | 级别 |
|---|---|---|
| 域名/路径/参数/字段名硬编码 | `server.py:Config`、`tools/*`、`session.py`、`normalize.py` | P0 |
| 遗留脚本 `gdmu_self` 依赖（外部目录） | `cj_tool/kb_tool/ks_tool/grxx_tool/course_advisor_tool` 优先 `from gdmu_self import ...` | P1 |
| 培养方案文件路径依赖本机目录 | `rules/curriculum.py:_TRAINING_PROGRAM_ROOTS` 含 `~/Documents/广东医mcp/...` | P1 |
| 规则/判定口径散落且互不校验 | gdmu_agent `rules/risk.py` 与 ADE `risk/rules.py` 是两套独立评分 | P1 |

## 4. MCP Coupling

| 问题 | 证据 | 级别 |
|---|---|---|
| 工具返回裸 `{ok,data,error}`，未用统一 `ToolResponse` 契约 | `server.py` 直接 JSON 化工具结果；`packages/adapters/tool_schema.py` 无调用方 | P1 |
| 强副作用工具（选课/抢课）直接暴露在同一声明空间，无用户级鉴权 | `course_select_tool`/`auto_grab_tool` | P0 |
| 无 tools 版本/废弃管理、无工具级权限声明 | `Tool(name, description, inputSchema)` 仅三字段 | P2 |

## 5. Agent Coupling

| 问题 | 证据 | 级别 |
|---|---|---|
| 意图识别是关键词子串匹配（含乱序风险），LLM 只做工具选择 | `copilot/intent.py:_INTENT_KEYWORDS`；`orchestrator.py:_KEYWORD_ROUTING` | P1 |
| 两套 Agent 壳（Orchestrator vs AcademicCopilot）无统一会话 | 各自独立入口 | P1 |
| LLM 系统提示词写死“广东医科大学教务系统助手” | `llm/provider.py:_build_system_prompt` | P2 |

## 6. Context / State

| 问题 | 证据 | 级别 |
|---|---|---|
| Context 每次全量重算，无缓存/增量 | `CopilotContextBuilder.build()` 每次跑完整流水线 | P1 |
| Context/快照不落库 | 无 snapshot 仓库；`data/ade.sqlite` 无学生表 | P0 |
| 无统一 Academic State | 三套模型（ADE/ACF/原始 JSON）无转换 | P0 |

## 7. Workflow

| 问题 | 证据 | 级别 |
|---|---|---|
| 无工作流引擎/状态机 | 仅 `Orchestrator` 单轮分发 + `Scheduler` 定时 | P0 |
| 无中断/恢复/重试接线 | `config.max_retries` 未使用（`metrics.py` 自述） | P1 |
| 事件总线无订阅方 | `packages/domain/event_bus.py` 仅 mock 层 `emit` | P1 |

## 8. Security

| 问题 | 证据 | 级别 |
|---|---|---|
| cookie 明文落盘（`jw_session.json`），无加密/权限保护 | `browser_login.py`、`session.py` | P0 |
| 无用户身份模型：任何拿到 cookie 文件的人即完整学籍权限 | `SessionProxy` 单会话 | P0 |
| 写操作（选课提交）仅有应用层闸门，无服务端授权/审计追溯体系 | `analytics/course_select.py:run_all_gates`（窗口/限流/确认），日志为本地文件 | P0 |
| 登录向导交互式接收密码（CLI/浏览器） | `onboarding.py`、`browser_login.py` | P1 |
| `compliance.py` 合规自检未在 MCP 入口强制执行（仅 CLI 启动时） | `cli.py` 调用位置 | P2 |

## 9. Authentication

| 问题 | 证据 | 级别 |
|---|---|---|
| 会话失效只提示“重跑 browser_login”，无自动刷新 | `server.py`、`session.py`（`max_retries` 未接线） | P1 |
| 无多用户/多角色；无 OAuth/OIDC | 全项目无用户表 | P0 |
| aTrust 探测依赖本机端口猜测 | `network/atrust.py:_ATRUST_PORTS` | P2 |

## 10. Error handling

| 问题 | 证据 | 级别 |
|---|---|---|
| 工具异常全部转 `{ok:false, error:str}`，无错误码/重试标记 | `ToolProtocol` 无错误契约；`tool_schema.py:ToolError` 未用 | P1 |
| MCP 层 `except Exception` 吞掉细节 | `server.py:call_tool` | P2 |
| ADE 无错误枚举（除编译器 `errors.py`） | `decision/`、`audit/` 直接抛 `ValueError` | P2 |

## 11. Testing

| 问题 | 证据 | 级别 |
|---|---|---|
| 仓库根测试仅覆盖 `server.py`（37 个测试函数，全 mock） | `tests/` | P1 |
| 无端到端测试：真实教务数据 → ADE 决策 | ADE 示例用 demo JSON；capability 为 mock | P0 |
| gdmu_agent 工具层无测试（工作区外仓库，未见 tests） | `src/gdmu_agent/tests` 不存在 | P1 |
| ADE 测试覆盖良好但均在内存/示例数据上 | `packages/ade/tests/`（约 50 个测试文件） | P2（补集成即可） |

## 12. Observability

| 问题 | 证据 | 级别 |
|---|---|---|
| 仅 `metrics.log`（路由/计数）与 `notifications.log`，无结构化 trace/span | `metrics.py`、`infra/notify.py` | P1 |
| MCP 无请求级 request_id 贯穿（`ToolResponse.metadata.request_id` 未接线） | `server.py` | P1 |
| 无健康检查端点（`ade doctor` 是 CLI，非运行时探针） | `doctor.py` | P2 |

## 13. Data consistency

| 问题 | 证据 | 级别 |
|---|---|---|
| 学分/毕业口径两套（gdmu_agent rules vs ADE）可能给出不同结论 | `rules/risk.py` vs `ade/risk`+`decision` | P0 |
| 无数据新鲜度管理（除 xsxyqk 1h 缓存） | 各工具实时抓取，无版本化 | P1 |
| 快照哈希无持久化索引，无法验证“本次 vs 上次” | `ReplayEngine` 无存储 | P1 |
| `normalized_name` 正则依赖罗马数字剥离，规则脆弱 | `student/models.py:CourseRecord.normalized_name` | P2 |

## 14. Maintainability

| 问题 | 证据 | 级别 |
|---|---|---|
| 代码库分散在仓库内外（gdmu_mcp + ACF + 外部 gdmu_agent + 遗留脚本目录） | 工作区结构 | P1 |
| 双份 MCP 服务器、双份 DecisionResult、双份 Student 模型 | 见上文 | P1 |
| 大量“M0–M4.5/Stage/Epic”过程标记与 ADR 文档，实际代码与部分 ADR 不一致（如 ADR-0031 声称的 MCP 表面） | `docs/adr/` vs `adapters/mcp` 接线状态 | P2 |
| 关键路径依赖本机目录与 Python 3.10+ 手工安装（无统一环境管理） | `pyproject.toml`、Dockerfile（ACF 侧） | P2 |

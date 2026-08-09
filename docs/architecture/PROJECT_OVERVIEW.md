# GDMU-Academic-Runtime 项目总览

> 本文档基于当前仓库源码（`gdmu_mcp` 仓库根 + `academic-copilot-framework` 子框架 + 工作区内外部依赖 `gdmu_reverse/src/gdmu_agent`）撰写，未修改任何业务代码。

## 1. 当前项目定位

当前仓库是一个 **“广东医科大学教务系统（正方 V-9.0）MCP 数据桥 + 确定性学业决策引擎（ADE）实验框架”的混合体**，而不是一个成型的 Academic Copilot Runtime。

实际存在三套相互独立、尚未打通的能力：

1. **GDMU 教务数据获取层（`gdmu_agent`）**：通过 requests/Playwright 直连 `jw.gdmu.edu.cn` 的正方教务接口，封装为 19 个 MCP 工具（成绩/课表/考试/学籍/学业情况/选课等）。
2. **MCP 桥（`gdmu_mcp/server.py`）**：把上述 19 个工具暴露为标准 MCP（stdio）Server，供 LLM 客户端调用。
3. **Academic Decision Engine（`academic-copilot-framework/packages/ade`）**：与学校无关的确定性毕业判定/审计/风险/规划/模拟引擎，自带编译器（PDF→方案 JSON→SQLite）、本体匹配器、规则引擎、审计快照与回放。它有自己的 5 个 MCP 风格工具定义（`academic.*`），但**没有任何真实服务器把这些工具暴露出去**，且其数据输入侧（`capability`/`analyzer` 层）目前是 mock 实现。

项目 README 以“ADE 学业决策引擎”为第一定位，`gdmu_mcp` 是保留的 MCP 桥；但就运行形态而言，**唯一可实际启动的 MCP Server 是 `gdmu_mcp/server.py`（19 个教务数据工具）**。

## 2. 当前解决的问题

已实现并可在本机运行的能力：

- 教务系统自动登录（CAS + MFA，浏览器辅助，产出 `jw_session.json` cookie 文件）。
- 通过 MCP 协议向 LLM 暴露 19 个查询/操作工具：
  - 基础查询：成绩、课表、考试安排、学籍信息、学业完成情况、空闲教室、重修报名、考级报名、奖惩记录。
  - 分析：GPA 趋势、课表冲突、考试倒计时、学业预警、学业画像、毕业审核、毕业规划、学分模拟。
  - 操作：一键选课提交（两阶段确认 + 窗口/限流闸门）、登录。
- 学业决策引擎（ADE，独立于教务系统）：
  - 培养方案 PDF → AST → IR → plan JSON → SQLite 知识库的编译流水线。
  - CEL 风格毕业规则编译与求值（`rule/`、`decision/`、`validation/cel_engine.py`）。
  - 课程本体匹配（别名/等价/替代/依赖，`matcher/`）。
  - 毕业判定 + 五层证据链 + 审计快照（`decision/`、`audit/`）。
  - 学业进度、风险评级（`student/`、`risk/`）。
  - What-if 模拟与补救计划（`simulation/`、`planner/`）。
  - 快照回放与 diff（`audit/replay.py`）。

## 3. 已实现能力

| 领域 | 能力 | 证据位置 |
|---|---|---|
| 认证 | 浏览器 CAS+MFA 登录、cookie 落盘、会话校验与过期提示 | `browser_login.py`、`src/gdmu_agent/session.py` |
| 数据获取 | 19 个 MCP 工具直连正方教务 | `server.py:build_registry()`、`src/gdmu_agent/tools/*` |
| MCP | stdio 传输、tools/list、tools/call、stdout 保护 | `server.py` |
| 分析 | GPA/冲突/倒计时/预警/画像/毕业审核/规划/模拟 | `src/gdmu_agent/analytics/*`、`src/gdmu_agent/rules/*` |
| 操作 | 一键选课（两阶段确认+四闸门）、抢课调度器 | `src/gdmu_agent/tools/course_select_tool.py`、`auto_grab_tool.py` |
| 编排 | 关键词路由 + LLM 兜底的单轮分发 | `src/gdmu_agent/orchestrator.py` |
| 决策引擎 | 规则编译/求值、本体匹配、审计快照、风险、模拟、规划、回放 | `academic-copilot-framework/packages/ade/{rule,decision,matcher,audit,risk,simulation,planner}` |
| 知识编译 | PDF→JSON→SQLite、质量门禁、KQA | `packages/ade/compiler/`、`knowledge/`、`quality/qa.py` |
| 验证 | 单元测试、golden cases、benchmark、replay 校验 | `academic-copilot-framework/{tests,validation}`、`.github/workflows/ade-release.yml` |

## 4. 未实现能力

以下能力**当前源码中不存在**（或在仓库内不可运行），明确列出：

- ADE 决策能力的**真实对外服务**：`MCPToolset`（`packages/ade/adapters/mcp/tools.py`）只被测试与示例引用，无任何服务器实例化它；REST 仅存在于契约层与文档（`docs/api/openapi.json`），无 FastAPI/Flask 实现。
- ADE 与真实教务数据的打通：`packages/capability/implementations.py` 全部返回硬编码 mock（如 `_MOCK_TRANSCRIPT`、`_MOCK_STUDENT`），`packages/analyzer/implementations.py` 使用固定比例估算学分（50%/30%/20%）。
- 学生上下文持久化：ADE 的 `CopilotContext`/`AuditSnapshot` 只存在于进程内存，不落库（SQLite 仅存培养方案知识库）。
- 多用户/多会话隔离：MCP 侧是单 cookie 文件的全局会话，无用户身份与权限模型。
- 通知推送（仅终端/日志，见 `src/gdmu_agent/infra/notify.py`）、Webhook/App 推送均未实现。
- 统一的 `Academic State` 服务层：两份 StudentProfile/Transcript 模型并存（ADE 与 gdmu_agent 各有一套），互不转换。
- 真正的 workflow/编排引擎：`Orchestrator` 是单轮“关键词→工具”分发，无多步状态机、无持久化任务流。

## 5. 技术栈

- Python >= 3.10；依赖：`mcp>=1.0,<2.0`（MCP SDK）、`requests`、`pycryptodome`、`rich`、`pydantic`、`pyyaml`、`playwright`（可选）、`pdfplumber`/`python-docx`（编译器，脚本级依赖）、`pytest`/`pytest-cov`/`requests-mock`（测试）。
- 存储：SQLite（知识库 `academic-copilot-framework/data/ade.sqlite`）、JSON 文件（cookie、调度配置 `~/.gdmu_agent_scheduler.json`、缓存、metrics/notifications 日志）。
- 协议：MCP（stdio）、HTTP(S)（正方教务、CAS、LLM API）、Playwright（SSR 页面）。
- 部署脚本：Dockerfile（仓库根 + ACF 各一份）、Windows installer 脚手架（`academic-copilot-framework/installer/`）。

## 6. 启动入口

| 入口 | 命令/位置 | 说明 |
|---|---|---|
| MCP Server（19 工具） | `python server.py` 或 `python -m gdmu_mcp`（`server.py:main`） | 依赖 `jw_session.json`，先跑 `python browser_login.py` |
| gdmu_agent 自带 MCP | `python -m gdmu_agent.mcp`（`src/gdmu_agent/mcp/server.py`） | 与仓库入口功能重复 |
| gdmu_agent CLI | `python -m gdmu_agent`（`cli.py`） | 自然语言交互：关键词路由 + LLM 兜底 |
| ADE 编译器 CLI | `python -m compiler.cli`（`packages/ade/compiler/cli.py`） | `compile` / `inspect` / `validate` / `knowledge build` / `doctor` |
| ADE 示例 | `academic-copilot-framework/examples/01_basic_status.py` 等 | 基于 demo 学生 JSON + 预编译 SQLite 知识库 |
| 健康检查 | `python -m doctor`（`packages/ade/doctor.py`） | 版本/哈希/知识库/规则/匹配器/benchmark 校验 |

## 7. 核心运行流程

### 7.1 MCP 数据查询流程（可实际运行）

```mermaid
flowchart LR
    A[LLM 客户端] -->|MCP stdio| B[gdmu_mcp/server.py]
    B --> C[ToolRegistry 19 tools]
    C --> D[SessionProxy.get 校验 cookie]
    D --> E[gdmu_agent tool.execute]
    E --> F[requests / Playwright]
    F --> G[jw.gdmu.edu.cn 正方教务]
    G --> E
    E --> B
    B -->|JSON TextContent| A
```

### 7.2 ADE 决策流程（示例/测试内运行）

```mermaid
flowchart LR
    A[demo 学生 JSON] --> B[StudentProfile]
    B --> C[CopilotContextBuilder]
    C --> D[run_decision: 规则编译+匹配+求值]
    D --> E[run_audit: 覆盖分析+证据链+快照]
    E --> F[ProgressBuilder + RiskAnalyzer]
    F --> G[AcademicCopilot.answer 按意图分发]
    G --> H[CopilotResponse 证据化回答]
```

### 7.3 知识编译流程

`PDF/Word → extract → detect_sections → parse_courses → AST → validate → IR → seal → plan JSON → SQLite（knowledge build）→ Quality/KQA → Promotion → 可被决策引擎消费`（`packages/ade/compiler/compiler.py`、`knowledge/cli.py`）。

## 8. Agent、Runtime、MCP、Adapter 之间的关系（现状）

- **Agent**：`gdmu_agent`（含 `Orchestrator` 关键词路由 + LLM 工具选择）与 ADE 的 `AcademicCopilot`（意图→处理器分发）是两个互不认识的“Agent 壳”。
- **Runtime**：没有统一的 Runtime 进程。实际运行的运行时 = MCP stdio 进程（`server.py`）；ADE 决策引擎只在测试/示例/CLI 中按函数调用方式运行。
- **MCP**：`gdmu_mcp` 是“数据工具桥”（19 个 GDMU 工具）；ADE 的 `adapters/mcp` 是“决策工具契约”（5 个 `academic.*` 工具），**两者没有连接**。MCP 层是当前唯一真实存在的对外协议面。
- **Adapter**：存在两层不同含义的 adapter：
  1. `packages/adapters/school_provider.py`：`SchoolProvider` 抽象 + `GDMUProvider` 实现（字段映射/GPA/学期/端点），**定义了但未接入任何运行时**。
  2. `gdmu_agent` 的工具层：以硬编码方式直接耦合正方教务（端点、参数、页面），**没有经过 SchoolProvider**。

结论：Agent（两套）→ MCP（数据桥）→ GDMU 教务 是一条可跑通的链路；ADE → Academic Copilot 决策是一条只在仓库内函数级可跑的链路；两条链路之间的“数据获取→决策”集成点目前是空的。

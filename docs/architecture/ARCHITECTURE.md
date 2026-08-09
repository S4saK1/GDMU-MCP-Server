# 系统架构分析

> 基于当前源码（`gdmu_mcp` 仓库根、`academic-copilot-framework/`、工作区外部依赖 `gdmu_reverse/src/gdmu_agent/`）。

## 1. 总体架构图

```mermaid
flowchart TB
    subgraph Client["外部客户端"]
        LLM["LLM / MCP 客户端"]
    end

    subgraph Runtime["实际可运行运行时"]
        MCP1["gdmu_mcp/server.py<br/>MCP Server (19 tools)"]
        MCP2["gdmu_agent/mcp/server.py<br/>MCP Server (19 tools, 重复)"]
        CLI["gdmu_agent CLI<br/>Orchestrator 关键词路由+LLM"]
        SCHED["Scheduler 后台线程<br/>infra/scheduler.py"]
    end

    subgraph AgentLayer["gdmu_agent（数据/分析 Agent 层）"]
        TOOLS["tools/* 19+2 个 ToolProtocol 实现"]
        ANALYTICS["analytics/* 分析（GPA/冲突/预警/画像/审核/规划/模拟/抢课）"]
        RULES["rules/* 培养方案+风险规则引擎"]
        SESSION["session.py 会话管理 + aTrust 检测"]
        LEGACY["gdmu_self 遗留脚本（可选）"]
    end

    subgraph School["广东医科大学教务（正方 V-9.0）"]
        JW["jw.gdmu.edu.cn 教务接口"]
        CAS["authserver.gdmu.edu.cn CAS"]
    end

    subgraph ADE["academic-copilot-framework"]
        subgraph ADECore["packages/ade（决策引擎）"]
            APP["application/*<br/>Facade + Application Service"]
            COP["copilot/* 意图分发"]
            DEC["decision/ + rule/<br/>规则求值"]
            AUD["audit/ 审计快照+证据链+回放"]
            MAT["matcher/ 课程本体匹配"]
            RISK["risk/ + student/<br/>进度与风险"]
            SIM["simulation/ + planner/<br/>模拟与补救计划"]
        end
        subgraph Knowledge["知识层"]
            COMP["compiler/ PDF→AST→IR→JSON"]
            KB["knowledge/ SQLite 知识库"]
            ONTO["knowledge/ontology/ 课程本体"]
        end
        subgraph MOCK["未接线的层（mock）"]
            CAP["packages/capability/*<br/>14 个能力契约 + mock 实现"]
            ANA["packages/analyzer/*<br/>7 个分析器 + 占位实现"]
            SDP["packages/adapters/<br/>SchoolProvider + GDMUProvider"]
            MCPTOOL["ade/adapters/mcp/*<br/>MCPToolset（仅测试/示例使用）"]
        end
    end

    LLM --> MCP1
    LLM --> MCP2
    CLI --> TOOLS
    MCP1 --> TOOLS
    MCP2 --> TOOLS
    TOOLS --> SESSION
    TOOLS --> ANALYTICS
    TOOLS --> RULES
    TOOLS --> LEGACY
    SCHED --> TOOLS
    SESSION --> JW
    LEGACY --> JW
    ANALYTICS --> JW
    CAS -.->|browser_login.py| SESSION

    APP --> COP
    COP --> DEC
    COP --> AUD
    COP --> RISK
    COP --> SIM
    DEC --> MAT
    DEC --> KB
    MAT --> ONTO
    AUD --> DEC
    SIM --> DEC
    SIM --> AUD
    KB --> COMP

    CAP -.->|"契约引用"| ADECore
    ANA -.->|"契约引用"| ADECore
    MCPTOOL -.->|"仅测试/示例"| APP
    SDP -.->|"定义了但无调用方"| TOOLS

    style MOCK fill:#fdd,stroke:#c00
```

## 2. 核心模块与职责

| 模块 | 职责 | 关键符号 |
|---|---|---|
| `gdmu_mcp/server.py` | MCP 协议适配：工具注册、会话懒加载、stdout 保护 | `Config`、`SessionProxy`、`ToolRegistry`、`build_registry()`、`create_server()` |
| `gdmu_agent/tools/` | 19+2 个教务工具（查询/分析/操作） | `ToolProtocol.execute(session, **kwargs)` |
| `gdmu_agent/session.py` | cookie 加载、会话存活校验、aTrust 代理 | `ensure_session()`、`session_alive()`、`SessionExpired` |
| `gdmu_agent/analytics/` | 纯分析逻辑（无网络） | `gpa.py`、`conflict.py`、`warning.py`、`profile.py`、`planner.py`、`simulator.py`、`auto_grab.py`、`course_select.py` |
| `gdmu_agent/rules/` | 培养方案判定 + 毕业风险评分 | `curriculum.py:build_summary_from_plan_file`、`risk.py:compute_risk` |
| `gdmu_agent/orchestrator.py` | 单轮意图分发（关键词快路径 + LLM 兜底） | `_KEYWORD_ROUTING`、`Orchestrator.process()` |
| `gdmu_agent/infra/` | 定时调度 + 通知 | `Scheduler`（60s 轮询，JSON 持久化）、`notify()`（终端+日志） |
| `ade/application/` | 决策应用门面（会话感知） | `AcademicCopilotFacade`、`AcademicCopilotApplication`、`StudentSession` |
| `ade/copilot/` | 意图识别与回答组装 | `detect_intent()`（关键词）、`AcademicCopilot.answer()` |
| `ade/decision/` + `ade/rule/` | 规则编译与求值 | `RuleCompiler`、`RuleEngine`、`CreditEvaluator/CourseEvaluator/ModuleEvaluator` |
| `ade/audit/` | 覆盖分析、证据链、快照、回放 | `SnapshotBuilder`、`EvidenceGraphBuilder`、`ReplayEngine` |
| `ade/matcher/` | 课程名确定性匹配 | `AcademicMatcher.match()`、`build_program_match()` |
| `ade/student/` + `ade/risk/` | 进度/时间线/风险 | `ProgressBuilder`、`AcademicTimeline`、`RiskAnalyzer` |
| `ade/simulation/` + `ade/planner/` | What-if 与补救计划 | `WhatIfSimulator`、`RecoveryPlanner` |
| `ade/knowledge/` | 培养方案知识库（SQLite） | `KnowledgeRepository`（唯一 DB 入口）、`ProgramContext` |
| `ade/compiler/` | PDF/Word → 方案 JSON | `compile_document()`、`ast_to_ir()`、`seal_ir()` |
| `packages/capability/` | 能力契约（14 个）+ **mock 实现** | `GetTranscript`/`GetTranscriptImpl` 等 |
| `packages/analyzer/` | 分析契约（7 个）+ **占位实现** | `GraduationAnalyzerImpl` 等 |
| `packages/adapters/` | 学校适配抽象（定义未接线） | `SchoolProvider`、`GDMUProvider` |
| `packages/domain/` | ACF 冻结领域实体 | `Student`、`Transcript`、`TrainingProgram`、`AgentContext` |
| `ade/adapters/mcp/` | ADE 决策 MCP 工具（契约层，无服务器） | `MCPToolset`、`TOOL_SPECS` |

## 3. 模块依赖关系与调用方向

### 3.1 调用方向（真实链路）

```mermaid
flowchart LR
    Client -->|MCP stdio| gdmu_mcp
    gdmu_mcp -->|import + execute| gdmu_agent.tools
    gdmu_agent.tools -->|import| gdmu_agent.analytics
    gdmu_agent.tools -->|import| gdmu_agent.rules
    gdmu_agent.tools -->|import| gdmu_agent.session
    gdmu_agent.analytics -->|import| gdmu_agent.rules
    gdmu_agent.rules -->|读取| training_programs[training_programs/*.json 文件树]
    gdmu_agent.tools -->|requests/Playwright| JW[jw.gdmu.edu.cn]
```

### 3.2 ADE 内部调用方向（函数级）

```mermaid
flowchart TD
    Facade[AcademicCopilotFacade] --> App[AcademicCopilotApplication]
    App --> Ctx[CopilotContextBuilder]
    Ctx --> Dec[run_decision]
    Ctx --> Aud[run_audit]
    Ctx --> Mat[MatcherService.resolve]
    Ctx --> Pro[ProgressBuilder]
    Ctx --> Rsk[RiskAnalyzer]
    Dec --> Comp[RuleCompiler]
    Dec --> Eng[RuleEngine]
    Dec --> Mat
    Eng --> Eval[Credit/Course/ModuleEvaluator]
    Aud --> Snap[SnapshotBuilder]
    Aud --> Cov[CoverageAnalyzer]
    Aud --> Graph[EvidenceGraphBuilder]
    Sim[WhatIfSimulator] --> Dec
    Sim --> Aud
    Sim --> Replay[ReplayEngine]
    Plan[RecoveryPlanner] --> Sim
    Mat --> Onto[OntologyRepository]
    Dec --> KB[KnowledgeRepository]
```

## 4. 数据流（概要）

1. **MCP 查询流**：客户端 → `call_tool(name, arguments)` → `SessionProxy.get()`（校验 cookie）→ `tool.execute(session, **args)` → 正方教务 HTTP/Playwright → `{"ok", "data", "error"}` → JSON `TextContent`。
2. **ADE 决策流**：`StudentProfile`（demo JSON 或调用方构造）→ `context_for()` → `run_decision()`（程序 + 规则 + 匹配结果）→ `run_audit()`（快照）→ `ProgressBuilder`/`RiskAnalyzer` → 按意图回答。
3. **知识流**：源 PDF → 编译器 → plan JSON → `knowledge build`（loader→mapper→writer→builder）→ SQLite → `KnowledgeRepository` → 决策引擎。

## 5. 当前架构中的强耦合点

| 耦合点 | 说明 | 位置 |
|---|---|---|
| GDMU 域名字面量 | 工具层/会话层硬编码 `https://jw.gdmu.edu.cn`、`authserver.gdmu.edu.cn`、`/sso/jziotlogin` | `server.py:Config`、`src/gdmu_agent/session.py`、`browser_login.py` |
| 正方参数约定 | `xnm`/`xqm` 学期编码（3=第一学期、12=第二学期）、`gnmkdm` 菜单码 | 所有查询工具、`normalize.py` |
| 遗留脚本依赖 | `CjTool/GrxxTool/KbTool/KsTool/CourseAdvisorTool` 优先 `from gdmu_self import ...`（`scripts_dir` 下的旧脚本），失败才走内置 HTTP | `src/gdmu_agent/tools/*_tool.py` |
| 自动探测学期表 | `_AUTO_SEMESTERS` 硬编码 2023–2026 | `cj_tool.py`、`ks_tool.py` |
| 培养方案文件树 | `rules/curriculum.py` 硬编码 `training_programs/{grade}/{major}.json` 路径（含 `~/Documents/广东医mcp/...` 历史路径） | `src/gdmu_agent/rules/curriculum.py:_TRAINING_PROGRAM_ROOTS` |
| 风险/规划参数 | `MAX_SEM_CREDITS=25`、模块权重、`_SEMESTER_LABELS` 从 2026 起硬编码 | `analytics/simulator.py`、`analytics/planner.py`、`rules/risk.py` |
| ADE 默认规则 | `run_decision()` 无 rules JSON 时只生成一条 `totalCredits >= N` 规则 | `packages/ade/decision/pipeline.py` |
| 证书规则占位 | `ModuleEvaluator` 对 `certificate[...].passed` 恒返回 PASS | `packages/ade/decision/evaluator.py` |
| 决策 ↔ 数据断层 | ADE `capability` 返回 mock；真实工具结果与 ADE 输入模型（`CourseRecord`）之间没有转换器 | `packages/capability/implementations.py` |
| MCP 双实现 | `gdmu_mcp/server.py` 与 `gdmu_agent/mcp/server.py` 重复实现同一注册/代理/调用逻辑 | 两处 `build_registry()` |

## 6. 当前架构中的抽象边界

**已存在的抽象（且被遵守）：**

- `ToolProtocol`（`src/gdmu_agent/tools/base.py`）：所有工具统一 `execute(session, **kwargs)` + `name/description/parameters`，是 gdmu_agent 侧的稳定边界。
- `KnowledgeRepositoryProtocol`（`packages/ade/knowledge/repository.py`）：ADE 唯一 DB 入口，业务层禁止直连 SQLite（`knowledge/sqlite.py` 注释明确）。
- `MatcherService` Protocol（`packages/ade/decision/services/matcher_service.py`）：决策引擎只消费 `ProgramMatchResult`，不解析课程名。
- `DecisionContext`（`packages/ade/decision/models.py`）：规则引擎的唯一输入；规则引擎不读 DB、不解析 CEL。
- `SchoolProvider`（`packages/adapters/school_provider.py`）：学校无关契约，但**当前没有任何调用方**。
- `api.contracts`（`packages/ade/api/`）：统一请求/响应契约（`ApiRequest`/`ApiResponse`），与 FastAPI 解耦。
- 确定性约定：冻结 dataclass + 内容哈希（`context_hash`/`snapshot_id`/`response_hash`），ADR-0026。

**边界缺口（声称存在但实际断裂）：**

- ADE 侧 `adapters/mcp` 声称“MCP 层只能调用 `AcademicCopilotApplication`”，但 MCP 层实际调用的是 `gdmu_agent` 工具，两者契约不同（`{"ok":...}` vs `ApiResponse`）。
- `packages/domain/entities.py` 的 `AgentContext` 与 ADE 自己的 `CopilotContext` 是两个并行状态模型，没有任何转换。
- `SchoolProvider` 定义在 ACF 的 `packages/adapters`，而真实教务访问代码在 `gdmu_agent`，两者无 import 关系（后者硬编码字段名 `xh/kcmc/xf/cj/jd` 等）。

## 7. 结论

架构呈现“双核”形态：**数据核（gdmu_agent，GDMU 强耦合、可运行）** 与 **决策核（ADE，学校无关、仅函数级可运行）**。当前唯一的集成桥梁是 MCP 协议外壳，但桥的两端只接了数据核；决策核的对外服务、以及两核之间的数据转换层，均未实现。

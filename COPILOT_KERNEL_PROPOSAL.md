# COPILOT_KERNEL_PROPOSAL — 不重写 ADE 与 gdmu_agent，如何收敛成一个真正可运行的 Academic Copilot Kernel

> 状态：提案（v1）
> 范围：仓库根（gdmu_mcp）+ `academic-copilot-framework/`（ADE）+ 外部依赖 `gdmu_agent`（gdmu_reverse，`pip install -e ..` 引入）
> 依据：本文所有「现状」结论均可从源码或 `docs/architecture/` 现有分析核验；引文为 `path:line` 形式。

---

## 0. 核心问题与答案（TL;DR）

**问题：如果不重写现有 ADE 和 gdmu_agent，如何把二者收敛成一个真正可运行的 Academic Copilot Kernel？**

**答案：不新增任何「第四套模型」、不重写任何引擎；在两者之上加一个薄的组合层 `academic_copilot/kernel/`，把已经存在但「没接上」的契约全部接上。**

现状是两个各自能跑的运行时，中间有一条空的集成带：

| 运行时 | 状态 | 关键证据 |
|---|---|---|
| gdmu_agent 数据核 | **真实可运行**：19 个 MCP 工具直连正方教务 | [server.py:125](server.py:125) `build_registry()` |
| ADE 决策核 | **函数级可运行**：毕业判定/审计/风险/模拟/规划，带证据链 | [packages/ade/application/academic_service.py:22](academic-copilot-framework/packages/ade/application/academic_service.py:22) |
| 集成带 | **空的**：capability 层是 mock、`MCPToolset` 无服务器、`SchoolProvider` 无调用方 | [packages/capability/implementations.py:114](academic-copilot-framework/packages/capability/implementations.py:114) 返回 `_MOCK_TRANSCRIPT` |

收敛的本质是 **接线，不是重写**：

1. **Data Bridge** 把 19 个工具抓到的原始 JSON 转成 ADE 的 `StudentProfile/TranscriptSnapshot`（复用 `GDMUProvider.map_fields` 做第一跳，[school_provider.py:51](academic-copilot-framework/packages/adapters/school_provider.py:51) 终于有了调用方）。
2. **Academic State** 把 ADE 每次全量重算的 `CopilotContext` 落成 SQLite 里的持久化状态（`context_hash`/`snapshot_id` 内容寻址已在，缺的只是存储）。
3. **服务桥**：新增 `kernel_server.py` 作为唯一 MCP 入口，同一进程暴露 19 个数据工具 + 5 个 `academic.*` 决策工具（`MCPToolset` 不动，[tools.py:26](academic-copilot-framework/packages/ade/adapters/mcp/tools.py:26)，只补一个把它接进真实服务器的壳）。
4. 现有代码**一行不删、一行不改**地完成 Step 1；Step 2/3 只做「边界包装 + 抽取」，删除动作全部是清理无调用方的 mock/重复实现。

迁移路径（详见 §4）：

```
Current（双核断裂：19 工具 MCP 桥 + 函数级 ADE）
   ↓ Step 1  数据桥 + 组合根（最小可运行 Kernel：真实数据 → 真实毕业判定，状态落库）
   ↓ Step 2  State 服务化 + Workflow 引擎 + 统一 MCP 面（连续可用、多步流程、事件驱动）
   ↓ Step 3  Adapter 抽取 + 边界加固 + 双 Agent 壳收敛（学校无关、写操作受控、可部署）
   ↓
Copilot Kernel（单进程、24 个 MCP 工具、持久化状态、可回放、可重试工作流）
```

---

## 1. 现状盘点（迁移的出发点）

### 1.1 已有资产（全部保留，一个都不重写）

| 资产 | 位置 | 说明 |
|---|---|---|
| 19 个教务数据工具（成绩/课表/考试/学籍/学业/选课等） | `gdmu_agent.tools.*`（外部包，经 [server.py:125](server.py:125) 注册） | 真实可用，`ToolProtocol` 是唯一稳定工具契约 |
| 会话/cookie 登录与存活校验 | [server.py:53](server.py:53) `SessionProxy`、gdmu_agent `session.py` | 单用户可用 |
| ADE 决策流水线（decision→audit→match→progress→risk） | [copilot/context.py:93](academic-copilot-framework/packages/ade/copilot/context.py:93) `CopilotContextBuilder` | 确定性、内容寻址、~50 个测试文件 |
| 证据链 + 审计快照 + 回放 | `ade/audit/`（`ReplayEngine`） | 缺的只是快照存储 |
| 意图路由 + 证据化回答 | [copilot/service.py:33](academic-copilot-framework/packages/ade/copilot/service.py:33) `AcademicCopilot`、[copilot/intent.py:34](academic-copilot-framework/packages/ade/copilot/intent.py:34) `detect_intent` | 6 意图确定性分发 |
| 统一契约层（尚未接线） | `ApiRequest/ApiResponse`、`StudentSession`、`MCPToolset`、`SchoolProvider`、`ToolResponse`、`AgentContext`、EventBus | 全部「定义了但没人调用」——这是迁移的主要工作量所在 |
| 知识编译与 SQLite 知识库 | `ade/compiler/`、`ade/knowledge/`、`data/ade.sqlite` | 可直接消费 |

### 1.2 结构性债务（本次迁移要消灭的）

按 `docs/architecture/COPILOT_GAP_ANALYSIS.md` §5 与 `CURRENT_LIMITATIONS.md` 的既有结论，与本提案直接相关的债务是：

1. **双核不连**：`gdmu_agent`（数据）与 `ade`（决策）零集成，capability 层是 mock（[implementations.py:114](academic-copilot-framework/packages/capability/implementations.py:114)）。
2. **ADE 决策工具无服务器**：`MCPToolset` 只被测试/示例引用（`search_content "MCPToolset"` 无任何运行时接线）。
3. **无 State 持久化**：`CopilotContext`/`AuditSnapshot` 纯内存，`data/ade.sqlite` 只有培养方案知识库。
4. **无工作流引擎**：仅 gdmu_agent 单轮 `Orchestrator` + `Scheduler` 定时器。
5. **双 MCP 服务器**：`server.py` 与 `gdmu_agent/mcp/server.py` 重复注册。
6. **双毕业/风险口径**：gdmu_agent `rules/risk.py` 与 ADE `audit/risk` 互不对账。
7. **Adapter 未接线**：`SchoolProvider`/`GDMUProvider`（[school_provider.py:28](academic-copilot-framework/packages/adapters/school_provider.py:28)）零调用方；工具层硬编码域名/路径/字段。
8. **mock 层未清理**：`capability`/`analyzer` 占位实现会被误认为「已实现」。

### 1.3 一个必须正视的约束

**`gdmu_agent` 是本仓库之外的 pip 包**（`requirements.txt` 里 `-e ..`，指向 gdmu_reverse 仓库）。因此：

- 本仓库内**只能 import/包装** `gdmu_agent`，不能直接改它的文件；
- 对 `gdmu_agent` 内部的改动（如抽 `ZhengFangTransport`）必须以 **PR 形式落地到 gdmu_reverse**；
- 本提案所有 Step 都不依赖这些 PR 才能跑通——Step 1/2 只做包装，Step 3 的抽取是「加分的解耦」，不做也能用。

---

## 2. 收敛原则（Karpathy Guidelines 落地）

1. **接线优先于新建**：能用现有契约（`ApiRequest/ApiResponse`、`StudentSession`、`MCPToolset`、`SchoolProvider`、`ToolResponse`）就绝不新造。
2. **不新增模型体系**：Kernel 标准模型 = ADE `student/models.py` 的 `CourseRecord/TranscriptSnapshot` + `profile.py` 的 `StudentProfile`；唯一新增的领域模型是 `AcademicState`（读视图），且由现有 `digest()/to_dict()` 组装。
3. **双运行时并行**：迁移期间 `python server.py`（19 工具）与 ADE 示例/测试保持原样可运行；新入口 `kernel_server.py` 只是多一个选择，不抢线。
4. **口径收敛到 ADE**：毕业/风险以 ADE `audit` + `risk` 为唯一权威；gdmu_agent 工具降级为「数据视图」，新增只读对账，不删除、不悄悄改结论。
5. **写操作受控**：选课/抢课在 Kernel 里包成带确认令牌 + 审计的受控工作流；不在本提案中移除既有 MCP 暴露（保持客户端兼容），但文档明确推荐受控路径。
6. **外科手术**：每步的删除清单必须标注「先验证零调用方」。

---

## 3. Copilot Kernel 目标架构（10 个重点面）

```mermaid
flowchart TB
    subgraph Hosts["宿主（不变/新增）"]
        MCPC["MCP 客户端 (LLM)"]
        CLI["CLI (Orchestrator)"]
        REST["REST API（Step 3，复用 ApiRequest/ApiResponse）"]
    end
    subgraph Boundary["对外面"]
        S["kernel_server.py — 统一 MCP Server<br/>19 数据工具 + 5 academic.* 工具"]
    end
    subgraph Kernel["Copilot Kernel（新增 academic_copilot/kernel/）"]
        APP["CopilotApplication — 唯一业务入口"]
        WF["WorkflowEngine<br/>refresh_student_state / graduation_check / course_action"]
        INT["Intelligence — IntentRouter + AnswerService"]
        ST["AcademicState — StateService + StateRepository(SQLite)"]
        CTX["Context — loader + SessionStore(TTL)"]
        BR["Data Bridge — sources → 转换 → 校验"]
        ADP["Adapter — UniversityRegistry / SessionProvider / Transport"]
        AU["对账 reconcile（ADE vs gdmu 口径）"]
    end
    subgraph ADE["ADE 决策引擎（一行不改）"]
        ENG["decision/audit/risk/simulation/planner/copilot"]
        KB["KnowledgeRepository (ade.sqlite)"]
    end
    subgraph GDMU["gdmu_agent（外部包，只包装）"]
        T["19+2 工具 (ToolProtocol)"]
        SESS["session.py / SessionProxy"]
        SCH["infra/scheduler（定时触发器）"]
    end
    MCPC --> S
    CLI --> S
    REST --> S
    S --> APP
    APP --> INT
    APP --> WF
    APP --> CTX
    WF --> BR
    BR --> ADP
    ADP --> T
    ADP --> SESS
    WF --> ST
    ST --> CTX
    INT --> ENG
    ENG --> KB
    ST --> ENG
    AU --> ST
    SCH -.触发.-> WF
```

### 3.1 Domain Model（领域模型：收敛为单一事实来源）

**现状**：三套并存、互不转换——ADE 的 `CourseRecord/TranscriptSnapshot/StudentProfile`、ACF `domain/entities.py` 的 `Student/Transcript/AgentContext`、正方原始字段（`xh/kcmc/xf/cj`）。

**决策（不合并、不重写，只定标准 + 补转换）**：

| 模型 | 位置 | Kernel 决策 |
|---|---|---|
| `CourseRecord`/`TranscriptSnapshot` | [ade/student/models.py](academic-copilot-framework/packages/ade/student/models.py) | ✅ **Kernel 标准输入模型**（不动） |
| `StudentProfile`（PII-free、内容寻址） | [ade/student/profile.py](academic-copilot-framework/packages/ade/student/profile.py) | ✅ **Kernel 标准身份模型**（不动） |
| `CopilotContext`（冻结聚合） | [copilot/context.py:93](academic-copilot-framework/packages/ade/copilot/context.py:93) | ✅ 标准上下文聚合（补持久化，字段不动） |
| `AuditSnapshot`（证据制品） | `ade/audit/models.py` | ✅ 标准证据制品（补存储） |
| `StudentSession`（哈希绑定会话） | [application/session.py:19](academic-copilot-framework/packages/ade/application/session.py:19) | ✅ 标准会话（TTL/持久化在 Kernel 侧补，不动其字段） |
| `CopilotQuery`/`CopilotResponse` | `ade/copilot/models.py`、`response.py` | ✅ 标准问答契约（答案即证据） |
| `ApiRequest`/`ApiResponse` | `ade/api/schemas.py` | ✅ 标准 REST 契约（Step 3 接线） |
| ACF `Student/Transcript/AgentContext` | [packages/domain/entities.py](academic-copilot-framework/packages/domain/entities.py) | ⚠️ 保留为 capability 层 DTO；`AgentContext` 作为 State 服务的载体，不并入 ADE 模型 |
| 正方原始字段 | gdmu_agent 工具内部 | 只允许出现在 Data Bridge 内（见 3.2） |
| `ToolResponse`/`ToolError` | [packages/adapters/tool_schema.py](academic-copilot-framework/packages/adapters/tool_schema.py) | ✅ 边界包装契约（Step 2 采用） |
| **`AcademicState`** | `kernel/state/models.py`（**新增**） | 🆕 唯一新增模型：面向 Agent 的只读状态视图 |

**新增文件**：`academic_copilot/kernel/state/models.py`（`AcademicState`：student_hash、context_hash、snapshot_id、transcript_hash、profile_digest、status、risk_level、completion_rate、data_freshness、updated_at——全部字段来自现有 `digest()/to_dict()`，无新语义）。

**不做什么**：不改 `entities.py` 的冻结字段（其文件头自述「field changes are forbidden」）；不给 ADE 模型加字段；不建第四套 `CopilotCourseRecord`。

### 3.2 Data Bridge（数据桥：真实教务数据进入决策引擎的唯一通道）

**现状**：capability 层 mock（[implementations.py:114](academic-copilot-framework/packages/capability/implementations.py:114)），`GDMUProvider.map_fields`（[school_provider.py:51](academic-copilot-framework/packages/adapters/school_provider.py:51)）定义了「原始字段 → 标准字段」映射但零调用方。

**目标**：`kernel/bridge/` 三个文件，全部新增：

- `sources.py` — `DataSource` 协议：包 19 个工具中的只读工具，返回原始 `{ok, data}`。首批实现 3 个：
  - `TranscriptSource`（包 `cj_tool`：全学期成绩）
  - `StudentInfoSource`（包 `grxx_tool`：学籍 → 专业/年级/学院/学制）
  - `AcademicProgressSource`（包 `xsxyqk_tool`：学分完成情况，做交叉校验）
- `zhengfang.py` — `convert_to_profile(raw...) -> StudentProfile`：
  1. `GDMUProvider.map_fields()` 做字段首跳（`xh→student_id`、`kcmc→course_name`、`xf→credits`、`cj→score`、`jd→grade_point`、`xq→semester` 等 26 条映射，复用 [school_provider.py:53](academic-copilot-framework/packages/adapters/school_provider.py:53) 起的 `FIELD_MAPPINGS`）；
  2. `GDMUProvider.parse_semester()` 归一学期（支持 `"2023-2024-1"` 与 `"20231"`）；
  3. 逐条构造 ADE `CourseRecord`（`is_passed` 由 `cj>=60` 或 `grade_level` 判定；`source="zhengfang"`）；
  4. 组装 `TranscriptSnapshot` → 调用现成的 `StudentProfile.from_transcript()`（[profile.py](academic-copilot-framework/packages/ade/student/profile.py)，无需新写）。
- `validate.py` — 复用 `packages/validation/engine.py` 的 V001–V005 校验思路（学分和一致性/必填字段/重复课程），新增 V006（成绩条目数 > 0）、V007（course_code 非空率阈值）。

**接线效果**：`SchoolProvider` 从「文档性代码」变成 Bridge 的第一环；capability mock 层被绕开（它零运行时调用方，见 §4 Step 3 的删除理由）。

**验证**：`test_bridge.py` 用 `requests-mock` 灌入正方响应样例，断言 `StudentProfile.digest()` 与人工构造一致；真实 cookie 下 `academic.get_status` 与 `graduation_analyzer` 人工对账。

### 3.3 Academic State（统一状态：让 Agent 拿到一致的聚合视图）

**现状**：`CopilotContext`/`AuditSnapshot` 纯内存、按请求全量重建（[academic_service.py:23](academic-copilot-framework/packages/ade/application/academic_service.py:23) `context_for()` 每次全跑流水线）；`data/ade.sqlite` 只有培养方案知识库；`ReplayEngine` 有 diff 能力但没数据可回放。

**目标**：`kernel/state/` 新增：

- `repository.py` — SQLite（`data/copilot_state.sqlite`，与 ADE 知识库分开，互不侵入）：
  - `state(student_hash PK, context_hash, snapshot_id, transcript_hash, profile_digest, status, risk_level, completion_rate, data_freshness_json, updated_at)` — 聚合读视图
  - `snapshot(snapshot_id PK, student_hash, payload_json, created_at)` — `AuditSnapshot`/`CopilotContext` 全文，**回放的数据源**
  - `session(session_id PK, student_hash, context_hash, created_at, expires_at, created_from)`
- `service.py` — `AcademicStateService`：
  - `get_state(student_hash, refresh=False)`：命中且 `transcript_hash` 未变 → 直接返回；否则触发 `refresh_student_state` 工作流（3.6）；
  - `upsert_state(context, profile, transcript)`：一次写入 state + snapshot 两行；
  - `invalidate(student_hash)`：事件驱动失效（`TranscriptUpdated` 订阅）。

**版本化**：一切沿用现有内容寻址——`transcript.snapshot_hash()`、`context.context_hash`、`AuditSnapshot.snapshot_id` 都是现成的版本标识；State 行按 hash 变化即可感知数据新鲜度，`ReplayEngine.diff(snapshot_v1, snapshot_v2)` 从此有数据可用（回答「为什么去年没过今年过了」）。

**数据新鲜度**：`data_freshness_json` 沿用 ACF `DataFreshness` 概念（transcript_as_of / plan_version / rule_version）。

**验证**：两次查询返回同一 `state_hash`；模拟成绩变化后 hash 变化；重启进程后 `get_state` 仍命中（持久化生效）。

### 3.4 Context（上下文：从「每次全量重建」到「命中复用 + 增量刷新」）

**现状**：`CopilotContextBuilder`（[copilot/context.py:93](academic-copilot-framework/packages/ade/copilot/context.py:93)）每次请求全量执行「决策→审计→匹配→进度→风险」；`StudentSession` 无存储、无 TTL（[session.py:19](academic-copilot-framework/packages/ade/application/session.py:19)）。

**目标**：`kernel/context/` 新增两个文件：

- `loader.py` — `get_or_build_context(student_hash, refresh=False)`：
  1. 查 `state` 表取 `profile_digest` + `transcript_hash`；
  2. 命中 → 从 State 库反序列化 `StudentProfile` + `TranscriptSnapshot`（两者都有现成 `to_dict`，重建成本为零），重建 `CopilotContext`——**ADE 流水线确定性（ADR-0026）保证重建出的 `context_hash` 与原值逐字节一致**，这本身就是校验；
  3. 未命中或 `refresh=True` → 触发数据拉取 + 全量构建 → 回写 State（与 3.3 同一动作）。
- `session_store.py` — `StudentSession` 持久化 + TTL（默认 30 分钟可配，`expires_at` 落在 `session` 表）；`answer_session` 沿用现有哈希校验（[facade.py:14](academic-copilot-framework/packages/ade/application/facade.py:14) `AcademicCopilotFacade`），补过期拒绝。

**边界**：`CopilotContextBuilder`、`AcademicCopilotApplication`、`AcademicCopilotFacade` **一行不改**；loader 只是它们的「缓存层 + 触发器」。

**验证**：多轮 `answer_session` 在同一 `transcript_hash` 下只触发一次构建（打点计数）；TTL 过期后被拒绝；重建 context 的 hash 与首次一致。

### 3.5 Intelligence Interface（智能面：意图路由 + 证据化回答的协议）

**现状**：两套互不认识的「Agent 壳」——gdmu_agent `Orchestrator`（关键词路由 + LLM 选工具，CLI 用）与 ADE `AcademicCopilot`（6 意图分发，[copilot/service.py:33](academic-copilot-framework/packages/ade/copilot/service.py:33)）。意图识别是确定性关键词（[intent.py:34](academic-copilot-framework/packages/ade/copilot/intent.py:34)），回答自带 facts/evidence/sources/hash。

**目标**：`kernel/intelligence/` 新增：

- `router.py` — `IntentRouter` 协议：`resolve(text, parameters) -> QueryIntent`。
  - `DeterministicIntentRouter`：**直接包 `detect_intent()`**（[intent.py:34](academic-copilot-framework/packages/ade/copilot/intent.py:34)），行为与今天完全一致，零风险；
  - `LLMIntentRouter`（Step 2，可选）：复用 gdmu_agent `llm/` provider 做兜底，但**输出仍被约束在 6 个意图内**——换识别器、不换领域逻辑（这正是 [intent.py:2](academic-copilot-framework/packages/ade/copilot/intent.py) 文件头注明的设计）。
- `answer.py` — `AnswerService.answer(student_hash, query_text, intent=None, params=None) -> CopilotResponse`：resolve 意图 → 3.4 loader 拿 context → `AcademicCopilot.answer(query, context)` → 返回**现成的** `CopilotResponse`（facts/evidence/actions/decision/hash 全带）。

**口径收敛（对账）**：`kernel/audit/reconcile.py`（新增）只读比对 ADE 毕业判定/风险等级 vs gdmu_agent `graduation_analyzer_tool` + `rules/risk.py` 输出，不一致时写入 `state` 行 + `metrics`，**不阻断、不改结论**；文档标注 gdmu 侧 `compute_risk` 降级为「数据视图口径」。

**验证**：`test_intent_router.py` 断言 `DeterministicIntentRouter` 与 `detect_intent` 全量等价；`test_answer.py` 断言 `CopilotResponse.response_hash` 稳定。

### 3.6 Workflow Interface（工作流面：轻量状态机，不引入新框架）

**现状**：无工作流引擎。只有 gdmu_agent 单轮 `Orchestrator`（22 条关键词路由 + LLM 兜底）与 `Scheduler`（60s 轮询定时器，仅抢课用）；`config.max_retries` 存在但未接线；EventBus（[packages/domain/event_bus.py](academic-copilot-framework/packages/domain/event_bus.py)）有 10 种事件类型但零订阅方。

**目标**：`kernel/workflow/` 新增：

- `models.py` — `WorkflowDefinition(name, steps[])`、`WorkflowStep(name, fn, retry, timeout, compensate)`（纯 dataclass）。
- `engine.py` — `WorkflowEngine.run(def, payload)`：顺序执行、每步状态写入 SQLite `workflow_run(run_id, name, step, status, payload_json, error, updated_at)`；失败按 `retry` 重试（`config.max_retries` 终于被接线）；`resume(run_id)` 从失败步继续（中断恢复）。
- `flows.py` — 首批 3 个流程，**全部由现有函数组合，无新业务逻辑**：
  1. `refresh_student_state`：`xsxyqk 抓取 → cj 抓取 → grxx 抓取 → bridge 转换 → validate → state.upsert → publish(TranscriptUpdated)`；
  2. `graduation_check`：`state 就绪 → answer(GRADUATION_STATUS) → 状态变化则 notify`；
  3. `course_action`（受控写）：`gate_check（复用 course_select 的四闸门 run_all_gates）→ 签发确认令牌 → submit（course_select_tool）→ 审计落库 → notify`。
- 触发：`Scheduler` 保持为定时触发器（risk monitor 周期跑 `graduation_check`）；MCP/CLI 调用触发同步流程。
- 事件接线：Kernel 订阅 `TranscriptUpdated → state.invalidate`、`GraduationStatusChanged → notify`（EventBus 本身不改，[event_bus.py](academic-copilot-framework/packages/domain/event_bus.py) 已实现内存 publish/subscribe）。

**验证**：`test_workflow.py` —— 注入失败步骤断言重试与 `resume`；`test_event_driven.py` —— 发 `TranscriptUpdated` 事件断言 state 失效重算。

### 3.7 Adapter Interface（适配面：把「接口已画好、实现在别处」接上）

**现状**：`SchoolProvider`/`GDMUProvider` 完整定义但零调用方（[school_provider.py:28](academic-copilot-framework/packages/adapters/school_provider.py:28)）；19 个工具的域名/路径/字段硬编码在工具内部。

**目标**：`kernel/adapter/` 新增：

- `registry.py` — `UniversityRegistry`：`school_code → {provider, auth, transport}`；默认 `gdmru`。Kernel 通过它装配，移除 `Config` 默认域名依赖（[server.py:28](server.py:28)）在 Kernel 侧的复制。
- `auth.py` — `SessionProvider` 协议：`load()/validate()/refresh()/expire()`。GDMU 实现 = **包现有 `SessionProxy` 逻辑**（[server.py:53](server.py:53) cookie 加载 + `index_initMenu` 存活探测 + `requests.Session`），不重写；`refresh()` 先落桩（提示重跑 `browser_login.py`，与现状行为一致）。
- `transport.py` — `ZhengFangTransport`（**Step 3，作为对 gdmu_reverse 的 PR**）：把 19 个工具里的「URL + 参数 + cookie + 响应解析」收编为单类，工具改调 transport，**保持 `ToolProtocol` 与 `{ok,data}` 输出不变**（纯抽取，非重写）。

**接线效果**：Bridge 调 `GDMUProvider.map_fields` → SchoolProvider 首次成为运行时契约；未来 SZU 只需新增 provider + transport + auth 实现，ADE/Kernel 核心零改动。

**验证**：`test_registry.py` 断言 `registry.get("gdmru").map_fields(...)` 输出标准字段；`test_auth.py`（requests-mock）断言过期 cookie 被拒。

### 3.8 MCP Boundary（MCP 边界：一个服务器、两族工具、一套包装）

**现状**：`server.py` 是唯一真实 MCP Server（19 工具）；`MCPToolset`（5 个 `academic.*` 决策工具）无服务器；工具返回裸 `{ok,data,error}` 未用 `ToolResponse` 契约。

**目标**：

- **新入口 `kernel_server.py`**（新增，复用不复制）：自己创建 `mcp.Server`，注册表 = `gdmu_mcp.server.build_registry(config)` 的 19 个数据工具 + Kernel 的 5 个 academic 工具；`SessionProxy`、`_capture_stdout`（[server.py:38](server.py:38)）直接 import 复用。**`server.py` 一行不改**，`python server.py` 作为遗留入口继续可用。
- `kernel/mcp/academic_tools.py`（新增）— academic 工具处理器：`student_hash → StateService.get_state → 反序列化 profile → MCPToolset.get_status(profile)`。**`MCPToolset` 保持字节级不变**（[tools.py:26](academic-copilot-framework/packages/ade/adapters/mcp/tools.py:26)）。
- **academic 工具输入 schema 迁移**（必要且唯一破坏性变更）：现在 `TOOL_SPECS` 输入是 `student_profile: StudentProfile` 对象（[schemas.py](academic-copilot-framework/packages/ade/adapters/mcp/schemas.py)），对象无法跨 MCP。Kernel 侧 schema 改为 `student_hash` + `refresh(bool)`；输出仍是 CopilotResponse 结构（summary/facts/evidence/actions/hash）。`TOOL_SPECS` 本身不动——Kernel 用自己的 schema 元数据注册。
- **边界包装**（Step 2）：对外输出统一为 `ToolResponse` 风格 `{ok, data, error, meta:{request_id, duration_ms, cached, tool_version}}`——顶层 `ok/data/error` 键不变（LLM 客户端零破坏），`meta` 纯增量。
- **写工具定位**：`course_select_tool`/`auto_grab_tool` 保留注册（客户端兼容），Kernel 文档明确推荐走 `course_action` 受控工作流（确认令牌 + 审计），不静默移除。

**验证**：`test_mcp_academic.py` 用 `mcp` SDK 的 in-process client 断言 `academic.get_status` 与 `cj_tool` 同服务器可调；已有 37 个 server 测试（`tests/`）保持绿。

### 3.9 Application Boundary（应用边界：唯一业务入口 + 组合根）

**现状**：业务入口是 `AcademicCopilotFacade`（[facade.py:14](academic-copilot-framework/packages/ade/application/facade.py:14)）/`AcademicCopilotApplication`（[academic_service.py:22](academic-copilot-framework/packages/ade/application/academic_service.py:22)），无状态、按 profile 输入；装配逻辑散在 `examples/_bootstrap.py`。

**目标**：`kernel/kernel.py` + `kernel/application.py` 新增：

- `CopilotKernel`（组合根，`kernel.py`）：构造 `KnowledgeRepository(data/ade.sqlite)` + `OntologyMatcherService` + rules 路径（复制 `_bootstrap.py` 的装配参数）+ `StateRepository` + `StateService` + `WorkflowEngine` + bridge sources + registry + EventBus 订阅；提供 `build()` 与 `close()`。启动时跑 `ade doctor` 健康检查，提示缺失知识库的构建命令。
- `CopilotApplication`（`application.py`，**唯一业务入口**）：`get_state(student_hash, refresh)`、`answer(student_hash, query, intent, params)`、`what_if(...)`、`plan_recovery(...)`、`run_workflow(name, payload)`、`list_state_history(student_hash)`。内部委托现有 Facade/Application（不动），额外做状态解析与写回。
- 宿主矩阵：MCP（`kernel_server.py`）→ `CopilotApplication`；REST（Step 3，FastAPI 复用 `api/contracts.py` 的 `request_from_dict/response_to_dict`，[contracts.py](academic-copilot-framework/packages/ade/api/contracts.py)）；CLI（Step 3，Orchestrator 学术意图委托 Kernel）。

**意义**：MCP 与 REST 从此共享同一入口（消灭「工具级原子调用」与「决策调用」并存的局面）；`CopilotApplication` 是未来一切宿主（App/Webhook/CLI）唯一依赖对象。

**验证**：`test_application.py` 断言 `CopilotApplication.answer` 与直接调 Facade 结果 `response_hash` 一致（包装无副作用）。

### 3.10 Migration Strategy（迁移策略：见 §4 完整阶梯）

---

## 4. 迁移路径（Current → Step 1 → Step 2 → Step 3 → Copilot Kernel）

> 每步都要求：现有测试全绿 + 新增 Kernel 测试全绿 + 两条现有运行路径（`python server.py`、ADE examples）不受影响。
> 「废弃」= 文档标注 + （对 gdmu_agent 的）PR 提案，**不是立即删除**；「删除」必须有零调用方证据。

### Current（现状，双核断裂）

- 19 工具 MCP 桥可跑（[server.py:125](server.py:125)）；ADE 决策引擎函数级可跑；`MCPToolset`/`SchoolProvider`/`ToolResponse`/`capability` 均未接线。

### Step 1 — 数据桥 + 组合根（最小可运行 Kernel）

**目标**：第一条真实端到端链路 —— `cj/xsxyqk/grxx → Data Bridge → ADE 决策 → 证据化回答`，状态落库；`kernel_server.py` 可选暴露 `academic.get_status`。

**修改哪些文件**

| 文件 | 改动 |
|---|---|
| `pyproject.toml` | 仅追加（可选）：kernel 测试的 `testpaths`、ruff/mypy 覆盖目录、`project.scripts` 加 `academic-copilot = "kernel_server:main"` |

**新增哪些文件**

```
academic_copilot/
├── __init__.py
├── paths.py                 # sys.path bootstrap（复制 examples/_bootstrap.py 的接线逻辑：validation/、packages/、packages/ade）
├── kernel.py                # CopilotKernel 组合根
├── application.py           # CopilotApplication（唯一业务入口，委托现有 Facade）
├── bridge/
│   ├── __init__.py
│   ├── sources.py           # DataSource 协议 + Transcript/StudentInfo/AcademicProgress 三个实现（包 cj/grxx/xsxyqk 工具）
│   ├── zhengfang.py         # raw JSON → CourseRecord[]/TranscriptSnapshot/StudentProfile（GDMUProvider 首跳）
│   └── validate.py          # V001–V007 校验
├── state/
│   ├── __init__.py
│   ├── models.py            # AcademicState（唯一新增领域模型）
│   └── repository.py        # SQLite：state / snapshot / session 三表
├── mcp/
│   ├── __init__.py
│   └── academic_tools.py    # academic.* 处理器（student_hash → profile → MCPToolset）
└── tests/
    ├── test_bridge.py
    ├── test_state.py
    └── test_e2e_bridge_decision.py
kernel_server.py              # 统一 MCP 入口：build_registry() 19 工具 + academic.*（复用 SessionProxy/_capture_stdout）
```

**删除哪些文件**：无。

**哪些代码保留**：全部——`server.py`、`gdmu_mcp/`、`academic-copilot-framework/` 全部、`browser_login.py`。

**哪些代码废弃**：文档级标注 `packages/capability`、`packages/analyzer` 为「mock 遗留，由 Kernel Data Bridge 替代」（不删——先留证据，Step 3 再处理）。

**哪些接口需要迁移**：

- capability 契约（14 个）→ 由 Bridge 替代（零运行时调用方，仅文档声明）；
- `examples/_bootstrap.py` 的装配逻辑 → 复制到 `kernel/paths.py` + `kernel/kernel.py`（示例保持原样继续可用）。

**验证**：`pytest academic_copilot/kernel/tests`；真实 cookie 下 `python kernel_server.py` → 调 `academic.get_status` 返回真实毕业判定（与 `graduation_analyzer` 人工对账）；重启后 State 仍命中。

**风险**：bridge 字段映射偏差（`is_passed` 判定、`semester` 解析）；无真实 `jw_session.json` 时端到端只能靠 `requests-mock` 集成测试兜底。

### Step 2 — State 服务化 + Workflow 引擎 + 统一 MCP 面（连续可用）

**目标**：状态感知的连续会话（多轮复用、TTL 会话）；多步可恢复工作流；一个服务器同时暴露数据 + 决策工具。

**修改哪些文件**

| 文件 | 改动 |
|---|---|
| `kernel_server.py` | academic 工具默认开启（`GDMU_ENABLE_ACADEMIC` 默认 1）；对外统一 `ToolResponse` 边界包装（加 `meta`，顶层键不变）；注册 EventBus 订阅 |
| `pyproject.toml` | console script 默认指向 `kernel_server.py`（保留 `gdmu-mcp` 旧脚本兼容） |

**新增哪些文件**

```
kernel/state/service.py        # get_state / upsert_state / invalidate + data_freshness
kernel/context/loader.py       # get_or_build_context（state 命中复用，transcript_hash 变化才重建）
kernel/context/session_store.py# StudentSession 持久化 + TTL
kernel/workflow/models.py      # WorkflowDefinition / WorkflowStep
kernel/workflow/engine.py      # 顺序执行 + 重试 + SQLite 持久化 + resume
kernel/workflow/flows.py       # refresh_student_state / graduation_check / course_action
kernel/intelligence/router.py  # IntentRouter 协议 + DeterministicIntentRouter（包 detect_intent）
kernel/intelligence/answer.py  # AnswerService → CopilotResponse
kernel/intelligence/llm_router.py  # 可选：复用 gdmu_agent/llm 的 LLM NLU（输出仍限 6 意图）
kernel/audit/reconcile.py      # ADE vs gdmu 口径对账（只读）
kernel/mcp/tool_response.py    # ToolResponse 边界适配（复用 packages/adapters/tool_schema.py）
kernel/tests/test_workflow.py
kernel/tests/test_context.py
kernel/tests/test_mcp_academic.py
kernel/tests/test_reconcile.py
```

**删除哪些文件**：无。

**哪些代码保留**：19 工具、ADE 全部、`Orchestrator`（CLI 继续用）、`Scheduler`（降级为定时触发器）、`server.py`（遗留入口）。

**哪些代码废弃**：

- `gdmu_agent/mcp/server.py`（双 MCP 服务器收敛）→ 文档标注 + 对 gdmu_reverse 的 PR 提议停止维护；
- gdmu_agent `rules/risk.py` 的 `compute_risk` 作为「权威毕业/风险口径」→ 降级为对账对象（Kernel `reconcile` 消费其输出），工具本身保留；
- `packages/capability`/`analyzer` mock 层 → 标注「禁止新增调用方」。

**哪些接口需要迁移**：

- **会话概念**：MCP 无状态工具级调用 → Kernel `StudentSession` + TTL（协议不变，宿主升级）；
- **输出包装**：裸 `{ok,data,error}` → `ToolResponse` 风格（`meta` 纯增量，向后兼容）；
- **academic 工具 schema**：`student_profile` 对象 → `student_hash` + `refresh`（Kernel 侧新 schema 元数据，`TOOL_SPECS` 不动）；
- **事件**：EventBus 从「零订阅方」→ Kernel 订阅 `TranscriptUpdated`/`GraduationStatusChanged`。

**验证**：同一 `transcript_hash` 两次调用返回同一 `state_hash`；数据变化后 hash 变化；工作流注入失败后 `resume` 从失败步续跑；`mcp` in-process client 同时调 `cj_tool` 与 `academic.get_status`；`tests/` 37 个旧测试保持绿。

**风险**：academic 工具输入 schema 变化对已接入 LLM 客户端的兼容（缓解：kernel 侧接受 `student_hash`，必要时同时接受旧字段名映射）；SQLite 并发（单进程 stdio 场景无碍，文档注明）。

### Step 3 — Adapter 抽取 + 边界加固 + 双壳收敛（产品化）

**目标**：学校无关化（域名字面量消失）、写操作服务端受控、CLI/Agent 壳收敛、可观测。

**修改哪些文件（仓库内）**

| 文件 | 改动 |
|---|---|
| `academic-copilot-framework/tests/unit/test_m2.py`、`test_m3.py`、`tests/integration/test_m4_m7.py`、`validation/tests/test_rule_coverage.py` | 移除对 `capability`/`analyzer` 的引用（删除前置） |
| `academic-copilot-framework/packages/ade/decision/models.py` | 删除遗留 `DecisionResult` 重复定义（`engine.py` 实际用 `result.py` 的版本，见 `CURRENT_LIMITATIONS.md` §1） |

**修改哪些文件（对 gdmu_reverse 的 PR，本仓库不落地）**

| 文件 | 改动 |
|---|---|
| `src/gdmu_agent/tools/*.py` | HTTP 逻辑抽为 `ZhengFangTransport`（纯抽取：URL+参数+cookie+解析收编单类），工具改调 transport，`ToolProtocol`/`{ok,data}` 不变 |
| `src/gdmu_agent/session.py` | 实现 `SessionProvider` 协议（load/validate/refresh/expire） |
| `src/gdmu_agent/orchestrator.py` | 学术意图（毕业/风险/规划/模拟）委托 Kernel `CopilotApplication`，数据查询保留原路由 |
| `src/gdmu_agent/mcp/server.py` | 删除或标注 deprecated（双 MCP 收敛） |

**新增哪些文件**

```
kernel/adapter/registry.py    # UniversityRegistry（school_code → provider/auth/transport）
kernel/adapter/auth.py        # SessionProvider 协议 + GDMU 实现（包现有 SessionProxy 逻辑）
kernel/adapter/transport.py   # ZhengFangTransport 接口定义（实现在 gdmu_reverse PR 落地）
kernel/rest/app.py            # FastAPI：复用 api/contracts.py 的 ApiRequest/ApiResponse（[contracts.py]）
kernel/memory/store.py        # 对话记录 + 快照历史查询 API（`list_state_history` 之上）
kernel/tests/test_registry.py
kernel/tests/test_rest.py
kernel/tests/test_auth.py
```

**删除哪些文件**：

- `academic-copilot-framework/packages/capability/`（删前确认：仅 ACF 单元测试与 validation 测试引用，业务零调用方——上表先改测试）；
- `academic-copilot-framework/packages/analyzer/`（同上）；
- `academic-copilot-framework/packages/ade/decision/models.py` 中的遗留类（P2，可后置）。

**哪些代码保留**：`ToolProtocol`、`ToolResponse` 契约、19 工具对外表面、ADE 全量引擎、`examples/`、`validation/`（golden cases）、`browser_login.py`、`ade doctor`。

**哪些代码废弃**：`_AUTO_SEMESTERS` 硬编码学期探测与域名字面量（随 transport 抽取移除）；gdmu_agent `analytics/planner.py`/`simulator.py` 的 GDMU 常量（工具保留为「数据视图」，权威规划/模拟收敛到 ADE `planner`/`simulation`）。

**哪些接口需要迁移**：

- `SessionProxy`（[server.py:53](server.py:53)）→ `SessionProvider` 适配（Kernel 装配，server.py 不动）；
- `Orchestrator._KEYWORD_ROUTING`（22 条）→ Kernel `IntentRouter` 表（CLI 入口切换后旧路由表废弃）；
- `Config` 默认域名（[server.py:28](server.py:28)）→ `UniversityRegistry` 装配（gdmru 默认，环境变量可覆盖）。

**验证**：`SCHOOL=gdmru` 与未来 `SCHOOL=szu` 配置切换后同一套 Kernel 代码跑通；无 cookie/过期 cookie/越权写操作被拒（`test_auth.py`）；`ade doctor` 健康检查扩展为 Kernel 运行时探针；全量测试绿。

**风险**：gdmu_reverse PR 依赖外部协作（可无限期后置，不影响 Step 1/2 成果）；REST 暴露面需鉴权设计（文档要求：仅本机/内网默认，Token 鉴权后续）。

### Copilot Kernel（终态）

```
Current → Step 1 → Step 2 → Step 3 → Copilot Kernel
```

「真正可运行」的验收基线：

| 能力 | 终态 |
|---|---|
| 启动 | `academic-copilot`（或 `python kernel_server.py`）单进程拉起，无需第二个 MCP 服务器 |
| MCP 面 | 24 个工具：19 数据 + 5 决策（`academic.get_status/check_risk/what_if/plan_recovery/explain_decision`），统一 `ToolResponse` 包装 |
| 数据→决策 | `cj/xsxyqk/grxx → Data Bridge → ADE`，`academic.get_status` 输出真实数据驱动的毕业判定 + 证据链 |
| State | SQLite 持久化，跨重启可用；快照历史可 `ReplayEngine.diff`（「今年为什么能毕业」） |
| Workflow | 刷新/审核/选课三条流程，可重试、可 `resume`、事件驱动失效 |
| 口径 | ADE 唯一权威，gdmu 工具对账无静默分歧 |
| 兼容 | `python server.py`、ADE examples、37 个旧测试全部原样可用 |

---

## 5. 明确不做的事（与 COPILOT_GAP_ANALYSIS §8 一致）

1. **不重写 ADE 决策引擎**——确定性/证据链/回放是全项目最接近产品级的资产。
2. **不重写 19 个工具的 HTTP 逻辑**——Step 3 只做纯抽取（transport），且是可后置的 PR。
3. **不新增第四套领域模型**——Kernel 标准模型就是 ADE `student/models.py` + `profile.py`；`AcademicState` 是唯一新增，且由现有 hash/digest 组装。
4. **不引入工作流框架/消息队列/向量库**——SQLite + 内存 EventBus + dataclass 状态机足够；语义记忆排后（先有快照历史）。
5. **不拆微服务**——模块化单体（Kernel 进程内分层），拆服务只会放大双核断裂。
6. **不把选课/抢课变成 LLM 自由调用**——受控工作流（确认令牌 + 服务端审计），既有暴露保留但文档明确降级。
7. **不照抄 ADR 文档做规划**——以源码为准（如 ADR-0031 声称的 MCP 表面与实现不符，本提案以 `MCPToolset` 实际接线状态为基准）。

---

## 6. 风险与开放问题

| # | 问题 | 处置 |
|---|---|---|
| 1 | `is_passed`/`grade_level` 判定规则依赖正方输出格式 | Bridge 校验 V006/V007 + 真实数据对账测试兜底 |
| 2 | academic 工具 schema 从 `student_profile` 对象改为 `student_hash` | 向后兼容映射（同时接受两种输入），文档发布迁移说明 |
| 3 | gdmu_agent 是外部包，内部改造依赖 gdmu_reverse PR | Step 1/2 纯包装零依赖；Step 3 的 transport 抽取无限期可后置 |
| 4 | 单用户 cookie 安全模型 | Step 3 前不扩大暴露面；写操作加确认令牌 + 审计 |
| 5 | State 表与 ADE 知识库两个 SQLite 的一致性 | 同一事务内更新 state/snapshot 两表；`context_hash` 校验防止脏状态 |
| 6 | 双口径对账可能长期存在小分歧 | `reconcile` 只读记录，不阻断；分歧收敛到 ADE 的路线图独立维护 |

---

## 附录：文件清单速查

| 动作 | 文件 |
|---|---|
| 新增（Step 1） | `academic_copilot/{__init__,paths,kernel,application}.py`、`kernel/bridge/{sources,zhengfang,validate}.py`、`kernel/state/{models,repository}.py`、`kernel/mcp/academic_tools.py`、`kernel/tests/{test_bridge,test_state,test_e2e_bridge_decision}.py`、`kernel_server.py` |
| 新增（Step 2） | `kernel/state/service.py`、`kernel/context/{loader,session_store}.py`、`kernel/workflow/{models,engine,flows}.py`、`kernel/intelligence/{router,answer,llm_router}.py`、`kernel/audit/reconcile.py`、`kernel/mcp/tool_response.py`、`kernel/tests/{test_workflow,test_context,test_mcp_academic,test_reconcile}.py` |
| 新增（Step 3） | `kernel/adapter/{registry,auth,transport}.py`、`kernel/rest/app.py`、`kernel/memory/store.py`、`kernel/tests/{test_registry,test_rest,test_auth}.py` |
| 修改（仓库内） | `pyproject.toml`（Step 1/2）；`kernel_server.py`（Step 2 默认开启 + ToolResponse + 事件订阅）；ACF 四个测试文件去 capability/analyzer 引用（Step 3） |
| 修改（gdmu_reverse PR） | `tools/*`、`session.py`、`orchestrator.py`、`mcp/server.py`（Step 3，可后置） |
| 删除 | `packages/capability/`、`packages/analyzer/`、`ade/decision/models.py` 遗留类（Step 3，先改测试、先验证零调用方） |
| 保留（永不删） | ADE 全量引擎、19 工具表面、`ToolProtocol`/`ToolResponse` 契约、`server.py`（遗留入口）、`examples/`、`validation/`、`browser_login.py`、`ade doctor` |
| 废弃（文档/PR 级） | `gdmu_agent/mcp/server.py`、gdmu `rules/risk.py` 权威口径地位、`capability`/`analyzer` mock 层、`_AUTO_SEMESTERS`/域名字面量、`_KEYWORD_ROUTING`（Step 3 后） |

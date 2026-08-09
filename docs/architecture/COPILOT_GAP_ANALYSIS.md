# Copilot Gap Analysis：GDMU-Academic-Runtime → Academic Copilot Runtime

## 0. 核心问题回答

**“当前 GDMU-Academic-Runtime 距离真正的 Academic Copilot Runtime 还有多远？”**

结论：**决策引擎距离产品级约 30%，Runtime 距离产品级约 15%。**

具体说：

- ADE 的**确定性决策能力**（毕业判定/审计/风险/模拟/规划/回放）已经具备产品级引擎的骨架——确定性、证据链、内容哈希、快照 diff 都在；缺的是持久化与对外服务。
- 但**“Runtime”缺得更多**：没有统一 Academic State、没有学生数据持久化、没有工作流引擎、没有记忆、没有通知、没有多用户安全模型、没有学校适配接线。
- 最关键的断点是：**真实教务数据与决策引擎之间没有转换层**（capability 是 mock），以及 **ADE 决策工具没有任何服务器暴露**。这两点补齐前，当前系统只能算“两个能跑的 demo（MCP 数据桥 + ADE 示例）”，不算 Runtime。

---

## 1. 当前系统能力地图

```mermaid
flowchart TB
    subgraph Now["当前真实可运行"]
        D1[19 个 MCP 数据/分析工具]
        D2[登录与会话 cookie 管理]
        D3[GPA/冲突/预警/画像/审核/规划/模拟 分析]
        D4[选课提交与抢课调度]
        D5[关键词路由 + LLM 工具选择 CLI]
    end
    subgraph Now2["仓库内函数级可运行（非服务）"]
        E1[ADE 决策引擎]
        E2[知识编译与 SQLite]
        E3[课程本体匹配]
        E4[模拟与补救计划]
        E5[回放与 diff]
    end
    subgraph Now3["仅定义/文档"]
        F1[SchoolProvider 接口]
        F2[统一 ToolResponse 契约]
        F3[ApiRequest/ApiResponse 契约]
        F4[插件 SDK/通知契约]
        F5[事件总线]
    end
```

## 2. Academic Copilot 应具备的能力地图

```mermaid
flowchart TB
    subgraph Target["Academic Copilot Runtime"]
        A[统一 Academic State<br/>持久化 + 增量刷新 + 版本化]
        B[数据获取层<br/>University Adapter（多校）]
        C[决策层<br/>Graduation / Risk / Planning / What-if]
        D[意图与对话层<br/>NLU + 证据化回答 + Memory]
        E[Workflow Engine<br/>多步编排 + 重试/恢复]
        F[Notification<br/>事件驱动主动触达]
        G[对外面<br/>MCP + REST + SDK]
        H[安全与治理<br/>用户身份/授权/审计/加密]
        I[可观测性<br/>trace/metrics/健康检查]
    end
    B --> A
    A --> C
    C --> D
    D --> E
    E --> F
    C --> E
    D --> G
    G --> H
    G --> I
```

## 3. 当前已有能力（可直接复用）

| 能力 | 状态 | 位置 |
|---|---|---|
| 确定性毕业判定 + 五层证据链 | ✅ 已实现 | `ade/decision`、`ade/audit` |
| 规则编译与求值（CEL 子集） | ✅ 已实现 | `ade/rule`、`validation/cel_engine.py` |
| 课程本体匹配（别名/等价/替代/依赖） | ✅ 已实现 | `ade/matcher`、`knowledge/ontology` |
| 学业进度与时间线 | ✅ 已实现 | `ade/student` |
| 风险评级（5 条固定规则，确定性） | ✅ 已实现 | `ade/risk` |
| What-if 模拟 | ✅ 已实现 | `ade/simulation` |
| 补救计划（约束组合搜索） | ✅ 已实现 | `ade/planner` |
| 快照回放与 diff | ✅ 已实现（缺存储） | `ade/audit/replay.py` |
| 培养方案编译（PDF→JSON→SQLite） | ✅ 已实现 | `ade/compiler`、`knowledge` |
| 知识质量门禁（KQA/Promotion） | ✅ 已实现 | `ade/knowledge/identity.py`、`quality/qa.py` |
| 教务数据抓取（19 工具） | ✅ 已实现（GDMU 专用） | `gdmu_agent/tools` |
| 会话/cookie/登录 | ✅ 已实现（单用户） | `gdmu_agent/session`、`browser_login.py` |
| 定时调度 + 通知（终端/日志） | ✅ 已实现（雏形） | `gdmu_agent/infra` |
| 度量采集（JSONL） | ✅ 已实现（雏形） | `gdmu_agent/metrics.py` |
| 契约层（API/Session/MCP 决策工具定义） | ✅ 已实现（未接线） | `ade/api`、`ade/adapters/mcp` |
| 插件契约（Notification/Rule/Planner/Matcher） | ✅ 已实现（未接线） | `plugins/` |

## 4. 当前缺失能力（按严重度）

| # | 缺失能力 | 说明 |
|---|---|---|
| 1 | **数据→决策转换层** | 真实教务数据无法进入 ADE（capability 为 mock） |
| 2 | **ADE 对外服务** | `academic.*` 工具无服务器；REST 无实现 |
| 3 | **统一 Academic State + 持久化** | 快照/上下文全部内存态 |
| 4 | **工作流引擎** | 无多步编排、重试、中断恢复 |
| 5 | **Memory** | 无任何历史/对话/偏好记忆 |
| 6 | **通知通道** | 仅终端/日志，无推送/Webhook |
| 7 | **多用户与安全模型** | 单 cookie、无身份/授权/审计服务 |
| 8 | **University Adapter 接线** | 接口存在但零调用方；工具层硬编码 |
| 9 | **数据一致性治理** | 两套毕业/风险口径无对账；无新鲜度版本管理 |
| 10 | **可观测性** | 无 trace/span、无运行时健康探针 |
| 11 | **统一错误契约** | 工具层无错误码/重试标记（契约已定义未用） |

## 5. 架构债务

1. **双核不连**：`gdmu_agent`（数据）与 `ade`（决策）零集成，是最大的结构性债务。
2. **双 MCP 服务器**：`server.py` 与 `gdmu_agent/mcp/server.py` 重复实现。
3. **双模型体系**：`CourseRecord`（ADE）、ACF `CourseRecord`/`Transcript`（domain）、正方原始字段——三套并存。
4. **双毕业口径**：`rules/risk.py`（gdmu_agent）与 ADE audit/risk——可能给出不同结论。
5. **硬编码学校知识**：域名、学期编码、`_AUTO_SEMESTERS`、`_SEMESTER_LABELS`、`training_programs` 路径、遗留脚本路径。
6. **mock 层未清理**：`capability`/`analyzer` 的占位实现会被误认为“已实现”（`GetTranscriptImpl` 返回硬编码成绩单）。
7. **契约文档超前**：ADR 声称的 MCP/REST/SDK 面与运行实现不一致。
8. **单机单会话**：全局 cookie、内存注册表、内存事件总线，无法多租户/水平扩展。
9. **写操作无服务端治理**：选课/抢课的闸门在工具内部，日志为本地文件，无集中审计。

## 6. 最重要的 10 个升级点

| 优先级 | 升级点 | 说明 |
|---|---|---|
| 1 | 数据桥（gdmu_agent → ADE 标准模型） | 让决策引擎吃到真实数据 |
| 2 | ADE MCP/REST 服务化 | `MCPToolset` + `api` 契约接上真实服务器 |
| 3 | Snapshot/State 持久化 | SQLite 扩展存学生快照，支撑回放与连续会话 |
| 4 | 统一 Academic State API | 面向 Agent 的单一状态读取面 |
| 5 | Workflow Engine（轻量） | 拉取→校验→决策→规划→通知的可编排流程 |
| 6 | 毕业/风险口径收敛 | 二套评分合并到 ADE，gdmu_agent 只产出标准化数据 |
| 7 | 安全加固 | cookie 加密、用户会话隔离、写操作审计服务 |
| 8 | SchoolProvider 接线 + 传输层抽取 | 为多校铺路，先消除域名字面量 |
| 9 | Notification 扩展 | 在 Scheduler/事件总线上加 Webhook/App 通道 |
| 10 | 可观测性 | 请求 id、结构化日志、trace、健康探针 |

## 7. 推荐优先级

```mermaid
flowchart LR
    U1[1. 数据桥] --> U2[2. ADE 服务化]
    U2 --> U3[3. State 持久化]
    U3 --> U4[4. 统一 State API]
    U4 --> U5[5. Workflow + 通知]
    U5 --> U6[6. 口径收敛]
    U6 --> U7[7. 安全]
    U7 --> U8[8. 学校解耦]
```

理由：1→2 打通“能用”；3→4 打通“连续可用”；5→6 打通“主动与可信”；7→8 打通“产品化与多校”。

## 8. 不建议现在做的事情

- **不重写 ADE 决策引擎**：它是全项目最接近产品级的资产，重写 = 丢掉确定性/证据链/回放。
- **不急于上向量库/语义记忆**：当前连基础状态持久化都没有，先做快照历史，再做语义记忆。
- **不拆微服务**：单机单用户阶段，模块化单体（进程内分层）+ 独立服务边界即可；拆服务只会放大双核断裂问题。
- **不为 19 个工具逐一建 Adapter 接口**：先抽传输层（一个 `ZhengFangTransport`），工具接口保持 `ToolProtocol` 不变。
- **不把选课/抢课做成 LLM 可自由调用的工具**：写操作应先收敛为受控服务（人工确认 + 服务端鉴权 + 审计），否则任何 Copilot 壳都会放大风险。
- **不照抄 ADR 文档做规划**：部分 ADR（如 ADR-0031 声称的 MCP 表面）与实现不符，以源码为准。

## 9. 最终推荐架构

```mermaid
flowchart TB
    subgraph Clients["客户端"]
        LLM["LLM / MCP 客户端"]
        APP["App / Web"]
    end

    subgraph Exposure["对外面"]
        MCP["Academic MCP Server<br/>(数据工具 + academic.* 决策工具)"]
        REST["REST API (FastAPI)<br/>基于 api.contracts"]
    end

    subgraph Runtime["Academic Copilot Runtime"]
        ORCH["Orchestration / Workflow Engine<br/>重试/恢复/事件"]
        STATE["Academic State Service<br/>快照仓库 + 会话存储 + Memory"]
        COP["Copilot 层<br/>意图 + 证据化回答"]
        ENG["ADE 引擎<br/>decision/audit/risk/sim/planner"]
        KB["Knowledge<br/>SQLite + Ontology"]
        NOTIF["Notification Service"]
    end

    subgraph DataLayer["数据获取层"]
        BRIDGE["Data Bridge<br/>原始 JSON → 标准模型 + 校验"]
        ADP["University Adapter<br/>SchoolProvider + Transport + Auth"]
        GDMU["GDMUProvider / ZhengFang"]
        SZU["SZUProvider（未来）"]
    end

    LLM --> MCP
    APP --> REST
    MCP --> ORCH
    REST --> ORCH
    ORCH --> COP
    ORCH --> STATE
    ORCH --> NOTIF
    COP --> ENG
    ENG --> KB
    ORCH --> BRIDGE
    BRIDGE --> ADP
    ADP --> GDMU
    ADP --> SZU
    STATE --> ENG
```

架构要点：

1. **单一编排入口**：MCP 与 REST 都走 Workflow/Orchestration，不再“工具级原子调用”与“决策调用”并存。
2. **State 作为枢纽**：数据桥更新 State，决策引擎读 State，回放 diff 历史 State。
3. **Adapter 在数据层**：学校差异收敛在 `University Adapter`，Core（ADE + State + Copilot）完全学校无关。
4. **写操作隔离**：选课/抢课作为受控工作流（人工确认 + 审计）存在，不直接暴露给 LLM。
5. **渐进实施**：Phase 0 数据桥 + ADE 服务化即可形成“最小 Copilot Runtime”；其余按 Phase 1–3 递增。

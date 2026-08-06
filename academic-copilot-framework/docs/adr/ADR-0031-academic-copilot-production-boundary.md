# ADR-0031: Academic Copilot Production Boundary

- **Status**: Accepted
- **Date**: 2026-08-06
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0026 (Deterministic Runtime), ADR-0028 (What-if Simulation), ADR-0029 (Academic Recovery Planner), ADR-0030 (Academic Copilot Interface)

---

## Context

Copilot 查询层（5.5）已就绪，但调用链太底层：外部系统直接碰到 `CopilotService -> ContextBuilder -> 各种 Engine`。生产环境需要：

1. 给 MCP / REST / App 一个唯一业务入口（Application Layer）。
2. 会话模型解决「用户打开系统 -> 当前状态是什么？」。
3. 统一的 API 契约（Request / Response），不绑定具体框架。
4. MCP 适配器只允许调用 Application，杜绝 `MCP -> DecisionEngine` 的架构污染。

## Decision

### 1. 包结构

```
packages/ade/application/
├── academic_service.py   # AcademicCopilotApplication（唯一业务入口）
├── session.py            # StudentSession（frozen，纯哈希，无 PII）
└── facade.py             # AcademicCopilotFacade（会话化编排）

packages/ade/api/
├── schemas.py            # ApiRequest / ApiResponse（接口模型，无 FastAPI）
└── contracts.py          # 契约转换（request<->query, response<->copilot）

packages/ade/adapters/mcp/
├── schemas.py            # 5 个工具规格
└── tools.py              # MCPToolset（只调用 AcademicCopilotApplication）
```

### 2. Application Layer（唯一业务入口）

`AcademicCopilotApplication`：

- `get_student_status(profile) -> CopilotResponse`
- `explain_risk(profile) -> CopilotResponse`
- `simulate(profile, scenario) -> SimulationResult`
- `generate_plan(profile, goal) -> PlannerResult`

要求：不包含业务逻辑、只负责编排、不允许访问 Repository、不允许计算学分。所有判定继续来自 DecisionResult / AuditSnapshot / RiskAssessment / SimulationResult / RecoveryPlan。

### 3. Student Session

```
Student Login -> Create Session -> Build CopilotContext -> Query
```

`StudentSession`：`student_hash` + `snapshot_hash` + `created_from` + `context_hash`，frozen、确定性 `session_hash`、无 PII。`AcademicCopilotFacade.answer_session` 校验会话与学生状态一致（student/context mismatch 即报错）。

### 4. API 契约（不实现 FastAPI）

```json
Request:  { "student_hash": "", "query": "毕业审核" }
Response: { "status": "", "summary": "", "facts": [], "evidence": [], "actions": [], "hash": "" }
```

`api/schemas.py` 用 frozen dataclass 定义模型；`api/contracts.py` 负责与 Copilot 域互转。未来 MCP Server / REST API / Mobile App 全部复用同一套契约。

### 5. MCP 适配器

暴露工具：`academic.get_status`、`academic.check_risk`、`academic.what_if`、`academic.plan_recovery`、`academic.explain_decision`。

**MCP 层只能调用 `AcademicCopilotApplication`。** 源码边界测试强制 `tools.py` 不含 `run_decision` / `run_audit` / `sqlite3` / `RuleCompiler`。

### 6. 冻结原则

| 原则 | 含义 |
|------|------|
| 1. Application Layer 是唯一业务入口 | MCP/API/UI 一律走 Application |
| 2. Adapter 不包含领域逻辑 | 只做协议翻译 |
| 3. MCP/API/UI 永远不能直接调用 Engine | 源码边界检查 + 测试锁定 |
| 4. 所有回答必须来源于四大产物 | DecisionResult / AuditSnapshot / RiskAssessment / SimulationResult / RecoveryPlan |

### 7. E2E Benchmark

`validation/benchmarks/product_v1/`：10 个端到端案例覆盖 Query→Intent→Copilot→Decision→Audit→Response、What-if→Simulation、RiskEngine→Evidence→Explain、Session 流、API 契约流；`run.py` 输出 `manifest.json` / `metrics.json` / `report.md` / `hashes.txt`。

## Consequences

### 正面

- 唯一入口：未来 MCP / REST / App 全部指向 Application Layer。
- 架构污染可检测：源码边界测试 + 工具级 spy 测试。
- 会话确定性：同一学生状态生成的 session_hash / context_hash 恒定。
- 契约统一：六个响应字段不随接入方变化。

### 负面

- Application 每次调用都会重建 CopilotContext（含一次决策+审计），未做缓存；高频场景需要显式复用 session 的 context。
- MCP 工具当前直接接收 StudentProfile 对象；真实 MCP JSON 入参需要序列化层补齐（后续阶段）。
- 契约的 `status` 取自 `decision.status`，对 What-if/Plan 类调用需要调用方自行解释。

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| MCP/API 直接调用 Engine | 架构污染，无法审计 |
| Application 直接查 Repository | 违反「唯一入口 + 边界」 |
| 用 FastAPI/pydantic 定义契约 | 绑定框架，违背「接口模型先行」 |
| Session 存原始学号 | 违反 no PII |

## References

- [ADR-0026: Deterministic Runtime](./ADR-0026-deterministic-runtime.md)
- [ADR-0028: What-if Simulation](./ADR-0028-what-if-simulation.md)
- [ADR-0029: Academic Recovery Planner](./ADR-0029-academic-recovery-planner.md)
- [ADR-0030: Academic Copilot Interface](./ADR-0030-academic-copilot-interface.md)
- Benchmark: `validation/benchmarks/product_v1/`

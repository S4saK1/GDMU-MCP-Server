# COPILOT_KERNEL_V0.1.1 — Academic Copilot Kernel 产品化版本

> Commit 7：v0.1.0 → v0.1.1。不重构架构；全部能力经已有 CopilotResponse / MCP 体系扩展。

---

## 1. 当前架构图

```mermaid
flowchart TB
    subgraph Hosts["宿主"]
        CLI["scripts/academic_copilot.py<br/>scripts/copilot_check.py"]
        MCPC["MCP 客户端 (LLM)"]
    end
    subgraph Exposure["对外面"]
        S["kernel_server.py — 统一 MCP Server（24 tools）"]
    end
    subgraph Kernel["Academic Copilot Kernel (academic_copilot/)"]
        APP["CopilotKernel<br/>get_status / check_risk / plan_recovery<br/>get_profile / explain_decision"]
        SNAP["snapshot.py — StudentSnapshot（画像快照）"]
        ST["state.py — StateRepository<br/>profile_json + response_json 双缓存"]
        BR["bridge.py — 数据桥（真实正方兼容）"]
        VAL["validation.py — 质量闸门"]
    end
    subgraph ADE["ADE 决策引擎（零修改）"]
        ENG["context_for → answer<br/>decision/audit/risk/progress"]
        KB["KnowledgeRepository（6 专业 ade.sqlite）"]
    end
    CLI --> APP
    MCPC --> S
    S --> APP
    APP --> SNAP
    APP --> ST
    APP --> BR
    APP --> VAL
    APP --> ENG
    ENG --> KB
```

## 2. MCP Tools（19 数据 + 5 academic = 24）

| 工具 | 版本 | 说明 |
|---|---|---|
| academic.get_status | v0.1.0 | 毕业状态 + 证据链 |
| academic.check_risk | v0.1.0 | 风险等级 + 评分 + 证据 |
| academic.plan_recovery | v0.1.0 | 补救行动（ADE planner） |
| **academic.get_profile** | **v0.1.1 新增** | 画像快照：snapshot + student + academic_status |
| **academic.explain_decision** | **v0.1.1 新增** | 毕业解释：原因 + 缺失项 + 建议行动（重组 ADE 输出） |

## 3. 数据流

```
MCP/CLI → CopilotKernel
  ├─ get_status     → [response 缓存] → bridge 抓取 → context_for → answer → 存 state
  ├─ get_profile    → get_status(缓存) + context_for → StudentSnapshot.from_context
  ├─ explain_decision → get_status(缓存) + plan_recovery(ADE) → 重组
  └─ check_risk     → profile 缓存 → ADE RISK_EXPLANATION
```

## 4. Cache 策略（v0.1.1）

| 层 | 键 | 命中行为 | 失效 |
|---|---|---|---|
| response 缓存 | student_hash | `get_status` 直接返回 `response_json`（跳过抓取 **和** ADE） | `refresh=True` |
| profile 缓存 | student_hash | `_resolve_profile` 反序列化，零网络 | `refresh=True` |
| ADE 上下文 | — | 每次调用在内存重建（~18ms，确定性） | — |

验证：`test_response_cache_hit` —— 第二次 `get_status` 不调用 CjDataSource/GrxxDataSource，hash 一致。

## 5. 下一阶段规划

| 项 | 说明 |
|---|---|
| 模块级规则 | 按专业把 module_groups 编译为 CEL 规则（必修90/选修34 粒度判定） |
| Snapshot 历史 | 按 snapshot_hash 落库，支撑趋势/回放 |
| 事件驱动失效 | EventBus 订阅成绩更新 → 主动 invalidate |
| 多用户 | cookie 隔离 + 用户身份模型 |
| 通知 | 风险等级变化主动触达 |

## 6. 验收标准

| 项 | 状态 |
|---|---|
| 新增 10+ 测试 | ✅ 12 个（snapshot 4 / cache 1 / profile 1 / explain 3 / mcp 2 / cli 1） |
| `pytest academic_copilot/tests` | ✅ 61 passed |
| `pytest tests`（根套件） | ✅ 37 passed |
| tools/list 数量 | ✅ 24（19 数据 + 5 academic） |
| server.py / gdmu_mcp/ / ADE 核心 | ✅ 零修改 |

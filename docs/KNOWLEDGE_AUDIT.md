# KNOWLEDGE_AUDIT — Knowledge Audit & Accuracy Governance 设计

> Commit 18：在 Governance 链路（Commit 13-17：registry → release → version policy
> → gate → runtime enforcement）之上补齐 **审计观察层**——把 Gate 执行历史、
> Release 使用审计、Accuracy 质量登记 沉淀为**不可变、可复现**的事件日志。
> 目标：每一次治理决策都可追溯、可回放、可回归。
> 原则：**Gate / Accuracy / Release 是主体，Audit 是观察者**——
> 审计绝不反向影响任何治理流程；ADE engine 零修改。

---

## 1. 为什么需要 Audit

Commit 16/17 之后，知识版本可以注册、审核、发布、校验、加载，但治理过程
**不留痕**：

| 缺口 | 现状（Commit 17） | Commit 18 |
|---|---|---|
| Gate 执行历史 | enforce 返回 GateResult，**不落任何历史** | 每次执行落 GATE_CHECK（含 gate_hash / failed_checks） |
| Release 使用审计 | 发布有记录，但**无事件流** | 每次发布落 RELEASE_PUBLISH（含发布人 / release_hash） |
| Accuracy 质量登记 | evaluate 返回即时报告，**历史数字不沉淀** | 每次评估落 ACCURACY_EVALUATION（accuracy / case_count） |

三个问题由此产生：闸门为什么在某天拒绝过？发布后质量如何演进？准确率数字
变化能否追溯？Audit Layer 把这三个问题变成一次只读查询。

## 2. Governance Flow

```
 Before (Commit 17)              After (Commit 18)
 ┌──────────────┐                ┌──────────────┐
 │ release      │                │ release      │
 │   ↓          │                │   ↓          │
 │ gate         │                │ gate  ──→ audit (GATE_CHECK)
 │   ↓          │                │   ↓          │
 │ runtime      │                │ audit        │
 │              │                │   ↓          │
 │ accuracy     │                │ runtime      │
 └──────────────┘                │   ↓          │
                                 │ accuracy ──→ audit (ACCURACY_EVALUATION)
                                 └──────────────┘
```

每次治理决策都追加一条事件；事件只增不改（append-only），历史永不丢失。

## 3. Event Model

`academic_copilot/knowledge_audit/model.py`：

```python
class AuditEventType(str, Enum):
    GATE_CHECK           = "GATE_CHECK"            # 闸门执行（success=是否通过）
    KNOWLEDGE_LOAD       = "KNOWLEDGE_LOAD"        # 知识加载（保留类型，供加载路径接入）
    ACCURACY_EVALUATION  = "ACCURACY_EVALUATION"   # 准确率评估（质量登记）
    RELEASE_PUBLISH      = "RELEASE_PUBLISH"       # 知识发布（使用审计）
```

`AuditEvent` 字段：`event_id / event_type / major / version / release_id /
gate_hash / success / details / created_at`。

**event_id 是确定性内容指纹**（与 GateResult.gate_hash、release_id 同风格）：

```python
event_id = SHA256(event_type, major, version, release_id, gate_hash, success)[:16]
```

- `created_at` **不参与**哈希：同一事件任意时刻重建 → 同一标识，可跨环境
  复现、可作回归基线；
- 六元组任一字段变化 → 新 event_id（内容指纹变化）；
- `success` 归一化为 bool：`"true" / "false" / 1 / 0` 均正确归一，
  参与哈希与序列化的口径一致。

## 4. Immutable Log（不可变日志）

`academic_copilot/knowledge_audit/repository.py`（SQLite `knowledge_audit.sqlite`）：

- `add()` 恒 INSERT——同一事件多次发生 → 相同 event_id 的**多条记录**
  （指纹相同，发生次数各自保留；`get()` 返回最近一条）；
- **禁止 update / delete**：仓库不提供任何改写方法（审计历史不可改写）；
- 查询：`get / list（可选过滤）/ list_by_release / list_by_type / stats`；
- 排序：`created_at ASC`（日志按发生顺序回放），同刻按插入序稳定；
- `stats()`：`{total_events, by_type, by_success, by_major}`。

| 场景 | 行为 |
|---|---|
| 同一次闸门重复执行 | 两条记录，event_id 相同（指纹验证） |
| 审计 DB 故障 | 事件丢弃，**治理流程不受影响**（观察者吞异常） |
| 查询历史 | 只读，永不触发写入 |

## 5. 生命周期接入

`academic_copilot/knowledge_audit/service.py` — `KnowledgeAuditService`：

| 方法 | 事件 | 接入点 |
|---|---|---|
| `record_gate_result(result)` | GATE_CHECK，success=result.ok，details 含 release_status / failed_checks | `KnowledgeGateEnforcer.enforce()`（Commit 17 强制边界，成功/失败都落账） |
| `record_release_event(release)` | RELEASE_PUBLISH，details 含 released_by / release_hash / artifact_ids | `KnowledgeReleaseService.publish_release()`（发布成功即落账） |
| `record_accuracy_report(report, release_id)` | ACCURACY_EVALUATION，details 含 accuracy / total_cases / release_ids | `AccuracyService.evaluate()`（注入 audit_repository 时自动登记） |
| `get_history(...)` | 只读回放 | Kernel / MCP / CLI |

三个集成点都遵循同一原则：**主体是 source of truth，审计是 observer**——
审计写入包在 try/except 中，任何审计失败都不影响闸门通过/拒绝、发布流程、
评估结果。

```
 发布流程（Commit 14-17）              加载流程（Commit 17-18）
 ┌──────────────────────┐              ┌──────────────────────────┐
 │ registry APPROVED    │              │ CopilotKernel.build()    │
 │   ↓                  │              │  ├─ enforce()            │
 │ publish → RELEASED   │──→ audit     │  │   └─ GATE_CHECK 落账  │
 │   （RELEASE_PUBLISH）│              │  └─ PASS → 加载知识库      │
 │   ↓                  │              │       ↓                  │
 │ supersede / rollback │              │  runtime enforce         │
 └──────────────────────┘              │       └─ GATE_CHECK 落账  │
                                        │  get_accuracy_report     │
                                        │       └─ ACCURACY_EVALUATION 落账
                                        └──────────────────────────┘
```

## 6. 查询接口

**Kernel**（`CopilotKernel.get_knowledge_audit`，只读）：

```python
kernel.get_knowledge_audit(release_id="", major="", version="")
# → {"release_id": "", "events": [{event_id, event_type, major, version,
#     release_id, gate_hash, success, details, created_at}, ...]}
```

**MCP**（`academic.get_knowledge_audit`，无需 student_hash）：

```
输入: {major: "", version: "", release_id: ""}   # 均可选，可叠加过滤
输出: {"ok": true, "data": {"release_id": "", "events": [...]}}
```

**CLI**（`scripts/knowledge_audit.py`）：

```bash
python scripts/knowledge_audit.py list                          # 全部事件（可选过滤）
python scripts/knowledge_audit.py history 英语(050201) 2023     # 指定专业审计历史
python scripts/knowledge_audit.py stats                         # 审计统计
```

## 7. 存储与零影响

- 新 SQLite：`academic_copilot/data/knowledge_audit.sqlite`（首次使用自动创建，
  与 registry / release 库并列）；
- Audit Layer 不修改 registry / release / golden_cases / state / ADE 任何数据；
- 不参与毕业判定，不触碰 ADE engine（`server.py / gdmu_mcp / packages/ade`
  零修改）；
- 测试隔离：Kernel 提供 `audit_db` 参数，测试一律使用 tmp_path 审计库，
  不写仓库内 data 文件。

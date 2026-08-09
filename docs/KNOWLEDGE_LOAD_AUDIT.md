# KNOWLEDGE_LOAD_AUDIT — Knowledge Load Audit Boundary

> Commit 21：在 Commit 18/19/20 的 immutable knowledge audit 基础上，补齐
> **Runtime 知识加载阶段**的不可变审计——知识加载成功即落账，失败不记录，
> 审计永远是观察者。
> 原则：**不修改 packages/ade / server.py / gdmu_mcp；不新增 bypass；
> 不记录敏感信息；event_id 保持确定性。**

---

## 1. 动机

Commit 18 覆盖 Gate 执行、Commit 19 覆盖 Compile 边界、Commit 20 覆盖
Registry Artifact / Release 生命周期。但「编译产物最终进入运行时」这一
**加载动作**本身没有审计留痕：

| 缺口 | 现状（Commit 18/19/20） | 补齐后（Commit 21） |
|---|---|---|
| 加载无记录 | GATE_CHECK / COMPILE_GATE 只覆盖「校验与写入」 | KNOWLEDGE_LOAD 记录「加载成功」 |
| 无法回答「哪版知识在运行」 | release 状态可查，但运行态无关联 | KNOWLEDGE_LOAD 携带 release_id / projection_hash |
| 未治理加载不可见 | gate 关闭路径（测试专用）零留痕 | 如实记录（release_id 为空 = 未治理加载） |

## 2. 唯一加载边界（load flow）

```
CopilotKernel.build()（kernel.py）
  audit_repo / audit_service（观察者装配）
  ↓
_enforce_build_gate()                    → GATE_CHECK（major/version/release_id 在 gate_status）
  ↓
if not db.exists():
    compile_knowledge(...)               → COMPILE_GATE + build_projection（gate 开）
    build_projection(...)                →（gate 关，单元测试专用路径）
  ↓
knowledge_repo = KnowledgeRepository(str(db))   ← ★ 唯一 KNOWLEDGE_LOAD boundary
  ↓（加载成功后）
_record_knowledge_load_audit(...)        → KNOWLEDGE_LOAD（观察者，吞异常）
  ↓
OntologyRepository / Application 装配
```

- **边界**：`KnowledgeRepository(str(db))` 构造点——编译产物（写）进入运行时
  （读）的唯一入口，每次 build 都执行（db 新建或已存在）。
- **失败不记录**：compile / build_projection / gate 抛错时永不抵达该点，
  天然满足「失败不记录」；加载成功与否由是否到达边界决定，无新增判定。

## 3. 事件契约

`KnowledgeAuditService.record_knowledge_load(major, version, release_id, artifact_db, projection_hash)`

| 字段 | 说明 |
|---|---|
| event_type | `KNOWLEDGE_LOAD`（Commit 18 保留类型，本 Commit 启用） |
| major / version | 闸门上下文；gate 关闭时从培养方案解析 |
| release_id | 生效发布的完整 ID；未治理加载 = 空字符串 |
| success | 恒 `True`（只在加载成功后调用） |
| details.artifact_db | 加载的 ADE sqlite 路径 |
| details.projection_hash | ADE L3 确定性投影哈希（`knowledge.hash.projection_hash`，忽略 `_projection_meta` 时间戳，同输入同哈希） |

**禁止**：student / token / password / 原始知识内容 / traceback——details
只承载路径与内容指纹。

## 4. 审计保证

- **observer-only**：`_record_knowledge_load_audit` 全程 try/except——审计写入
  失败（含 projection_hash 计算异常）被吞掉，绝不反向影响知识加载；
- **append-only**：复用 `AuditRepository.add()` 恒 INSERT，无 update/delete；
- **event_id deterministic**：沿用 SHA256(六元组)[:16]，created_at 不参与；
  同一次加载多次发生 → 同 event_id 的多条记录（内容指纹 + 行序区分）；
- **无自动加载 / 无 bypass**：不触发任何状态流转、无降级、无重试。

## 5. 视图

- Kernel：`get_knowledge_audit()` 自然返回 KNOWLEDGE_LOAD（无 kernel 查询层改动）；
- MCP：`academic.get_knowledge_audit` 零改动（无新增工具、schema 不变）；
- CLI：`scripts/knowledge_audit.py list --type KNOWLEDGE_LOAD` 可直接过滤。

## 6. 测试

`tests/test_knowledge_load_audit.py`（41 个）覆盖：model 确定性哈希 / service
record / kernel 加载集成（含 gate 开关两路径、已存在 db 重载）/ 审计失败隔离
（monkeypatch add 与 projection_hash 抛异常）/ 无敏感数据 / 事件顺序
（GATE_CHECK → COMPILE_GATE → KNOWLEDGE_LOAD → ACCURACY_EVALUATION）/
回归（append-only / kernel 视图 / CLI / MCP 只读）。

既有 `tests/test_knowledge_audit.py` 的 7 处 kernel 构建计数断言随新事件扩展。

# KNOWLEDGE_PROVENANCE — Knowledge Provenance Query & Audit Intelligence

> Commit 22：在 Commit 18-21 的 Audit Event Stream 之上，新增**只读聚合层**——
> 把 Gate / Compile / Load / Accuracy / Release / Artifact 六类既有数据
> 关联成一次快照式的 Knowledge Provenance Graph，回答
> **「这份知识从哪来、经过什么闸门、如何加载、质量如何」**。
> 原则：**只读聚合，零写入**；不新增状态机；不新增 bypass；
> AuditRepository 保持 append-only；provenance_hash 确定性（时间无关）；
> 不触碰 server.py / gdmu_mcp/ / packages/ade/。

---

## 1. 动机

前序 Commit 已经把治理链路每一步都沉淀了数据，但**没有一条只读查询能把
它们串成一条完整的知识溯源链**：

| 缺口 | 现状（Commit 18-21） | 补齐后（Commit 22） |
|---|---|---|
| 溯源靠人工拼 | release / audit / registry 各查各的 | `get_provenance(major, version)` 一次聚合六段 |
| 「哪版知识在运行」无指纹 | KNOWLEDGE_LOAD 有 projection_hash，但无汇总 | load 段 + provenance_hash 唯一标识一次发布的全链路 |
| 质量数字无关联 | ACCURACY_EVALUATION 独立落账 | accuracy 段与 release 绑定，进哈希 |
| 无法复现/对账 | 各哈希口径分散 | provenance_hash 汇总五元组，时间无关 |

## 2. Current Provenance Graph（Step 1 只读分析结论）

既有数据的关联关系（全部为 Commit 18-21 已存在的数据，本 Commit 只读聚合）：

```
 plan JSON（fixtures/program/*.json）
    │  compile（Compile Gate → build_projection）      COMPILE_GATE 事件
    ▼
 registry artifacts（PLAN/SEMANTIC/SEED/COVERAGE/ACCURACY）   ARTIFACT_STATUS 事件
    │  validate_release（必需资产 APPROVED）           [release_service.validate_release]
    ▼
 release（确定性 release_id = release_hash[:16]）      RELEASE_PUBLISH / SUPERSEDE / ROLLBACK 事件
    │  gate（五项检查 → 确定性 gate_hash）             GATE_CHECK 事件
    ▼
 kernel build → KnowledgeRepository（加载）            KNOWLEDGE_LOAD 事件（artifact_db + projection_hash）
    │
    ▼
 golden_cases → AccuracyService.evaluate               ACCURACY_EVALUATION 事件（accuracy 质量数字）
```

关联键（join key）：

| 数据 | 模型 | 关联键 |
|---|---|---|
| release | `KnowledgeRelease` | `release_id`（`release_hash[:16]`，确定性） |
| artifacts | `KnowledgeArtifact` | `artifact_id` = SHA256(`major:version:type`)[:16]；release 通过 `artifact_ids` / `artifact_hashes` 关联 |
| gate | `GateResult` | `gate_hash` = SHA256(major, version, release_id, checks)；事件按 `release_id` 绑定 |
| compile | `CompileContext` / COMPILE_GATE 事件 | `release_id` + `gate_hash` |
| load | KNOWLEDGE_LOAD 事件 | `release_id` + `details.projection_hash` |
| accuracy | ACCURACY_EVALUATION 事件 | `release_id`（事件**不带** major/version） |

**Provenance Graph 聚合规则**（`KnowledgeProvenanceService.get_provenance`）：

- `release`：`release_id` 给定 → 精确读取；空 → 该 major:version 的 latest（status=RELEASED）；
- `artifacts`：release.artifact_ids → registry 快照（保持 release 的确定性排序）；
- `gate` / `compile` / `load`：绑定该 release_id 的审计事件中**最近一次**
  （按 major + version + release_id 过滤）；
- `accuracy`：绑定该 release_id 的 ACCURACY_EVALUATION 最近一次
  （事件不带 major/version → **单独按 release_id 聚合**；无发布 → 无 accuracy 段，
  不跨专业泄漏）；
- 发布不存在 → 空图（各段 None/[]，provenance_hash 仍确定性）。

## 3. 确定性哈希（Step 3）

```
provenance_hash = SHA256(
    release_id,          # 发布标识（空图 = 空字符串）
    artifact_ids,        # 发布内资产标识（排序去重，字段序无关）
    gate_hash,           # 最近 GATE_CHECK 事件的 gate_hash
    projection_hash,     # 最近 KNOWLEDGE_LOAD 事件的 details.projection_hash
    accuracy_summary,    # 最近 ACCURACY_EVALUATION 的质量数字
                         #   {total_cases, match_count, different_count,
                         #    pending_count, accuracy}（sort_keys 序列化）
)
```

- **不包含 datetime**：created_at / released_at / generated_at 一律不参与；
- 同图任意时刻重建 → 同哈希（可跨环境复现 / 回归验证，与 event_id /
  release_hash / gate_hash / source_hash 同风格）；
- accuracy_summary 只取 5 个质量数字字段（`created_at` / `release_ids` /
  `errors` 等不参与）；
- 返回 64 hex（与 release_hash 同长度）。

## 4. 只读保证

- **零写入**：`get_provenance` 只调用 audit / registry / release 三个仓库的
  读方法；不写审计事件、不登记资产、不发布/回滚、不审批；
- **不新增状态机**：状态完全复用 release 既有 RELEASED/SUPERSEDED/ROLLED_BACK
  与 registry 既有 DRAFT/REVIEWING/APPROVED/DEPRECATED；
- **不新增 bypass**：不 import enforcer/checker，无任何「绕过闸门」参数；
- **AuditRepository 保持 append-only**：本 Commit 只新增只读查询
  `list_by_major_version()`（复用 list 的参数化过滤，无 update/delete）；
- **不触碰**：server.py / gdmu_mcp/ / packages/ade/ 零改动。

## 5. 接口

| 层 | 接口 | 说明 |
|---|---|---|
| Service | `KnowledgeProvenanceService.get_provenance(major, version, release_id="")` | 返回 `KnowledgeProvenance`（含 `provenance_hash`） |
| Model | `compute_provenance_hash(...)` / `KnowledgeProvenance.to_dict()` | 确定性哈希 + 可序列化输出 |
| Repository | `AuditRepository.list_by_major_version(major, version)` | 按专业 + 版本过滤（日志顺序） |
| Kernel | `CopilotKernel.get_knowledge_provenance(major, version, release_id="")` | 只读视图，返回 dict |
| MCP | `academic.get_knowledge_provenance` | 需 major/version；只读，无需 student_hash |
| CLI | `scripts/knowledge_provenance.py get MAJOR VERSION [--release-id R] [--json]` | text / json 输出 |

CLI 示例：

```
python scripts/knowledge_provenance.py get 英语\(050201\) 2023
python scripts/knowledge_provenance.py get 英语\(050201\) 2023 --json
```

## 6. 测试

`tests/test_knowledge_provenance.py`（61 个，≥45）覆盖：A. model 确定性哈希
（字段序无关 / 时间无关 / 五元组敏感性）/ B. KnowledgeProvenance 模型
（冻结 / to_dict 契约 / JSON 往返）/ C. repository `list_by_major_version`
（过滤 / 日志顺序 / append-only 保留每次发生）/ D. service 聚合（latest 解析 /
显式 release_id / 六段填充 / 最近一次优先 / 跨发布与未治理事件隔离 / 空图 /
只读性：get_provenance 前后审计 stats 不变）/ E. kernel 只读视图（六段齐全 /
零写入 / 跨构建哈希稳定）/ F. MCP（spec / handler / 缺参错误契约）/
G. CLI（text / json / 缺参退出码 2）/ H. failure 与边界（空库 / 未知发布 /
历史发布可溯源 / 不 import enforcer/checker）。

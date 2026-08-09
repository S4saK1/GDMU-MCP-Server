# KNOWLEDGE_RELEASE — Knowledge Release Management 设计

> Commit 14：在 Knowledge Pipeline（Commit 12）+ Accuracy Evaluation（Commit 11）
> + Knowledge Governance Layer（Commit 13）之上增加**知识发布层**。
> 目标：把已人工批准的资产打包为**可回滚、可审计、有内容哈希**的知识发布，
> 并提供 `latest()` 当前生效版本 + accuracy 报告按发布绑定/过滤。
> 原则：**只登记与查询，不自动批准、不自动发布**——ADE engine 零修改。

---

## 1. 动机

Commit 13 让资产有了版本/状态/哈希，但缺少「发布」这一层：

| 缺口 | 现状（Commit 13） | 发布层（Commit 14） |
|---|---|---|
| 无发布概念 | 资产 APPROVED 即「可用」，无统一发布动作 | publish_release()：校验后一次性打包 |
| 无生效版本 | 无从判断「当前在跑哪个版本」 | latest()：status=RELEASED 中最新一条 |
| 无回滚 | 只能手动改状态 | rollback_release()：RELEASED → ROLLED_BACK，留审计轨迹 |
| 无发布内容指纹 | source_hash 只到单个资产 | release_hash：跨资产打包哈希（同内容同哈希） |
| accuracy 无发布关联 | 黄金样本与发布无关 | GoldenStudentCase.release_id + 按发布过滤报告 |

## 2. 架构

```
  Knowledge Pipeline (12)          Accuracy Evaluation (11)
   plan/seed/coverage/accuracy  ──►  knowledge_registry (13)  DRAFT
                                            │ 人工审批（update_status）
                                            ▼
                                        APPROVED
                                            │
  scripts/knowledge_release.py publish ──►  release_service.publish_release()
                                            │  validate_release()（必须 APPROVED，禁止自动发布）
                                            ▼
                                   knowledge_release.sqlite (14)
                                            │
  kernel.get_knowledge_release()  ──────────┘（只读视图）
  MCP academic.get_knowledge_release
```

## 3. 发布模型（release.py）

```python
@dataclass(frozen=True)
class KnowledgeRelease:
    release_id: str        # release_hash[:16]（同内容同发布人幂等）
    major: str             # 专业名，如 英语(050201)
    version: str           # 方案版本，如 2023
    artifact_ids: tuple    # 纳入发布的资产标识（确定性排序）
    artifact_hashes: dict  # {type: source_hash}（发布内容指纹）
    released_by: str       # 发布人（人工操作者，禁止自动发布）
    released_at: str       # 发布时间（UTC ISO；不参与哈希）
    status: ReleaseStatus  # RELEASED / ROLLED_BACK
    release_hash: str      # 内容确定性哈希（64 hex）
```

| ReleaseStatus | 含义 | 流转 |
|---|---|---|
| RELEASED | 已发布（当前生效，latest() 返回） | 发布时创建 |
| ROLLED_BACK | 已回滚（被撤销，保留审计轨迹） | RELEASED → ROLLED_BACK |

### 哈希（确定性）

- `release_hash = SHA256({major, version, artifact_ids, artifact_hashes, released_by})`
  ——**released_at 不参与**（同输入任意时刻重建 → 同哈希，与 case_hash /
  source_hash 同规则）；
- `release_id = release_hash[:16]`：
  - 同内容同发布人 → 同 release_id（重复发布幂等覆盖）；
  - 任一资产内容变化（source_hash 变化）或发布人变化 → 新 release_id
    （新记录，历史保留，回滚可审计）。

## 4. 发布仓库（release_repository.py）

SQLite 单表 `releases`：`release_id` 主键（幂等覆盖）+ major/version/status/
released_at 索引列。缺省库：`academic_copilot/data/knowledge_release.sqlite`。

- `add / get / list`（按 released_at 倒序，最新在前）
- `list_by_major(major, version=None)`
- `latest(major=None, version=None)`：status=RELEASED 中最新一条（回滚不参与）
- `rollback(release_id)`：RELEASED → ROLLED_BACK（status 列与 release_json 同步）
- `stats()`：{total_releases, by_status, by_major}

## 5. 发布服务（release_service.py）

### validate_release(major, version)

校验规则（**PLAN SEMANTIC SEED COVERAGE 必须 APPROVED**）：

- 必需资产：PLAN / SEMANTIC / SEED / COVERAGE 必须全部**已登记且 APPROVED**，
  缺一不可（missing / not_approved 非空 → valid=False）；
- ACCURACY 可选：未登记不影响发布；已登记则必须 APPROVED 才纳入
  （已登记但 DRAFT 不纳入，也不阻断发布）。

返回 `{major, version, artifact_ids, artifact_hashes, missing, not_approved, valid}`。

### publish_release(major, version, released_by)

- **禁止自动发布**：released_by 必填（空值抛 ValueError）；
- 先校验，valid=False 抛 ValueError（需先人工审批 DRAFT/REVIEWING → APPROVED）；
- 通过 → 生成确定性 release_id/release_hash，落库 status=RELEASED。

### rollback_release(release_id)

- RELEASED → ROLLED_BACK（记录保留，latest() 不再返回）；
- 不存在返回 None；已回滚幂等。

## 6. CLI（scripts/knowledge_release.py）

```bash
# 查看发布记录（含最新生效发布）
python scripts/knowledge_release.py list [--major 英语(050201)] [--json]

# 发布（必需资产必须 APPROVED；失败退出非 0）
python scripts/knowledge_release.py publish 英语(050201) 2023 --by 教务管理员

# 回滚
python scripts/knowledge_release.py rollback <release_id>
```

规则：

- `publish` 内置 validate_release，**校验失败退出非 0（禁止自动发布）**；
- `--by` 必填（发布人留痕）；
- `--registry-db` 指定审批状态来源（默认 knowledge_registry.sqlite）；
- `--db` 指定发布库（默认 knowledge_release.sqlite）。

## 7. Kernel / MCP 视图（Step 6/7）

- `kernel.get_knowledge_release(release_id="", major="", version="")`：
  只读发布库 `{releases, latest, stats}`（release_id 给定 →
  `{release, latest, stats}`）；零判定影响；
- `academic.get_knowledge_release`：MCP 工具，透传同一视图，无需 student_hash。

## 8. Accuracy 绑定（Step 8）

- `GoldenStudentCase.release_id`（Commit 14 Step 8）：
  - 参与 case_hash（同输入含 release_id；created_at 仍不参与）；
  - `to_golden_case(record, release_id="")` / `import_from_reconciliation(
    records, golden_repo=None, release_id="")` 支持批量绑定；
- `AccuracyService.evaluate(release_id=None)`：
  - 给定 release_id → 只统计绑定该发布的黄金样本；
  - 报告新增 `release_ids`（样本中出现的发布标识集合，确定性排序）；
- `kernel.get_accuracy_report(release_id=None)` 透传同参数。

## 9. 边界与禁止事项

| 约束 | 状态 |
|---|---|
| `server.py` / `gdmu_mcp/` / `packages/ade/` | **零改动** |
| ADE engine | 零修改：发布层只读注册表审批状态 + 写发布库 |
| 自动发布 | **禁止**：publish 必须显式发布人 + 全部必需资产 APPROVED |
| 自动批准 | 禁止：发布层不修改资产状态（审批仍走人工 update_status） |
| 产物内容 | 发布层不重写 plan/seed/coverage/accuracy 文件 |
| 回滚 | 只改发布状态（RELEASED → ROLLED_BACK），不删记录（审计保留） |

### Commit 14 附带修复

`KnowledgeRegistryRepository.update_status()` 原只更新 status 列、不同步
`artifact_json`，导致 get/list 读到滞后状态；已改为列与 JSON 同步更新
（发布校验依赖审批状态，必须读得到 APPROVED）。

## 10. 测试（Step 9）

`academic_copilot/tests/test_knowledge_release.py`（48 个）+ 全套件
（`pytest academic_copilot/tests` = 288 passed ≥ 270）：

- model：status 枚举 / id 确定性 / to_dict 往返 / artifact_ids 排序 / 默认状态；
- hash：released_at 不参与 / 内容变化 / 发布人变化 / ids+hashes 参与；
- repository：add/get/幂等 / list 排序 / list_by_major / latest 排除回滚 /
  rollback / stats / 独立库名 knowledge_release.sqlite；
- validation：完整通过 / 缺类型 / 未 APPROVED / ACCURACY 可选 / ids 与注册表一致；
- publish：成功 / 未批准拒绝 / 缺类型拒绝 / 缺发布人拒绝（禁止自动发布）/
  同内容幂等 / 内容变化新发布（历史保留）；
- rollback：成功 / 不存在 / 幂等 / 回滚后修正再发布（新旧记录并存）；
- CLI：list / publish / 校验失败退出非 0 / rollback；
- kernel：只读视图（list/latest/stats + 单条详情）；
- MCP：schema（无 required）/ handler 透传；
- accuracy：release_id 哈希参与 / roundtrip / 导入绑定 / 按发布过滤 / release_ids /
  发布 → 绑定 → 按发布报告端到端；
- 回归：英语 / 护理发布零破坏；registry update_status 同步 JSON。

## 11. 下一阶段建议

1. **RELEASED 自动 DEPRECATED 联动**：同 major 新版本发布时，把上一版
   RELEASED 资产标记 DEPRECATED（保留审计轨迹）。
2. **发布闸门接入编译**：compile 前强制 `latest()` 存在且 validate 通过，
   未发布的版本不允许进入 ADE 知识库。
3. **ACCURACY 自动登记**：publish 时把当前 accuracy 报告登记为 ACCURACY
   资产（已 APPROVED 才纳入发布），闭环「发布即评估」。
4. **发布审计导出**：release 库导出 JSON/CSV 快照（发布人/时间/内容指纹），
   供合规对账。
5. **MCP 发布操作面**：当前 MCP 只读；如需，可加人工确认的发布工具
   （仍禁止自动发布）。

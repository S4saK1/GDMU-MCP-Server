# KNOWLEDGE_GOVERNANCE — Knowledge Governance Layer 设计

> Commit 13：在 Knowledge Pipeline（Commit 12）+ Accuracy Evaluation（Commit 11）
> 之上增加**知识资产版本治理**。
> 目标：让「方案、语义元数据、seed、覆盖率、准确率」成为**有版本、有状态、
> 有哈希、可审计**的知识资产，人工审核 alias，杜绝自动批准。
> 原则：**只登记与审计，不改产物、不改判定、不自动批准**——ADE engine 零修改。

---

## 1. 动机

Commit 12 的 pipeline 能自动产出 plan / seed / coverage，Commit 11 能产出
accuracy 报告，但缺少「治理层」：

| 缺口 | 现状（Commit 12/11） | 治理后（Commit 13） |
|---|---|---|
| 无版本标识 | 文件即事实，无版本追溯 | artifact_id（major:version:type 确定性派生） |
| 无状态流转 | seed candidates 靠 CLI 打印提示 | DRAFT → REVIEWING → APPROVED → DEPRECATED |
| 无内容哈希 | artifact_hash 只对 plan | 全部资产登记 source_hash（内容变化可检出） |
| 无人工审核记录 | candidates「只展示」无结论落盘 | approved_seed.json（批准/拒绝留痕） |
| 无整体清单 | 分散文件 | knowledge_manifest.json（build 自动生成） |

## 2. 架构

```
                    ┌────────────────────────────────────┐
                    │  knowledge_registry/               │
                    │  ├── model.py     资产模型 + 枚举 + 哈希 │
                    │  ├── repository.py SQLite 注册表      │
                    │  └── service.py   登记/manifest/校验   │
                    └────────────────────────────────────┘
   Knowledge Pipeline (12)          Accuracy Evaluation (11)
   plan/seed/coverage/accuracy  ────►  register_artifact()
                                          │
                                    knowledge_registry.sqlite
                                          │
   scripts/knowledge_pipeline.py build ──► knowledge_manifest.json
   scripts/knowledge_review.py approve ──► approved_seed.json
                                          │
   kernel.get_knowledge_registry()  ──────┘（只读视图）
   MCP academic.get_knowledge_registry
```

## 3. 资产模型（model.py）

### 枚举

| ArtifactType | 说明 | 来源 |
|---|---|---|
| PLAN | ADE plan JSON（module_groups + metadata） | generator |
| SEMANTIC | 语义元数据（metadata.modules） | generator |
| SEED | ontology seed（aliases + candidates） | seed_generator |
| COVERAGE | coverage audit report | coverage |
| ACCURACY | accuracy evaluation report | evaluation |

| ArtifactStatus | 含义 | 流转 |
|---|---|---|
| DRAFT | 生成后初始状态 | 初始 |
| REVIEWING | 人工审核中 | DRAFT → REVIEWING |
| APPROVED | 人工批准（可被消费） | REVIEWING → APPROVED |
| DEPRECATED | 已废弃（被新版本替代） | 任意 → DEPRECATED |

**禁止自动 APPROVED**：所有状态变更只经人工（review CLI）或显式调用；
service 登记恒为 DRAFT。

### 哈希（确定性）

- `artifact_id = SHA256(major:version:artifact_type)[:16]`——同输入同标识，
  跨环境可复现（与 ADE program_id 同风格）；
- `source_hash = SHA256(sort_keys 序列化)`——内容变化 → 哈希变化，
  created_at 不参与（与 GoldenStudentCase.case_hash 同规则）。

## 4. 注册表（repository.py）

SQLite 单表 `artifacts`：`artifact_id` 主键（幂等覆盖）+ major/version/status
索引。支持 add / get / list / list_by_major / list_by_status / update_status /
stats。缺省库：`academic_copilot/data/knowledge_registry.sqlite`。

## 5. 服务（service.py）

- `register_artifact(major, version, type, payload|path)`：登记 + 计算哈希，
  默认 DRAFT；
- `create_manifest(major, version)`：汇总该版本全部资产 → manifest dict /
  文件（`artifact_hashes` + 确定性 `manifest_hash`）；
- `validate_version(major, version, require_approved=False)`：版本完整性校验
  ——关键资产（PLAN/SEMANTIC/SEED/COVERAGE）是否齐全、文件内容哈希与登记是否
  一致、可选要求 APPROVED。输出 missing / hash_mismatch / not_approved。

## 6. Pipeline Manifest（Step 3）

`build` 后自动生成 `knowledge_manifest.json`：

```json
{
  "schema_version": "1.0",
  "major": "英语(050201)",
  "version": "2023",
  "pipeline_version": "1.0.0",
  "artifacts": [{"artifact_id", "major", "version", "artifact_type",
                 "path", "source_hash", "generated_at", "status"}],
  "artifact_hashes": {"PLAN": "…", "SEMANTIC": "…", "SEED": "…", "COVERAGE": "…"},
  "manifest_hash": "…"
}
```

## 7. Alias Review 工作流（Step 4）

```bash
# 查看候选与审核状态
python scripts/knowledge_review.py list 英语_2023_seed.json

# 人工批准（写入 approved_seed.json，绝不自动）
python scripts/knowledge_review.py approve 英语_2023_seed.json "体育(一)" --reason "序号变体，人工确认"
python scripts/knowledge_review.py reject  英语_2023_seed.json "体育(二)" --reason "误判"
```

规则：

- **只能批准 candidates**（seed 中明确列为待审核的项），不能批准任意字符串；
- 重复 approve / reject 幂等；
- 产出 `英语_2023_approved_seed.json`：`{approved:[{alias, canonical_course,
  confidence, source, reason, reviewed_at}], rejected:[…]}`——审核留痕；
- 纯 `list` 不产生任何文件（**禁止自动 approve**）。

## 8. Pipeline 集成（Step 5）

```bash
python scripts/knowledge_pipeline.py build 培养方案.json \
    --out-dir data/plans/<major>/ \
    --transcript 成绩单.json \
    --use-approved-seed 英语_2023_approved_seed.json
```

合并规则（`merge_seed_with_approved`，确定性，approved 优先）：

- final aliases = 人工批准的 approved（覆盖同 alias 的生成别名）+ 未处理的
  低风险生成别名（归一化等价）；
- rejected 候选**不进入** final_seed；
- 产出 `英语_2023_final_seed.json`（generated + approved = final）。

## 9. Kernel / MCP 视图（Step 6/7）

- `kernel.get_knowledge_registry()`：只读注册表
  `{stats, artifacts, by_major, by_status}`——零判定影响；
- `academic.get_knowledge_registry`：MCP 工具，透传同一视图，无需 student_hash。

## 10. 边界与禁止事项

| 约束 | 状态 |
|---|---|
| `server.py` / `gdmu_mcp/` / `packages/ade/` | **零改动** |
| ADE engine | 零修改：registry 只登记产物文件与哈希 |
| 判定修改 | **绝不自动修改任何判定**：approve 只写 approved_seed.json |
| 自动批准 | 禁止：登记恒 DRAFT，状态变更只经人工流程 |
| 产物内容 | registry 不重写 plan/seed/coverage 文件 |

## 11. 测试（Step 8）

`academic_copilot/tests/test_knowledge_registry.py`（39 个）+ 全套件：

- artifact model：id 确定性 / type 区分 / major/version 区分 / hash 确定性 /
  枚举 / to_dict 往返 / 默认 DRAFT；
- repository：add/get / 幂等 / list_by_major / list_by_status / stats；
- service：register（dict/文件）/ 缺 payload 报错 / manifest（内容+确定性+写盘）/
  validate_version（完整/缺失/哈希不匹配/require_approved）；
- review：list / approve（含 reason）/ 幂等 / 非候选拒绝 / reject / 禁止自动 approve；
- merge：approved 优先 / rejected 排除 / approved 覆盖生成别名 / 空批准；
- pipeline：build 写 manifest / --use-approved-seed 全链路；
- kernel / MCP：只读 registry 视图；
- 回归：英语 / 护理零破坏。

## 12. 下一阶段建议

1. **Reviewing 状态接线**：review CLI `approve` 目前直接写 approved_seed，
   可接入 registry 状态流转（candidates → REVIEWING → APPROVED 同步更新）。
2. **ACCURACY 登记**：`get_accuracy_report` 输出登记为 ACCURACY 资产，
   纳入 manifest 与版本校验。
3. **DEPRECATED 自动触发**：同 major 新版本 build 时把旧版本资产标记
   DEPRECATED（保留审计轨迹）。
4. **审批策略**：validate_version(require_approved=True) 作为编译前闸门，
   未批准的 SEED 阻止 `knowledge build` 使用最终 seed。
5. **审计导出**：registry 支持导出 CSV/JSON 快照，供合规对账。

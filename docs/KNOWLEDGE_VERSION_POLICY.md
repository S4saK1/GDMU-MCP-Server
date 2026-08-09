# KNOWLEDGE_VERSION_POLICY — Knowledge Release Version Policy 设计

> Commit 15：在 Knowledge Release（Commit 14：publish / rollback / artifact
> lifecycle）之上补齐**版本治理**。
> 目标：**同 major 同一时刻至多一个生效发布（RELEASED）**——新版本发布自动
> 替代旧版本（旧 RELEASED → SUPERSEDED），回滚不触发替代，历史全程可审计。
> 原则：**不自动发布、不自动批准**——supersede 只做状态流转，不改变审批与
> 发布门槛；ADE engine 零修改。

---

## 1. 动机

Commit 14 允许同 major 存在多个 RELEASED（重复发布不同内容后，两条都是
RELEASED，`latest()` 只按时间取最新），缺少「版本互斥」：

| 缺口 | 现状（Commit 14） | 版本策略（Commit 15） |
|---|---|---|
| 多生效版本 | 同 major 可多个 RELEASED 并存 | 至多一个 RELEASED（单一生效版本） |
| 无替代语义 | 旧版本永远 RELEASED | 新发布自动 supersede 旧版（保留审计） |
| 无法检测异常态 | 无检测能力 | VersionPolicy.check()：released_count / multiple |
| 版本历史不直观 | list 平铺 | CLI history：major/version/status/release_time |

## 2. 状态机变化

```
 Commit 14:                        Commit 15:
 ┌────────────┐  rollback  ┌──────────────┐
 │  RELEASED  │ ──────────► │  ROLLED_BACK │
 └────────────┘             └──────────────┘
        │
        │ 新版本发布（自动，publish 内）
        ▼
 ┌──────────────┐
 │  SUPERSEDED  │  （新增：已被新版本替代，非生效，保留审计轨迹）
 └──────────────┘
```

| ReleaseStatus | 含义 | 流转 | latest() |
|---|---|---|---|
| RELEASED | 已发布（当前生效） | 发布时创建 | ✅ 返回 |
| SUPERSEDED | 已被新版本替代 | 新发布自动（publish 内） | ❌ 排除 |
| ROLLED_BACK | 已回滚（被撤销） | 人工 rollback | ❌ 排除 |

兼容性：RELEASED / ROLLED_BACK 值不变；旧库数据（无 SUPERSEDED 记录）读取
不受影响；状态**不参与** release_hash（SUPERSEDED 后哈希不变，可追溯原内容）。

## 3. 版本策略（version_policy.py）

`VersionPolicy` 依赖发布仓库（release_repository），只做状态流转与检测：

- `check(major)`：
  - `released_count`：同 major 生效发布数量（正常 0/1）；
  - `multiple`：>1 即为异常态（Commit 14 遗留数据 / 并发发布），暴露给
    审计 / 调用方；
  - `released_releases`：生效发布明细（release_id / version / released_at）。
- `supersede_old(major)`：
  - 先 check（审计当前生效态），再逐条把 RELEASED → SUPERSEDED；
  - **自动收敛**：即使异常态存在多条 RELEASED 也全部替代，保证
    「单一生效版本」不变量；返回被替代的 release_id 列表。

## 4. 发布流程（release_service.publish_release，Commit 15 Step 4）

```
 1) validate       必需资产（PLAN/SEMANTIC/SEED/COVERAGE）APPROVED，未就绪拒绝
 2) policy check   VersionPolicy.check(major)：检测同 major 生效发布
 3) supersede old  VersionPolicy.supersede_old(major)：旧 RELEASED → SUPERSEDED
 4) publish new    status=RELEASED，落库（同内容同发布人 → 幂等覆盖）
```

- 幂等：同内容同发布人重复发布 → 同 release_id（supersede 后 add 覆盖，
  最终仍是单条 RELEASED）；
- 内容变化发布 → 新 release_id（旧记录保留 SUPERSEDED，可审计回退）。

## 5. Rollback 不触发 supersede

`rollback_release()` 保持 Commit 14 语义，**不调用版本策略**：

- 回滚当前生效发布 → ROLLED_BACK（该 major 可能 0 个生效，需人工重新发布）；
- 已 SUPERSEDED 的记录不可回滚（repo.supersede/rollback 均只作用于 RELEASED）；
- 回滚不会替代其他发布，也不会「复活」旧版本。

## 6. CLI（scripts/knowledge_release.py）

新增 `history` 命令（Commit 15 Step 5）：

```bash
# 版本历史：major / version / status / release_time
python scripts/knowledge_release.py history 英语(050201) [--version 2023] [--json]

# 发布（内部自动 supersede 旧版本）
python scripts/knowledge_release.py publish 英语(050201) 2023 --by 教务管理员
```

输出示例：

```
major: 英语(050201)  共 2 条发布（最新在前）
  🟢 version=2023  status=RELEASED   release_time=2026-08-09T11:59:30+00:00  by=教务管理员
  🟡 version=2023  status=SUPERSEDED release_time=2026-08-09T11:59:21+00:00  by=教务管理员
当前生效（latest）: version=2023 status=RELEASED
```

`--json` 输出每条含 `major / version / status / release_time / release_id /
released_by`。

## 7. Kernel / MCP

- `kernel.get_knowledge_release()`：releases 列表自然包含 SUPERSEDED 记录，
  `latest` 只指向 RELEASED；零判定影响（只读视图）；
- `academic.get_knowledge_release`：透传同一视图，无需 student_hash；
- 附带修复：kernel 视图 `version=""` 空串不再被当作真实过滤条件
  （`list_by_major(major, version or None)`）。

## 8. 测试（Step 6）

`academic_copilot/tests/test_release_policy.py`（26 个）+ 全套件
（`pytest academic_copilot/tests` = 315 passed ≥ 310）：

- status 扩展：SUPERSEDED 枚举 / 旧状态兼容解析 / to_dict 往返；
- check：single / none / **multiple 异常态检测**；
- supersede_old：自动收敛（多条 RELEASED 全替代）/ 空列表无副作用；
- repository.supersede：RELEASED → SUPERSEDED / 只对 RELEASED 生效；
- publish 集成：首发布无副作用 / **新版本自动 supersede 旧版本** / 同内容幂等 /
  多 major 隔离（互不影响）/ 审批闸门不绕过；
- rollback：**不触发 supersede** / SUPERSEDED 不可回滚 / 单发布回滚无 SUPERSEDED；
- hash 稳定：SUPERSEDED 后 release_hash/release_id 不变 / 状态不参与哈希；
- CLI history：文本 + json 字段（major/version/status/release_time）/ 空库；
- kernel 视图：releases 含 SUPERSEDED、latest 只指向 RELEASED / 回滚后 latest None；
- MCP：schema（无 required）/ handler 透传；
- 回归：英语 / 护理发布 + 方案解析零破坏。

## 9. 边界与禁止事项

| 约束 | 状态 |
|---|---|
| `server.py` / `gdmu_mcp/` / `packages/ade/` | **零改动** |
| ADE engine | 零修改：策略层只读/写发布库状态 |
| 自动发布 | 禁止：publish 仍需显式发布人 + 全部必需资产 APPROVED |
| 自动批准 | 禁止：策略层不触碰 registry 审批状态 |
| 自动 supersede | 允许（Commit 15 明确定义）：新发布时旧 RELEASED → SUPERSEDED |
| rollback | 不触发 supersede；SUPERSEDED / ROLLED_BACK 记录不被再次流转 |
| 产物内容 | 策略层不重写任何产物文件 |

## 10. 下一阶段建议

1. **DEPRECATED 联动**：同 major 新版本发布时，把旧版本对应资产（artifact）
   标记 DEPRECATED，与 release SUPERSEDED 保持同一生命周期口径。
2. **发布闸门接入编译**：compile 前强制 `latest()` 存在且 validate 通过，
   未发布的版本不允许进入 ADE 知识库。
3. **异常态告警**：`check().multiple` 在 CLI list / kernel 视图标记警示，
   提示人工收敛（当前 publish 已自动收敛，告警用于遗留数据治理）。
4. **rollback 恢复策略**：回滚后提供「恢复上一 SUPERSEDED 版本」的显式命令
   （人工确认，禁止自动复活）。
5. **ACCURACY 登记**：publish 时把当前 accuracy 报告登记为 ACCURACY 资产
   （已 APPROVED 才纳入发布），闭环「发布即评估」。

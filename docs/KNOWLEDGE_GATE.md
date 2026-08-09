# KNOWLEDGE_GATE — Knowledge Gate 设计

> Commit 16：在 Knowledge Pipeline（12）→ Registry（13）→ Release（14）→
> Version Policy（15）之上建立**知识编译闸门**——知识进入 ADE / Copilot 前的
> 统一验证层。
> 目标：一条「可消费知识」必须同时满足——有发布、发布生效、资产齐全、
> 资产已审批、内容哈希未被改动。五项全过，闸门才开。
> 原则：**只读校验，不修改任何数据、不自动发布、不参与任何毕业判定、
> ADE engine 零修改**。

---

## 1. 动机

Commit 14/15 提供了发布与版本互斥，但没有「消费前校验」：

| 缺口 | 现状（Commit 13-15） | 闸门（Commit 16） |
|---|---|---|
| 无统一验证入口 | 各层状态分散（registry/release 各查各的） | `validate_knowledge_release()` 一次五项全查 |
| 无法断言「可消费」 | latest 存在 ≠ 资产可用 | `GateResult.ok`：五项全 passed 才可消费 |
| 发布后内容漂移不可见 | 只有 validate_version（registry 层） | 闸门比对发布快照哈希 vs 注册表当前哈希 |
| 无异常语义 | 返回值自行判读 | `KnowledgeGateError`（raise_on_fail） |
| 无确定性基线 | 输出含时间戳 | `gate_hash`：同输入同输出（可回归） |

## 2. 架构

```
  registry (13) ──APPROVED──► release (14) ──RELEASED──► 可消费
        ▲                            ▲
        │                            │
        └───────── knowledge_gate (16) ─────────┘
                 validate_knowledge_release()
                  五项检查 → GateResult（确定性输出）
        │
        ├── kernel.get_knowledge_gate()      （只读视图）
        ├── MCP academic.check_knowledge_gate
        └── scripts/knowledge_gate.py check  （退出码 0/1 闸门语义）
```

## 3. 数据模型（model.py）

- `GateCheck`：检查请求 `{major, version, release_id}`（release_id 空 = 该
  major:version 的 latest RELEASED）；
- `GateResult`：检查结果 `{major, version, release_id, release_status, ok,
  checks, gate_hash}`；
- **确定性输出**：`to_dict()` 不含任何时间戳；checks 固定顺序
  （release_exists → release_released → required_artifacts →
  artifact_approved → artifact_hash_match）；
- `gate_hash = SHA256({major, version, release_id, checks})`——同输入同输出，
  可作回归基线；未知检查名排在固定顺序之后（按名排序，仍确定）。

## 4. 检查器（checker.py）— validate_knowledge_release()

| # | 检查 | 规则 | 失败示例 |
|---|---|---|---|
| 1 | release_exists | 指定 release_id 存在，或该 major:version 有 latest | 无任何发布 |
| 2 | release_released | 发布状态 == RELEASED（latest 必然 RELEASED；显式指定可命中 SUPERSEDED / ROLLED_BACK） | 回滚后的发布 |
| 3 | required_artifacts | 发布包含 PLAN / SEMANTIC / SEED / COVERAGE 全部必需资产 | 发布缺 SEED |
| 4 | artifact_approved | 发布内资产在注册表全部 APPROVED（人工审批） | 资产被改回 DRAFT/REVIEWING |
| 5 | artifact_hash_match | 注册表 source_hash 与发布快照 artifact_hashes 逐项一致 | 发布后重新登记（内容漂移） |

- `raise_on_fail=True` → 未通过抛 `KnowledgeGateError`（携带完整 GateResult）；
- 只读：不写发布库 / 注册表，不修改任何产物。

## 5. Kernel / MCP / CLI

- `kernel.get_knowledge_gate(major, version, release_id="")`：只读视图，返回
  GateResult dict；复用 kernel 已装配的 registry + release 仓库，零判定影响；
- `academic.check_knowledge_gate`：MCP 工具，输入 major/version（必填）+
  可选 release_id；`data` = GateResult（`data.ok` 为闸门结果，MCP 层 ok 恒为
  调用成功）；
- `scripts/knowledge_gate.py check MAJOR VERSION [--release-id X] [--json]`：
  退出码 0 = 通过，1 = 未通过（闸门语义，可直接进 CI），2 = 参数错误。

```bash
python scripts/knowledge_gate.py check 英语(050201) 2023
# [knowledge-gate] 英语(050201):2023 ❌ 未通过
#   release=a72c3d83cd6c678b  status=RELEASED
#   ✅ release_exists: ...
#   ❌ artifact_hash_match: 发布后内容被改动: ['SEED(expected=7a079ed1…, actual=e044f357…)]
```

## 6. 测试（Step 8）

`academic_copilot/tests/test_knowledge_gate.py`（42 个）+ 全套件
（`pytest academic_copilot/tests` = 357 passed ≥ 350）：

- model：GateCheck / GateResult 默认值 / ok 聚合 / 确定性输出 /
  gate_hash 稳定与变化 / 往返 / failed_checks；
- release_exists：无发布 / latest 缺省 / 显式 release_id / 不存在 id /
  supersede 后 latest 指向新版本；
- release_released：RELEASED 通过 / SUPERSEDED 拒绝 / ROLLED_BACK 拒绝；
- required_artifacts：缺 SEED / 缺 COVERAGE / 齐全；
- artifact_approved：DRAFT / REVIEWING 拒绝 / 全 APPROVED 通过；
- artifact_hash_match：发布后内容漂移检出 / 一致通过 / ACCURACY 同样校验；
- 聚合与异常：五项全过 ok / raise_on_fail 抛 KnowledgeGateError（携带 result）；
- 确定性：同输入同输出 / 不同输入不同哈希；
- kernel / MCP / CLI（含退出码、--json、缺参）；
- 回归：英语 / 护理全流程（审批 → 发布 → 闸门通过；内容改动 → 闸门拒绝）。

## 7. 边界与禁止事项

| 约束 | 状态 |
|---|---|
| `server.py` / `gdmu_mcp/` / `packages/ade/` | **零改动** |
| ADE engine | 零修改：闸门只读两层 SQLite 状态 |
| 自动发布 / 自动批准 | 禁止：闸门不触发任何状态流转 |
| 数据修改 | 闸门不写库、不重写产物 |
| 毕业判定 | 闸门不参与任何判定链路 |
| 消费前提 | 五项全 passed（`GateResult.ok=True`）才允许进入 ADE/Copilot |

## 8. 下一阶段建议

1. **编译闸门接线**：把 `validate_knowledge_release(raise_on_fail=True)` 接入
   ADE plan 编译 / kernel 装配入口——闸门未开则拒绝加载知识库。
2. **闸门审计**：每次 check 结果落审计表（major/version/gate_hash/ok/检查人），
   供合规对账。
3. **漂移告警**：`artifact_hash_match` 失败时提示「发布后内容被改动」，
   联动 knowledge_pipeline 触发重新发布流程。
4. **多版本闸门**：按 `latest()` 之外指定 release_id 检查历史版本的可消费性，
   支持灰度验证。
5. **MCP 结果缓存**：gate_hash 稳定 → 同输入结果可缓存，减少重复校验成本。

# KNOWLEDGE_GATE_ENFORCEMENT — Knowledge Gate Enforcement 设计

> Commit 17：把 Commit 16 的**查询型闸门**升级为 **Runtime 强制边界**——
> 未通过 Knowledge Gate 的知识版本，不允许进入 Kernel / ADE 加载流程。
> 目标：fail-fast，加载前拦截；禁止自动修复 / 自动发布 / 自动降级 / bypass。
> 原则：**enforce 只判读，不触发任何状态流转**；ADE engine 零修改。

---

## 1. 为什么需要 Enforcement

Commit 16 的 gate 是独立 CLI / MCP 查询能力：

```bash
python scripts/knowledge_gate.py check 英语(050201) 2023   # 查一下，仅此而已
```

它**没有成为 Runtime 的强制边界**——kernel 装配时不会校验，未通过闸门的
知识版本照样被加载进 ADE。Commit 17 的 enforcement 把校验插入知识加载路径：

| 场景 | Commit 16（查询） | Commit 17（强制） |
|---|---|---|
| 未发布知识 | check 输出 ok=False | **kernel 拒绝加载（初始化失败）** |
| 内容漂移 | check 提示 hash 不匹配 | **加载前拦截，KnowledgeGateError** |
| 回滚后 | check 提示无生效版本 | **kernel 无法启动（fail-fast）** |
| CI 闸门 | exit 1（需手动接线） | 默认内置，无需额外接线 |

## 2. Runtime 生命周期

```
 发布流程（Commit 14-16）            加载流程（Commit 17）
 ┌────────────────────┐             ┌──────────────────────────┐
 │ registry APPROVED  │             │ CopilotKernel.build()    │
 │      ↓             │             │  ├─ 解析 plan major/grade │
 │ publish → RELEASED │             │  ├─ enforce()            │
 │      ↓             │             │  │   ├─ release_exists   │
 │ supersede /        │             │  │   ├─ release_released │
 │ rollback           │             │  │   ├─ required_assets  │
 └────────────────────┘             │  │   ├─ asset_approved   │
                                    │  │   └─ hash_match       │
                                    │  │   └─ FAIL → raise     │
                                    │  └─ PASS → 加载知识库      │
                                    │       ↓                  │
                                    │  build_projection → ADE  │
                                    └──────────────────────────┘
```

## 3. Gate 插入位置

`CopilotKernel.build()`（唯一知识加载入口）在最前面执行：

```python
# 修改前（Commit 15）：
plans_dir → build_projection → KnowledgeRepository → 本体 → Application

# 修改后（Commit 17）：
解析 plan major/grade
    ↓
KnowledgeGateEnforcer.enforce(major, version)   # 默认开启
    ├─ FAIL → KnowledgeGateError（"knowledge release cannot be loaded"）→ 初始化失败
    └─ PASS → 继续原有加载流程
```

- `enforce_knowledge_gate: bool = True`（默认开启，spec 定义的开关）；
- 闸门**先于** build_projection / KnowledgeRepository 执行——
  gate 失败时 ADE 知识库文件都不会被创建（测试断言 kb.sqlite 不存在）；
- `gate_status`（major/version/release_id/gate_ok/gate_hash/enforced）
  随 kernel 保存，`get_knowledge_gate_status()` 只读展示。

## 4. Fail-fast 原则

- **加载前拦截**：未通过 → 立即抛 `KnowledgeGateError`，异常消息明确
  `knowledge release cannot be loaded: {major}:{version} — gate failed: …`；
- **异常携带完整 GateResult**：`KnowledgeGateError.to_dict()` →
  `{code: KNOWLEDGE_GATE_FAILED, detail, result}`，结构化失败契约；
- **MCP 不吞异常**：`academic.enforce_knowledge_gate` 未通过返回结构化错误，
  非闸门异常原样抛出；
- **CLI 退出码**：`knowledge_gate.py enforce` 通过 → 0，未通过 → 1，
  输出 `Knowledge Gate PASSED/FAILED` + 逐项 `[✓]/[x]` 清单。

## 5. 禁止 bypass

| 禁止项 | 实现保障 |
|---|---|
| 自动修复 | enforcer 只读 checker，不写任何数据 |
| 自动发布 | enforce 失败不触发 publish / supersede / rollback |
| 自动降级 | 失败即拒载，无「降级为旧版本继续加载」逻辑 |
| bypass 参数 | 无绕过开关；唯一开关 `enforce_knowledge_gate`（spec 定义，默认 True） |

例外（显式文档化）：`--fixture` 演示 / 聚焦其他层的单元测试可显式
`enforce_knowledge_gate=False`——真实模式（kernel_server / CLI 真实会话 /
CI 闸门）保持默认强制。

## 6. 测试覆盖

`academic_copilot/tests/test_gate_enforcement.py`（43 个）+ 全套件
（`pytest academic_copilot/tests` = **400 passed**）：

- Enforcer：valid pass / missing release / rollback / superseded /
  artifact missing / hash drift / 异常携带 result / 无自动修复；
- Kernel：默认开启 / 失败阻断加载 / **加载前于 knowledge db** /
  成功加载 / gate status 视图（只读）/ 运行时 enforce / 回滚后拒载；
- MCP：schema / 成功 / 失败结构化错误 / 缺参 / 不吞异常 / release_id 透传 /
  check 工具零回归；
- CLI：enforce 成功 exit 0 / 失败 exit 1 / json / hash drift / 不存在的
  release_id / check 零回归；
- 回归：英语 fixture（拒载 → 发布 → 加载）/ 护理 fixture（get_status 全链路）/
  supersede 后状态 / 既有只读接口零影响。

## 7. 边界与禁止事项

| 约束 | 状态 |
|---|---|
| `server.py` / `gdmu_mcp/` / `packages/ade/` | **零改动** |
| ADE engine | 零修改：enforcement 只读两层 SQLite 状态 |
| 状态流转 | enforcer 不触发任何流转（无自动修复/发布/降级） |
| 默认行为 | 加载知识前强制校验（fail-fast） |
| 显式关闭 | 仅 fixture/单元测试路径（文档化开关，非 bypass） |

## 8. 下一阶段建议

1. **编译闸门**：ADE plan 编译入口同样接入 enforce，与 kernel 加载双闸。
2. **审计留痕**：每次 enforce 通过/失败记录审计表（major/version/gate_hash/结果）。
3. **漂移联动**：hash_match 失败时自动提示 pipeline 重新发布流程（人工确认）。
4. **多版本灰度**：enforce(release_id=…) 支持指定历史版本校验，灰度验证。
5. **结果缓存**：gate_hash 稳定 → kernel 启动缓存闸门结果，避免重复校验。

# KNOWLEDGE_COMPILE_GATE — ADE Compile Gate Enforcement 设计

> Commit 19：把 Commit 17/18 已建立的 Knowledge Gate **正式接入 ADE plan compile
> 边界**——任何 ADE 知识编译（plan JSON → ade.sqlite）都必须经过
> `KnowledgeGateEnforcer.enforce()`，失败时 fail-fast 且绝不污染编译产物，
> 并把编译闸门结果纳入 Commit 18 的 Audit（COMPILE_GATE 事件）。
> 原则：**Gate 是知识治理边界，Compile 不能绕过 Gate**。

---

## 1. 为什么需要 Compile Gate

Commit 17 的 gate 在 kernel 装配（加载）边界强制，Commit 18 的 audit 记录执行
历史。但 ADE 知识编译（`build_projection`：plan JSON → ade.sqlite）本身没有
正式边界——kernel.build 是生产面唯一调用方且已有 gate，但：

1. 任何新调用方直接调 `build_projection()` 都可以绕过 gate（目前仅测试直调）；
2. 编译产物（ade.sqlite）是 **overwrite 模式**：`reset_db` 先删后建——gate
   必须**先于写路径**执行，否则失败时旧产物已被删除；
3. 编译闸门的结果没有独立审计事件（只有加载边界的 GATE_CHECK）。

Commit 19 建立 **canonical compile boundary**：一个恒强制 gate 的编译入口，
生产代码（kernel、未来工具）一律经由它编译知识。

## 2. Kernel Gate 与 Compile Gate 的关系

| 边界 | 事件 | 时机 | 职责 |
|---|---|---|---|
| Load Gate（Commit 17） | GATE_CHECK | kernel 装配，加载知识前 | 未发布/失效知识不得进入 ADE（含缓存 db） |
| Compile Gate（Commit 19） | COMPILE_GATE | compile 边界，写路径前 | 未发布/失效知识不得编译为 ade.sqlite |

两个边界共用同一把尺子：`KnowledgeGateEnforcer.enforce()`（五项检查，零复制）。
Load Gate 在 kernel.build 开头；Compile Gate 在 `compile_knowledge()` 内部——
kernel.build 的全新构建会依次经过两者（两条独立审计事件，语义不同）。

## 3. Canonical Compile Boundary

```
 compile_knowledge(plans_dir, db_path, major, version, release_id, ...)
     ↓
 resolve_compile_context(...)        # CompileContext：major/version/release_id
     ↓
 KnowledgeGateEnforcer.enforce(...)  # 复用 Commit 16 五项检查（不复制）
     ↓ FAIL → KnowledgeGateError（携带完整 GateResult）→ 立即终止
     ↓ PASS
 记录 COMPILE_GATE(success=True)     # Commit 18 审计日志（观察者）
     ↓
 build_projection(plans_dir, db_path)  # 原 compile 流程（packages/ade，零修改）
     ↓
 artifact（ade.sqlite）
```

- **实现位置**：`academic_copilot/knowledge_pipeline/compile.py`（kernel 外部，
  packages/ade 保护路径零修改）；
- **kernel 接线**：`CopilotKernel.build()` 全新构建走 `compile_knowledge()`；
  `CopilotKernel.compile_knowledge()` 是公开编译入口（恒强制 Gate）；
- **无第二套 checker**：直接复用 `KnowledgeGateEnforcer`。

## 4. CompileContext

编译必须能确定知识版本（Step 3）：

```python
CompileContext:
    plans_dir    # 培养方案 plan JSON 目录（compile 输入）
    db_path      # ADE 知识库 sqlite（compile 输出）
    major        # 专业名（如 英语(050201)）
    version      # 方案版本（如 2023）
    release_id   # 指定发布；空 = latest
```

`resolve_compile_context()` 规则：
- major / version 显式传入 → **直接使用**（只解析缺失项，不覆盖显式值）；
- 全空 → 从 plans_dir 的 plan JSON 解析（与 kernel `_resolve_plan_context`
  同口径：`major.name` + `grade`）；
- release_id 空 → gate 内部走 latest（status=RELEASED 中最新）；
- plans_dir 不存在 / plan 缺 major/grade / 无法确定版本 → KnowledgeGateError；
- **不允许 compile 在无法确定 release 时偷偷使用本地知识文件**——解析失败即失败。

## 5. Fail-fast 机制

- Gate FAIL → `KnowledgeGateError` 立即抛出，**不执行后续 compile**；
- 异常携带完整 `GateResult`：`release_id / release_status / checks / gate_hash`
  （`to_dict()` 契约 `KNOWLEDGE_GATE_FAILED`）；
- 不创建新 artifact、不覆盖旧 artifact、不删除旧 artifact；
- 不自动 rollback / publish / approve / 修改 registry / 修改 release status。

## 6. Artifact 防污染机制

`build_projection` 是 overwrite 模式（`reset_db` 先删后建）——所以：

```
Gate FAIL ──→ build_projection 未执行 ──→ 磁盘产物（新旧）分毫未动
Gate PASS ──→ build_projection 正常执行 ──→ 产物重建（compile 自身语义）
```

测试证明（test_compile_gate.py）：
- FAIL 时 compiler 未调用（monkeypatch 哨兵）；
- FAIL 时目标 db 文件不存在（未生成）；
- FAIL 时已有 db 字节不变（未覆盖）；
- FAIL 时已有 db 的 projection hash 不变（内容未改）；
- PASS 时 compiler 调用且产物生成。

## 7. Audit 事件

新增 `AuditEventType.COMPILE_GATE`（Commit 18 模型演进）：

```python
COMPILE_GATE:
    major / version / release_id / gate_hash / success   # 事件字段
    details: {compile_context: {plans_dir, db_path, ...},
              release_status, failed_checks}              # 编译上下文
```

- **成功与失败都留痕**：PASS → `COMPILE_GATE(success=True)`；
  FAIL → `COMPILE_GATE(success=False)`（记录后再抛异常）；
- 审计是观察者：写入失败被吞掉，**不影响 Gate / Compile / Release / Runtime**
  （与 Commit 18 的 fail-open 原则一致）；
- compile 边界只落 COMPILE_GATE（enforcer 不挂通用审计），避免同一次
  enforce 重复留痕。

## 8. release_id 解析规则

1. 显式传入 release_id → gate 精确校验该发布（不存在 → `release_exists` FAIL）；
2. 未传入 → 该 major:version 的 latest（status=RELEASED 中最新）；
3. 已 SUPERSEDED / ROLLED_BACK 的历史发布 → 显式指定时 `release_released` FAIL
   （历史 release 不可编译）；
4. 无任何发布 → `release_exists` FAIL。

## 9. Bypass 禁止规则

- `compile_knowledge()` **无 bypass / enforce 参数**——恒强制 Gate（签名测试断言）；
- kernel 的 `enforce_knowledge_gate=False` 是 Commit 17 既有的**显式**装配开关
  （聚焦其他层的单元测试，非静默 fallback）；默认 True 的编译路径全部走
  canonical 边界；
- `CopilotKernel.compile_knowledge()` 公开入口恒强制 Gate，与 kernel 装配状态无关；
- 不新增 MCP compile 工具（项目无 compile MCP tool，Step 9）；
- 不新增 CLI compile 命令（scripts/ 无 compile 命令，Step 10）。

## 10. 测试矩阵（test_compile_gate.py，48 测试）

| 组 | 覆盖 |
|---|---|
| Gate 矩阵 | valid PASS / missing release / rolled back / superseded / 缺 PLAN/SEMANTIC/SEED/COVERAGE / unapproved / hash drift → FAIL |
| 产物安全 | FAIL 不调用 compiler / 不生成 / 不覆盖 / hash 不变；PASS 正常调用与生成 |
| 上下文 | explicit release_id / latest / 多 major 隔离 / version 隔离 / plan 解析 / 显式值优先 |
| Audit | COMPILE_GATE success/failure；审计失败不阻塞 compile、不改 gate result |
| 入口 | kernel compile 路径 / canonical 路径 / 无 bypass 参数 |
| 错误契约 | KnowledgeGateError 保留完整 GateResult / gate_hash 稳定 / 同输入同结果 |
| 零副作用 | 不 approve / publish / rollback / 不改 registry / 不改 release status |
| 扩展 | 输出确定性（L3 projection hash）/ audit history / 历史 release_id / invalid release_id |

## 11. 后续扩展

- 若未来新增 CLI / MCP compile 工具：必须调用 `compile_knowledge()`（或
  `CopilotKernel.compile_knowledge()`），禁止直调 `build_projection`；
- `KNOWLEDGE_LOAD` 审计类型已预留，可接入知识加载路径；
- 多 major 批量编译：可在边界内逐 major 解析 + enforce（当前单 plan 目录语义
  与 kernel.build 一致，未扩展）。

# STUDENT_IDENTITY_SESSION — Student Identity & Academic Session Layer

> Commit 37：在 Acquisition / Source 与 Academic Core 之间，建立
> 「谁在使用系统 + 这次工作对应哪个 Academic State」的基础设施边界。
>
> 核心原则：**Identity ≠ Session ≠ Acquisition ≠ Source ≠ Snapshot ≠
> Intelligence**。Session 是「状态与身份边界」，不是 Intelligence。

---

## 1. 为什么需要 Identity

Academic Copilot 支持多个 `StudentDataSource`（fixture / imported / gdmu）
与多个学生。在进入 Academic Core 之前，需要一个**显式、确定性、PII-free**
的「身份」对象，回答两个问题：

1. 当前学生是谁 —— `student_hash`（确定性脱敏哈希，非明文学号）；
2. 当前用哪个数据源 —— `source_name`（仅名称，不持有 source 对象）。

在此之前，「学生是谁 + 从哪来」分散在 `Kernel.get_student_source(name)`
与 `get_snapshot(student_hash)` 的调用参数里，没有一个独立可哈希、
可序列化、可验证一致性的身份载体。`StudentIdentity` 补上这一层。

## 2. 为什么需要 Session

一次 Academic Copilot 工作（获取快照 → Profile → Context → Planning →
Explanation → Dashboard）应当对应一个**稳定的逻辑状态**。`AcademicSession`
把 `StudentIdentity` 与本次工作的 `StudentDataSnapshot.digest()` 绑定，
产生一个确定性 `session_id`，从而回答「这次工作对应哪个 Academic State」。

`session_id` 是**确定性逻辑身份**（由 identity.digest + snapshot_digest
唯一决定），不是随机生命周期 ID，因此可复现、可校验、可跨进程比较。

## 3. Identity 与 Snapshot 的区别

| 维度 | StudentIdentity | StudentDataSnapshot |
| --- | --- | --- |
| 回答 | 「谁 + 哪个 source」 | 「这个学生的学业数据是什么」 |
| 字段 | student_hash + source_name | major / major_code / grade / academic_year / completed_courses / credits_earned / current_status |
| 是否含课程/学分 | 否 | 是 |
| 是否含 source_name | 是 | 否 |

Identity 是**身份**，Snapshot 是**数据**。Identity 绝不持有 Snapshot 对象。

## 4. Session 与 Snapshot 的区别

`AcademicSession` **不持有** `StudentDataSnapshot` 对象，只保存
`snapshot_digest`（Snapshot 的 64-hex 摘要）。原因：

- Snapshot 是不可变对象，但持有它会把「状态边界」变成「数据容器」，
  模糊 Session 的职责；
- 只存 digest 使 Session 保持最小、可哈希、可序列化、PII-free；
- 需要 Snapshot 时由上层重新获取（Session 只做一致性引用，不做数据缓存）。

## 5. Session 与 Acquisition 的区别

| 维度 | Acquisition（Commit 35/36） | AcademicSession（Commit 37） |
| --- | --- | --- |
| 职责 | 从外部源获取 raw 数据 + 脱敏 + 哈希 | 绑定身份与快照、描述生命周期 |
| 是否接触网络 | 是（Live 经注入 client） | 否（零网络） |
| 是否管理凭据/Cookie | 是（runtime boundary） | 否 |
| 是否产生 Raw/Snapshot | 是（RawStudentDataSnapshot） | 否（只引用 snapshot_digest） |

Acquisition 负责「数据从哪来」，Session 负责「本次工作的稳定身份」。
Session 绝不 import / 调用 Acquisition。

## 6. Session 为什么不负责 Intelligence

GPA / Risk / Graduation / Planning / Course Recommendation / Explanation
都属于 Academic Intelligence，位于 Snapshot 之后。Session 只做身份与状态
绑定，若让它计算 GPA/风险/规划，就会把「状态边界」与「决策引擎」耦合，
破坏分层。因此 Session 明确禁止：业务计算、LLM / Agent / RAG / Vector DB、
网络 / 数据库 / 写操作、自动刷新学生数据。

## 7. deterministic hash 规则

复用全项目既有 canonical 约定（不发明新规则）：

```python
_canonical_json(v) = json.dumps(v, sort_keys=True, ensure_ascii=False)
_sha256(seed)      = hashlib.sha256(_canonical_json(seed).encode("utf-8")).hexdigest()
```

- `StudentIdentity.digest()` = `_sha256({"student_hash": ..., "source_name": ...})`
- `snapshot_digest` = `StudentDataSnapshot.digest()`（Source 层既有 64-hex）
- `session_id` = `_sha256({"identity_digest": ..., "snapshot_digest": ...})`

`student_hash` 复用项目既有 `_HEX_HASH`（`^[0-9a-fA-F]{16,64}$`），
小写归一化（与 `student_source/gdmu.py` `_normalize_key` 同口径）。

## 8. created_at 为什么不参与 hash

`created_at` 是 provenance / lifecycle metadata（什么时候创建这个 session），
与「这次工作对应的 Academic State」无关。若参与 hash，则相同身份 + 相同
快照在不同时刻会产生不同 session_id，破坏确定性。因此：

- `session_id` 只由 `identity.digest + snapshot_digest` 决定；
- 相同 identity + snapshot，无论 `created_at` 是否不同，`session_id` /
  `session.digest()` 完全一致。

## 9. source_name 为什么属于 identity

「数据来自哪个 source」是身份的一部分，而不是数据的一部分——同一个
`student_hash` 在不同 source 下可能是不同语义（fixture 演示 vs 真实教务）。
把 `source_name` 放进 Identity 使「谁 + 从哪来」成为一个不可变、可哈希的
整体；同时只记录名称、不持有 source 对象，避免 `Identity → Registry →
Source → Snapshot` 的对象耦合。

## 10. snapshot_digest 为什么属于 session

`snapshot_digest` 回答「这次工作对应哪个 Academic State」。它属于 Session
（一次工作的状态绑定）而不属于 Identity（身份跨多次工作稳定）。把
`snapshot_digest` 与 `identity` 一起 hash 得到 `session_id`，使 Session
成为「身份 + 状态」的确定性关联。

## 11. Kernel 如何创建 session

`CopilotKernel.create_academic_session(student_hash, source=None)`（Commit 37
极薄集成，懒 import identity 的公共 contract）：

```
source → StudentSourceRegistry → StudentDataSource.get_snapshot()
       → StudentDataSnapshot
       → StudentIdentity(student_hash=snapshot.student_hash, source_name=实际 source)
       → AcademicSession.create(identity, snapshot, source_name=实际 source)
       → immutable AcademicSession
```

Kernel **不保存**全局 / mutable session state（无 `self._current_session` /
global / singleton），只返回 immutable `AcademicSession`。

## 12. 多 Source 如何工作

`source_name` 决定用哪个 `StudentDataSource`；`create_academic_session`
按 source 名经 `StudentSourceRegistry` 调度（fixture / gdmu / imported）。
同一 `student_hash` + 不同 `source_name` 产生不同 `identity.digest` 与不同
`session_id`（不同逻辑身份）。未知 source → `SourceRegistryError`。

## 13. 未来 Snapshot Refresh 如何接入

本 Commit **不实现** Snapshot Refresh / Diff / Historical Store / Timeline。
未来接入时，刷新产生**新** `StudentDataSnapshot`（新 `digest`），从而产生
**新** `session_id`——旧 session 仍不可变地指向旧状态，新 session 指向新
状态。`AcademicSession` 的不可变 + 确定性设计天然支持「同一身份、多状态
快照」的历史视角，无需改动既有边界。

## 14. 未来 Academic State 如何建立

Academic State（对账 / 毕业状态 / 学业画像）位于 Snapshot 之后的
Intelligence 层。Identity/Session 只提供「谁 + 哪个 snapshot」的稳定引用；
上层可把 `session_id` 作为 Academic State 的稳定寻址键（不进入 Academic
hash），在其上建立不可变的历史与审计。这属于后续 Commit，本 Commit 只
建立 Identity + Session 基础设施。

---

## AcademicSession 不做的事

- CAS / HTTP / Cookie / 登录 / 自动刷新 / 抢课 / 自动选课 / 成绩修改
- GPA 计算 / Risk 分析 / Graduation 判定 / Planning / 课程推荐 / 解释
- LLM / Agent / RAG / Vector DB / MCP 新工具
- 网络请求 / SQLite / Redis / 文件写入 / 任何持久化 store
- 保存 PII / 凭据 / 明文学号 / 姓名 / 身份证 / 手机号 / password / cookie / token

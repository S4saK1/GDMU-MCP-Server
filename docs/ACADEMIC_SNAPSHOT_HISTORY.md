# ACADEMIC_SNAPSHOT_HISTORY — Immutable Snapshot History & Refresh & Diff

> Commit 38：在 StudentIdentity + AcademicSession（Commit 37）之上，建立
> 「不可变 Academic Snapshot 历史 + Refresh + AcademicDiff」层。
>
> 让 Academic Copilot 第一次能够回答：「我和上次相比发生了什么？」
>
> 核心原则：**History ≠ Session ≠ Intelligence**。历史层只做
> persistence（append-only）+ 数据层差异（纯比较），**绝不重新计算**
> GPA / Risk / Graduation / Planning。

---

## 1. 为什么需要 Snapshot History

Commit 31–37 建立的是**当前学业状态**视图：

    StudentIdentity → AcademicSession → StudentDataSnapshot
        → Academic Core（Profile / Context / Planning / Explanation / Dashboard）

但「当前」没有时间维度——系统无法回答：

- 上次抓到的数据和这次有什么不同？
- 这学期新增了哪些课程、哪些课程成绩变了？
- 学分 / 学籍状态 / 专业相比上次变化了多少？

Commit 38 在**不改变既有架构**的前提下，新增一层不可变历史：

    Identity
       ├── Snapshot A → Session A
       ├── Snapshot B → Session B
       └── Snapshot C → Session C
    Snapshot A → Snapshot B → AcademicDiff

## 2. 为什么现有 StateRepository 不能承担历史

`state.py`（Commit 早期）是 **current read view / cache**：

- 每学生只有一行（`student_hash PRIMARY KEY`），`upsert` 直接覆盖；
- 存的是 ADE 派生输出（profile_json / response_json），不是 Source 层数据；
- 没有 append 顺序、没有唯一键、没有历史查询。

历史需要**另一种存储语义**：append-only、不可变、按 capture order 可重放。
因此 Commit 38 建立独立仓库，**不复用 / 不修改 student_state**。

## 3. 为什么 History 必须独立（架构）

Snapshot History 有自己的生命周期与治理约束：

- **append-only**：只插入，不更新 / 不删除（无 update / delete 方法）；
- **幂等去重**：唯一键 `(student_hash, snapshot_digest)`——同 digest 重复
  capture 返回既有记录，不产生第二条；
- **专用数据库**：只写 `data/academic_snapshots.sqlite`，绝不触碰
  knowledge_registry / knowledge_release / knowledge_audit /
  student_state（zero-change，治理库 byte-identical 由测试保证）；
- **单向依赖**：`snapshot_history → Academic Core`（历史层是 Core 的上游
  persistence，Core 对历史无感知——capture / refresh / session 全部不改变
  profile_hash / context_hash / plan_hash / explanation_hash /
  dashboard_hash，回归测试强制验证）。

## 4. 模型：AcademicSnapshotRecord

字段按职责严格分组：

| 分组 | 字段 | 说明 |
| --- | --- | --- |
| Snapshot identity | `student_hash`, `source_name` | 谁 + 哪个 source（PII-free） |
| Snapshot payload | `snapshot_digest`, `academic_snapshot` | StudentDataSnapshot 内容寻址 + canonical payload |
| Academic derived | `profile_hash`, `context_hash`, `plan_hash`, `explanation_hash`, `dashboard_hash` | Academic Core 指纹（空串 = 未计算；Refresh 不计算） |
| Lifecycle metadata | `session_id`, `captured_at`, `seq` | 只作 provenance / 排序，**绝不进入任何 hash** |

硬性规则：

- `captured_at` 只能作为 metadata，不得进入 `snapshot_digest` 或任何
  derived hash（测试强制：不同 captured_at → 同 digest / 同 diff_hash）；
- 同 `(student_hash, snapshot_digest)` → 同 `session_id`（Commit 37 算法
  原样复用，本层**不修改** session hash）；
- snapshot_digest 不同 → session_id 必然不同。

## 5. Repository：ImmutableSnapshotRepository

SQLite 单表 `academic_snapshots`：

    seq INTEGER PRIMARY KEY AUTOINCREMENT,   -- capture order（单调，永不回收）
    student_hash TEXT NOT NULL,
    source_name TEXT NOT NULL,
    snapshot_digest TEXT NOT NULL,
    session_id TEXT NOT NULL,
    captured_at TEXT NOT NULL DEFAULT '',
    academic_snapshot TEXT NOT NULL,          -- canonical JSON（PII-free）
    profile_hash / context_hash / plan_hash / explanation_hash / dashboard_hash,
    UNIQUE(student_hash, snapshot_digest)

- `add(record)` → `(record, inserted)`：`INSERT OR IGNORE`，重复 digest
  幂等命中既有记录（不覆盖、不更新）；
- `get_latest` / `get_history` / `get_snapshot` / `get_history_before` /
  `exists` / `count`：全部按 `seq`（capture order）确定性排序；
- **没有 update / delete 方法**（架构测试断言）；`captured_at` 为空时
  用 `seq` 决定 latest（插入序列），**绝不用随机 UUID**。

## 6. Service：AcademicSnapshotService

    capture(snapshot, session=None, *, source_name, captured_at, derived_hashes)
        → AcademicSnapshotRecord        # 幂等
    get_latest(student_hash)            → record | None
    get_history(student_hash)           → [record]（capture order ASC）
    get_snapshot(student_hash, digest)  → record | None
    resolve_student_snapshot(hash, digest) → StudentDataSnapshot（重建）
    refresh(student_hash, source=None)  → {status: "captured"|"unchanged", ...}

`refresh` 流程（Step 5）：

    student_hash → source registry → StudentDataSource.get_snapshot()
        → 新 StudentDataSnapshot → 与 latest.snapshot_digest 比较
        → 相同：{status: "unchanged"}（不写入）
        → 不同：capture → 保存新历史（{status: "captured"}）

Refresh **只负责**：获取新快照、判断 digest 是否变化、保存历史。
**不计算** GPA / Risk / Graduation / Planning；不自动重新规划、不通知、
不选课（Read-only Academic Core）。

## 7. Diff：AcademicSnapshotDiff

纯数据结构 + 纯函数 `compute_snapshot_diff(before, after)`：

    {student_hash, before_digest, after_digest,
     before_snapshot, after_snapshot,
     added_courses, removed_courses, changed_courses,
     credits_before, credits_after, credit_delta,
     status_before, status_after, major_before, major_after,
     snapshot_changed, diff_hash}

课程匹配（stable key，**不比较 list position**）：

1. 候选键集合 = {非空 course_id} ∪ {非空 course_name}；
2. after 课程按 after 顺序找第一个未占用的 before 配对（交集非空）——
   「course_id 从无到有」的同名课程仍配对为 changed（course_id 出现在
   changes），不误判 added + removed；
3. 两者都为空 → 仅 `#<position>` 配对（完全匿名课程，最后手段）。

changed 至少检查：course_id / course_name / credits / grade / semester /
status。diff_hash = SHA256(canonical 稳定字段)，时间无关、可复现。

**绝对禁止**：Diff 模块重新计算 GPA / Risk / Graduation / Planning。
需要前后指标时使用历史记录的 derived hashes / Academic Core 输出。

## 8. Session 集成（Commit 37 不变）

每条历史记录携带 `session_id`（Commit 37 确定性 session）：

    Snapshot A → Session A
    Snapshot B → Session B

同 digest → 同 session_id；digest 不同 → session_id 不同。本层
**不修改** Commit 37 的 session hash 算法（`compute_session_id` 单一
事实来源，模型校验记录 session_id 与 (student_hash, source_name,
snapshot_digest) 的确定性映射一致，fail-fast）。

## 9. Kernel API（薄接口，不保存 mutable history）

    get_snapshot_history(student_hash)                       → {student_hash, count, snapshots:[...]}
    get_latest_snapshot(student_hash)                        → record | None
    get_snapshot_diff(student_hash, before_digest="", after_digest="") → diff dict
    refresh_student_snapshot(student_hash, source=None)      → refresh dict

- Kernel 只做 composition：Repository / Service 持有 history；
- 懒装配：裸 kernel 构造不创建默认库（首次调用快照 API 才写）；
- diff 缺省语义：after 缺省 = 最新；before 缺省 = after 的前一条
  （首快照 → before=None，全部为 added）；显式 digest 不存在 →
  `SnapshotNotFoundError`（不吞异常）。

## 10. MCP（只读，不暴露 refresh）

新增两个**只读**工具（工具数 27 → 29）：

- `academic.get_snapshot_history`（student_hash）
- `academic.get_snapshot_diff`（student_hash + 可选 before_digest/after_digest）

**不暴露 refresh**：refresh 是状态变更操作（写入历史），MCP 默认只读展示；
Kernel / CLI 提供显式 refresh。

## 11. CLI

`scripts/academic_snapshot.py`：

    python scripts/academic_snapshot.py history STUDENT_HASH
    python scripts/academic_snapshot.py latest STUDENT_HASH
    python scripts/academic_snapshot.py diff STUDENT_HASH [BEFORE] [AFTER]
    python scripts/academic_snapshot.py refresh STUDENT_HASH [--source NAME]
    （--db PATH 可指定独立快照历史库）

refresh 必须**显式调用**，任何路径都不隐式刷新。

## 12. WebUI

不重构现有 Dashboard。只预留未来内部数据 API 能力；历史时间戳
**不出现在 dashboard**（dashboard_hash 不包含任何 history 字段，
既有 dashboard 完全不受影响）。

## 13. Security & Zero Change

- 只写 `data/academic_snapshots.sqlite`（默认
  `academic_copilot/data/academic_snapshots.sqlite`）；
- 不修改 registry / release / audit / gate / student_state（测试验证
  运行前后 SHA256 / byte-identical）；
- `snapshot_history/` 禁止 import acquisition / webui / mcp / LLM / Agent /
  RAG / Academic Core；只依赖 stdlib + identity.model + student_source；
- PII-free：只保存 student_hash + source_name + digest + 既有脱敏 payload
  （StudentDataSnapshot 已严格 PII-free，不设计第二套 sanitizer）；
- 无 TTL / 无归档 / 无压缩 / 无后台清理：append-only，全部保留。

## 14. Tests（Commit 38 新增 ≥100，实测 165）

| section | 文件 | 数量 |
| --- | --- | --- |
| A Model | test_snapshot_history_model.py | 26 |
| B Repository | test_snapshot_history_repository.py | 26 |
| C Service | test_snapshot_history_service.py | 16 |
| D Refresh | test_snapshot_history_service.py | 12 |
| E Diff Model | test_snapshot_diff.py | 16 |
| F Course Diff | test_snapshot_diff.py | 14 |
| G Kernel | test_snapshot_history_kernel.py | 12 |
| H Session integration | test_snapshot_history_kernel.py | 6 |
| I Determinism | test_snapshot_history_kernel.py | 10 |
| K Regression | test_snapshot_history_kernel.py | 6 |
| CLI | test_snapshot_history_kernel.py | 4 |
| J Security + Architecture + Zero-change | test_snapshot_history_security.py | 12 |

覆盖：first snapshot / duplicate / multiple / latest / history / unknown
student / unknown snapshot / hash deterministic / captured_at 不进 hash /
session 不变与变化 / added / removed / changed（grade/credits/status/
semester）/ major / status / unchanged / diff_hash / before==after /
missing before / missing after / append-only / no update-delete / 幂等 /
core hashes 不变 / no PII / no credentials / no network / no Intelligence /
no bypass / source selection / fixture / imported / gdmu snapshot。

## 15. Known Limitations & Exact Next Step

**本 Commit 不做（Commit 39 及以后）**：

- GPA Trend Engine / Risk Trend Engine / Graduation Trend Engine；
- Academic Timeline UI；
- Predictive model / Recommendation AI / LLM / Agent / RAG；
- 自动 refresh / 自动重新规划 / 自动通知 / 自动选课；
- Snapshot retention（TTL / 归档 / 压缩 / 后台清理）。

**Exact Next Step**：在 Diff 之上实现 **Academic Timeline View**——
把 Snapshot A → B → C 的 diff 序列聚合为「学期变化视图」
（新增课程 / 成绩提升 / 学分增长 / 状态变化时间线），
GPA / Risk / Graduation 的前后值一律复用历史记录的 derived hashes
与既有 Academic Core，绝不在 Timeline 层重新计算。

## 16. 数据流总览

    Student（student_hash）
        ↓ StudentDataSource（fixture / imported / gdmu）
    StudentDataSnapshot A ──capture──▶ AcademicSnapshotRecord A（seq 1）
        ↓ AcademicSession（Commit 37）  session_id_A（identity + digest_A）
    StudentDataSnapshot B ──capture──▶ AcademicSnapshotRecord B（seq 2）
        ↓                                          session_id_B（digest_B ≠ digest_A）
    StudentDataSnapshot C ──capture──▶ AcademicSnapshotRecord C（seq 3）
        ↓
    AcademicDiff（B vs C）：added / removed / changed courses
        + credits_delta + status_before/after + major_before/after
        + snapshot_changed + diff_hash（确定性，纯数据层）

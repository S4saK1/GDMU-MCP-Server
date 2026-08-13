# ACADEMIC_TIMELINE — Academic Timeline View

> Commit 39：在 Commit 38 的 Immutable Snapshot History + AcademicSnapshotDiff
> 之上，把「Snapshot A → Snapshot B → Snapshot C」组织成用户可理解的
> **Academic Timeline**，让 Academic Copilot 回答：「我的学业状态是怎么
> 一步一步变化的？」
>
> 核心原则：**Timeline ≠ Diff ≠ Intelligence**。Timeline 是纯只读的
> Derived Read Model——只做 diff 数据的模板化呈现，**不实现任何新的
> Intelligence Engine**（GPA/Risk/Graduation Trend 属 Commit 40+）。

---

## 1. Timeline 为什么存在

Commit 38 的 Snapshot History 是**数据层**资产：digest / diff 是给机器
看的。用户需要的是「发生了什么」——新增了哪些课、成绩怎么变、学分涨了
多少、学籍状态何时变化。Academic Timeline 把历史的差异序列翻译成
**用户可读的事件**（title / summary / details 模板），并给出确定性
`timeline_hash` 作为整条历史的指纹。

## 2. Timeline 与 Snapshot History 的区别

| 维度 | Snapshot History（Commit 38） | Academic Timeline（Commit 39） |
| --- | --- | --- |
| 角色 | **Source of Truth**（唯一存储） | **Derived Read Model**（每次查询动态构建） |
| 持久化 | SQLite（append-only） | 无（不写第二个 DB，从历史实时生成） |
| 语义 | 原始数据 + 数据层差异 | 用户可读事件（7 种类型） |
| 写入 | capture / refresh | **零写入**（只读 repository.get_history） |

Timeline 绝不修改 snapshot_history DB：不 update / 不 delete / 不重新
capture / 不 refresh / 不调用 acquisition（测试：查询前后 DB byte-identical）。

## 3. Timeline 与 Dashboard 的区别

- Dashboard = **当前状态**视图（学分 / GPA / 风险 / 建议，全部回声
  Academic Core）；
- Timeline = **变化历史**视图（只有 7 种数据层事件，无指标、无建议）；
- Timeline **不进入 dashboard_hash**——dashboard_hash 五元组
  （student_hash + profile/context/plan/explanation hash）零漂移。

## 4. Timeline 与 Intelligence 的区别

Timeline 只允许写：「完成 3 门课程」「学分 +6.0」「成绩 72 → 86」。
**禁止**写：「你最近学习状态变好了」「GPA 提升 0.3」「转专业成功」
「因此已经毕业」——除非该句直接来自既有 Explanation 层。
GPA Trend / Risk Trend / Graduation Trend / Prediction / LLM summary
全部属于 Commit 40+。

## 5. 事件类型（Enum）

| event_type | 触发条件 | details |
| --- | --- | --- |
| SNAPSHOT_CAPTURED | 每个 Snapshot（定位用） | {snapshot_digest, session_id, seq} |
| COURSE_ADDED | diff.added_courses | 课程全字段（course_id/name/credits/grade/semester/status） |
| COURSE_REMOVED | diff.removed_courses | 课程全字段 |
| COURSE_CHANGED | diff.changed_courses（逐课程） | {course_id, course_name, changes: {field: {before, after}}}——只含实际变化字段 |
| CREDIT_CHANGED | credits_before ≠ credits_after | {before, after, delta}（纯减法，不推导风险） |
| STATUS_CHANGED | status_before ≠ status_after | {before, after}（如 ACTIVE → GRADUATED，不解释毕业） |
| MAJOR_CHANGED | major 或 major_code 变化 | {major_before, major_after, major_code_before, major_code_after}（不解释转专业） |

生成顺序（每对 A→B，确定性）：COURSE_ADDED → COURSE_REMOVED →
COURSE_CHANGED → CREDIT_CHANGED → STATUS_CHANGED → MAJOR_CHANGED →
SNAPSHOT_CAPTURED。**首快照只生成 SNAPSHOT_CAPTURED**（建立基线，
不把首快照的全部课程标为 added）。

## 6. Event Hash

    event_hash = SHA256(student_hash, snapshot_digest, event_type,
                        canonical(details))

- **不含 captured_at / generated_at / 随机 UUID**；
- 同输入必然同 event_hash；captured_at 只是显示 metadata；
- `event_id` = SHA256(全稳定字段含 title/summary/before/after)——
  同内容必然同 id（也是时间无关）。

## 7. Timeline Hash

    timeline_hash = SHA256(canonical(student_hash, ordered [event_hash, ...]))

- 同一历史 → 相同 timeline_hash；
- 仅时间 metadata 改变（captured_at）→ **不变**；
- 新增 Snapshot → 事件序列变化 → timeline_hash 变化；
- 删除不允许（Snapshot History append-only）；顺序敏感（事件顺序变化
  → hash 变化）。

## 8. Snapshot A → B → C

    Snapshot A（seq 1）──capture──▶ SNAPSHOT_CAPTURED(A)         [基线]
    Snapshot B（seq 2）──capture──▶ COURSE_ADDED / COURSE_CHANGED
                                   / CREDIT_CHANGED → SNAPSHOT_CAPTURED(B)
    Snapshot C（seq 3）──capture──▶ STATUS_CHANGED / MAJOR_CHANGED
                                   → SNAPSHOT_CAPTURED(C)

CLI 展示（按 captured_at 月份分组，新→旧）：

    ## 2026-07
    ### STATUS_CHANGED
    学籍状态变化：ACTIVE → GRADUATED
    ### SNAPSHOT_CAPTURED
    学业快照：第 3 次学业快照已捕获
    ## 2026-01
    ### COURSE_ADDED
    新增课程：高数（+4 学分）
    ...

## 9. 查询接口

Kernel（薄接口，只做 composition）：

    get_academic_timeline(student_hash)          → {student_hash, event_count,
                                                     events, timeline_hash}
    get_recent_academic_events(student_hash, limit=10) → 时间尾部子集

Service：

    get_timeline(student_hash)
    get_recent_events(student_hash, limit)      # limit ≥ 1
    get_between(student_hash, start, end)       # seq 区间；end=0 → 无上界

MCP（只读，**无 refresh / 无 source switching / 无 write**）：

    academic.get_academic_timeline（student_hash + 可选 limit）

CLI：

    python scripts/academic_timeline.py timeline STUDENT_HASH [--json]
    python scripts/academic_timeline.py recent STUDENT_HASH [--limit 10] [--json]

## 10. Security

- `timeline/` 禁止 import acquisition / webui server / mcp / kernel / LLM /
  Agent / RAG / requests / urllib.request / socket / http.client；
  只依赖 stdlib + snapshot_history（repository/diff/model）+
  student_source.model + 本包；
- Timeline 查询前后 `academic_snapshots.sqlite` byte-identical；治理库
  （registry / release / audit / gate / student_state）byte-identical；
- 零 PII / 零凭据 / 零网络 / 零 Intelligence 逻辑（测试断言源码 token）；
- 懒装配：裸 kernel 构造不创建任何 DB。

## 11. 不自动推理

Timeline 只有数据事件，没有推荐 / 趋势 / 预测 / 总结。`STATUS_CHANGED`
报告「ACTIVE → GRADUATED」但不写「已毕业」；`CREDIT_CHANGED` 报告
「学分 +6」但不写「学业改善」。毕业判断仍只回声 ADE；学业解释仍只来自
Commit 27 Explanation 层。

## 12. 下一步（Commit 40+）

**GPA / Risk / Graduation Trend Engine**：把 Timeline 事件序列 + 历史
记录中的 derived hashes（profile/context/plan/explanation hash）聚合为
趋势视图。边界不变：Trend 层也只复用既有 Academic Core 输出，绝不重新
实现 GPA / 风险 / 毕业计算；Prediction / Forecast / AI Summary 更晚。

## 架构总览

    Snapshot History（Commit 38，Source of Truth）
        ↓ 只读：get_history → diff(A,B) → 事件模板
    Academic Timeline（Commit 39，Derived Read Model）
        ↓
    Timeline View（formatter / CLI / MCP / kernel dict）
        ↓
    Dashboard/UI（Commit 40+ 可选展示，不进入 dashboard_hash）

    Timeline
        ↓（禁止）
    Intelligence

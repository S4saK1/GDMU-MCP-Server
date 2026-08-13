"""AcademicSnapshotDiff — 两个 Academic Snapshot 的数据层差异（Commit 38）。

纯数据结构 + 纯函数比较：

    Snapshot A（before）  ──┐
                           ├─→ AcademicSnapshotDiff（added / removed /
    Snapshot B（after）   ──┘    changed courses + credits/status/major 变化）

**绝对禁止重新计算 Intelligence**：本模块不计算 GPA / Risk / Graduation /
Planning。如果将来需要「GPA before/after」，必须使用既有层的确定性输出
（AcademicSnapshotRecord 的 derived hashes / Academic Core），**绝不在此
重新实现**。Diff 只做数据层差异比较。

课程差异（stable key，不比较 list position）：
1. 优先 `course_id`（Source 契约的主键语义）；
2. `course_id` 为空 → 显式 fallback `course_name`（strip 后比较）；
3. 两者都为空 → 显式 fallback `#<position>`（该快照课程列表内位置，
   仅当课程既无 ID 也无名称时的最后手段——**明确定义，不猜测**）。

匹配规则（course_id 从无到有时不误判）：
- 每门课的**候选键集合** = {非空 course_id} ∪ {非空 course_name}
  （全空 → {#position}）；
- after 课程按 after 顺序找第一个未占用的 before 配对（候选键集合
  交集非空）——「course_id 从无到有」的同名课程仍配对为 changed
  （course_id 出现在 changes），而不是 added + removed；
- 完全匿名课程（无 id 无 name）仅按 #position 配对（最后手段）。

changed 至少检查：course_id / course_name / credits / grade / semester /
status（逐字段比较，收集变化字段名）。

全部输出 deterministic：
- added / removed 按快照内原始顺序（快照本身确定性）；
- changed 按 before 快照内原始顺序（交集过滤）；
- diff_hash = SHA256(canonical 稳定字段)——无时间、无随机、无 PII。

本模块只依赖 stdlib + student_source.model（SourceCourseRecord / 状态
常量）；不 import identity / repository / service / Academic Core。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from academic_copilot.snapshot_history.errors import InvalidSnapshotRecordError

__all__ = [
    "CHANGED_FIELDS",
    "AcademicSnapshotDiff",
    "compute_snapshot_diff",
    "course_stable_key",
]

# student_hash 形态（与全项目同口径）
_HEX_HASH = re.compile(r"^[0-9a-fA-F]{16,64}$")

# changed 至少检查的字段（spec：course_id/course_name/credits/grade/semester/status）
CHANGED_FIELDS = (
    "course_id",
    "course_name",
    "credits",
    "grade",
    "semester",
    "status",
)


def _canonical_json(value: Any) -> str:
    """确定性 JSON：sort_keys + ensure_ascii=False（与既有层同风格）。"""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _sha256(seed: Any) -> str:
    """确定性 64-hex 摘要（canonical JSON + sha256）。"""
    return hashlib.sha256(_canonical_json(seed).encode("utf-8")).hexdigest()


def course_stable_key(course: Any, position: int = 0) -> str:
    """课程的 stable key（显式 fallback 链，绝不比较 list position）。

    1. course_id（非空）→ 原样（strip）；
    2. 否则 course_name（非空）→ strip；
    3. 否则 `#<position>`（既无 ID 也无名称——明确定义，不猜）。

    `course` 为 SourceCourseRecord 鸭子（.course_id / .course_name）。
    """
    course_id = str(getattr(course, "course_id", "") or "").strip()
    if course_id:
        return course_id
    course_name = str(getattr(course, "course_name", "") or "").strip()
    if course_name:
        return course_name
    return f"#{int(position)}"


def _course_to_dict(course: Any) -> dict:
    """课程 → dict（to_dict 优先；鸭子兜底）。"""
    to_dict = getattr(course, "to_dict", None)
    if callable(to_dict):
        data = to_dict()
        if isinstance(data, dict):
            return dict(data)
    return {
        "course_id": str(getattr(course, "course_id", "") or ""),
        "course_name": str(getattr(course, "course_name", "") or ""),
        "credits": float(getattr(course, "credits", 0.0) or 0.0),
        "grade": getattr(course, "grade", None),
        "semester": getattr(course, "semester", None),
        "status": str(getattr(course, "status", "") or ""),
    }


def _field_changed(field_name: str, before: Any, after: Any) -> bool:
    """单字段比较（None-safe；credits 按 2 位小数归一）。"""
    if field_name == "credits":
        b = round(float(before or 0.0), 2)
        a = round(float(after or 0.0), 2)
        return b != a
    return before != after


def _snapshot_field(snapshot: Any, field_name: str, default: Any = "") -> Any:
    value = getattr(snapshot, field_name, None)
    if value is None:
        return default
    return value


@dataclass(frozen=True)
class AcademicSnapshotDiff:
    """两个快照之间的数据层差异（纯数据结构，全部字段 deterministic）。

    Attributes:
        student_hash: 学生标识（from before/after，二者必须一致）。
        before_digest / after_digest: 前后快照 digest（缺失侧为 ""）。
        before_snapshot / after_snapshot: 前后快照 payload dict
            （缺失侧为 None；首快照 → before None，全部为 added）。
        added_courses: after 新增课程 dict（after 原始顺序）。
        removed_courses: before 移除课程 dict（before 原始顺序）。
        changed_courses: 交集课程中字段变化的 [{course_key, before,
            after, changes}]（before 原始顺序；changes 为 CHANGED_FIELDS
            子集，确定性）。
        credits_before / credits_after / credit_delta: 已获学分
            （回声 snapshot.credits_earned——Source 层既有语义，非 GPA）。
        status_before / status_after: 学籍状态（current_status）。
        major_before / major_after: 专业名。
        snapshot_changed: digest 是否变化（缺失侧 → True）。
        diff_hash: SHA256(canonical 稳定字段)，时间无关、可复现。
    """

    student_hash: str
    before_digest: str = ""
    after_digest: str = ""
    before_snapshot: dict | None = None
    after_snapshot: dict | None = None
    added_courses: tuple = field(default_factory=tuple)
    removed_courses: tuple = field(default_factory=tuple)
    changed_courses: tuple = field(default_factory=tuple)
    credits_before: float = 0.0
    credits_after: float = 0.0
    credit_delta: float = 0.0
    status_before: str = ""
    status_after: str = ""
    major_before: str = ""
    major_after: str = ""
    snapshot_changed: bool = False
    diff_hash: str = ""

    def __post_init__(self):
        if not _HEX_HASH.fullmatch(str(self.student_hash or "")):
            raise InvalidSnapshotRecordError(
                "student_hash 必须为确定性 hex 哈希（16-64 hex）"
            )
        object.__setattr__(self, "added_courses", tuple(self.added_courses))
        object.__setattr__(self, "removed_courses", tuple(self.removed_courses))
        object.__setattr__(self, "changed_courses", tuple(self.changed_courses))
        if not self.diff_hash:
            object.__setattr__(
                self,
                "diff_hash",
                _sha256(
                    {
                        "student_hash": self.student_hash,
                        "before_digest": self.before_digest,
                        "after_digest": self.after_digest,
                        "added_courses": self.added_courses,
                        "removed_courses": self.removed_courses,
                        "changed_courses": self.changed_courses,
                        "credits_before": self.credits_before,
                        "credits_after": self.credits_after,
                        "credit_delta": self.credit_delta,
                        "status_before": self.status_before,
                        "status_after": self.status_after,
                        "major_before": self.major_before,
                        "major_after": self.major_after,
                        "snapshot_changed": self.snapshot_changed,
                    }
                ),
            )

    def to_dict(self) -> dict:
        """确定性输出（字段序固定；diff_hash 时间无关）。"""
        return {
            "student_hash": self.student_hash,
            "before_digest": self.before_digest,
            "after_digest": self.after_digest,
            "before_snapshot": self.before_snapshot,
            "after_snapshot": self.after_snapshot,
            "added_courses": list(self.added_courses),
            "removed_courses": list(self.removed_courses),
            "changed_courses": list(self.changed_courses),
            "credits_before": self.credits_before,
            "credits_after": self.credits_after,
            "credit_delta": self.credit_delta,
            "status_before": self.status_before,
            "status_after": self.status_after,
            "major_before": self.major_before,
            "major_after": self.major_after,
            "snapshot_changed": self.snapshot_changed,
            "diff_hash": self.diff_hash,
        }


def compute_snapshot_diff(
    before: Any | None, after: Any | None
) -> AcademicSnapshotDiff:
    """before/after StudentDataSnapshot（鸭子）→ AcademicSnapshotDiff。

    - before 或 after 可为 None（首快照 / 全移除）：缺失侧课程为空，
      另一侧全部为 added / removed（**不猜中间态**）；
    - 二者都存在时校验 student_hash 一致（不一致 → 抛错，禁止跨学生比较）；
    - 纯数据比较：**不计算 GPA / Risk / Graduation / Planning**；
    - 输出全部 deterministic（顺序 + diff_hash 可复现）。
    """
    if before is None and after is None:
        raise InvalidSnapshotRecordError("diff 至少需要一个快照（before 或 after）")

    student_hash = _snapshot_field(after, "student_hash", "") or _snapshot_field(
        before, "student_hash", ""
    )
    if not _HEX_HASH.fullmatch(str(student_hash or "")):
        raise InvalidSnapshotRecordError(
            "快照 student_hash 缺失或非法（16-64 hex）"
        )
    if (
        before is not None
        and after is not None
        and _snapshot_field(before, "student_hash", "") != student_hash
    ):
        raise InvalidSnapshotRecordError(
            "before/after 属于不同学生，禁止跨学生 diff"
        )

    before_courses = _ordered_courses(before)
    after_courses = _ordered_courses(after)
    added, removed, changed = _match_courses(before_courses, after_courses)

    credits_before = (
        round(float(_snapshot_field(before, "credits_earned", 0.0)), 2)
        if before is not None
        else 0.0
    )
    credits_after = (
        round(float(_snapshot_field(after, "credits_earned", 0.0)), 2)
        if after is not None
        else 0.0
    )
    before_digest = _digest_of(before)
    after_digest = _digest_of(after)
    snapshot_changed = before_digest != after_digest

    return AcademicSnapshotDiff(
        student_hash=student_hash,
        before_digest=before_digest,
        after_digest=after_digest,
        before_snapshot=_payload_of(before),
        after_snapshot=_payload_of(after),
        added_courses=tuple(added),
        removed_courses=tuple(removed),
        changed_courses=tuple(changed),
        credits_before=credits_before,
        credits_after=credits_after,
        credit_delta=round(credits_after - credits_before, 2),
        status_before=str(_snapshot_field(before, "current_status", "") or ""),
        status_after=str(_snapshot_field(after, "current_status", "") or ""),
        major_before=str(_snapshot_field(before, "major", "") or ""),
        major_after=str(_snapshot_field(after, "major", "") or ""),
        snapshot_changed=snapshot_changed,
    )


# ── 内部 ─────────────────────────────────────────────────


def _candidate_keys(course: Any, position: int) -> frozenset:
    """课程的候选标识键集合（匹配用，非展示用 stable key）。

    - course_id（非空）与 course_name（非空）都作为候选键——这样
      「course_id 从无到有」的同一门课（name 相同）仍能配对为 changed
      （course_id 出现在 changes 里），而不是误判 added + removed；
    - 两者都为空 → 仅 `#<position>`（该快照内位置，最后手段——
      仅用于完全匿名课程，明确定义，不猜）。
    """
    keys = set()
    course_id = str(getattr(course, "course_id", "") or "").strip()
    if course_id:
        keys.add(course_id)
    course_name = str(getattr(course, "course_name", "") or "").strip()
    if course_name:
        keys.add(course_name)
    if not keys:
        keys.add(f"#{int(position)}")
    return frozenset(keys)


def _match_courses(before_courses: tuple, after_courses: tuple) -> tuple:
    """课程匹配：added / removed / changed（全部确定性）。

    - 候选键集合交集匹配：after 课程按 after 顺序逐门找第一个未占用的
      before 配对（交集非空）；匹配后 before 侧占位，避免重复配对；
    - 未匹配的 after → added（after 原始顺序）；
    - 未匹配的 before → removed（before 原始顺序）；
    - 匹配对做逐字段比较（CHANGED_FIELDS），变化 → changed（before 原始
      顺序；course_key 用 course_stable_key——优先 id，其次 name，
      最后 #position）；
    - 完全匿名课程（无 id 无 name）用 #position 配对——仅限最后手段。
    """
    added: list[dict] = []
    removed: list[dict] = []
    changed: list[dict] = []
    used_before: set[int] = set()
    after_keys = [
        _candidate_keys(c, i) for i, c in enumerate(after_courses)
    ]
    before_keys = [
        _candidate_keys(c, i) for i, c in enumerate(before_courses)
    ]
    for i, after_key_set in enumerate(after_keys):
        match = -1
        for j in range(len(before_courses)):
            if j in used_before:
                continue
            if after_key_set & before_keys[j]:
                match = j
                break
        if match == -1:
            added.append(_course_to_dict(after_courses[i]))
            continue
        used_before.add(match)
        before_course = before_courses[match]
        fields = [
            f
            for f in CHANGED_FIELDS
            if _field_changed(f, _get(before_course, f), _get(after_courses[i], f))
        ]
        if fields:
            changed.append(
                {
                    "course_key": course_stable_key(before_course, match),
                    "before": _course_to_dict(before_course),
                    "after": _course_to_dict(after_courses[i]),
                    "changes": fields,
                }
            )
    for j, before_course in enumerate(before_courses):
        if j not in used_before:
            removed.append(_course_to_dict(before_course))
    return tuple(added), tuple(removed), tuple(changed)


def _ordered_courses(snapshot: Any | None) -> tuple:
    """快照课程序列（None → 空元组；保持快照内原始顺序）。"""
    if snapshot is None:
        return ()
    return tuple(getattr(snapshot, "completed_courses", ()) or ())


def _get(course: Any, field_name: str) -> Any:
    return getattr(course, field_name, None)


def _digest_of(snapshot: Any | None) -> str:
    if snapshot is None:
        return ""
    digest_fn = getattr(snapshot, "digest", None)
    return str(digest_fn() or "") if callable(digest_fn) else ""


def _payload_of(snapshot: Any | None) -> dict | None:
    if snapshot is None:
        return None
    to_dict = getattr(snapshot, "to_dict", None)
    if not callable(to_dict):
        return None
    data = to_dict()
    return dict(data) if isinstance(data, dict) else None

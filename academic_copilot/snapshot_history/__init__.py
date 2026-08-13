"""Academic Snapshot History Layer（Commit 38）——不可变历史 + Refresh + Diff。

把 Academic Copilot 从「当前学业状态」升级为「可追踪的 Academic State」：

    StudentIdentity
        ↓
    AcademicSession（Commit 37：identity + snapshot_digest）
        ↓
    AcademicSnapshotRecord（identity + payload + derived + lifecycle）
        ↓
    ImmutableSnapshotRepository（append-only SQLite，
        默认 data/academic_snapshots.sqlite）
        ↓
    AcademicSnapshotService（capture / get_latest / get_history /
        get_snapshot / refresh）

        Snapshot A ──┐
        Snapshot B ──┼─→ AcademicSnapshotDiff（added / removed /
        Snapshot C ──┘    changed courses + credits/status/major 变化）

架构边界（单向依赖，绝无反向）：

    Snapshot History（snapshot_history）
        ↓
    Academic Core（Profile → Context → Planning → Explanation → Dashboard）

- 本包只依赖 stdlib + identity.model + student_source 家族（model /
  registry / factory / errors）+ 本包内部；**禁止 import** acquisition /
  webui / mcp / context / planning / explanation / dashboard /
  intelligence / student_profile / ADE / LLM / Agent / RAG；
- **不计算 GPA / Risk / Graduation / Planning**——派生哈希（profile_hash
  等）由 Kernel composition 按需计算后传入，Repository 内部零计算；
- **captured_at / session_id / seq 是 lifecycle metadata**，绝不进入
  snapshot_digest 或任何 derived hash；
- 历史 append-only、幂等去重、无 update / delete；
- PII-free：只保存 student_hash + source_name + digest + 既有脱敏 payload，
  不设计第二套 sanitizer。

- errors.py    SnapshotHistoryError 体系（INVALID_SNAPSHOT_RECORD /
               SNAPSHOT_NOT_FOUND）
- model.py     AcademicSnapshotRecord（frozen、确定性、PII-free）
- repository.py ImmutableSnapshotRepository（append-only，幂等）
- service.py   AcademicSnapshotService（capture / 查询 / refresh）
- diff.py      AcademicSnapshotDiff（纯数据差异，stable course key）
"""

from academic_copilot.snapshot_history.diff import (
    CHANGED_FIELDS,
    AcademicSnapshotDiff,
    compute_snapshot_diff,
    course_stable_key,
)
from academic_copilot.snapshot_history.errors import (
    INVALID_SNAPSHOT_RECORD,
    SNAPSHOT_NOT_FOUND,
    InvalidSnapshotRecordError,
    SnapshotHistoryError,
    SnapshotNotFoundError,
)
from academic_copilot.snapshot_history.model import (
    DERIVED_HASH_FIELDS,
    AcademicSnapshotRecord,
)
from academic_copilot.snapshot_history.repository import (
    DEFAULT_SNAPSHOT_DB,
    ImmutableSnapshotRepository,
)
from academic_copilot.snapshot_history.service import AcademicSnapshotService

__all__ = [
    "CHANGED_FIELDS",
    "DEFAULT_SNAPSHOT_DB",
    "DERIVED_HASH_FIELDS",
    "INVALID_SNAPSHOT_RECORD",
    "SNAPSHOT_NOT_FOUND",
    "AcademicSnapshotDiff",
    "AcademicSnapshotRecord",
    "AcademicSnapshotService",
    "ImmutableSnapshotRepository",
    "InvalidSnapshotRecordError",
    "SnapshotHistoryError",
    "SnapshotNotFoundError",
    "compute_snapshot_diff",
    "course_stable_key",
]

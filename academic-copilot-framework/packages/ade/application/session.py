"""Student session - ADE Stage 5.6 (ADR-0031).

Resolves 'user opened the system -> what is the current state?'.
Contains only hashes, never PII.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True, eq=False)
class StudentSession:
    """Frozen session bound to one student state snapshot."""

    student_hash: str
    snapshot_hash: str
    created_from: str
    context_hash: str
    session_id: str = ""
    session_hash: str = ""

    def __post_init__(self):
        if not self.session_hash:
            seed = {
                "student_hash": self.student_hash,
                "snapshot_hash": self.snapshot_hash,
                "created_from": self.created_from,
                "context_hash": self.context_hash,
            }
            session_hash = hashlib.sha256(
                _canonical_json(seed).encode("utf-8")
            ).hexdigest()
            object.__setattr__(self, "session_hash", session_hash)
        if not self.session_id:
            object.__setattr__(self, "session_id", self.session_hash[:16])

    def to_dict(self) -> dict:
        return {
            "student_hash": self.student_hash,
            "snapshot_hash": self.snapshot_hash,
            "created_from": self.created_from,
            "context_hash": self.context_hash,
            "session_id": self.session_id,
            "session_hash": self.session_hash,
        }

    def digest(self) -> str:
        return self.session_hash

    def __eq__(self, other):
        return isinstance(other, StudentSession) and self.session_hash == other.session_hash

    def __hash__(self):
        return int(self.session_hash, 16)

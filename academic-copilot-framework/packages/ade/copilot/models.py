"""Copilot query model - ADE Stage 5.5 (ADR-0030)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from .intent import QueryIntent


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True, eq=False)
class CopilotQuery:
    """Frozen user query routed to one domain intent."""

    query_id: str
    student_hash: str
    intent: QueryIntent
    parameters: dict = field(default_factory=dict)
    query_hash: str = ""

    def __post_init__(self):
        if not self.query_hash:
            seed = {
                "student_hash": self.student_hash,
                "intent": (
                    self.intent.value if hasattr(self.intent, "value") else str(self.intent)
                ),
                "parameters": self.parameters,
            }
            query_hash = hashlib.sha256(
                _canonical_json(seed).encode("utf-8")
            ).hexdigest()
            object.__setattr__(self, "query_hash", query_hash)

    def to_dict(self) -> dict:
        return {
            "query_id": self.query_id,
            "student_hash": self.student_hash,
            "intent": (
                self.intent.value if hasattr(self.intent, "value") else str(self.intent)
            ),
            "parameters": dict(self.parameters),
            "query_hash": self.query_hash,
        }

    def digest(self) -> str:
        return self.query_hash

    def __eq__(self, other):
        return isinstance(other, CopilotQuery) and self.query_hash == other.query_hash

    def __hash__(self):
        return int(self.query_hash, 16)

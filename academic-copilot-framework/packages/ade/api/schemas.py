"""API schema models - ADE Stage 5.6 (ADR-0031).

Interface-only dataclasses; framework-free by design.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True, eq=False)
class ApiRequest:
    """Unified request: student_hash + natural-language query."""

    student_hash: str
    query: str
    intent: str = ""
    parameters: dict = field(default_factory=dict)
    request_id: str = ""
    request_hash: str = ""

    def __post_init__(self):
        if not self.request_hash:
            seed = {
                "student_hash": self.student_hash,
                "query": self.query,
                "intent": self.intent,
                "parameters": self.parameters,
            }
            request_hash = hashlib.sha256(
                _canonical_json(seed).encode("utf-8")
            ).hexdigest()
            object.__setattr__(self, "request_hash", request_hash)
        if not self.request_id:
            object.__setattr__(self, "request_id", self.request_hash[:16])

    def to_dict(self) -> dict:
        return {
            "student_hash": self.student_hash,
            "query": self.query,
            "intent": self.intent,
            "parameters": dict(self.parameters),
            "request_id": self.request_id,
            "request_hash": self.request_hash,
        }

    def digest(self) -> str:
        return self.request_hash

    def __eq__(self, other):
        return isinstance(other, ApiRequest) and self.request_hash == other.request_hash

    def __hash__(self):
        return int(self.request_hash, 16)


@dataclass(frozen=True, eq=False)
class ApiResponse:
    """Unified response contract."""

    status: str = ""
    summary: str = ""
    facts: tuple = ()
    evidence: tuple = ()
    actions: tuple = ()
    hash: str = ""

    def __post_init__(self):
        object.__setattr__(self, "facts", tuple(self.facts))
        object.__setattr__(self, "evidence", tuple(self.evidence))
        object.__setattr__(self, "actions", tuple(self.actions))

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "summary": self.summary,
            "facts": list(self.facts),
            "evidence": list(self.evidence),
            "actions": list(self.actions),
            "hash": self.hash,
        }

    def digest(self) -> str:
        return self.hash

    def __eq__(self, other):
        return isinstance(other, ApiResponse) and self.to_dict() == other.to_dict()

    def __hash__(self):
        return int(self.hash or 0, 16)

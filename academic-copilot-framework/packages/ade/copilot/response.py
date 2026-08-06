"""Copilot response model - ADE Stage 5.5 (ADR-0030).

Every answer carries facts, evidence, sources, and the underlying decision.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True, eq=False)
class CopilotResponse:
    """Frozen, evidence-backed copilot answer."""

    type: str = ""
    summary: str = ""
    facts: tuple = ()
    evidence: tuple = ()
    actions: tuple = ()
    sources: tuple = ()
    decision: dict = field(default_factory=dict)
    query_id: str = ""
    response_id: str = ""
    response_hash: str = ""

    def __post_init__(self):
        object.__setattr__(self, "facts", tuple(self.facts))
        object.__setattr__(self, "evidence", tuple(self.evidence))
        object.__setattr__(self, "actions", tuple(self.actions))
        object.__setattr__(self, "sources", tuple(self.sources))
        if not self.response_hash:
            seed = {
                "type": self.type,
                "summary": self.summary,
                "facts": list(self.facts),
                "evidence": list(self.evidence),
                "actions": list(self.actions),
                "sources": list(self.sources),
                "decision": self.decision,
                "query_id": self.query_id,
            }
            response_hash = hashlib.sha256(
                _canonical_json(seed).encode("utf-8")
            ).hexdigest()
            object.__setattr__(self, "response_hash", response_hash)
        if not self.response_id:
            object.__setattr__(self, "response_id", self.response_hash[:16])

    def to_dict(self) -> dict:
        return {
            "response_id": self.response_id,
            "type": self.type,
            "summary": self.summary,
            "facts": list(self.facts),
            "evidence": list(self.evidence),
            "actions": list(self.actions),
            "sources": list(self.sources),
            "decision": dict(self.decision),
            "query_id": self.query_id,
            "response_hash": self.response_hash,
        }

    def digest(self) -> str:
        return self.response_hash

    def __eq__(self, other):
        return isinstance(other, CopilotResponse) and self.response_hash == other.response_hash

    def __hash__(self):
        return int(self.response_hash, 16)

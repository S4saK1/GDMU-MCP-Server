"""Tests: Stage 5.5 - Copilot query domain model (ADR-0030)."""

import json
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from copilot.intent import QueryIntent
from copilot.models import CopilotQuery


def _query(**overrides):
    values = {
        "query_id": "q-001",
        "student_hash": "a" * 64,
        "intent": QueryIntent.GRADUATION_STATUS,
        "parameters": {},
    }
    values.update(overrides)
    return CopilotQuery(**values)


def test_intent_enum_has_six_values():
    assert {i.value for i in QueryIntent} == {
        "GRADUATION_STATUS",
        "RISK_EXPLANATION",
        "MISSING_REQUIREMENTS",
        "WHAT_IF_ANALYSIS",
        "RECOVERY_PLAN",
        "PROGRESS_SUMMARY",
    }


def test_query_is_frozen():
    query = _query()
    with pytest.raises(FrozenInstanceError):
        query.student_hash = "b" * 64


def test_query_hash_deterministic():
    q1 = _query()
    q2 = _query()
    assert q1.query_hash == q2.query_hash
    assert hash(q1) == hash(q2)


def test_query_parameters_affect_hash():
    q1 = _query(parameters={"operations": [{"type": "ADD_COURSE", "course": "X"}]})
    q2 = _query()
    assert q1.query_hash != q2.query_hash


def test_query_to_dict_json_serializable():
    query = _query(parameters={"deadline": "2027_spring"})
    payload = query.to_dict()
    json.dumps(payload, ensure_ascii=False)
    assert payload["intent"] == "GRADUATION_STATUS"
    assert payload["query_hash"] == query.query_hash


def test_query_digest_equals_query_hash():
    query = _query()
    assert query.digest() == query.query_hash


def test_query_equality_by_hash():
    q1 = _query()
    q2 = _query()
    assert q1 == q2
    assert q1 != _query(parameters={"x": 1})

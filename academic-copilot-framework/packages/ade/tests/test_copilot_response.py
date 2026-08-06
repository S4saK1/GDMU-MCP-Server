"""Tests: Stage 5.5 - Copilot response model (ADR-0030)."""

import json
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from copilot.response import CopilotResponse


def _response(**overrides):
    values = {
        "type": "GRADUATION_STATUS",
        "summary": "当前无法毕业",
        "facts": ("缺少毕业实习",),
        "evidence": ({"type": "audit_status", "source": "audit_snapshot"},),
        "actions": (),
        "sources": ({"kind": "audit_snapshot", "id": "s" * 16},),
        "decision": {"status": "FAIL"},
        "query_id": "q-001",
    }
    values.update(overrides)
    return CopilotResponse(**values)


def test_response_to_dict_json_serializable():
    response = _response()
    payload = response.to_dict()
    json.dumps(payload, ensure_ascii=False)
    assert payload["type"] == "GRADUATION_STATUS"
    assert payload["response_hash"] == response.response_hash


def test_response_hash_deterministic():
    r1 = _response()
    r2 = _response()
    assert r1.response_hash == r2.response_hash
    assert hash(r1) == hash(r2)


def test_response_is_frozen():
    response = _response()
    with pytest.raises(FrozenInstanceError):
        response.summary = "x"


def test_response_id_derived_from_hash():
    response = _response()
    assert response.response_id == response.response_hash[:16]


def test_response_equality_by_hash():
    assert _response() == _response()
    assert _response() != _response(summary="different")

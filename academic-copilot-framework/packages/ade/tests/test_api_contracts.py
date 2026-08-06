"""Tests: Stage 5.6 - API contracts (no FastAPI, interface models only)."""

import inspect
import json
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.contracts import (
    request_from_dict,
    request_to_query,
    response_from_copilot,
    response_to_dict,
)
from api.schemas import ApiRequest, ApiResponse
from copilot.intent import QueryIntent
from copilot.response import CopilotResponse


def test_api_request_model():
    request = ApiRequest(student_hash="a" * 64, query="毕业审核")
    assert request.student_hash == "a" * 64
    assert request.query == "毕业审核"
    assert request.request_hash
    with pytest.raises(FrozenInstanceError):
        request.query = "x"


def test_request_from_dict():
    request = request_from_dict({"student_hash": "a" * 64, "query": "毕业审核"})
    assert isinstance(request, ApiRequest)
    assert request.query == "毕业审核"


def test_request_hash_deterministic():
    r1 = request_from_dict({"student_hash": "a" * 64, "query": "毕业审核"})
    r2 = request_from_dict({"student_hash": "a" * 64, "query": "毕业审核"})
    assert r1.request_hash == r2.request_hash


def test_api_response_contract_keys():
    response = ApiResponse(
        status="FAIL",
        summary="当前无法毕业",
        facts=("缺少毕业实习",),
        evidence=({"type": "audit_status"},),
        actions=(),
        hash="h" * 64,
    )
    payload = response.to_dict()
    assert set(payload) == {"status", "summary", "facts", "evidence", "actions", "hash"}
    json.dumps(payload, ensure_ascii=False)


def test_response_from_copilot():
    copilot_response = CopilotResponse(
        type="GRADUATION_STATUS",
        summary="当前无法毕业",
        facts=("缺少毕业实习",),
        evidence=({"type": "audit_status"},),
        sources=({"kind": "audit_snapshot", "id": "s" * 16},),
        decision={"status": "FAIL"},
    )
    response = response_from_copilot(copilot_response)
    assert response.status == "FAIL"
    assert response.summary == "当前无法毕业"
    assert response.hash == copilot_response.response_hash
    assert response.facts == ("缺少毕业实习",)


def test_request_to_query_detects_intent():
    request = request_from_dict({"student_hash": "a" * 64, "query": "我还能毕业吗？"})
    query = request_to_query(request)
    assert query.intent == QueryIntent.GRADUATION_STATUS
    assert query.student_hash == "a" * 64


def test_response_to_dict_roundtrip():
    response = ApiResponse(status="PASS", summary="当前可以毕业", hash="h" * 64)
    payload = response_to_dict(response)
    assert payload["status"] == "PASS"
    json.dumps(payload, ensure_ascii=False)


def test_no_fastapi_or_pydantic():
    import api.contracts as contracts_module
    import api.schemas as schemas_module

    for module in (contracts_module, schemas_module):
        source = inspect.getsource(module)
        assert "fastapi" not in source.lower()
        assert "pydantic" not in source.lower()

"""API contracts - ADE Stage 5.6 (ADR-0031).

Conversion helpers between the unified API models and the Copilot domain.
"""

from __future__ import annotations

from copilot.intent import QueryIntent, detect_intent
from copilot.models import CopilotQuery

from .schemas import ApiRequest, ApiResponse


def request_from_dict(payload: dict) -> ApiRequest:
    """Build an ApiRequest from a JSON payload."""
    return ApiRequest(
        student_hash=payload["student_hash"],
        query=payload["query"],
        intent=payload.get("intent", ""),
        parameters=dict(payload.get("parameters", {})),
        request_id=payload.get("request_id", ""),
    )


def request_to_query(request: ApiRequest) -> CopilotQuery:
    """Convert an ApiRequest to a CopilotQuery (detects intent when empty)."""
    if request.intent:
        intent = QueryIntent(request.intent)
    else:
        intent = detect_intent(request.query)
    return CopilotQuery(
        query_id=request.request_id or f"api-{request.request_hash[:8]}",
        student_hash=request.student_hash,
        intent=intent,
        parameters=request.parameters,
    )


def response_from_copilot(copilot_response) -> ApiResponse:
    """Map a CopilotResponse to the unified ApiResponse contract."""
    return ApiResponse(
        status=copilot_response.decision.get("status", "OK"),
        summary=copilot_response.summary,
        facts=tuple(copilot_response.facts),
        evidence=tuple(copilot_response.evidence),
        actions=tuple(copilot_response.actions),
        hash=copilot_response.response_hash,
    )


def response_to_dict(response: ApiResponse) -> dict:
    return response.to_dict()

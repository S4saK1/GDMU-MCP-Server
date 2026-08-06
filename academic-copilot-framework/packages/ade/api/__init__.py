"""API contracts - ADE Stage 5.6 (ADR-0031).

Interface models only (no FastAPI). MCP / REST / Mobile App all reuse
these request/response shapes.
"""

from .contracts import (
    request_from_dict,
    request_to_query,
    response_from_copilot,
    response_to_dict,
)
from .schemas import ApiRequest, ApiResponse

__all__ = [
    "ApiRequest",
    "ApiResponse",
    "request_from_dict",
    "request_to_query",
    "response_from_copilot",
    "response_to_dict",
]

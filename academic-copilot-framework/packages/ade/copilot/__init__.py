"""Academic Copilot - ADE Stage 5.5 (Task 1 / ADR-0030).

Query layer on top of the frozen ADE stack. The copilot owns no business
logic: intents are routed to precomputed domain objects or to the
Simulation / Planner engines, and every answer is evidence-backed.
"""

from .context import CopilotContext, CopilotContextBuilder
from .intent import QueryIntent, build_query, detect_intent
from .models import CopilotQuery
from .response import CopilotResponse
from .service import AcademicCopilot

__all__ = [
    "AcademicCopilot",
    "CopilotContext",
    "CopilotContextBuilder",
    "CopilotQuery",
    "CopilotResponse",
    "QueryIntent",
    "build_query",
    "detect_intent",
]

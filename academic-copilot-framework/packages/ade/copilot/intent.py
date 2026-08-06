"""Query intent - ADE Stage 5.5 (ADR-0030).

First version fixes six intents. Intent detection is a deterministic
keyword mapper (expression, not judgment) - an LLM may replace the mapper
later, but never the domain logic behind each intent.
"""

from __future__ import annotations

from enum import Enum


class QueryIntent(str, Enum):
    GRADUATION_STATUS = "GRADUATION_STATUS"
    RISK_EXPLANATION = "RISK_EXPLANATION"
    MISSING_REQUIREMENTS = "MISSING_REQUIREMENTS"
    WHAT_IF_ANALYSIS = "WHAT_IF_ANALYSIS"
    RECOVERY_PLAN = "RECOVERY_PLAN"
    PROGRESS_SUMMARY = "PROGRESS_SUMMARY"


_INTENT_KEYWORDS = (
    (QueryIntent.RECOVERY_PLAN, ("怎么办", "应该先修", "补救", "先修什么", "计划")),
    (QueryIntent.WHAT_IF_ANALYSIS, ("如果", "会怎样", "怎么样")),
    (QueryIntent.MISSING_REQUIREMENTS, ("缺什么", "还缺", "差什么")),
    (QueryIntent.RISK_EXPLANATION, ("为什么风险", "风险高", "风险为什么")),
    (QueryIntent.PROGRESS_SUMMARY, ("进度", "完成了多少", "学分多少")),
    (QueryIntent.GRADUATION_STATUS, ("毕业", "能毕业", "能否")),
)

DEFAULT_INTENT = QueryIntent.GRADUATION_STATUS


def detect_intent(text: str) -> QueryIntent:
    """Deterministic keyword-based intent detection (first match wins)."""
    for intent, keywords in _INTENT_KEYWORDS:
        for keyword in keywords:
            if keyword in text:
                return intent
    return DEFAULT_INTENT


def build_query(
    query_id: str,
    student_hash: str,
    text: str | None = None,
    intent: QueryIntent | None = None,
    parameters: dict | None = None,
):
    """Build a CopilotQuery, detecting the intent from text when omitted."""
    from .models import CopilotQuery

    resolved_intent = intent if intent is not None else detect_intent(text or "")
    return CopilotQuery(
        query_id=query_id,
        student_hash=student_hash,
        intent=resolved_intent,
        parameters=dict(parameters or {}),
    )

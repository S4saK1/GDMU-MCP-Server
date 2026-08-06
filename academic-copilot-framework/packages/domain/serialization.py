"""
Domain Entity Serialization — M1

Provides to_dict / from_dict for all frozen dataclasses.
Handles nested entities, Enum conversion, and Optional fields.
"""

from __future__ import annotations
from dataclasses import fields, is_dataclass
from typing import Any, get_type_hints, get_origin, get_args
from enum import Enum
from datetime import datetime

from .entities import (
    Student, Major, StudentStatus,
    Course, CourseAlias, CourseRecord, SemesterRecord, Transcript,
    Module, TrainingProgram,
    NormalizedCourse,
    GraduationRule, RuleResult,
    CreditReport, GPAReport, MatchReport, ModuleResult,
    GraduationReport, RiskFactor, RiskReport, PlanReport,
    Confidence, ConfidenceBreakdown, DataFreshness,
    ExplainStep, ExplainTree,
    AgentContext, DomainEvent,
)


def to_dict(obj: Any) -> dict:
    """Serialize any domain entity to a plain dict (recursive)."""
    if obj is None:
        return None

    if isinstance(obj, Enum):
        return obj.value

    if isinstance(obj, datetime):
        return obj.isoformat()

    if isinstance(obj, list):
        return [to_dict(item) for item in obj]

    if isinstance(obj, dict):
        return {k: to_dict(v) for k, v in obj.items()}

    if is_dataclass(obj):
        result = {}
        for f in fields(obj):
            value = getattr(obj, f.name)
            result[f.name] = to_dict(value)
        return result

    # Primitive types (str, int, float, bool)
    return obj


def from_dict(cls: type, data: dict) -> Any:
    """Deserialize a plain dict to a domain entity (recursive)."""
    if data is None:
        return None

    hints = get_type_hints(cls)

    # Handle Enum types
    if issubclass(cls, Enum):
        return cls(data)

    if not is_dataclass(cls):
        return data

    kwargs = {}
    for f in fields(cls):
        key = f.name
        if key not in data:
            if f.default is not f.default_factory:  # has default value
                continue
            kwargs[key] = None
            continue

        value = data[key]
        field_type = hints.get(key, str)

        # Optional[T] → extract T
        origin = get_origin(field_type)
        if origin is list:
            item_type = get_args(field_type)[0] if get_args(field_type) else str
            kwargs[key] = [_deserialize_item(item_type, item) for item in (value or [])]
        elif origin is dict:
            kwargs[key] = value  # keep dict as-is
        elif origin is type(None):  # Optional
            inner = get_args(field_type)[0] if get_args(field_type) else str
            kwargs[key] = _deserialize_item(inner, value) if value is not None else None
        else:
            kwargs[key] = _deserialize_item(field_type, value)

    return cls(**kwargs)


def _deserialize_item(field_type: type, value: Any) -> Any:
    """Deserialize a single field value based on its type."""
    if value is None:
        return None
    if isinstance(field_type, type) and issubclass(field_type, Enum):
        return field_type(value)
    if is_dataclass(field_type):
        return from_dict(field_type, value)
    if isinstance(value, dict) and not is_dataclass(field_type):
        return value
    return value


# ============================================================
# Convenience module-level aliases
# ============================================================

def student_to_dict(s: Student) -> dict:
    return to_dict(s)


def student_from_dict(d: dict) -> Student:
    return from_dict(Student, d)


def transcript_to_dict(t: Transcript) -> dict:
    return to_dict(t)


def transcript_from_dict(d: dict) -> Transcript:
    return from_dict(Transcript, d)


def agent_context_to_dict(ctx: AgentContext) -> dict:
    return to_dict(ctx)


def agent_context_from_dict(d: dict) -> AgentContext:
    return from_dict(AgentContext, d)

"""Scenario builders - ADE Stage 5.3 (Epic 5.3 / ADR-0028).

Convenience constructors for the three supported operation types.
"""

from __future__ import annotations

from .models import SimulationOperation, SimulationOperationType, SimulationScenario


def add_course(
    course: str,
    credits: float,
    grade: float | None = None,
    semester: str = "",
    course_code: str = "",
) -> SimulationOperation:
    """Add a completed course to the virtual transcript."""
    return SimulationOperation(
        type=SimulationOperationType.ADD_COURSE,
        course=course,
        credits=credits,
        grade=grade,
        is_passed=True,
        semester=semester,
        course_code=course_code,
    )


def remove_course(course: str, course_code: str = "") -> SimulationOperation:
    """Remove every course matching the name (and code when given)."""
    return SimulationOperation(
        type=SimulationOperationType.REMOVE_COURSE,
        course=course,
        course_code=course_code,
    )


def update_course_status(
    course: str,
    is_passed: bool | None = None,
    grade: float | None = None,
    credits: float | None = None,
) -> SimulationOperation:
    """Update pass status / grade / credits of the first matching course."""
    return SimulationOperation(
        type=SimulationOperationType.UPDATE_COURSE_STATUS,
        course=course,
        is_passed=is_passed,
        grade=grade,
        credits=credits or 0.0,
    )


def build_scenario(
    base_snapshot_hash: str,
    operations,
    scenario_id: str = "",
    description: str = "",
) -> SimulationScenario:
    """Build a hashed SimulationScenario bound to one base AuditSnapshot."""
    ops = tuple(operations)
    for op in ops:
        if not isinstance(op, SimulationOperation):
            raise TypeError(f"expected SimulationOperation, got {type(op).__name__}")
    return SimulationScenario(
        scenario_id=scenario_id,
        base_snapshot_hash=base_snapshot_hash,
        operations=ops,
        description=description,
    )


def operation_from_dict(op: dict) -> SimulationOperation:
    """Convert an operation dict to a SimulationOperation (deterministic)."""
    op_type = op["type"]
    if op_type == "ADD_COURSE":
        return add_course(op["course"], op.get("credits", 0.0), grade=op.get("grade"))
    if op_type == "REMOVE_COURSE":
        return remove_course(op["course"])
    if op_type == "UPDATE_COURSE_STATUS":
        return update_course_status(
            op["course"],
            is_passed=op.get("is_passed"),
            grade=op.get("grade"),
            credits=op.get("credits"),
        )
    raise ValueError(f"unknown operation type: {op_type}")

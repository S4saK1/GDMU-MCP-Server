"""Risk rules - ADE Stage 5.0 (Epic 5.2 / ADR-0027).

Each rule is a pure function: same inputs -> same RiskEvidence tuple.
No runtime randomness, no clock: deterministic by construction (ADR-0026).
"""

from __future__ import annotations

from .models import RiskEvidence

PRACTICE_MARKERS = ("实习", "论文")


def _practice_name(name: str) -> bool:
    return any(marker in name for marker in PRACTICE_MARKERS)


def status_rule(profile, program, progress, match_result, audit_snapshot) -> tuple:
    """BLOCKED / AT_RISK statuses surface as evidence; GRADUATED is no risk."""
    status = profile.current_status
    if status.value == "GRADUATED":
        return ()
    if status.value == "BLOCKED":
        return (
            RiskEvidence(
                evidence_type="status_blocked",
                description="student status is BLOCKED",
                value={"status": status.value},
                weight=5.0,
                rule="status_rule",
            ),
        )
    if status.value == "AT_RISK":
        return (
            RiskEvidence(
                evidence_type="status_at_risk",
                description="student status is AT_RISK",
                value={"status": status.value},
                weight=1.0,
                rule="status_rule",
            ),
        )
    return ()


def missing_courses_rule(profile, program, progress, match_result, audit_snapshot) -> tuple:
    """Every required course without a transcript match is evidence."""
    return tuple(
        RiskEvidence(
            evidence_type="missing_required_course",
            description=f"missing required course: {name}",
            value={"course": name},
            weight=2.0,
            rule="missing_courses_rule",
        )
        for name in progress.missing_courses
    )


def credit_gap_rule(profile, program, progress, match_result, audit_snapshot) -> tuple:
    """Credit shortfall to graduation, weighted by magnitude."""
    gap = float(progress.remaining)
    if gap <= 0:
        return ()
    if gap >= 50.0:
        weight = 3.0
    elif gap >= 20.0:
        weight = 2.0
    else:
        weight = 1.0
    return (
        RiskEvidence(
            evidence_type="credit_gap",
            description="credit gap to graduation",
            value={
                "gap": gap,
                "total_required": progress.total_required,
                "completed": progress.completed,
            },
            weight=weight,
            rule="credit_gap_rule",
        ),
    )


def requirement_gap_rule(profile, program, progress, match_result, audit_snapshot) -> tuple:
    """Non-practice requirement shortfalls from the AuditSnapshot coverage."""
    if audit_snapshot is None:
        return ()
    evidence = []
    for item in audit_snapshot.coverage.items:
        if item.status not in ("MISSING", "PARTIAL"):
            continue
        if _practice_name(item.name):
            continue  # handled by practice_not_scheduled_rule
        evidence.append(
            RiskEvidence(
                evidence_type="requirement_gap",
                description=f"requirement not met: {item.name}",
                value={
                    "requirement": item.name,
                    "required": item.required,
                    "actual": item.actual,
                    "gap": item.gap,
                },
                weight=2.0,
                rule="requirement_gap_rule",
            )
        )
    return tuple(evidence)


def practice_not_scheduled_rule(
    profile, program, progress, match_result, audit_snapshot
) -> tuple:
    """Internship / thesis practice requirements not yet scheduled."""
    evidence = []
    if audit_snapshot is not None:
        for item in audit_snapshot.coverage.items:
            if item.status in ("MISSING", "PARTIAL") and _practice_name(item.name):
                evidence.append(
                    RiskEvidence(
                        evidence_type="practice_not_scheduled",
                        description=f"practice requirement not scheduled: {item.name}",
                        value={
                            "requirement": item.name,
                            "required": item.required,
                            "actual": item.actual,
                            "gap": item.gap,
                        },
                        weight=3.0,
                        rule="practice_not_scheduled_rule",
                    )
                )
        return tuple(evidence)
    if match_result is not None:
        for req in match_result.required_courses:
            if req.matched:
                continue
            if _practice_name(req.canonical_course) or _practice_name(req.module):
                evidence.append(
                    RiskEvidence(
                        evidence_type="practice_not_scheduled",
                        description=f"practice requirement not scheduled: {req.canonical_course}",
                        value={"course": req.canonical_course, "module": req.module},
                        weight=3.0,
                        rule="practice_not_scheduled_rule",
                    )
                )
    return tuple(evidence)


RULES = (
    status_rule,
    missing_courses_rule,
    credit_gap_rule,
    requirement_gap_rule,
    practice_not_scheduled_rule,
)

"""Candidate action generator - ADE Stage 5.4 (Epic 5.4 / ADR-0029).

Maps missing coverage requirements to deterministic recovery actions.
"""

from __future__ import annotations

from .actions import (
    add_course_action,
    retake_course_action,
    schedule_internship_action,
)


def generate_candidate_actions(
    snapshot,
    coverage,
    missing_courses=(),
    missing_by_module=None,
    failed_courses=(),
    default_credit_course="",
) -> tuple:
    """Generate deterministic candidate actions from an AuditSnapshot coverage.

    Args:
        snapshot: AuditSnapshot (identity anchor)
        coverage: CoverageReport (requirement gaps)
        missing_courses: unmatched canonical courses (from the matcher)
        missing_by_module: module -> [missing canonical courses]
        failed_courses: (course_name, credits) pairs from the transcript
        default_credit_course: fallback course for unclassified credit gaps
    """
    missing_by_module = missing_by_module or {}
    missing_courses = tuple(missing_courses)
    actions = []
    seen = set()

    for item in coverage.items:
        if item.status not in ("MISSING", "PARTIAL"):
            continue
        credits = item.gap if item.gap > 0 else item.required
        name = item.name
        if "实习" in name:
            action = schedule_internship_action(credits=credits)
        elif "论文" in name:
            action = add_course_action("毕业论文（设计）", credits=credits)
        else:
            candidates = tuple(missing_by_module.get(name) or ())
            if not candidates:
                candidates = missing_courses
            course = candidates[0] if candidates else default_credit_course
            if not course:
                continue
            action = add_course_action(course, credits=credits)
        key = (action.kind, action.course, action.credits)
        if key not in seen:
            seen.add(key)
            actions.append(action)

    for course, credits in failed_courses:
        action = retake_course_action(course, credits=credits)
        key = (action.kind, action.course, action.credits)
        if key not in seen:
            seen.add(key)
            actions.append(action)

    return tuple(sorted(actions, key=lambda a: (a.kind, a.course)))

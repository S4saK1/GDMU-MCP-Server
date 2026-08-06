"""Academic Recovery Planner - ADE Stage 5.4 (Epic 5.4 / ADR-0029).

Deterministic constraint-search engine on top of the What-if Simulator.
No AI, no randomness, no black-box scoring: every plan is a simulated
scenario that reached PASS, ranked by frozen rules.
"""

from .actions import (
    AddCourseAction,
    RetakeCourseAction,
    ScheduleAction,
    add_course_action,
    retake_course_action,
    schedule_internship_action,
)
from .evaluator import generate_candidate_actions
from .models import RecoveryGoal, RecoveryPlan
from .planner import RecoveryPlanner, rank_plans
from .result import NO_FEASIBLE_PLAN, PLANS_FOUND, PlannerResult

__all__ = [
    "NO_FEASIBLE_PLAN",
    "PLANS_FOUND",
    "AddCourseAction",
    "PlannerResult",
    "RecoveryGoal",
    "RecoveryPlan",
    "RecoveryPlanner",
    "RetakeCourseAction",
    "ScheduleAction",
    "add_course_action",
    "generate_candidate_actions",
    "rank_plans",
    "retake_course_action",
    "schedule_internship_action",
]

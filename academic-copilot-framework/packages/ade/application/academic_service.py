"""Academic Copilot application service - ADE Stage 5.6 (ADR-0031).

The only business entry point for MCP / REST / App. Orchestration only:
no domain logic, no repository access, no credit computation.
"""

from __future__ import annotations

from copilot.context import CopilotContext, CopilotContextBuilder
from copilot.intent import QueryIntent
from copilot.models import CopilotQuery
from copilot.response import CopilotResponse
from copilot.service import AcademicCopilot
from planner.models import RecoveryGoal
from planner.planner import RecoveryPlanner
from planner.result import PlannerResult
from simulation.models import SimulationScenario
from simulation.result import SimulationResult
from simulation.scenario import build_scenario, operation_from_dict


class AcademicCopilotApplication:
    """Session-less orchestration facade over the Copilot domain service."""

    VERSION = "1.0.0"

    def __init__(self, knowledge_repo, matcher_service, rules_json_path=None):
        self._builder = CopilotContextBuilder(
            knowledge_repo, matcher_service, rules_json_path
        )
        self._copilot = AcademicCopilot(knowledge_repo, matcher_service, rules_json_path)

    def context_for(self, student_profile) -> CopilotContext:
        """Build the frozen CopilotContext for a StudentProfile."""
        return self._builder.build_from_profile(student_profile)

    def answer(self, query, context) -> CopilotResponse:
        """Route one CopilotQuery against an existing context."""
        return self._copilot.answer(query, context)

    def get_student_status(self, student_profile) -> CopilotResponse:
        context = self.context_for(student_profile)
        query = CopilotQuery(
            query_id=f"app-{context.context_hash[:8]}",
            student_hash=student_profile.student_id_hash,
            intent=QueryIntent.GRADUATION_STATUS,
        )
        return self._copilot.answer(query, context)

    def explain_risk(self, student_profile) -> CopilotResponse:
        context = self.context_for(student_profile)
        query = CopilotQuery(
            query_id=f"app-{context.context_hash[:8]}",
            student_hash=student_profile.student_id_hash,
            intent=QueryIntent.RISK_EXPLANATION,
        )
        return self._copilot.answer(query, context)

    def simulate(self, student_profile, scenario) -> SimulationResult:
        context = self.context_for(student_profile)
        scenario_obj = self._coerce_scenario(context, scenario)
        return self._copilot.simulator_for(context).simulate(
            context.snapshot, scenario_obj
        )

    def generate_plan(self, student_profile, goal) -> PlannerResult:
        context = self.context_for(student_profile)
        goal_obj = self._coerce_goal(goal)
        return RecoveryPlanner(self._copilot.simulator_for(context)).plan(
            context.snapshot, goal_obj
        )

    def _coerce_scenario(self, context, scenario) -> SimulationScenario:
        if isinstance(scenario, SimulationScenario):
            operations = scenario.operations
        elif isinstance(scenario, dict):
            operations = [
                operation_from_dict(op) for op in scenario.get("operations", ())
            ]
        else:
            operations = [operation_from_dict(op) for op in scenario]
        return build_scenario(context.snapshot.snapshot_id, operations)

    @staticmethod
    def _coerce_goal(goal) -> RecoveryGoal:
        if isinstance(goal, RecoveryGoal):
            return goal
        if goal is None:
            return RecoveryGoal()
        return RecoveryGoal(
            target_status=goal.get("target_status", "PASS"),
            deadline=goal.get("deadline", ""),
            constraints=tuple(goal.get("constraints", ())),
        )

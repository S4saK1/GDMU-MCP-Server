"""MCP toolset - ADE Stage 5.6 (ADR-0031).

The only import target from the MCP layer is AcademicCopilotApplication.
"""

from __future__ import annotations

from application.academic_service import AcademicCopilotApplication
from copilot.explain import render_response

from .schemas import TOOL_SPECS


def _copilot_result(tool: str, response) -> dict:
    return {
        "tool": tool,
        "type": response.type,
        "summary": response.summary,
        "facts": list(response.facts),
        "evidence": list(response.evidence),
        "actions": list(response.actions),
        "hash": response.response_hash,
    }


class MCPToolset:
    """MCP tool implementations over the Application layer only."""

    def __init__(self, application: AcademicCopilotApplication):
        self._application = application

    def get_status(self, student_profile) -> dict:
        return _copilot_result(
            "academic.get_status", self._application.get_student_status(student_profile)
        )

    def check_risk(self, student_profile) -> dict:
        return _copilot_result(
            "academic.check_risk", self._application.explain_risk(student_profile)
        )

    def what_if(self, student_profile, operations) -> dict:
        result = self._application.simulate(
            student_profile, {"operations": list(operations)}
        )
        return {
            "tool": "academic.what_if",
            "status": result.projected_snapshot.status,
            "risk_level": result.projected_risk.risk_level.value,
            "simulation_hash": result.simulation_hash,
            "diff": result.diff.to_dict(),
        }

    def plan_recovery(self, student_profile, goal=None) -> dict:
        result = self._application.generate_plan(student_profile, goal or {})
        return {
            "tool": "academic.plan_recovery",
            "outcome": result.outcome,
            "plan_hash": result.plan_hash,
            "plans": [p.to_dict() for p in result.plans[:3]],
        }

    def explain_decision(self, student_profile, query_text: str = "") -> dict:
        response = self._application.get_student_status(student_profile)
        return {
            "tool": "academic.explain_decision",
            "summary": response.summary,
            "explanation": render_response(response),
            "hash": response.response_hash,
        }

    def list_tools(self) -> list[dict]:
        return list(TOOL_SPECS)

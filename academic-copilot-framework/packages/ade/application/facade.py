"""Session-aware facade - ADE Stage 5.6 (ADR-0031).

Student Login -> Create Session -> Build CopilotContext -> Query.
"""

from __future__ import annotations

from copilot.intent import build_query

from .academic_service import AcademicCopilotApplication
from .session import StudentSession


class AcademicCopilotFacade:
    """Composition root for session-aware product flows."""

    def __init__(self, knowledge_repo, matcher_service, rules_json_path=None):
        self._application = AcademicCopilotApplication(
            knowledge_repo, matcher_service, rules_json_path
        )

    def create_session(self, student_profile, created_from: str = "api") -> StudentSession:
        context = self._application.context_for(student_profile)
        return StudentSession(
            student_hash=student_profile.student_id_hash,
            snapshot_hash=context.snapshot.snapshot_id,
            created_from=created_from,
            context_hash=context.context_hash,
        )

    def answer_session(
        self,
        session,
        student_profile,
        query_text: str,
        intent=None,
        parameters=None,
    ):
        if session.student_hash != student_profile.student_id_hash:
            raise ValueError("session/student mismatch")
        context = self._application.context_for(student_profile)
        if context.context_hash != session.context_hash:
            raise ValueError("session context mismatch")
        query = build_query(
            f"q-{session.session_id}",
            session.student_hash,
            text=query_text,
            intent=intent,
            parameters=parameters,
        )
        return self._application.answer(query, context)

    def get_student_status(self, student_profile):
        return self._application.get_student_status(student_profile)

    def explain_risk(self, student_profile):
        return self._application.explain_risk(student_profile)

    def simulate(self, student_profile, scenario):
        return self._application.simulate(student_profile, scenario)

    def generate_plan(self, student_profile, goal):
        return self._application.generate_plan(student_profile, goal)

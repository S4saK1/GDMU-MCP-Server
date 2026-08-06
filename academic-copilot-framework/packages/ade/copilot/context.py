"""Copilot context - ADE Stage 5.5 (ADR-0030).

The context builder assembles the frozen domain objects by calling the
Decision Engine (run_decision) and Audit Engine (run_audit), then derives
progress, risk, and optional recovery plans from them. The copilot itself
never computes credits or graduation status.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from audit.pipeline import run_audit
from decision.pipeline import run_decision
from planner.models import RecoveryGoal
from planner.planner import RecoveryPlanner
from risk.analyzer import RiskAnalyzer
from simulation.simulator import SimulationContext, WhatIfSimulator
from student.models import TranscriptSnapshot
from student.profile import StudentProfile
from student.progress import ProgressBuilder


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True, eq=False)
class CopilotContext:
    """Frozen bundle of the domain state a copilot answer may consume."""

    student_hash: str
    profile: StudentProfile
    program: object
    transcript: object
    progress: object
    risk: object
    snapshot: object
    plans: tuple = ()
    context_id: str = ""
    context_hash: str = ""

    def __post_init__(self):
        plans = tuple(self.plans)
        object.__setattr__(self, "plans", plans)
        if not self.context_hash:
            seed = {
                "student_hash": self.student_hash,
                "transcript_hash": self.transcript.snapshot_hash(),
                "profile": self.profile.digest(),
                "progress": self.progress.digest(),
                "risk": self.risk.digest(),
                "snapshot": self.snapshot.snapshot_id,
                "plans": [p.plan_hash for p in plans],
            }
            context_hash = hashlib.sha256(
                _canonical_json(seed).encode("utf-8")
            ).hexdigest()
            object.__setattr__(self, "context_hash", context_hash)
        if not self.context_id:
            object.__setattr__(self, "context_id", self.context_hash[:16])

    def to_dict(self) -> dict:
        return {
            "student_hash": self.student_hash,
            "profile": self.profile.to_dict(),
            "program": self.program.to_summary(),
            "transcript": {
                "course_count": len(self.transcript.courses),
                "credits": self.transcript.total_credits_earned,
                "snapshot_hash": self.transcript.snapshot_hash(),
            },
            "progress": self.progress.to_dict(),
            "risk": self.risk.to_dict(),
            "snapshot": self.snapshot.to_dict(),
            "plans": [p.to_dict() for p in self.plans],
            "context_id": self.context_id,
            "context_hash": self.context_hash,
        }

    def digest(self) -> str:
        return self.context_hash

    def __eq__(self, other):
        return isinstance(other, CopilotContext) and self.context_hash == other.context_hash

    def __hash__(self):
        return int(self.context_hash, 16)


class CopilotContextBuilder:
    """Assembles CopilotContext by calling the frozen ADE engines."""

    def __init__(
        self,
        knowledge_repo,
        matcher_service,
        rules_json_path=None,
        school: str = "gdmru",
    ):
        self._knowledge_repo = knowledge_repo
        self._matcher_service = matcher_service
        self._rules_json_path = rules_json_path
        self._school = school

    def _resolve_program(self, major: str, grade: str, program_id: str):
        if program_id:
            program = self._knowledge_repo.get_program(program_id)
        elif major and grade:
            program = self._knowledge_repo.find_by_major(self._school, major, grade)
        else:
            program = None
        if program is None:
            raise ValueError("training program not found")
        return program

    def build(
        self,
        student_id: str,
        transcript,
        major: str = "",
        grade: str = "",
        program_id: str = "",
        goal: RecoveryGoal | None = None,
        include_plans: bool = False,
    ) -> CopilotContext:
        """Build the full context: DecisionEngine + AuditEngine + risk + plans."""
        program = self._resolve_program(major, grade, program_id)
        profile = StudentProfile.from_transcript(
            student_id,
            transcript,
            major=major or program.major_name,
            grade=grade or program.grade,
        )
        decision = run_decision(
            transcript,
            program.program_id,
            self._knowledge_repo,
            rules_json_path=self._rules_json_path,
            matcher_service=self._matcher_service,
        )
        audit = run_audit(decision, program.program_id, profile.student_id_hash)
        match = self._matcher_service.resolve(transcript, program)
        progress = ProgressBuilder().build(
            profile, program, match_result=match, audit_snapshot=audit.snapshot
        )
        risk = RiskAnalyzer().analyze(
            profile, program, progress, match_result=match, audit_snapshot=audit.snapshot
        )

        plans = ()
        if include_plans:
            simulator = WhatIfSimulator(
                SimulationContext(
                    transcript=transcript,
                    knowledge_repo=self._knowledge_repo,
                    matcher_service=self._matcher_service,
                    rules_json_path=self._rules_json_path,
                )
            )
            resolved_goal = goal or RecoveryGoal()
            plans = RecoveryPlanner(simulator).generate(audit.snapshot, resolved_goal)

        return CopilotContext(
            student_hash=profile.student_id_hash,
            profile=profile,
            program=program,
            transcript=transcript,
            progress=progress,
            risk=risk,
            snapshot=audit.snapshot,
            plans=tuple(plans),
        )

    def build_from_profile(
        self,
        profile: StudentProfile,
        program_id: str = "",
        goal: RecoveryGoal | None = None,
        include_plans: bool = False,
    ) -> CopilotContext:
        """Build the context from an existing StudentProfile (no re-hash)."""
        program = self._resolve_program(profile.major, profile.grade, program_id)
        transcript = TranscriptSnapshot(
            student_id=profile.student_id_hash,
            courses=list(profile.completed_courses),
        )
        decision = run_decision(
            transcript,
            program.program_id,
            self._knowledge_repo,
            rules_json_path=self._rules_json_path,
            matcher_service=self._matcher_service,
        )
        audit = run_audit(decision, program.program_id, profile.student_id_hash)
        match = self._matcher_service.resolve(transcript, program)
        progress = ProgressBuilder().build(
            profile, program, match_result=match, audit_snapshot=audit.snapshot
        )
        risk = RiskAnalyzer().analyze(
            profile, program, progress, match_result=match, audit_snapshot=audit.snapshot
        )

        plans = ()
        if include_plans:
            simulator = WhatIfSimulator(
                SimulationContext(
                    transcript=transcript,
                    knowledge_repo=self._knowledge_repo,
                    matcher_service=self._matcher_service,
                    rules_json_path=self._rules_json_path,
                )
            )
            resolved_goal = goal or RecoveryGoal()
            plans = RecoveryPlanner(simulator).generate(audit.snapshot, resolved_goal)

        return CopilotContext(
            student_hash=profile.student_id_hash,
            profile=profile,
            program=program,
            transcript=transcript,
            progress=progress,
            risk=risk,
            snapshot=audit.snapshot,
            plans=tuple(plans),
        )

"""What-if Simulation Engine - ADE Stage 5.3 (Epic 5.3 / ADR-0028).

Architecture:

    Current Snapshot (AuditSnapshot A)
        |
        v
    WhatIfSimulator (virtual transcript + frozen Decision Pipeline)
        |
        v
    Projected Audit (AuditSnapshot B)
        |
        v
    ReplayEngine.diff(A, B)  ->  SimulationResult

Invariants:
- the real transcript / snapshot are never mutated
- simulation produces no real grades, only a projected audit
- every scenario is hashed; every result carries a simulation_hash
- the Decision Engine is unaware of simulation (it just sees a transcript)
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path

from audit.pipeline import run_audit
from audit.replay import ReplayEngine
from decision.pipeline import run_decision
from risk.analyzer import RiskAnalyzer
from student.models import CourseRecord, TranscriptSnapshot
from student.profile import StudentProfile
from student.progress import ProgressBuilder

from .models import SimulationOperationType
from .result import SimulationResult, build_explanation


def _canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


@dataclass(frozen=True)
class SimulationContext:
    """Everything needed to project a virtual transcript through ADE."""

    transcript: TranscriptSnapshot
    knowledge_repo: object
    matcher_service: object
    rules_json_path: str | Path | None = None


def _matches(course: CourseRecord, op) -> bool:
    return (
        course.course_name == op.course
        and (not op.course_code or course.course_code == op.course_code)
    )


class WhatIfSimulator:
    """Deterministic projector: real snapshot + scenario -> projected audit."""

    VERSION = "1.0.0"

    def __init__(self, context: SimulationContext):
        self._context = context
        self._replay = ReplayEngine()

    @property
    def context(self) -> SimulationContext:
        """The simulation context (transcript + pipeline dependencies)."""
        return self._context

    def virtual_transcript(self, snapshot, scenario) -> TranscriptSnapshot:
        """Apply scenario operations to a clone of the base transcript."""
        if scenario.base_snapshot_hash != snapshot.snapshot_id:
            raise ValueError(
                f"scenario bound to {scenario.base_snapshot_hash}, "
                f"snapshot is {snapshot.snapshot_id}"
            )
        base = self._context.transcript
        courses = list(base.courses)
        for op in scenario.operations:
            if op.type == SimulationOperationType.ADD_COURSE:
                courses.append(
                    CourseRecord(
                        course_name=op.course,
                        course_code=op.course_code,
                        credits=op.credits,
                        grade=op.grade,
                        semester=op.semester,
                        is_passed=op.is_passed if op.is_passed is not None else True,
                    )
                )
            elif op.type == SimulationOperationType.REMOVE_COURSE:
                courses = [c for c in courses if not _matches(c, op)]
            elif op.type == SimulationOperationType.UPDATE_COURSE_STATUS:
                for index, course in enumerate(courses):
                    if _matches(course, op):
                        courses[index] = replace(
                            course,
                            is_passed=(
                                course.is_passed
                                if op.is_passed is None
                                else op.is_passed
                            ),
                            grade=course.grade if op.grade is None else op.grade,
                            credits=(
                                course.credits if op.credits == 0 else op.credits
                            ),
                        )
                        break
        source = base.source
        source = f"{source};simulation" if source else "simulation"
        return TranscriptSnapshot(
            student_id=base.student_id,
            courses=tuple(courses),
            source=source,
        )

    def _project(self, transcript: TranscriptSnapshot, program_id: str, student_id: str):
        """Run the frozen Decision Pipeline + Audit on a transcript."""
        decision = run_decision(
            transcript,
            program_id,
            self._context.knowledge_repo,
            rules_json_path=self._context.rules_json_path,
            matcher_service=self._context.matcher_service,
        )
        return run_audit(decision, program_id, student_id)

    def simulate(self, snapshot, scenario) -> SimulationResult:
        """Project the scenario and produce the full SimulationResult."""
        virtual = self.virtual_transcript(snapshot, scenario)
        program = self._context.knowledge_repo.get_program(snapshot.program_id)
        if program is None:
            raise ValueError(f"program not found: {snapshot.program_id}")

        base_audit = self._project(
            self._context.transcript, snapshot.program_id, snapshot.student_id
        )
        if base_audit.snapshot.snapshot_id != snapshot.snapshot_id:
            raise ValueError(
                "base snapshot is not derived from the context transcript"
            )
        projected = self._project(virtual, snapshot.program_id, snapshot.student_id)
        snapshot_b = projected.snapshot
        decision_b = projected.decision

        match_a = self._context.matcher_service.resolve(
            self._context.transcript, program
        )
        match_b = self._context.matcher_service.resolve(virtual, program)

        profile_a = StudentProfile.from_transcript(
            self._context.transcript.student_id,
            self._context.transcript,
            major=program.major_name,
            grade=program.grade,
        )
        profile_b = StudentProfile.from_transcript(
            virtual.student_id,
            virtual,
            major=program.major_name,
            grade=program.grade,
        )

        progress_a = ProgressBuilder().build(
            profile_a, program, match_result=match_a, audit_snapshot=snapshot
        )
        progress_b = ProgressBuilder().build(
            profile_b, program, match_result=match_b, audit_snapshot=snapshot_b
        )
        risk_a = RiskAnalyzer().analyze(
            profile_a, program, progress_a, match_result=match_a, audit_snapshot=snapshot
        )
        risk_b = RiskAnalyzer().analyze(
            profile_b, program, progress_b, match_result=match_b, audit_snapshot=snapshot_b
        )

        diff = self._replay.diff(snapshot, snapshot_b)
        explanation = build_explanation(
            scenario, snapshot, snapshot_b, diff, risk_a, risk_b
        )
        simulation_hash = self._simulation_hash(
            scenario, snapshot, snapshot_b, diff, risk_a, risk_b, decision_b
        )

        return SimulationResult(
            scenario=scenario,
            base_snapshot=snapshot,
            projected_snapshot=snapshot_b,
            base_risk=risk_a,
            projected_risk=risk_b,
            decision=decision_b,
            diff=diff,
            explanation=explanation,
            simulation_hash=simulation_hash,
        )

    @staticmethod
    def _simulation_hash(
        scenario, snapshot_a, snapshot_b, diff, risk_a, risk_b, decision
    ) -> str:
        seed = {
            "scenario_hash": scenario.scenario_hash,
            "snapshot_a": snapshot_a.snapshot_id,
            "snapshot_b": snapshot_b.snapshot_id,
            "decision_status": decision.status,
            "diff": diff.to_dict(),
            "risk_a": risk_a.risk_level.value,
            "risk_b": risk_b.risk_level.value,
        }
        return hashlib.sha256(_canonical_json(seed).encode("utf-8")).hexdigest()

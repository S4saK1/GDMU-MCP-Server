"""Risk Analyzer - ADE Stage 5.0 (Epic 5.2 / ADR-0027).

Runs the fixed rule set in a fixed order, aggregates deterministic
RiskEvidence, and maps the score to LOW / MEDIUM / HIGH.
"""

from __future__ import annotations

from dataclasses import replace

from student.progress import ProgressBuilder

from .models import RiskAssessment, RiskLevel
from .rules import RULES


class RiskAnalyzer:
    VERSION = "1.0.0"

    def analyze(
        self,
        profile,
        program,
        progress=None,
        match_result=None,
        audit_snapshot=None,
    ) -> RiskAssessment:
        """Deterministic risk assessment.

        Args:
            profile: StudentProfile
            program: ProgramContext
            progress: AcademicProgress (built automatically when omitted)
            match_result: optional ProgramMatchResult from MatcherService
            audit_snapshot: optional AuditSnapshot from the Decision Pipeline
        """
        if progress is None:
            progress = ProgressBuilder().build(
                profile, program, match_result=match_result, audit_snapshot=audit_snapshot
            )

        collected = []
        for rule in RULES:
            collected.extend(rule(profile, program, progress, match_result, audit_snapshot))

        snapshot_id = ""
        context_hash = ""
        if audit_snapshot is not None:
            snapshot_id = audit_snapshot.snapshot_id or ""
            context_hash = audit_snapshot.context_hash or ""
            collected = [replace(e, snapshot_id=snapshot_id) for e in collected]

        seen = set()
        reasons = []
        for evidence in sorted(collected, key=lambda e: (e.evidence_type, e.description)):
            key = (
                evidence.evidence_type,
                evidence.description,
                tuple(sorted(evidence.value.items())),
            )
            if key in seen:
                continue
            seen.add(key)
            reasons.append(evidence)
        reasons = tuple(reasons)

        if profile.current_status.value == "GRADUATED":
            level, score, reasons = RiskLevel.LOW, 0.0, ()
        elif profile.current_status.value == "BLOCKED":
            score = round(sum(e.weight for e in reasons), 4)
            level = RiskLevel.HIGH
        else:
            score = round(sum(e.weight for e in reasons), 4)
            if score >= 6.0:
                level = RiskLevel.HIGH
            elif score >= 3.0:
                level = RiskLevel.MEDIUM
            else:
                level = RiskLevel.LOW

        return RiskAssessment(
            student_id_hash=profile.student_id_hash,
            program_id=program.program_id,
            risk_level=level,
            risk_score=score,
            reasons=reasons,
            snapshot_id=snapshot_id,
            context_hash=context_hash,
            risk_version=self.VERSION,
        )

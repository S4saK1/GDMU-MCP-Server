"""
Decision Context — ADE Stage 3.5 (ADR-0017)

The single frozen input for Rule Engine.
Three pipelines converge here: TrainingProgram + CompiledRule + Transcript.
"""

from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json

from knowledge.repository import ProgramContext
from rule.models import RuleBundle
from student.models import TranscriptSnapshot


@dataclass(frozen=True)
class DecisionContext:
    """Frozen input for Rule Engine (M4.5 four-piece set).

    ADR-0017: Rule Engine NEVER queries DB, parses CEL, or loads PDF.
    All data arrives through this immutable context.

    M4.5: the context carries the ProgramMatchResult so the Rule Engine
    never parses course names itself.
    """

    student_id: str
    program_id: str

    transcript: TranscriptSnapshot
    training_program: ProgramContext
    rules: RuleBundle
    match_result: object = None        # Optional[ProgramMatchResult]

    context_hash: str = ""

    def __post_init__(self):
        if not self.context_hash:
            h = hashlib.sha256()
            h.update(self.student_id.encode())
            h.update(self.program_id.encode())
            h.update(self.transcript.snapshot_hash().encode())
            if self.training_program is not None:
                h.update(self.training_program.program_id.encode())
            # Include rule bundle hash
            from rule.hash import bundle_hash
            h.update(bundle_hash(self.rules).encode())
            if self.match_result is not None:
                h.update(_match_result_hash(self.match_result).encode())
            object.__setattr__(self, 'context_hash', h.hexdigest()[:16])


def _match_result_hash(match_result) -> str:
    """Deterministic hash of a ProgramMatchResult (excludes course objects)."""
    import json
    content = json.dumps(
        {
            "program_id": match_result.program_id,
            "transcript_hash": match_result.transcript_hash,
            "total_credits": match_result.total_credits,
            "module_credits": dict(match_result.module_credits),
            "group_credits": dict(match_result.group_credits),
            "course_credits": dict(match_result.course_credits),
            "type_credits": dict(match_result.type_credits),
            "required": sorted(
                (
                {
                    "canonical": r.canonical_course,
                    "module": r.module,
                    "credits": r.total_credits,
                    "courses": sorted(
                        (m.course.course_name, m.evidence.matched_by)
                        for m in r.matched_courses
                    ),
                }
                for r in match_result.required_courses
                ),
                key=lambda item: item["canonical"],
            ),
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    import hashlib
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class DecisionResult:
    """Output of Rule Engine evaluation.

    Status: PASS | FAIL | INCOMPLETE
    Evidence: per-requirement match details.
    """

    context: DecisionContext
    status: str                     # PASS | FAIL | INCOMPLETE
    evidence: list[dict] = ()       # per-requirement evidence entries
    rule_results: dict[str, bool] = ()  # rule_id → passed
    summary: str = ""

    @property
    def is_pass(self) -> bool:
        return self.status == "PASS"

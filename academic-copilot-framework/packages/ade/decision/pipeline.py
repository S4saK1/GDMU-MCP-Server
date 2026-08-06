"""
Decision Pipeline — ADE Stage 4

Full end-to-end: Transcript + Program + Rules → DecisionResult.

Three pipelines converge → one DecisionResult.
"""

from __future__ import annotations

from knowledge.repository import KnowledgeRepository
from rule.compiler import RuleCompiler
from rule.repository import RuleRepository
from student.models import TranscriptSnapshot
from decision.models import DecisionContext
from decision.engine import RuleEngine


def run_decision(
    transcript: TranscriptSnapshot,
    training_program_id: str,
    knowledge_repo: KnowledgeRepository,
    rules_json_path: str | None = None,
    matcher_service=None,
) -> DecisionResult:
    """Run a complete decision pipeline.

    Args:
        transcript: Student transcript snapshot
        training_program_id: Target training program
        knowledge_repo: KnowledgeRepository (already populated)
        rules_json_path: Path to rules JSON (uses nursing rules if None)
        matcher_service: Optional MatcherService (M4.5). When provided, the
            transcript is resolved once and the Rule Engine consumes the
            resulting ProgramMatchResult only.

    Returns:
        DecisionResult with aggregated rule results and evidence
    """
    # 1. Get TrainingProgram from Repository
    program_ctx = knowledge_repo.get_program(training_program_id)
    if program_ctx is None:
        raise ValueError(f"TrainingProgram not found: {training_program_id}")

    # 2. Compile rules
    compiler = RuleCompiler()
    if rules_json_path:
        from pathlib import Path
        rules = compiler.compile_from_json(Path(rules_json_path), training_program_id)
    else:
        # Generate minimal rules from program context
        rules = compiler.compile_rule(
            expression=f"totalCredits >= {program_ctx.total_credits}",
            name="总学分要求",
            program_id=training_program_id,
        )
        from rule.models import RuleBundle
        rules = RuleBundle(program_id=training_program_id, rules=[rules])

    # 3. Resolve the transcript through the MatcherService (M4.5)
    match_result = None
    if matcher_service is not None:
        match_result = matcher_service.resolve(transcript, program_ctx)

    # 4. Build DecisionContext
    context = DecisionContext(
        student_id=transcript.student_id,
        program_id=training_program_id,
        transcript=transcript,
        training_program=program_ctx,
        rules=rules,
        match_result=match_result,
    )

    # 5. Evaluate
    engine = RuleEngine()
    return engine.evaluate(context)

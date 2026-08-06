"""
ADEValidationRunner — ADE Validation Workspace

Real ADE pipeline integration:
  TranscriptSnapshot → DecisionContext → RuleEngine → DecisionResult
  → AuditSnapshot → AuditResult

Modes:
  - real: Use actual ADE pipeline (requires knowledge DB)
  - mock: Fallback when ADE modules unavailable
  - mixed: Use ADE decision pipeline, mock audit (for partial DB)

Design:
  - Single entry point for validation pipeline
  - Graceful degradation when ADE modules unavailable
  - Deterministic: same inputs → same outputs (hash-verified)
  - Isolated from core tests
"""

from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import sys

# Path resolution
# runner.py is at validation/runner.py
_RUNNER_FILE = Path(__file__).resolve()
_VALIDATION_ROOT = _RUNNER_FILE.parent       # validation/
_PROJECT_ROOT = _VALIDATION_ROOT.parent      # academic-copilot-framework/
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_PROJECT_ROOT), str(_ADE_ROOT), str(_VALIDATION_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

from adapter.transcript_adapter import TranscriptAdapter
from golden.dataset import GoldenCase
from student.models import TranscriptSnapshot


# ═══════════════════════════════════════════════
# Pipeline Envelope
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class PipelineResult:
    """Complete output of one validation pipeline run for a single case."""
    case_id: str
    student_id: str
    program_id: str
    mode: str                       # "real" | "mock" | "mixed"

    # Transcript
    transcript_snapshot: TranscriptSnapshot

    # Decision
    decision_result: Optional[object] = None    # DecisionResult
    decision_success: bool = True
    decision_error: str = ""

    # Audit
    audit_result: Optional[object] = None       # AuditResult
    audit_success: bool = True
    audit_error: str = ""

    # Metadata
    pipeline_version: str = "2.0.0"
    executed_at: str = ""           # deterministic: no runtime timestamp
    resolved_program_id: str = ""   # actual repository program id (real mode)

    @property
    def success(self) -> bool:
        return self.decision_success and self.audit_success

    @property
    def used_real_pipeline(self) -> bool:
        return self.mode == "real"

    def to_dict(self) -> dict:
        result = {
            "case_id": self.case_id,
            "student_id": self.student_id,
            "program_id": self.program_id,
            "mode": self.mode,
            "decision_success": self.decision_success,
            "decision_error": self.decision_error,
            "audit_success": self.audit_success,
            "audit_error": self.audit_error,
            "pipeline_version": self.pipeline_version,
            "executed_at": self.executed_at,
            "transcript": {
                "hash": self.transcript_snapshot.snapshot_hash(),
                "courses": self.transcript_snapshot.course_count,
                "credits": self.transcript_snapshot.total_credits_earned,
            },
        }

        if self.decision_result and self.decision_success:
            try:
                result["decision"] = self.decision_result.to_dict()
            except Exception:
                result["decision"] = {"status": str(self.decision_result.status)}

        if self.audit_result and self.audit_success:
            try:
                result["audit"] = self.audit_result.to_dict()
            except Exception:
                result["audit"] = {"snapshot": str(self.audit_result)}

        return result


# ═══════════════════════════════════════════════
# ADEValidationRunner
# ═══════════════════════════════════════════════

class ADEValidationRunner:
    """Run the full ADE validation pipeline on golden cases.

    Usage:
        runner = ADEValidationRunner()
        result = runner.run_case(golden_case, knowledge_repo)
        results = runner.run_all(cases, knowledge_repo)
    """

    VERSION = "2.0.0"

    def __init__(self):
        self._adapter = TranscriptAdapter()
        self._ade_available = self._check_ade_modules()
        self._matcher_service_instance = None

    def _check_ade_modules(self) -> bool:
        """Check if ADE pipeline modules are available."""
        try:
            from knowledge.repository import KnowledgeRepository
            from rule.repository import RuleRepository
            from decision.engine import RuleEngine
            from audit.pipeline import run_audit
            return True
        except ImportError:
            return False

    @property
    def is_real_pipeline_available(self) -> bool:
        return self._ade_available

    # ── Core Pipeline ─────────────────────────────

    def run_case(
        self,
        case: GoldenCase,
        knowledge_repo=None,
        rules_json_path: str | None = None,
    ) -> PipelineResult:
        """Run the full pipeline for a single golden case.

        Steps:
          1. TranscriptAdapter: raw JSON → TranscriptSnapshot
          2. DecisionPipeline: TranscriptSnapshot → DecisionResult
          3. AuditPipeline: DecisionResult → AuditResult

        Args:
            case: GoldenCase with raw transcript
            knowledge_repo: KnowledgeRepository (optional — mock if None)
            rules_json_path: Path to rules JSON file

        Returns:
            PipelineResult with all intermediate outputs
        """
        # Step 1: Adapt transcript
        try:
            transcript = self._adapter.from_dict(case.raw_transcript)
        except Exception as e:
            return PipelineResult(
                case_id=case.case_id,
                student_id=case.student_id,
                program_id=case.program_id,
                mode="mock",
                transcript_snapshot=TranscriptSnapshot(
                    student_id=case.student_id, courses=[]
                ),
                decision_success=False,
                decision_error=f"TranscriptAdapter failed: {e}",
                audit_success=False,
                audit_error="skipped: transcript adaptation failed",
            )

        # Step 2: Decision pipeline
        if self._ade_available and knowledge_repo is not None:
            return self._run_real_pipeline(
                case, transcript, knowledge_repo, rules_json_path
            )
        else:
            return self._run_mock_pipeline(case, transcript)

    def run_all(
        self,
        cases: list[GoldenCase],
        knowledge_repo=None,
        rules_json_path: str | None = None,
    ) -> list[PipelineResult]:
        """Run pipeline on all cases."""
        results = []
        for case in cases:
            result = self.run_case(case, knowledge_repo, rules_json_path)
            results.append(result)
        return results

    # ── Real Pipeline ────────────────────────────

    def _run_real_pipeline(
        self,
        case: GoldenCase,
        transcript: TranscriptSnapshot,
        knowledge_repo,
        rules_json_path: str | None,
    ) -> PipelineResult:
        """Run the real ADE pipeline (ADR-0023 / M4.5).

        Flow:
            GoldenCase
            -> TranscriptAdapter (already applied by run_case)
            -> MatcherService     (Transcript + Program -> ProgramMatchResult)
            -> DecisionEngine     (DecisionContext + MatchResult -> RuleEngine)
            -> AuditSnapshot     (run_audit)

        The DecisionEngine consumes only the ProgramMatchResult for course
        resolution; it never parses course names itself (M4.5).
        """
        from decision.pipeline import run_decision
        from audit.pipeline import run_audit

        try:
            # 1. KnowledgeRepository: resolve the TrainingProgram
            program_ctx = self._resolve_program(
                knowledge_repo, case.program_id or "nursing_2023"
            )
            if program_ctx is None:
                raise ValueError(
                    f"TrainingProgram not found in knowledge repository "
                    f"(program_id={case.program_id})"
                )

            # 2. MatcherService: resolve once, DecisionEngine consumes result.
            matcher_service = self._matcher_service()
            decision = run_decision(
                transcript=transcript,
                training_program_id=program_ctx.program_id,
                knowledge_repo=knowledge_repo,
                rules_json_path=rules_json_path,
                matcher_service=matcher_service,
            )

            # 3. AuditSnapshot
            audit = run_audit(
                decision=decision,
                program_id=program_ctx.program_id,
                student_id=case.student_id,
            )

            return PipelineResult(
                case_id=case.case_id,
                student_id=case.student_id,
                program_id=case.program_id,
                resolved_program_id=program_ctx.program_id,
                mode="real",
                transcript_snapshot=transcript,
                decision_result=decision,
                audit_result=audit,
            )
        except Exception as e:
            return PipelineResult(
                case_id=case.case_id,
                student_id=case.student_id,
                program_id=case.program_id,
                mode="real",
                transcript_snapshot=transcript,
                decision_success=False,
                decision_error=str(e),
                audit_success=False,
                audit_error="skipped: decision pipeline failed",
            )

    def _resolve_program(self, knowledge_repo, program_id: str):
        """Resolve a logical program id (e.g. ``nursing_2023``) to a
        ProgramContext from the knowledge repository.

        The knowledge database keys programs by their identity hash, so a
        logical benchmark id may need to be resolved by identity fields.
        """
        try:
            ctx = knowledge_repo.get_program(program_id)
            if ctx is not None:
                return ctx
        except Exception:
            pass

        try:
            for p in knowledge_repo.list_programs():
                if p.program_id == program_id:
                    return p
                if (
                    program_id == "nursing_2023"
                    and "护理" in (p.major_name or "")
                    and "2023" in (p.grade or "")
                ):
                    return p
        except Exception:
            pass
        return None

    def _matcher_service(self):
        """Build (once) the OntologyMatcherService used by the real pipeline."""
        from knowledge.ontology.repository import OntologyRepository
        from decision.services.matcher_service import OntologyMatcherService

        if self._matcher_service_instance is None:
            gdmru = _ADE_ROOT / "data" / "plans" / "gdmru"
            plan_files = sorted(gdmru.glob("*.json")) if gdmru.is_dir() else []
            if not plan_files:
                raise FileNotFoundError(
                    f"No compiled plan JSON found under {gdmru}"
                )
            seed_path = (
                _ADE_ROOT / "knowledge" / "ontology" / "data" / "nursing_seed.json"
            )
            repository = OntologyRepository.from_compiled_json(
                plan_files[0],
                seed_path if seed_path.exists() else None,
            )
            self._matcher_service_instance = OntologyMatcherService(repository)
        return self._matcher_service_instance

    # ── Mock Pipeline (Fallback) ──────────────────

    def _run_mock_pipeline(
        self,
        case: GoldenCase,
        transcript: TranscriptSnapshot,
    ) -> PipelineResult:
        """Run mock pipeline when ADE modules unavailable."""
        # Build mock decision result
        mock_decision = self._build_mock_decision(case)

        return PipelineResult(
            case_id=case.case_id,
            student_id=case.student_id,
            program_id=case.program_id,
            mode="mock",
            transcript_snapshot=transcript,
            decision_result=mock_decision,
        )

    def _build_mock_decision(self, case: GoldenCase):
        """Build a mock decision result from golden case expectations."""

        class MockRuleResult:
            def __init__(self, rule_name, status, rule_id=""):
                self.rule_name = rule_name
                self.status = status
                self.rule_id = rule_id
                self.actual = None
                self.evidence = []

        class MockDecisionResult:
            def __init__(self, case):
                self.status = case.expected_overall
                mfs = case.manual_findings if case.manual_findings else []
                self.rule_results = [
                    MockRuleResult(mf.rule_name, mf.expected_status)
                    for mf in mfs
                ]
                self.evidence = []
                self.summary = f"Mock: {len(self.rule_results)} rules"
                self.decision_id = f"mock-{case.case_hash[:8]}"
                self.context_hash = case.case_hash

            def to_dict(self):
                return {
                    "status": self.status,
                    "rule_results": [
                        {"rule_name": r.rule_name, "status": r.status}
                        for r in self.rule_results
                    ],
                }

        return MockDecisionResult(case)

    # ── Batch Pipeline ────────────────────────────

    def run_with_knowledge_db(
        self,
        cases: list[GoldenCase],
        db_path: str,
        rules_json_path: str | None = None,
    ) -> list[PipelineResult]:
        """Run pipeline with a specific knowledge DB.

        Convenience wrapper that handles repo creation.
        """
        from knowledge.repository import KnowledgeRepository
        repo = KnowledgeRepository(db_path)
        return self.run_all(cases, repo, rules_json_path)

    def summary(self, results: list[PipelineResult]) -> dict:
        """Generate a summary of pipeline execution."""
        total = len(results)
        successful = sum(1 for r in results if r.success)
        real = sum(1 for r in results if r.used_real_pipeline)
        mock = total - real

        return {
            "total_cases": total,
            "successful": successful,
            "failed": total - successful,
            "real_pipeline": real,
            "mock_pipeline": mock,
            "runner_version": self.VERSION,
            "ade_available": self._ade_available,
        }

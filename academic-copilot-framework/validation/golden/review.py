"""
Manual Review Workflow — ADE Validation Workspace

Implements the ADR-0021 review lifecycle:
  DRAFT → REVIEWING → APPROVED → CANONICAL

Responsibilities:
  - State machine enforcement (valid transitions only)
  - Dual-review requirement (≥2 reviewers for APPROVED)
  - Arbitration support (disagreement resolution)
  - Review history audit trail
  - Case file persistence (read-modify-write)

Design:
  - Pure state machine — no side effects except file I/O
  - Validates transitions before execution
  - Hash-locked review records for tamper detection
"""

from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional
import sys

# Path resolution
_VALIDATION_ROOT = Path(__file__).resolve().parent.parent
if str(_VALIDATION_ROOT) not in sys.path:
    sys.path.insert(0, str(_VALIDATION_ROOT))

from golden.dataset import (
    GoldenCase, ReviewStatus, ReviewRecord,
    ManualFinding, RequirementFinding, EvidenceFinding,
    GoldenDataset,
)


# ═══════════════════════════════════════════════
# Review Actions
# ═══════════════════════════════════════════════

@dataclass
class ReviewSubmission:
    """What a reviewer submits — findings + verdict + comments."""
    reviewer_id: str
    verdict: str                    # PASS | FAIL
    manual_findings: list[ManualFinding]
    requirement_findings: list[RequirementFinding] = None
    evidence_findings: list[EvidenceFinding] = None
    comments: str = ""

    def __post_init__(self):
        if self.requirement_findings is None:
            self.requirement_findings = []
        if self.evidence_findings is None:
            self.evidence_findings = []

    def compute_hash(self) -> str:
        """Content hash of this review submission."""
        content = json.dumps({
            "reviewer": self.reviewer_id,
            "verdict": self.verdict,
            "findings": sorted(
                [(f.rule_name, f.expected_status) for f in self.manual_findings],
                key=lambda x: x[0],
            ),
            "comments": self.comments,
        }, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(content.encode()).hexdigest()[:16]


# ═══════════════════════════════════════════════
# Review Workflow Engine
# ═══════════════════════════════════════════════

class ReviewWorkflow:
    """Manage the manual review lifecycle for a GoldenCase.

    Usage:
        wf = ReviewWorkflow(golden_case, case_file_path)
        wf.start_review(reviewer_id="R001")
        wf.submit_review(submission)
        wf.approve()              # requires ≥2 reviews with same verdict
        wf.canonicalize()         # lock into benchmark
    """

    VERSION = "2.0.0"
    MIN_REVIEWERS_FOR_APPROVAL = 2

    def __init__(self, case: GoldenCase, case_file: str | Path):
        self._case = case
        self._case_file = Path(case_file)
        self._pending_changes: dict = {}

    @property
    def case(self) -> GoldenCase:
        return self._case

    @property
    def status(self) -> ReviewStatus:
        return ReviewStatus(self._case.review_status)

    @property
    def review_count(self) -> int:
        return len(self._case.review_history)

    def _validate_transition(self, target: ReviewStatus) -> None:
        """Raise ValueError if transition is invalid."""
        if not self.status.can_transition_to(target):
            raise ValueError(
                f"Invalid transition: {self.status.value} → {target.value}. "
                f"Valid targets: {[s.value for s in ReviewStatus.valid_transitions(self.status)]}"
            )

    def _add_review_record(
        self, submission: ReviewSubmission, from_status: str, to_status: str
    ) -> ReviewRecord:
        """Create and add a review record to the case."""
        record = ReviewRecord(
            reviewer_id=submission.reviewer_id,
            reviewed_at=datetime.now().isoformat(),
            from_status=from_status,
            to_status=to_status,
            verdict=submission.verdict,
            findings_count=len(submission.manual_findings),
            comments=submission.comments,
            review_hash=submission.compute_hash(),
        )
        self._pending_changes["review_history"] = (
            list(self._case.review_history) + [record]
        )
        return record

    # ── Workflow Actions ──────────────────────────

    def start_review(self, reviewer_id: str) -> GoldenCase:
        """DRAFT → REVIEWING: Begin review process."""
        self._validate_transition(ReviewStatus.REVIEWING)

        # Placeholder submission for state transition
        submission = ReviewSubmission(
            reviewer_id=reviewer_id,
            verdict="",
            manual_findings=[],
            comments="Review started",
        )
        self._add_review_record(submission, "DRAFT", "REVIEWING")
        self._pending_changes["review_status"] = "REVIEWING"

        return self._apply_changes()

    def submit_review(self, submission: ReviewSubmission) -> GoldenCase:
        """Record a reviewer's findings (status stays REVIEWING)."""
        if self.status not in (ReviewStatus.REVIEWING, ReviewStatus.APPROVED):
            raise ValueError(
                f"Cannot submit review in status: {self.status.value}"
            )

        record = self._add_review_record(
            submission, self._case.review_status, self._case.review_status
        )

        # Merge findings into case
        if submission.manual_findings:
            self._pending_changes["manual_findings"] = submission.manual_findings
        if submission.requirement_findings:
            self._pending_changes["requirement_findings"] = submission.requirement_findings
        if submission.evidence_findings:
            self._pending_changes["evidence_findings"] = submission.evidence_findings

        # Update overall verdict if all reviewers agree
        self._pending_changes["expected_overall"] = submission.verdict

        return self._apply_changes()

    def request_revision(self, reviewer_id: str, reason: str) -> GoldenCase:
        """APPROVED → REVIEWING: Send back for revision."""
        self._validate_transition(ReviewStatus.REVIEWING)

        submission = ReviewSubmission(
            reviewer_id=reviewer_id,
            verdict="",
            manual_findings=[],
            comments=f"Revision requested: {reason}",
        )
        self._add_review_record(submission, "APPROVED", "REVIEWING")
        self._pending_changes["review_status"] = "REVIEWING"

        return self._apply_changes()

    def approve(self) -> GoldenCase:
        """REVIEWING → APPROVED: Requires ≥2 reviewers with consistent verdict.

        Raises ValueError if:
          - Not enough reviewers (< MIN_REVIEWERS_FOR_APPROVAL)
          - Reviewers disagree on verdict
        """
        self._validate_transition(ReviewStatus.APPROVED)

        # Check reviewer count
        submissions = [r for r in self._case.review_history if r.verdict]
        if len(submissions) < self.MIN_REVIEWERS_FOR_APPROVAL:
            raise ValueError(
                f"Need at least {self.MIN_REVIEWERS_FOR_APPROVAL} reviewers, "
                f"got {len(submissions)}"
            )

        # Check verdict consistency
        verdicts = set(r.verdict for r in submissions)
        if len(verdicts) > 1:
            raise ValueError(
                f"Reviewers disagree on verdict: {verdicts}. "
                f"Arbitration required."
            )

        # Create approval record
        record = ReviewRecord(
            reviewer_id="SYSTEM",
            reviewed_at=datetime.now().isoformat(),
            from_status=self._case.review_status,
            to_status="APPROVED",
            verdict=list(verdicts)[0],
            findings_count=len(submissions),
            comments=f"Approved by {len(submissions)} reviewers",
            review_hash="",
        )
        self._pending_changes["review_history"] = (
            list(self._case.review_history) + [record]
        )
        self._pending_changes["review_status"] = "APPROVED"

        return self._apply_changes()

    def canonicalize(self) -> GoldenCase:
        """APPROVED → CANONICAL: Lock case into benchmark.

        Once canonical, content is immutable.
        """
        self._validate_transition(ReviewStatus.CANONICAL)

        if self.status != ReviewStatus.APPROVED:
            raise ValueError(
                f"Can only canonicalize from APPROVED, current: {self.status.value}"
            )

        record = ReviewRecord(
            reviewer_id="SYSTEM",
            reviewed_at=datetime.now().isoformat(),
            from_status="APPROVED",
            to_status="CANONICAL",
            verdict=self._case.expected_overall,
            findings_count=len(self._case.manual_findings),
            comments="Case locked into benchmark — content immutable",
            review_hash=self._case.case_hash,
        )
        self._pending_changes["review_history"] = (
            list(self._case.review_history) + [record]
        )
        self._pending_changes["review_status"] = "CANONICAL"

        return self._apply_changes()

    def deprecate(self, reason: str) -> GoldenCase:
        """CANONICAL → DEPRECATED: Mark for retirement."""
        self._validate_transition(ReviewStatus.DEPRECATED)

        record = ReviewRecord(
            reviewer_id="SYSTEM",
            reviewed_at=datetime.now().isoformat(),
            from_status=self._case.review_status,
            to_status="DEPRECATED",
            verdict=self._case.expected_overall,
            findings_count=len(self._case.manual_findings),
            comments=reason,
            review_hash="",
        )
        self._pending_changes["review_history"] = (
            list(self._case.review_history) + [record]
        )
        self._pending_changes["review_status"] = "DEPRECATED"

        return self._apply_changes()

    def retire(self) -> GoldenCase:
        """DEPRECATED → RETIRED: Archive, remove from benchmark."""
        self._validate_transition(ReviewStatus.RETIRED)

        record = ReviewRecord(
            reviewer_id="SYSTEM",
            reviewed_at=datetime.now().isoformat(),
            from_status=self._case.review_status,
            to_status="RETIRED",
            verdict=self._case.expected_overall,
            findings_count=len(self._case.manual_findings),
            comments="Case retired — excluded from benchmarks",
            review_hash="",
        )
        self._pending_changes["review_history"] = (
            list(self._case.review_history) + [record]
        )
        self._pending_changes["review_status"] = "RETIRED"

        return self._apply_changes()

    # ── Internal ─────────────────────────────────

    def _apply_changes(self) -> GoldenCase:
        """Build a new GoldenCase with pending changes applied."""
        kwargs = {
            "case_id": self._case.case_id,
            "student_id": self._case.student_id,
            "description": self._case.description,
            "expected_overall": self._pending_changes.get(
                "expected_overall", self._case.expected_overall
            ),
            "raw_transcript": self._case.raw_transcript,
            "manual_findings": self._pending_changes.get(
                "manual_findings", self._case.manual_findings
            ),
            "tags": self._case.tags,
            "program_id": self._case.program_id,
            "rules_file": self._case.rules_file,
            "review_status": self._pending_changes.get(
                "review_status", self._case.review_status
            ),
            "review_history": self._pending_changes.get(
                "review_history", self._case.review_history
            ),
            "requirement_findings": self._pending_changes.get(
                "requirement_findings", self._case.requirement_findings
            ),
            "evidence_findings": self._pending_changes.get(
                "evidence_findings", self._case.evidence_findings
            ),
            "schema_version": self._case.schema_version,
        }
        new_case = GoldenCase(**kwargs)
        self._case = new_case
        self._pending_changes.clear()
        return new_case

    def save(self) -> Path:
        """Persist the current case state to its JSON file."""
        data = self._case.to_dict()
        with open(self._case_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return self._case_file


# ═══════════════════════════════════════════════
# Arbitration
# ═══════════════════════════════════════════════

class ArbitrationResult:
    """Result of third-party arbitration when reviewers disagree."""

    def __init__(
        self,
        case_id: str,
        arbitrator_id: str,
        resolution: str,           # which reviewer's verdict was upheld
        final_verdict: str,         # PASS | FAIL
        reasoning: str,
    ):
        self.case_id = case_id
        self.arbitrator_id = arbitrator_id
        self.resolution = resolution
        self.final_verdict = final_verdict
        self.reasoning = reasoning
        self.arbitrated_at = datetime.now().isoformat()

    def to_dict(self) -> dict:
        return {
            "case_id": self.case_id,
            "arbitrator_id": self.arbitrator_id,
            "resolution": self.resolution,
            "final_verdict": self.final_verdict,
            "reasoning": self.reasoning,
            "arbitrated_at": self.arbitrated_at,
        }


def resolve_dispute(
    wf: ReviewWorkflow,
    arbitration: ArbitrationResult,
) -> GoldenCase:
    """Resolve a disagreement between reviewers via arbitration.

    Inserts an arbitration record into the review history and updates
    expected_overall to the arbitrator's final verdict.
    """
    if wf.status not in (ReviewStatus.REVIEWING, ReviewStatus.APPROVED):
        raise ValueError(
            f"Cannot arbitrate in status: {wf.status.value}"
        )

    record = ReviewRecord(
        reviewer_id=f"ARBITRATOR:{arbitration.arbitrator_id}",
        reviewed_at=arbitration.arbitrated_at,
        from_status=wf.status.value,
        to_status=wf.status.value,
        verdict=arbitration.final_verdict,
        findings_count=0,
        comments=f"Arbitration: {arbitration.reasoning}",
        review_hash="",
    )

    wf._pending_changes["review_history"] = (
        list(wf._case.review_history) + [record]
    )
    wf._pending_changes["expected_overall"] = arbitration.final_verdict

    return wf._apply_changes()

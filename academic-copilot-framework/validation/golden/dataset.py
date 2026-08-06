"""
Golden Student Dataset — ADE Validation Workspace

Defines:
  - GoldenCase: a canonical test case (V2: + review workflow, requirement/evidence findings)
  - ReviewStatus: state machine for manual review lifecycle
  - RequirementFinding / EvidenceFinding: multi-level manual findings
  - ReviewRecord: audit trail for review actions
  - GoldenDataset: collection of GoldenCases with loader

Each case is a self-contained JSON file with:
  - Student transcript (raw courses)
  - Expected ADE audit result (PASS/FAIL)
  - Multi-level manual audit findings (rule + requirement + evidence)
  - Review workflow state and history
  - Metadata (case_id, description, tags)

Design:
  - All cases are reproducible (deterministic hash)
  - Loaded via GoldenDataset loader
  - Backward compatible with V1 cases
  - Never modifies core test fixtures
"""

from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional
import sys

# Path resolution
_ADE_ROOT = Path(__file__).resolve().parent.parent.parent / "packages" / "ade"
if str(_ADE_ROOT) not in sys.path:
    sys.path.insert(0, str(_ADE_ROOT))

from student.models import TranscriptSnapshot


# ═══════════════════════════════════════════════
# Review Status — state machine
# ═══════════════════════════════════════════════

class ReviewStatus(str, Enum):
    """Case review lifecycle state (ADR-0021).

    DRAFT → REVIEWING → APPROVED → CANONICAL
                                    ↓
                               DEPRECATED → RETIRED
    """
    DRAFT = "DRAFT"              # 初始创建，未有人工审核
    REVIEWING = "REVIEWING"      # 至少 1 位审核人在审核中
    APPROVED = "APPROVED"        # 至少 2 位审核人一致通过
    CANONICAL = "CANONICAL"      # 锁定，参与 Benchmark
    DEPRECATED = "DEPRECATED"    # 标记但仍保留，用于回归
    RETIRED = "RETIRED"          # 归档，不参与任何计算

    @classmethod
    def valid_transitions(cls, from_status: "ReviewStatus") -> set["ReviewStatus"]:
        """Return valid next states from a given status."""
        transitions = {
            cls.DRAFT: {cls.REVIEWING, cls.DEPRECATED, cls.RETIRED},
            cls.REVIEWING: {cls.APPROVED, cls.DRAFT},
            cls.APPROVED: {cls.CANONICAL, cls.REVIEWING},
            cls.CANONICAL: {cls.DEPRECATED},
            cls.DEPRECATED: {cls.RETIRED},
            cls.RETIRED: set(),
        }
        return transitions.get(from_status, set())

    def can_transition_to(self, target: "ReviewStatus") -> bool:
        return target in self.valid_transitions(self)


# ═══════════════════════════════════════════════
# Multi-level Manual Findings (V2)
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class ManualFinding:
    """A single finding from the manual (human) audit — Level 2: Rule.

    Each finding states what the human auditor determined for a specific rule.
    """
    rule_name: str
    expected_status: str            # PASS | FAIL
    expected_value: Optional[float] = None
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "rule_name": self.rule_name,
            "expected_status": self.expected_status,
            "expected_value": self.expected_value,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ManualFinding":
        return cls(
            rule_name=d["rule_name"],
            expected_status=d["expected_status"],
            expected_value=d.get("expected_value"),
            notes=d.get("notes", ""),
        )


@dataclass(frozen=True)
class RequirementFinding:
    """Level 2: Per-requirement (module/course) manual finding.

    More granular than rule-level — maps to TrainingProgram requirements.
    """
    requirement_id: str             # unique ID for this requirement
    requirement_name: str           # e.g., "通识公共课≥45", "内科护理学必修"
    requirement_type: str           # CREDIT | COURSE | MODULE | CERTIFICATE
    expected_status: str            # MET | NOT_MET | PARTIAL
    expected_value: Optional[float] = None  # expected credits/count
    actual_value: Optional[float] = None    # manual calculation
    parent_rule: str = ""           # which rule this requirement maps to
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "requirement_id": self.requirement_id,
            "requirement_name": self.requirement_name,
            "requirement_type": self.requirement_type,
            "expected_status": self.expected_status,
            "expected_value": self.expected_value,
            "actual_value": self.actual_value,
            "parent_rule": self.parent_rule,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "RequirementFinding":
        return cls(
            requirement_id=d["requirement_id"],
            requirement_name=d["requirement_name"],
            requirement_type=d.get("requirement_type", "CREDIT"),
            expected_status=d["expected_status"],
            expected_value=d.get("expected_value"),
            actual_value=d.get("actual_value"),
            parent_rule=d.get("parent_rule", ""),
            notes=d.get("notes", ""),
        )


@dataclass(frozen=True)
class EvidenceFinding:
    """Level 3: Per-evidence manual finding.

    Maps to individual EvidenceLinks in the ADE evidence chain.
    Tracks which specific course records support/fail a requirement.
    """
    evidence_id: str                # unique ID
    evidence_type: str              # COURSE | CREDIT | MODULE | SOURCE
    description: str                # human-readable
    course_name: str = ""           # mapped course (for COURSE type)
    course_credits: float = 0.0     # course credits
    course_grade: Optional[float] = None
    course_passed: bool = True
    manual_judgment: str = "CORRECT"  # CORRECT | INCORRECT | MISSING | EXTRA
    parent_requirement: str = ""    # which requirement this evidence maps to
    parent_rule: str = ""           # which rule this evidence maps to
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "evidence_id": self.evidence_id,
            "evidence_type": self.evidence_type,
            "description": self.description,
            "course_name": self.course_name,
            "course_credits": self.course_credits,
            "course_grade": self.course_grade,
            "course_passed": self.course_passed,
            "manual_judgment": self.manual_judgment,
            "parent_requirement": self.parent_requirement,
            "parent_rule": self.parent_rule,
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "EvidenceFinding":
        return cls(
            evidence_id=d["evidence_id"],
            evidence_type=d.get("evidence_type", "COURSE"),
            description=d.get("description", ""),
            course_name=d.get("course_name", ""),
            course_credits=d.get("course_credits", 0.0),
            course_grade=d.get("course_grade"),
            course_passed=d.get("course_passed", True),
            manual_judgment=d.get("manual_judgment", "CORRECT"),
            parent_requirement=d.get("parent_requirement", ""),
            parent_rule=d.get("parent_rule", ""),
            notes=d.get("notes", ""),
        )


# ═══════════════════════════════════════════════
# Review Record — audit trail
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class ReviewRecord:
    """A single review action in the case's audit trail."""
    reviewer_id: str                # anonymized reviewer identity
    reviewed_at: str                # ISO 8601 timestamp
    from_status: str                # status before review
    to_status: str                  # status after review
    verdict: str = ""               # PASS | FAIL (overall)
    findings_count: int = 0         # number of manual findings recorded
    comments: str = ""              # reviewer notes
    review_hash: str = ""           # content hash of the review

    def to_dict(self) -> dict:
        return {
            "reviewer_id": self.reviewer_id,
            "reviewed_at": self.reviewed_at,
            "from_status": self.from_status,
            "to_status": self.to_status,
            "verdict": self.verdict,
            "findings_count": self.findings_count,
            "comments": self.comments,
            "review_hash": self.review_hash,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "ReviewRecord":
        return cls(
            reviewer_id=d["reviewer_id"],
            reviewed_at=d["reviewed_at"],
            from_status=d.get("from_status", ""),
            to_status=d.get("to_status", ""),
            verdict=d.get("verdict", ""),
            findings_count=d.get("findings_count", 0),
            comments=d.get("comments", ""),
            review_hash=d.get("review_hash", ""),
        )


# ═══════════════════════════════════════════════
# GoldenCase V2 — canonical validation case
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class GoldenCase:
    """A single golden validation case (V2).

    Contains:
      - Raw transcript data (for TranscriptAdapter)
      - Expected overall result (PASS/FAIL)
      - Multi-level manual findings (rule + requirement + evidence)
      - Review workflow state and history
      - Metadata for provenance
    """
    case_id: str
    student_id: str
    description: str
    expected_overall: str           # PASS | FAIL
    raw_transcript: dict            # Raw JSON for TranscriptAdapter.from_dict()
    manual_findings: list[ManualFinding] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    program_id: str = ""
    rules_file: str = ""

    # V2 fields
    review_status: str = "DRAFT"    # ReviewStatus value
    review_history: list[ReviewRecord] = field(default_factory=list)
    requirement_findings: list[RequirementFinding] = field(default_factory=list)
    evidence_findings: list[EvidenceFinding] = field(default_factory=list)
    schema_version: str = "2.0"     # dataset schema version

    # Cached transcript snapshot (populated after load)
    _snapshot: Optional[TranscriptSnapshot] = None

    @property
    def is_canonical(self) -> bool:
        """Is this case locked into the benchmark?"""
        return ReviewStatus(self.review_status) == ReviewStatus.CANONICAL

    @property
    def is_approved(self) -> bool:
        """Has this case passed dual review?"""
        return ReviewStatus(self.review_status) in (
            ReviewStatus.APPROVED, ReviewStatus.CANONICAL
        )

    @property
    def reviewer_count(self) -> int:
        """Number of unique reviewers who have reviewed this case."""
        return len(set(r.reviewer_id for r in self.review_history))

    @property
    def case_hash(self) -> str:
        """Deterministic case hash for reproducibility tracking."""
        content = json.dumps({
            "case_id": self.case_id,
            "student_id": self.student_id,
            "expected_overall": self.expected_overall,
            "review_status": self.review_status,
            "schema_version": self.schema_version,
            "courses": sorted(
                [(c["course_name"], c.get("credits", 0))
                 for c in self.raw_transcript.get("courses", [])],
                key=lambda x: x[0],
            ),
        }, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def can_transition_to(self, target: str) -> bool:
        """Check if a status transition is valid."""
        try:
            current = ReviewStatus(self.review_status)
            target_enum = ReviewStatus(target)
            return current.can_transition_to(target_enum)
        except ValueError:
            return False

    def to_dict(self) -> dict:
        result = {
            "case_id": self.case_id,
            "student_id": self.student_id,
            "description": self.description,
            "expected_overall": self.expected_overall,
            "transcript": self.raw_transcript,
            "manual_findings": [f.to_dict() for f in self.manual_findings],
            "tags": self.tags,
            "program_id": self.program_id,
            "rules_file": self.rules_file,
            "case_hash": self.case_hash,
            # V2 fields
            "review_status": self.review_status,
            "review_history": [r.to_dict() for r in self.review_history],
            "requirement_findings": [r.to_dict() for r in self.requirement_findings],
            "evidence_findings": [e.to_dict() for e in self.evidence_findings],
            "schema_version": self.schema_version,
        }
        return result

    @classmethod
    def from_dict(cls, d: dict) -> "GoldenCase":
        """Load a GoldenCase from a dict (JSON file content). Backward compatible with V1."""
        return cls(
            case_id=d["case_id"],
            student_id=d["student_id"],
            description=d["description"],
            expected_overall=d["expected_overall"],
            raw_transcript=d.get("transcript", {}),
            manual_findings=[
                ManualFinding.from_dict(f)
                for f in d.get("manual_findings", [])
            ],
            tags=d.get("tags", []),
            program_id=d.get("program_id", ""),
            rules_file=d.get("rules_file", ""),
            # V2 fields (with defaults for backward compat)
            review_status=d.get("review_status", "DRAFT"),
            review_history=[
                ReviewRecord.from_dict(r)
                for r in d.get("review_history", [])
            ],
            requirement_findings=[
                RequirementFinding.from_dict(r)
                for r in d.get("requirement_findings", [])
            ],
            evidence_findings=[
                EvidenceFinding.from_dict(e)
                for e in d.get("evidence_findings", [])
            ],
            schema_version=d.get("schema_version", "1.0"),
        )


# ═══════════════════════════════════════════════
# GoldenDataset — collection loader
# ═══════════════════════════════════════════════

class GoldenDataset:
    """Load and manage golden validation cases.

    Usage:
        ds = GoldenDataset("validation/cases/nursing")
        for case in ds.cases:
            snapshot = TranscriptAdapter().from_dict(case.raw_transcript)
            ...
    """

    def __init__(self, cases_dir: str | Path):
        self.cases_dir = Path(cases_dir)
        self._cases: list[GoldenCase] = []
        self._loaded = False

    def load(self) -> list[GoldenCase]:
        """Load all golden cases from the directory."""
        if self._loaded:
            return self._cases

        if not self.cases_dir.exists():
            raise FileNotFoundError(f"Cases directory not found: {self.cases_dir}")

        json_files = sorted(self.cases_dir.glob("case_*.json"))
        if not json_files:
            raise ValueError(f"No case_*.json files found in {self.cases_dir}")

        for f in json_files:
            with open(f, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            case = GoldenCase.from_dict(data)
            self._cases.append(case)

        self._loaded = True
        return self._cases

    @property
    def cases(self) -> list[GoldenCase]:
        if not self._loaded:
            self.load()
        return self._cases

    def get_by_id(self, case_id: str) -> Optional[GoldenCase]:
        for c in self.cases:
            if c.case_id == case_id:
                return c
        return None

    def by_status(self, status: str) -> list[GoldenCase]:
        """Filter cases by review_status."""
        return [c for c in self.cases if c.review_status == status]

    def canonical_cases(self) -> list[GoldenCase]:
        return [c for c in self.cases if c.is_canonical]

    def summary(self) -> dict:
        """Return a summary of loaded cases (V2)."""
        cases = self.cases
        status_counts = {}
        for c in cases:
            s = c.review_status
            status_counts[s] = status_counts.get(s, 0) + 1

        return {
            "total_cases": len(cases),
            "expected_pass": sum(
                1 for c in cases if c.expected_overall == "PASS"
            ),
            "expected_fail": sum(
                1 for c in cases if c.expected_overall == "FAIL"
            ),
            "by_review_status": status_counts,
            "by_tag": {
                tag: sum(1 for c in cases if tag in c.tags)
                for tag in sorted(set(t for c in cases for t in c.tags))
            },
            "v2_fields": {
                "with_requirements": sum(
                    1 for c in cases if c.requirement_findings
                ),
                "with_evidence": sum(
                    1 for c in cases if c.evidence_findings
                ),
                "with_reviews": sum(
                    1 for c in cases if c.review_history
                ),
            },
            "cases": [
                {
                    "case_id": c.case_id,
                    "student_id": c.student_id,
                    "expected": c.expected_overall,
                    "review_status": c.review_status,
                    "courses": len(c.raw_transcript.get("courses", [])),
                    "findings": len(c.manual_findings),
                    "requirements": len(c.requirement_findings),
                    "evidence": len(c.evidence_findings),
                    "reviewers": c.reviewer_count,
                    "tags": c.tags,
                }
                for c in cases
            ],
        }

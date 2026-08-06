"""
TrainingProgram Identity Management — ADE Knowledge Layer

Implements:
  ADR-0011: TrainingProgram Identity & Deduplication
  ADR-0013: Program Identity Lifecycle
  ADR-0014: KQA Confidence Policy & Quality Gates

TrainingProgram Identity is a composite key, NOT determined by filename.
Multiple artifacts (PDF with different names, re-uploads, Word/PDF variants)
can map to the same TrainingProgram entity.

Identity Key = f(school_code, college_name, major_name, grade, effective_year, schema_version)
program_id = SHA256(identity canonical string)[:16] — deterministic, used as SQLite PK.
"""

from __future__ import annotations
from typing import Optional
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import hashlib


# ═══════════════════════════════════════════════
# Quality Status (ADR-0014)
# ═══════════════════════════════════════════════

class QualityStatus(str, Enum):
    """Frozen quality gate status per ADR-0014.

    Status is persistent — once set, it does NOT change
    unless a re-evaluation is explicitly triggered.
    """
    COMPILED = "COMPILED"                 # Compiler output generated
    VALIDATED = "VALIDATED"               # Schema validation passed
    KQA_COMPLETED = "KQA_COMPLETED"       # KQA scan finished
    PROMOTED = "PROMOTED"                 # Passed Promotion Gate
    RULE_ENGINE_READY = "RULE_ENGINE_READY"  # Can enter Audit Engine

    @classmethod
    def from_kqa_score(cls, score: int, has_blocking_issues: bool = False) -> "QualityStatus":
        """Determine quality_status from KQA score per ADR-0014 gates.

        Gate rules (frozen):
          READY:               score ≥ 90 AND no blocking issues
          ACCEPT_WITH_WARNING: 70 ≤ score ≤ 89
          REVIEW_REQUIRED:     score < 70
        """
        if score >= 90 and not has_blocking_issues:
            return cls.PROMOTED
        elif score >= 70:
            return cls.KQA_COMPLETED  # KQA done but not promoted
        else:
            return cls.KQA_COMPLETED  # KQA done but review required

    @property
    def can_promote_to_ready(self) -> bool:
        """Can this status be promoted to RULE_ENGINE_READY?"""
        return self in (QualityStatus.PROMOTED,)

    @property
    def is_auditable(self) -> bool:
        """Is this program ready for Audit Engine?"""
        return self in (QualityStatus.PROMOTED, QualityStatus.RULE_ENGINE_READY)


@dataclass
class QualityGate:
    """Frozen quality gate thresholds per ADR-0014.

    These values are ADR-frozen. Changes require RFC.
    """
    READY_SCORE_MIN: int = 90
    ACCEPT_SCORE_MIN: int = 70
    ACCEPT_SCORE_MAX: int = 89

    @classmethod
    def evaluate(cls, score: int, blocking_issues: int = 0) -> QualityStatus:
        if score >= cls.READY_SCORE_MIN and blocking_issues == 0:
            return QualityStatus.PROMOTED
        elif score >= cls.ACCEPT_SCORE_MIN:
            return QualityStatus.KQA_COMPLETED
        else:
            return QualityStatus.KQA_COMPLETED


class PromotionGate:
    """Explicit state transition between KQA and Registry (ADR-0014 §3).

    Promotion is NOT automatic. It requires:
      1. KQA scan completed
      2. Score ≥ QualityGate threshold
      3. No blocking (severity=error) issues
      4. Explicit promotion call
    """

    @staticmethod
    def promote(
        entry: "ProgramEntry",
        kqa_score: int,
        blocking_issues: int = 0,
    ) -> QualityStatus:
        """Attempt to promote a program through the quality gate.

        Returns the resulting QualityStatus.
        """
        new_status = QualityGate.evaluate(kqa_score, blocking_issues)
        entry.quality_status = new_status
        return new_status

    @staticmethod
    def mark_rule_engine_ready(entry: "ProgramEntry") -> bool:
        """Final promotion step: mark as RULE_ENGINE_READY.

        Only PROMOTED entries can be marked ready.
        """
        if entry.quality_status == QualityStatus.PROMOTED:
            entry.quality_status = QualityStatus.RULE_ENGINE_READY
            return True
        return False


@dataclass(frozen=True)
class ProgramIdentity:
    """Immutable composite key for a TrainingProgram entity.

    ADR-0011 specifies this as the canonical identity, independent of source artifacts.
    """
    school_code: str
    major_name: str
    grade: str
    college_name: Optional[str] = None
    effective_year: Optional[str] = None
    schema_version: str = "1.0"

    def __post_init__(self):
        # Normalize: effective_year defaults to grade if not specified
        if self.effective_year is None:
            object.__setattr__(self, 'effective_year', self.grade)

    @property
    def identity_key(self) -> str:
        """Deterministic composite key for dedup.

        Format: school:college:major:grade:year:schema
        Example: gdmru:护理学院:护理学:2023:2023:1.0
        """
        college = self.college_name or "_"
        return f"{self.school_code}:{college}:{self.major_name}:{self.grade}:{self.effective_year}:{self.schema_version}"

    def hash(self) -> str:
        """Deterministic SHA256 hash → program_id for SQLite PK.

        ADR-0013: program_id is the primary key across all tables.
        Same composite key → same program_id, across environments.
        """
        canonical = f"{self.school_code}:{self.college_name or '_'}:{self.major_name}:{self.grade}:{self.effective_year}"
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]

    @property
    def program_id(self) -> str:
        """Alias for hash() — the canonical program identifier."""
        return self.hash()

    def __repr__(self) -> str:
        return f"ProgramIdentity(key={self.identity_key})"

    def is_same_entity(self, other: "ProgramIdentity") -> bool:
        """Two identities describe the same TrainingProgram if keys match."""
        return self.identity_key == other.identity_key

    def is_different_grade(self, other: "ProgramIdentity") -> bool:
        """Same major, different grade — should be different programs."""
        return (
            self.school_code == other.school_code
            and self.major_name == other.major_name
            and self.grade != other.grade
        )

    @classmethod
    def from_ir(cls, ir_document: dict) -> "ProgramIdentity":
        """Extract identity from a compiled IR document.

        Args:
            ir_document: IRDocument dict per ADR-0006 §4 (IR Format)

        Returns:
            ProgramIdentity extracted from IR metadata fields
        """
        school = ir_document.get("school", {})
        college = ir_document.get("college", {})
        major = ir_document.get("major", {})

        return cls(
            school_code=school.get("code", ""),
            college_name=college.get("name") if college else None,
            major_name=major.get("name", ""),
            grade=ir_document.get("grade", ""),
            effective_year=ir_document.get("grade", ""),
            schema_version=ir_document.get("ir_version", "1.0"),
        )


@dataclass
class ArtifactRecord:
    """A single compiler build output for a TrainingProgram.

    Multiple artifacts can belong to the same ProgramIdentity.
    """
    artifact_id: str
    source_file: str
    sha256: str
    compiler_version: str
    profile: str
    profile_version: str
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    @classmethod
    def compute_id(cls, source_file: str, sha256: str) -> str:
        """Deterministic artifact_id from source + hash."""
        return hashlib.sha256(f"{source_file}:{sha256}".encode()).hexdigest()[:12]


@dataclass
class KQARecord:
    """KQA result linked to an artifact (ADR-0012)."""
    artifact_id: str
    score: int
    confidence_level: str  # high | medium | low
    graded_at: str


@dataclass
class SnapshotMetadata:
    """Frozen metadata header for all ADE snapshots (ADR-0013 §5).

    This is the public header that precedes all business content
    (graduation, risk, reason, evidence) in M6+ snapshots.
    """
    program_id: str
    program_identity: dict
    artifact_id: str
    source_file: str
    sha256: str
    compiler_version: str
    profile: str
    profile_version: str
    kqa_score: Optional[int] = None
    kqa_confidence: Optional[str] = None
    snapshot_version: str = "1.0"
    generated_by: str = "ADE v0.1.0"
    generated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> dict:
        result = {
            "snapshot_metadata": {
                "snapshot_version": self.snapshot_version,
                "program_id": self.program_id,
                "program_identity": self.program_identity,
                "artifact": {
                    "artifact_id": self.artifact_id,
                    "source_file": self.source_file,
                    "sha256": self.sha256,
                    "compiler_version": self.compiler_version,
                    "profile": self.profile,
                    "profile_version": self.profile_version,
                },
                "generated_by": self.generated_by,
                "generated_at": self.generated_at,
            }
        }
        if self.kqa_score is not None:
            result["snapshot_metadata"]["kqa"] = {
                "score": self.kqa_score,
                "confidence_level": self.kqa_confidence,
            }
        return result


@dataclass
class ProgramEntry:
    """A TrainingProgram entity in the Registry, with its artifacts and KQA results.

    ADR-0013: Program → Artifact → CompilerBuild → Manifest lifecycle.
    ADR-0014: quality_status is persistent, not dynamically computed.
    """
    identity: ProgramIdentity
    artifacts: list[ArtifactRecord] = field(default_factory=list)
    kqa_results: dict[str, KQARecord] = field(default_factory=dict)
    quality_status: QualityStatus = QualityStatus.COMPILED

    @property
    def program_id(self) -> str:
        return self.identity.hash()

    @property
    def latest_artifact(self) -> Optional[ArtifactRecord]:
        """Return the most recently added artifact."""
        return self.artifacts[-1] if self.artifacts else None

    @property
    def canonical_artifact(self) -> Optional[ArtifactRecord]:
        """Latest artifact with KQA score ≥ 70 (ADR-0013 §4).

        If multiple qualify, pick the one with the highest compiler_version.
        If none qualify, return None — program needs review.
        """
        qualified = [
            a for a in self.artifacts
            if a.artifact_id in self.kqa_results
            and self.kqa_results[a.artifact_id].score >= 70
        ]
        if not qualified:
            return None
        return max(qualified, key=lambda a: a.compiler_version)

    @property
    def can_enter_audit(self) -> bool:
        """True if the program has a canonical artifact eligible for Audit Engine."""
        return self.canonical_artifact is not None

    @property
    def artifact_count(self) -> int:
        return len(self.artifacts)

    def add_kqa_result(self, result: "KQARecord") -> None:
        """Attach a KQA result to its artifact."""
        self.kqa_results[result.artifact_id] = result


class IdentityRegistry:
    """In-memory dedup layer between Compiler and Registry.

    Ensures one ProgramEntry per unique ProgramIdentity,
    regardless of how many source artifacts exist.
    """

    def __init__(self):
        self._entries: dict[str, ProgramEntry] = {}

    def register(
        self,
        identity: ProgramIdentity,
        artifact: ArtifactRecord,
    ) -> tuple[ProgramEntry, bool]:
        """Register a compiler artifact under its program identity.

        Returns:
            (ProgramEntry, is_new) — is_new=True if this identity was not previously registered
        """
        key = identity.identity_key

        if key in self._entries:
            entry = self._entries[key]
            # Check for duplicate artifact (same sha256)
            existing_hashes = {a.sha256 for a in entry.artifacts}
            if artifact.sha256 not in existing_hashes:
                entry.artifacts.append(artifact)
            return entry, False

        entry = ProgramEntry(identity=identity, artifacts=[artifact])
        self._entries[key] = entry
        return entry, True

    def lookup(self, identity: ProgramIdentity) -> Optional[ProgramEntry]:
        """Find a program entry by identity."""
        return self._entries.get(identity.identity_key)

    def get_statistics(self) -> dict:
        """Return dedup statistics for audits."""
        total_artifacts = sum(e.artifact_count for e in self._entries.values())
        return {
            "unique_programs": len(self._entries),
            "total_artifacts": total_artifacts,
            "duplicate_artifacts": total_artifacts - len(self._entries),
            "entries_with_multiple_artifacts": sum(
                1 for e in self._entries.values() if e.artifact_count > 1
            ),
        }

    def __len__(self) -> int:
        return len(self._entries)

"""
Step 2.2: Mapper — TrainingProgram → Rows

Pure transformation. No SQL, no file I/O.
Maps domain objects (TrainingProgram dict) to database Row dataclasses.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime
import hashlib
import json

from .identity import ProgramIdentity


# ═══════════════════════════════════════════════
# Row Types — database-ready plain data
# ═══════════════════════════════════════════════

@dataclass
class ProgramIdentityRow:
    program_id: str
    identity_key: str
    school_code: str
    college_name: Optional[str]
    major_name: str
    grade: str
    effective_year: str
    schema_version: str = "1.0"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class CompilerBuildRow:
    build_id: str
    compiler_version: str
    profile: str
    profile_version: str
    sha256: str
    schema_version: str = "1.0"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class ArtifactRow:
    artifact_id: str
    program_id: str
    build_id: str
    source_file: str
    sha256: str
    file_size: Optional[int] = None
    mime_type: Optional[str] = None
    source_url: Optional[str] = None
    download_time: Optional[str] = None
    compiled_json_path: Optional[str] = None
    is_canonical: int = 0
    schema_version: str = "1.0"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class TrainingProgramRow:
    artifact_id: str
    program_id: str
    total_credits: float
    course_count: int
    module_count: int
    data_schema: str = "1.0"
    compiler_schema: str = "0.1.0"
    rule_schema: str = "2026.1"
    json_path: str = ""
    status: str = "COMPILED"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class QualityReportRow:
    report_id: str
    artifact_id: str
    program_id: str
    score: int
    quality_status: str
    confidence_level: str
    blocking_issues: int = 0
    issues_json: Optional[str] = None
    schema_version: str = "1.0"
    graded_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class PromotionEventRow:
    event_id: str
    program_id: str
    artifact_id: str
    from_status: str
    to_status: str
    gate: str
    reason: str = ""
    operator: str = "ADE_PIPELINE"
    quality_policy: str = "1.0"
    schema_version: str = "1.0"
    approved_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class ProjectionResult:
    """All rows produced by mapping one or more TrainingPrograms."""
    identities: list[ProgramIdentityRow] = field(default_factory=list)
    builds: list[CompilerBuildRow] = field(default_factory=list)
    artifacts: list[ArtifactRow] = field(default_factory=list)
    programs: list[TrainingProgramRow] = field(default_factory=list)
    quality_reports: list[QualityReportRow] = field(default_factory=list)
    promotions: list[PromotionEventRow] = field(default_factory=list)


# ═══════════════════════════════════════════════
# Mapper
# ═══════════════════════════════════════════════

def _sha12(data: str) -> str:
    return hashlib.sha256(data.encode()).hexdigest()[:12]


def _compute_artifact_id(source_file: str, content_sha: str) -> str:
    return _sha12(f"{source_file}:{content_sha}")


def map_training_program(
    tp: dict,
    source_file: str = "",
    json_path: str = "",
    compiler_version: str = "0.1.0",
    profile: str = "layout_001",
    profile_version: str = "1.0.0",
) -> ProjectionResult:
    """Map a single TrainingProgram dict to database rows.

    Pure function — no side effects.
    """
    result = ProjectionResult()

    # Serialize JSON for content hash
    content = json.dumps(tp, sort_keys=True, ensure_ascii=False)
    content_sha = _sha12(content)

    # --- Identity ---
    identity = ProgramIdentity.from_ir(tp)
    program_id = identity.hash()
    now = datetime.now().isoformat()

    result.identities.append(ProgramIdentityRow(
        program_id=program_id,
        identity_key=identity.identity_key,
        school_code=identity.school_code,
        college_name=identity.college_name,
        major_name=identity.major_name,
        grade=identity.grade,
        effective_year=identity.effective_year,
        created_at=now,
        updated_at=now,
    ))

    # --- Compiler Build ---
    build_id = _sha12(f"{compiler_version}:{profile}:{profile_version}:{content_sha}")

    result.builds.append(CompilerBuildRow(
        build_id=build_id,
        compiler_version=compiler_version,
        profile=profile,
        profile_version=profile_version,
        sha256=content_sha,
        created_at=now,
    ))

    # --- Artifact ---
    artifact_id = _compute_artifact_id(source_file or f"{identity.major_name}_{identity.grade}", content_sha)

    result.artifacts.append(ArtifactRow(
        artifact_id=artifact_id,
        program_id=program_id,
        build_id=build_id,
        source_file=source_file or f"{identity.major_name}_{identity.grade}.json",
        sha256=content_sha,
        compiled_json_path=json_path or "",
        is_canonical=1,
        created_at=now,
    ))

    # --- TrainingProgram ---
    module_count = sum(len(g.get("modules", [])) for g in tp.get("module_groups", []))
    course_count = sum(
        len(m.get("courses", []))
        for g in tp.get("module_groups", [])
        for m in g.get("modules", [])
    )

    result.programs.append(TrainingProgramRow(
        artifact_id=artifact_id,
        program_id=program_id,
        total_credits=tp.get("total_credits", 0),
        course_count=course_count,
        module_count=module_count,
        json_path=json_path or "",
        status="COMPILED",
        created_at=now,
    ))

    # --- Quality Report (default: not yet evaluated) ---
    report_id = _sha12(f"{artifact_id}:kqa")
    result.quality_reports.append(QualityReportRow(
        report_id=report_id,
        artifact_id=artifact_id,
        program_id=program_id,
        score=0,
        quality_status="PENDING",
        confidence_level="unknown",
        graded_at=now,
    ))

    # --- Promotion Event (initial: COMPILED) ---
    event_id = _sha12(f"{program_id}:NONE:COMPILED")
    result.promotions.append(PromotionEventRow(
        event_id=event_id,
        program_id=program_id,
        artifact_id=artifact_id,
        from_status="NONE",
        to_status="COMPILED",
        gate="INITIAL",
        approved_at=now,
    ))

    return result


def map_all(programs: list[dict], compiler_version: str = "0.1.0") -> ProjectionResult:
    """Map all TrainingPrograms to a single ProjectionResult.

    Deduplicates by program_id — first occurrence wins.
    """
    merged = ProjectionResult()
    seen_ids: set[str] = set()

    for tp in programs:
        temp = map_training_program(tp, compiler_version=compiler_version)
        pid = temp.identities[0].program_id if temp.identities else ""

        if pid in seen_ids:
            continue
        seen_ids.add(pid)

        merged.identities.extend(temp.identities)
        merged.builds.extend(temp.builds)
        merged.artifacts.extend(temp.artifacts)
        merged.programs.extend(temp.programs)
        merged.quality_reports.extend(temp.quality_reports)
        merged.promotions.extend(temp.promotions)

    return merged

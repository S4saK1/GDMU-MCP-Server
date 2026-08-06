"""
Knowledge Repository Adapter — ADE Validation Workspace Phase 3

Provides a KnowledgeRepository-compatible interface that:
  1. Wraps a real KnowledgeRepository when SQLite DB is available
  2. Falls back to in-memory ProgramContext from compiled JSON files
  3. Never accesses SQLite directly

Architecture constraint (ADR-0015):
  JSON = Source of Truth. SQLite = Projection.
  When DB isn't built yet, we read directly from compiled JSON.

Usage:
    adapter = ValidationKnowledgeRepo(
        compiled_json_dir="packages/ade/data/plans/",
        program_mapping={"nursing_2023": "护理学_2023_v1.json"},
    )
    program_ctx = adapter.get_program("nursing_2023")
"""

from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
import sys

# Path resolution
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)


# ═══════════════════════════════════════════════
# In-Memory ProgramContext (no SQLite dependency)
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class ProgramContext:
    """Complete domain view of a TrainingProgram — no SQLite dependency.

    Mirrors knowledge.repository.ProgramContext but constructed from
    compiled JSON files instead of SQLite JOIN queries.
    """
    program_id: str
    identity_key: str
    school_code: str
    major_name: str
    grade: str
    college_name: Optional[str]
    effective_year: str

    # TrainingProgram index
    total_credits: float
    course_count: int
    module_count: int
    status: str

    # Schema versions
    data_schema: str
    compiler_schema: str
    rule_schema: str

    # Artifact
    artifact_id: str
    artifact_sha256: str
    source_file: str
    compiled_json_path: str

    # Quality
    kqa_score: Optional[int] = None
    quality_status: Optional[str] = None
    confidence_level: Optional[str] = None

    # Promotion
    promotion_status: Optional[str] = None
    promotion_gate: Optional[str] = None
    promotion_policy: Optional[str] = None

    @property
    def is_auditable(self) -> bool:
        return self.quality_status in ("READY",) and self.promotion_status in (
            "PROMOTED", "RULE_ENGINE_READY"
        )

    @property
    def display_name(self) -> str:
        return f"{self.major_name} ({self.grade}级)"

    def to_summary(self) -> dict:
        return {
            "program_id": self.program_id,
            "major": self.major_name,
            "grade": self.grade,
            "school": self.school_code,
            "status": self.status,
            "quality": self.quality_status,
            "credits": self.total_credits,
            "courses": self.course_count,
        }


# ═══════════════════════════════════════════════
# ProgramContext Factory: JSON → ProgramContext
# ═══════════════════════════════════════════════

def _build_program_context(
    program_json: dict,
    program_id: str,
    source_file: str,
) -> ProgramContext:
    """Build a ProgramContext from compiled TrainingProgram JSON.

    This mirrors what KnowledgeRepository does via SQLite JOIN,
    but reads directly from the JSON source of truth.
    """
    school = program_json.get("school", {})
    college = program_json.get("college", {})
    major = program_json.get("major", {})

    # Count courses and modules
    courses = 0
    modules = 0
    for mg in program_json.get("module_groups", []):
        for mod in mg.get("modules", []):
            modules += 1
            courses += len(mod.get("courses", []))

    # Compute identity key
    identity_parts = [
        school.get("code", "unknown"),
        college.get("name", ""),
        major.get("name", ""),
        str(program_json.get("grade", "")),
        str(program_json.get("edu_level", "")),
        "1.0",
    ]
    identity_key = "|".join(str(p) for p in identity_parts)

    # Compute artifact hash
    json_bytes = json.dumps(program_json, sort_keys=True, ensure_ascii=False).encode()
    artifact_sha256 = hashlib.sha256(json_bytes).hexdigest()

    return ProgramContext(
        program_id=program_id,
        identity_key=identity_key,
        school_code=school.get("code", ""),
        major_name=major.get("name", ""),
        grade=str(program_json.get("grade", "")),
        college_name=college.get("name", ""),
        effective_year=str(program_json.get("grade", "")),
        total_credits=float(program_json.get("total_credits", 0)),
        course_count=courses,
        module_count=modules,
        status="COMPILED",
        data_schema="1.0",
        compiler_schema="0.1.0",
        rule_schema="2026.1",
        artifact_id=hashlib.sha256(program_id.encode()).hexdigest()[:16],
        artifact_sha256=artifact_sha256,
        source_file=source_file,
        compiled_json_path=source_file,
        # Quality: mark as READY for validation purposes
        kqa_score=90,
        quality_status="READY",
        confidence_level="high",
        # Promotion: mark as RULE_ENGINE_READY
        promotion_status="RULE_ENGINE_READY",
        promotion_gate="KQA",
        promotion_policy="ADR-0014",
    )


# ═══════════════════════════════════════════════
# ValidationKnowledgeRepo
# ═══════════════════════════════════════════════

class ValidationKnowledgeRepo:
    """KnowledgeRepository-compatible adapter for validation.

    Two operating modes:
      1. With real DB: wraps KnowledgeRepository (passthrough)
      2. Without DB: builds ProgramContext from compiled JSON files

    Usage:
        # Mode 2: In-memory from JSON
        adapter = ValidationKnowledgeRepo.from_compiled_json(
            "packages/ade/data/plans/",
            program_mapping={"nursing_2023": "gdmru/护理学_2023_v1.json"},
        )

        # Mode 1: Wrap real repo
        from knowledge.repository import KnowledgeRepository
        adapter = ValidationKnowledgeRepo.from_real_repo(
            KnowledgeRepository("data/kb/ade.sqlite")
        )

    Never accesses SQLite directly — always through KnowledgeRepository interface.
    """

    def __init__(self):
        self._real_repo = None          # Optional[KnowledgeRepository]
        self._programs: dict[str, ProgramContext] = {}
        self._mode = "mock"

    @classmethod
    def from_compiled_json(
        cls,
        json_root: str | Path,
        program_mapping: dict[str, str],
    ) -> "ValidationKnowledgeRepo":
        """Build from compiled JSON files (no SQLite needed).

        Args:
            json_root: Root directory for compiled JSON
            program_mapping: {program_id: relative_json_path}
        """
        adapter = cls()
        adapter._mode = "json"
        json_root = Path(json_root)

        for program_id, rel_path in program_mapping.items():
            json_path = json_root / rel_path
            if not json_path.exists():
                raise FileNotFoundError(
                    f"Compiled JSON not found: {json_path} "
                    f"(program_id={program_id})"
                )

            data = json.loads(json_path.read_text(encoding="utf-8"))
            ctx = _build_program_context(data, program_id, str(json_path))
            adapter._programs[program_id] = ctx

        return adapter

    @classmethod
    def from_real_repo(cls, real_repo) -> "ValidationKnowledgeRepo":
        """Wrap a real KnowledgeRepository."""
        adapter = cls()
        adapter._real_repo = real_repo
        adapter._mode = "real"
        return adapter

    @classmethod
    def from_registry_json(cls, registry_path: str | Path) -> "ValidationKnowledgeRepo":
        """Build from knowledge_registry.json + compiled JSON files.

        Knowledge registry contains program_id → file path mapping.
        """
        registry_path = Path(registry_path)
        if not registry_path.exists():
            raise FileNotFoundError(f"Registry not found: {registry_path}")

        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        programs = registry.get("programs", []) or registry.get("entries", [])

        mapping = {}
        for entry in programs:
            pid = entry.get("program_id") or entry.get("id", "")
            path = entry.get("compiled_json_path") or entry.get("json_path", "")
            if pid and path:
                mapping[pid] = path

        if not mapping:
            raise ValueError(f"No program entries found in registry: {registry_path}")

        # Use the registry file's parent dir as root for relative paths
        json_root = registry_path.parent.parent  # go up from compiled/ to ade/
        if not any(Path(json_root / p).exists() for p in mapping.values()):
            # Try data/plans/ as root instead
            json_root = registry_path.parent.parent / "data" / "plans"
            if not any(Path(json_root / p).exists() for p in mapping.values()):
                # Use absolute paths from registry
                pass

        return cls.from_compiled_json(json_root, mapping)

    # ── KnowledgeRepository Interface ─────────────

    def get_program(self, program_id: str) -> Optional[ProgramContext]:
        """Get a ProgramContext by program_id."""
        if self._real_repo:
            ctx = self._real_repo.get_program(program_id)
            if ctx:
                return ProgramContext(
                    program_id=ctx.program_id,
                    identity_key=ctx.identity_key,
                    school_code=ctx.school_code,
                    major_name=ctx.major_name,
                    grade=ctx.grade,
                    college_name=ctx.college_name,
                    effective_year=ctx.effective_year,
                    total_credits=ctx.total_credits,
                    course_count=ctx.course_count,
                    module_count=ctx.module_count,
                    status=ctx.status,
                    data_schema=ctx.data_schema,
                    compiler_schema=ctx.compiler_schema,
                    rule_schema=ctx.rule_schema,
                    artifact_id=ctx.artifact_id,
                    artifact_sha256=ctx.artifact_sha256,
                    source_file=ctx.source_file,
                    compiled_json_path=ctx.compiled_json_path,
                    kqa_score=ctx.kqa_score,
                    quality_status=ctx.quality_status,
                    confidence_level=ctx.confidence_level,
                    promotion_status=ctx.promotion_status,
                    promotion_gate=ctx.promotion_gate,
                    promotion_policy=ctx.promotion_policy,
                )
            return None

        return self._programs.get(program_id)

    def list_programs(self) -> list[ProgramContext]:
        """List all programs."""
        if self._real_repo:
            return [
                ProgramContext(
                    program_id=p.program_id,
                    identity_key=p.identity_key,
                    school_code=p.school_code,
                    major_name=p.major_name,
                    grade=p.grade,
                    college_name=p.college_name,
                    effective_year=p.effective_year,
                    total_credits=p.total_credits,
                    course_count=p.course_count,
                    module_count=p.module_count,
                    status=p.status,
                    data_schema=p.data_schema,
                    compiler_schema=p.compiler_schema,
                    rule_schema=p.rule_schema,
                    artifact_id=p.artifact_id,
                    artifact_sha256=p.artifact_sha256,
                    source_file=p.source_file,
                    compiled_json_path=p.compiled_json_path,
                )
                for p in self._real_repo.list_programs()
            ]
        return list(self._programs.values())

    def list_ready_programs(self) -> list[ProgramContext]:
        """List programs with quality_status='READY'."""
        if self._real_repo:
            return [
                ProgramContext(
                    program_id=p.program_id,
                    identity_key=p.identity_key,
                    school_code=p.school_code,
                    major_name=p.major_name,
                    grade=p.grade,
                    college_name=p.college_name,
                    effective_year=p.effective_year,
                    total_credits=p.total_credits,
                    course_count=p.course_count,
                    module_count=p.module_count,
                    status=p.status,
                    data_schema=p.data_schema,
                    compiler_schema=p.compiler_schema,
                    rule_schema=p.rule_schema,
                    artifact_id=p.artifact_id,
                    artifact_sha256=p.artifact_sha256,
                    source_file=p.source_file,
                    compiled_json_path=p.compiled_json_path,
                )
                for p in self._real_repo.list_ready_programs()
            ]
        return [p for p in self._programs.values() if p.is_auditable]

    def find_by_major(
        self, school: str, major: str, grade: str
    ) -> Optional[ProgramContext]:
        """Find a program by school + major + grade."""
        if self._real_repo:
            ctx = self._real_repo.find_by_major(school, major, grade)
            if ctx:
                return ProgramContext(
                    program_id=ctx.program_id,
                    identity_key=ctx.identity_key,
                    school_code=ctx.school_code,
                    major_name=ctx.major_name,
                    grade=ctx.grade,
                    college_name=ctx.college_name,
                    effective_year=ctx.effective_year,
                    total_credits=ctx.total_credits,
                    course_count=ctx.course_count,
                    module_count=ctx.module_count,
                    status=ctx.status,
                    data_schema=ctx.data_schema,
                    compiler_schema=ctx.compiler_schema,
                    rule_schema=ctx.rule_schema,
                    artifact_id=ctx.artifact_id,
                    artifact_sha256=ctx.artifact_sha256,
                    source_file=ctx.source_file,
                    compiled_json_path=ctx.compiled_json_path,
                )
            return None

        for p in self._programs.values():
            if (p.school_code == school and p.major_name == major
                    and p.grade == grade):
                return p
        return None

    @property
    def mode(self) -> str:
        """Return current operating mode."""
        return self._mode

    @property
    def program_count(self) -> int:
        return len(self._programs) if not self._real_repo else 0

    def get_program_ids(self) -> list[str]:
        """Return all known program IDs."""
        if self._real_repo:
            return [p.program_id for p in self._real_repo.list_programs()]
        return list(self._programs.keys())

"""Tests: Stage 5.0 - Academic Copilot integration over the frozen ADE pipeline.

Proves the acceptance criteria end-to-end:
- existing ADE pipeline unchanged (reused: KnowledgeRepository, MatcherService,
  DecisionPipeline, AuditSnapshot)
- risk result deterministic
- evidence trace available
- snapshot compatible
"""

import sys
import tempfile
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit.pipeline import run_audit
from decision.pipeline import run_decision
from decision.services.matcher_service import OntologyMatcherService
from knowledge.builder import build_projection
from knowledge.ontology.repository import OntologyRepository
from knowledge.repository import KnowledgeRepository
from risk.analyzer import RiskAnalyzer
from risk.models import RiskLevel
from student.models import CourseRecord, TranscriptSnapshot
from student.profile import StudentProfile
from student.progress import ProgressBuilder
from student.timeline import AcademicTimeline

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
RULES_JSON = Path(__file__).resolve().parent / "fixtures" / "nursing_2023_rules.json"
SEED_PATH = (
    Path(__file__).resolve().parent.parent
    / "knowledge" / "ontology" / "data" / "nursing_seed.json"
)


@pytest.fixture
def pipeline():
    db = str(Path(tempfile.gettempdir()) / f"_test_copilot_{uuid.uuid4().hex[:8]}.sqlite")
    build_projection(DATA_DIR, db_path=db)
    knowledge_repo = KnowledgeRepository(db)
    plan_path = min(DATA_DIR.glob("*.json"))
    ontology = OntologyRepository.from_compiled_json(plan_path, SEED_PATH)
    matcher = OntologyMatcherService(ontology)
    return knowledge_repo, matcher


def _transcript():
    return TranscriptSnapshot(
        student_id="S2023001",
        courses=[
            CourseRecord("军事理论", credits=2.0, grade=80.0, semester="2023-1"),
            CourseRecord("生理学（Ⅰ）", credits=4.0, grade=88.0, semester="2023-2"),
            CourseRecord("医学统计学", credits=3.0, grade=75.0, semester="2024-1"),
            CourseRecord("大学英语Ⅰ", credits=3.0, grade=78.0, semester="2023-1"),
        ],
    )


def test_copilot_pipeline_is_deterministic_and_snapshot_compatible(pipeline):
    knowledge_repo, matcher = pipeline
    transcript = _transcript()
    profile = StudentProfile.from_transcript(
        "S2023001", transcript, major="nursing", grade="2023"
    )
    program = knowledge_repo.list_programs()[0]

    match = matcher.resolve(transcript, program)
    decision = run_decision(
        transcript,
        program.program_id,
        knowledge_repo,
        rules_json_path=RULES_JSON,
        matcher_service=matcher,
    )
    audit = run_audit(decision, program.program_id, profile.student_id_hash)

    # Re-run: identical audit snapshot (deterministic ADE pipeline)
    decision2 = run_decision(
        transcript,
        program.program_id,
        knowledge_repo,
        rules_json_path=RULES_JSON,
        matcher_service=matcher,
    )
    audit2 = run_audit(decision2, program.program_id, profile.student_id_hash)
    assert audit.snapshot.snapshot_id == audit2.snapshot.snapshot_id

    progress = ProgressBuilder().build(
        profile, program, match_result=match, audit_snapshot=audit.snapshot
    )
    timeline = AcademicTimeline.from_progress(progress)

    analyzer = RiskAnalyzer()
    assessment = analyzer.analyze(
        profile, program, progress, match_result=match, audit_snapshot=audit.snapshot
    )
    assessment2 = analyzer.analyze(
        profile, program, progress, match_result=match, audit_snapshot=audit.snapshot
    )

    # Snapshot compatible
    assert assessment.snapshot_id == audit.snapshot.snapshot_id
    assert assessment.context_hash == audit.snapshot.context_hash

    # Deterministic
    assert assessment.to_dict() == assessment2.to_dict()
    assert (
        progress.digest()
        == ProgressBuilder().build(
            profile, program, match_result=match, audit_snapshot=audit.snapshot
        ).digest()
    )
    assert timeline.state_hash == AcademicTimeline.from_progress(progress).state_hash

    # Evidence trace available
    assert len(assessment.reasons) > 0
    assert all(e.evidence_id and e.description for e in assessment.reasons)
    assert assessment.risk_level in (RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH)

    # Progress sane
    assert progress.total_required == 185.0
    assert 0.0 <= progress.progress <= 1.0
    assert progress.remaining == round(progress.total_required - progress.completed, 4)

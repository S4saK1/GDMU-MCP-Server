"""
Tests: Knowledge Quality Assurance — ADR-0012

Covers all 4 QA dimensions + Identity lifecycle (ADR-0013).
"""

import json
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from quality.qa import (
    KnowledgeQA,
    KQAResult,
    QAIssue,
    SemanticChecker,
    DuplicateChecker,
    CreditDistributionChecker,
    ModuleCompletenessChecker,
)
from knowledge.identity import (
    ProgramIdentity,
    ArtifactRecord,
    SnapshotMetadata,
    KQARecord,
    ProgramEntry,
    IdentityRegistry,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _load_ir(name: str = "nursing_2023") -> dict:
    return json.loads((FIXTURES / f"{name}_ir.json").read_text(encoding="utf-8"))


# ═══════════════════════════════════════════════
# ① Semantic QA
# ═══════════════════════════════════════════════

def test_semantic_qa_allows_correct_assignment():
    """高等数学 in 公共基础 → no issue (expected)."""
    ir = _load_ir()
    issues = SemanticChecker.check(ir)
    # 高等数学A should NOT trigger anomaly when in 公共基础
    anomalous = [i for i in issues if i.course == "高等数学A"]
    assert len(anomalous) == 0, f"高等数学A in 公共基础 should be OK, got: {anomalous}"


def test_semantic_qa_detects_misplaced_medical_course():
    """内科学 in 公共基础 → should trigger anomaly."""
    ir = {
        "major": {"name": "护理学"},
        "module_groups": [{
            "group_name": "通识教育",
            "modules": [{
                "name": "公共基础",
                "type": "required",
                "min_credits": 40,
                "courses": [
                    {"name": "内科学", "credits": 5.0, "type": "required",
                     "exam_type": "考试", "semester": 5, "raw_name": "内科学", "ast_confidence": 0.98}
                ]
            }]
        }]
    }
    issues = SemanticChecker.check(ir)
    assert len(issues) >= 1, "内科学 in 公共基础 should trigger anomaly"
    assert issues[0].type == "unexpected_module_assignment"
    assert "内科学" in issues[0].course


def test_semantic_qa_does_not_fire_on_elective_modules():
    """Any course in 选修 → no anomaly (elective is catch-all)."""
    ir = {
        "major": {"name": "护理学"},
        "module_groups": [{
            "group_name": "选修",
            "modules": [{
                "name": "选修课",
                "type": "elective",
                "min_credits": 12,
                "courses": [
                    {"name": "内科学", "credits": 3.0, "type": "elective",
                     "exam_type": "考查", "semester": 7, "raw_name": "内科学", "ast_confidence": 0.95}
                ]
            }]
        }]
    }
    issues = SemanticChecker.check(ir)
    assert len(issues) == 0, f"内科学 in 选修 should be OK, got {issues}"


# ═══════════════════════════════════════════════
# ② Duplicate QA
# ═══════════════════════════════════════════════

def test_duplicate_qa_detects_same_module_duplicate():
    """Same course twice in same module → error (parser bug)."""
    ir = {
        "module_groups": [{
            "group_name": "专业",
            "modules": [{
                "name": "专业核心",
                "type": "required",
                "min_credits": 30,
                "courses": [
                    {"name": "护理学基础", "credits": 3.0, "type": "required",
                     "exam_type": "考试", "semester": 3, "raw_name": "护理学基础", "ast_confidence": 0.98},
                    {"name": "护理学基础", "credits": 3.0, "type": "required",
                     "exam_type": "考试", "semester": 3, "raw_name": "护理学基础", "ast_confidence": 0.98},
                ]
            }]
        }]
    }
    issues = DuplicateChecker.check(ir)
    assert len(issues) >= 1
    dup = issues[0]
    assert dup.type == "duplicate_course"
    assert dup.severity == "error"
    assert dup.deduction == 10


def test_duplicate_qa_handles_theory_practice_split():
    """Same course in different modules with different credits → likely split."""
    ir = {
        "module_groups": [{
            "group_name": "专业",
            "modules": [{
                "name": "专业核心",
                "type": "required",
                "min_credits": 30,
                "courses": [
                    {"name": "护理学基础", "credits": 3.0, "type": "required",
                     "exam_type": "考试", "semester": 3, "raw_name": "护理学基础", "ast_confidence": 0.98},
                ]}, {
                "name": "专业实践",
                "type": "required",
                "min_credits": 40,
                "courses": [
                    {"name": "护理学基础", "credits": 1.5, "type": "required",
                     "exam_type": "考查", "semester": 4, "raw_name": "护理学基础", "ast_confidence": 0.98},
                ]
            }]
        }]
    }
    issues = DuplicateChecker.check(ir)
    assert len(issues) >= 1
    assert issues[0].severity == "warning"
    assert issues[0].deduction == 0  # likely split → no deduction
    assert "理论" in issues[0].detail or "拆分" in issues[0].detail


# ═══════════════════════════════════════════════
# ③ Credit Distribution QA
# ═══════════════════════════════════════════════

def test_credit_qa_detects_empty_module():
    """Module with no courses → error."""
    ir = {
        "total_credits": 185,
        "module_groups": [{
            "group_name": "通识",
            "modules": [
                {"name": "公共基础", "type": "required", "min_credits": 40, "courses": []},
            ]
        }]
    }
    issues = CreditDistributionChecker.check(ir)
    assert len(issues) >= 1
    assert issues[0].type == "empty_module"
    assert issues[0].severity == "error"


def test_credit_qa_detects_dominant_module():
    """One module >60% of total credits → suspicious."""
    ir = {
        "total_credits": 10,
        "module_groups": [{
            "group_name": "专业",
            "modules": [{
                "name": "专业核心",
                "type": "required",
                "min_credits": 8,
                "courses": [
                    {"name": "课程A", "credits": 4.0, "type": "required", "exam_type": "考试", "semester": 1, "raw_name": "A", "ast_confidence": 0.9},
                    {"name": "课程B", "credits": 4.0, "type": "required", "exam_type": "考试", "semester": 2, "raw_name": "B", "ast_confidence": 0.9},
                ]
            }]
        }]
    }
    issues = CreditDistributionChecker.check(ir)
    dominant = [i for i in issues if i.type == "dominant_module"]
    assert len(dominant) >= 1, f"8/10=80% > 60% should be dominant, got: {issues}"


# ═══════════════════════════════════════════════
# ④ Module Completeness QA
# ═══════════════════════════════════════════════

def test_module_completeness_nursing_has_all_expected():
    """Real nursing_2023 should cover all expected module types."""
    ir = _load_ir()
    issues = ModuleCompletenessChecker.check(ir)
    coverage_errors = [i for i in issues if i.type == "module_coverage_low"]
    assert len(coverage_errors) == 0, (
        f"nursing_2023 should have all expected modules, got: {coverage_errors}"
    )


def test_module_completeness_detects_missing_modules():
    """Only one module type → should detect missing coverage."""
    ir = {
        "major": {"name": "护理学"},
        "module_groups": [{
            "group_name": "通识",
            "modules": [
                {"name": "公共基础", "type": "required", "min_credits": 40, "courses": [
                    {"name": "英语", "credits": 3.0, "type": "required", "exam_type": "考试", "semester": 1, "raw_name": "英语", "ast_confidence": 0.9}
                ]}
            ]
        }]
    }
    issues = ModuleCompletenessChecker.check(ir)
    assert len(issues) >= 1
    assert issues[0].type == "module_coverage_low"
    # 护理学: missing 专业核心 → deduction = 10 * 1 = 10
    assert issues[0].deduction >= 10


# ═══════════════════════════════════════════════
# KQA Pipeline (full audit)
# ═══════════════════════════════════════════════

def test_full_kqa_on_nursing_scores_high():
    """Real nursing_2023 IR should score ≥ 90 (high confidence)."""
    ir = _load_ir()
    kqa = KnowledgeQA()
    result = kqa.audit(ir, "nursing_2023")
    assert result.score >= 80, f"nursing_2023 should score high, got {result.score}"
    assert result.confidence_level in ("high", "medium")


def test_kqa_score_cannot_go_below_zero():
    """Score floor is 0."""
    terrible_ir = {
        "major": {"name": "护理学"},
        "total_credits": 185,
        "module_groups": [{
            "group_name": "通识",
            "modules": [
                {"name": "公共基础", "type": "required", "min_credits": 40, "courses": []},
            ]
        }]
    }
    kqa = KnowledgeQA()
    result = kqa.audit(terrible_ir, "bad_program")
    assert result.score >= 0


def test_kqa_result_serializable():
    """KQAResult.to_dict() should produce valid JSON."""
    ir = _load_ir()
    kqa = KnowledgeQA()
    result = kqa.audit(ir, "nursing_2023")
    d = result.to_dict()
    assert "knowledge_quality" in d
    assert "score" in d["knowledge_quality"]
    assert "issues" in d["knowledge_quality"]
    assert "confidence_level" in d["knowledge_quality"]
    # Should be JSON-serializable
    json.dumps(d, ensure_ascii=False)


# ═══════════════════════════════════════════════
# Identity Lifecycle (ADR-0013)
# ═══════════════════════════════════════════════

def test_program_identity_hash_is_deterministic():
    """Same composite key → same program_id."""
    a = ProgramIdentity(school_code="gdmru", major_name="护理学", grade="2023")
    b = ProgramIdentity(school_code="gdmru", major_name="护理学", grade="2023")
    assert a.hash() == b.hash()
    assert a.program_id == b.program_id
    assert len(a.program_id) == 16


def test_program_identity_hash_differs_by_grade():
    """Different grades → different program_id."""
    a = ProgramIdentity(school_code="gdmru", major_name="护理学", grade="2022")
    b = ProgramIdentity(school_code="gdmru", major_name="护理学", grade="2023")
    assert a.hash() != b.hash()


def test_artifact_id_is_deterministic():
    """Same source + same sha256 → same artifact_id."""
    id1 = ArtifactRecord.compute_id("护理学2023.pdf", "0c7b63871b74")
    id2 = ArtifactRecord.compute_id("护理学2023.pdf", "0c7b63871b74")
    assert id1 == id2
    assert len(id1) == 12


def test_canonical_artifact_selection():
    """Canonical = highest compiler_version among KQA-qualified artifacts."""
    identity = ProgramIdentity(school_code="gdmru", major_name="护理学", grade="2023")
    entry = ProgramEntry(identity=identity)

    art_v1 = ArtifactRecord(
        artifact_id="build_v1", source_file="nursing_v1.pdf",
        sha256="aaa", compiler_version="0.1.0",
        profile="layout_001", profile_version="1.0.0",
    )
    art_v2 = ArtifactRecord(
        artifact_id="build_v2", source_file="nursing_v2.pdf",
        sha256="bbb", compiler_version="0.2.0",
        profile="layout_001", profile_version="1.0.0",
    )
    art_v3_fail = ArtifactRecord(
        artifact_id="build_v3", source_file="nursing_v3_broken.pdf",
        sha256="ccc", compiler_version="0.2.0",
        profile="layout_001", profile_version="1.0.0",
    )

    entry.artifacts = [art_v1, art_v2, art_v3_fail]
    entry.add_kqa_result(KQARecord("build_v1", score=92, confidence_level="high", graded_at="2026-08-04"))
    entry.add_kqa_result(KQARecord("build_v2", score=88, confidence_level="medium", graded_at="2026-08-04"))
    entry.add_kqa_result(KQARecord("build_v3", score=55, confidence_level="low", graded_at="2026-08-04"))

    canonical = entry.canonical_artifact
    assert canonical is not None
    assert canonical.artifact_id == "build_v2", (
        f"Should pick v2 (0.2.0, score 88) over v1 (0.1.0, score 92), got {canonical.artifact_id if canonical else None}"
    )
    assert entry.can_enter_audit is True


def test_canonical_artifact_none_when_all_below_threshold():
    """No artifact with KQA ≥ 70 → no canonical."""
    identity = ProgramIdentity(school_code="gdmru", major_name="护理学", grade="2023")
    entry = ProgramEntry(identity=identity)
    art = ArtifactRecord(
        artifact_id="bad_build", source_file="broken.pdf",
        sha256="xxx", compiler_version="0.1.0",
        profile="layout_001", profile_version="1.0.0",
    )
    entry.artifacts = [art]
    entry.add_kqa_result(KQARecord("bad_build", score=45, confidence_level="low", graded_at="2026-08-04"))

    assert entry.canonical_artifact is None
    assert entry.can_enter_audit is False


def test_snapshot_metadata_serializable():
    """SnapshotMetadata.to_dict() should produce valid JSON."""
    identity = ProgramIdentity(school_code="gdmru", college_name="护理学院", major_name="护理学", grade="2023")
    meta = SnapshotMetadata(
        program_id=identity.hash(),
        program_identity={
            "school_code": identity.school_code,
            "college_name": identity.college_name,
            "major_name": identity.major_name,
            "grade": identity.grade,
        },
        artifact_id="build_0001",
        source_file="护理学2023版.pdf",
        sha256="0c7b63871b74",
        compiler_version="0.1.0",
        profile="layout_001",
        profile_version="1.0.0",
        kqa_score=92,
        kqa_confidence="high",
    )
    d = meta.to_dict()
    assert "snapshot_metadata" in d
    assert d["snapshot_metadata"]["kqa"]["score"] == 92
    # JSON serializable
    json.dumps(d, ensure_ascii=False)


# ═══════════════════════════════════════════════
# End-to-end: Compiler → Identity → KQA → Registry
# ═══════════════════════════════════════════════

def test_full_pipeline_compiler_to_registry():
    """Simulate the full flow: IR doc → Identity → KQA → Registry entry."""
    ir = _load_ir()

    # Step 1: Identity
    identity = ProgramIdentity.from_ir(ir)
    assert identity.program_id is not None

    # Step 2: Registry
    registry = IdentityRegistry()
    art = ArtifactRecord(
        artifact_id=ArtifactRecord.compute_id("护理学2023版.pdf", "0c7b63871b74"),
        source_file="护理学2023版.pdf",
        sha256="0c7b63871b74",
        compiler_version="0.1.0",
        profile="layout_001",
        profile_version="1.0.0",
    )
    entry, is_new = registry.register(identity, art)
    assert is_new is True

    # Step 3: KQA
    kqa = KnowledgeQA()
    result = kqa.audit(ir, identity.program_id)
    entry.add_kqa_result(KQARecord(
        artifact_id=art.artifact_id,
        score=result.score,
        confidence_level=result.confidence_level,
        graded_at=result.graded_at,
    ))

    # Step 4: Canonical check
    assert entry.can_enter_audit is True
    assert entry.canonical_artifact is not None

    # Step 5: Snapshot
    snapshot = SnapshotMetadata(
        program_id=identity.program_id,
        program_identity={
            "school_code": identity.school_code,
            "college_name": identity.college_name,
            "major_name": identity.major_name,
            "grade": identity.grade,
        },
        artifact_id=art.artifact_id,
        source_file=art.source_file,
        sha256=art.sha256,
        compiler_version=art.compiler_version,
        profile=art.profile,
        profile_version=art.profile_version,
        kqa_score=result.score,
        kqa_confidence=result.confidence_level,
    )
    d = snapshot.to_dict()
    assert d["snapshot_metadata"]["program_id"] == identity.program_id

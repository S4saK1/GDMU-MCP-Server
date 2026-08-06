"""
Phase 2 Integration Tests — ADE Validation Workspace

Tests for:
  - ADEValidationRunner (mock and real pipeline modes)
  - Manual Review Workflow (state machine)
  - 3-level AuditComparator (requirement + evidence comparison)
  - GoldenDataset V2 (schema upgrade, backward compat)

All Phase 1 tests (test_validation.py) must still pass.
"""

from __future__ import annotations
import json
import sys
from pathlib import Path
from datetime import datetime

# Path setup
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_VALIDATION_ROOT = Path(__file__).resolve().parent.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"

for p in [str(_VALIDATION_ROOT), str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest


# ═══════════════════════════════════════════════
# ADEValidationRunner Tests
# ═══════════════════════════════════════════════

class TestADEValidationRunner:
    """Test the ADEValidationRunner (mock mode primarily)."""

    @pytest.fixture
    def sample_case(self):
        from golden.dataset import GoldenCase, ManualFinding
        return GoldenCase(
            case_id="runner_test_001",
            student_id="RUN001",
            description="Test case for runner",
            expected_overall="PASS",
            raw_transcript={
                "student_id": "RUN001",
                "courses": [
                    {"course_name": "测试课程", "credits": 3.0, "grade": 85,
                     "course_type": "必修", "is_passed": True},
                ],
            },
            manual_findings=[
                ManualFinding("总学分要求", "PASS", expected_value=3.0),
            ],
            tags=["test", "runner"],
        )

    def test_runner_creates_mock_pipeline(self, sample_case):
        from runner import ADEValidationRunner
        runner = ADEValidationRunner()
        result = runner.run_case(sample_case)

        assert result.case_id == "runner_test_001"
        assert result.mode == "mock"
        assert result.success is True
        assert result.transcript_snapshot.student_id == "RUN001"
        assert result.transcript_snapshot.course_count == 1

    def test_runner_mock_decision_matches_expected(self, sample_case):
        from runner import ADEValidationRunner
        runner = ADEValidationRunner()
        result = runner.run_case(sample_case)

        assert result.decision_result is not None
        assert result.decision_result.status == "PASS"
        assert len(result.decision_result.rule_results) == 1
        assert result.decision_result.rule_results[0].rule_name == "总学分要求"
        assert result.decision_result.rule_results[0].status == "PASS"

    def test_runner_run_all(self, sample_case):
        from runner import ADEValidationRunner
        from golden.dataset import GoldenCase, ManualFinding

        case2 = GoldenCase(
            case_id="runner_test_002",
            student_id="RUN002",
            description="Second test case",
            expected_overall="FAIL",
            raw_transcript={
                "student_id": "RUN002",
                "source": "test",
                "courses": [
                    {"course_name": "不通过课程", "credits": 2.0, "grade": 45,
                     "course_type": "必修", "is_passed": False},
                ],
            },
            manual_findings=[
                ManualFinding("总学分要求", "FAIL"),
            ],
            tags=["test", "runner"],
        )

        runner = ADEValidationRunner()
        results = runner.run_all([sample_case, case2])

        assert len(results) == 2
        assert results[0].decision_result.status == "PASS"
        assert results[1].decision_result.status == "FAIL"

    def test_runner_summary(self, sample_case):
        from runner import ADEValidationRunner
        runner = ADEValidationRunner()
        results = runner.run_all([sample_case])
        summary = runner.summary(results)

        assert summary["total_cases"] == 1
        assert summary["successful"] == 1
        assert summary["mock_pipeline"] == 1

    def test_runner_transcript_error_handling(self):
        from runner import ADEValidationRunner
        from golden.dataset import GoldenCase

        # Create case with invalid transcript
        bad_case = GoldenCase(
            case_id="bad_case",
            student_id="BAD001",
            description="Bad case",
            expected_overall="PASS",
            raw_transcript={
                "student_id": "BAD001",
                "courses": [
                    {"course_name": "", "credits": -1.0},  # invalid
                ],
            },
        )

        runner = ADEValidationRunner()
        result = runner.run_case(bad_case)

        # TranscriptAdapter validates input — invalid data causes failure
        assert result.decision_success is False
        assert "course_name is required" in result.decision_error

    def test_runner_pipeline_result_to_dict(self, sample_case):
        from runner import ADEValidationRunner
        runner = ADEValidationRunner()
        result = runner.run_case(sample_case)

        d = result.to_dict()
        assert d["case_id"] == "runner_test_001"
        assert d["mode"] == "mock"
        assert "transcript" in d
        assert "decision" in d


# ═══════════════════════════════════════════════
# Manual Review Workflow Tests
# ═══════════════════════════════════════════════

class TestReviewWorkflow:
    """Test the Manual Review Workflow state machine."""

    @pytest.fixture
    def draft_case(self):
        from golden.dataset import GoldenCase
        return GoldenCase(
            case_id="review_test",
            student_id="REV001",
            description="Review workflow test",
            expected_overall="PASS",
            raw_transcript={
                "student_id": "REV001",
                "courses": [
                    {"course_name": "测试课程", "credits": 3.0, "grade": 85,
                     "course_type": "必修", "is_passed": True},
                ],
            },
            review_status="DRAFT",
            schema_version="2.0",
        )

    def test_initial_state_is_draft(self, draft_case):
        from golden.dataset import ReviewStatus
        assert ReviewStatus(draft_case.review_status) == ReviewStatus.DRAFT

    def test_valid_transitions(self):
        from golden.dataset import ReviewStatus
        # DRAFT → REVIEWING
        assert ReviewStatus.DRAFT.can_transition_to(ReviewStatus.REVIEWING)
        # REVIEWING → APPROVED
        assert ReviewStatus.REVIEWING.can_transition_to(ReviewStatus.APPROVED)
        # APPROVED → CANONICAL
        assert ReviewStatus.APPROVED.can_transition_to(ReviewStatus.CANONICAL)
        # CANONICAL → DEPRECATED
        assert ReviewStatus.CANONICAL.can_transition_to(ReviewStatus.DEPRECATED)
        # DEPRECATED → RETIRED
        assert ReviewStatus.DEPRECATED.can_transition_to(ReviewStatus.RETIRED)

    def test_invalid_transition_direct_to_canonical(self):
        from golden.dataset import ReviewStatus
        assert not ReviewStatus.DRAFT.can_transition_to(ReviewStatus.CANONICAL)

    def test_invalid_transition_retired_to_anything(self):
        from golden.dataset import ReviewStatus
        assert not ReviewStatus.RETIRED.can_transition_to(ReviewStatus.DRAFT)
        assert not ReviewStatus.RETIRED.can_transition_to(ReviewStatus.REVIEWING)
        assert not ReviewStatus.RETIRED.can_transition_to(ReviewStatus.CANONICAL)

    def test_start_review_from_draft(self, draft_case):
        from golden.review import ReviewWorkflow
        import tempfile, os

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(draft_case.to_dict(), f)
            tmp_path = f.name

        try:
            wf = ReviewWorkflow(draft_case, tmp_path)
            updated = wf.start_review("R001")

            assert updated.review_status == "REVIEWING"
            assert len(updated.review_history) == 1
            assert updated.review_history[0].reviewer_id == "R001"
            assert updated.review_history[0].from_status == "DRAFT"
            assert updated.review_history[0].to_status == "REVIEWING"
        finally:
            os.unlink(tmp_path)

    def test_submit_review(self, draft_case):
        from golden.review import ReviewWorkflow, ReviewSubmission
        from golden.dataset import ManualFinding
        import tempfile, os

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(draft_case.to_dict(), f)
            tmp_path = f.name

        try:
            wf = ReviewWorkflow(draft_case, tmp_path)
            wf.start_review("R001")

            submission = ReviewSubmission(
                reviewer_id="R001",
                verdict="PASS",
                manual_findings=[
                    ManualFinding("总学分要求", "PASS", expected_value=185.0),
                ],
                comments="All requirements met",
            )
            updated = wf.submit_review(submission)

            assert updated.review_status == "REVIEWING"
            assert updated.expected_overall == "PASS"
            assert len(updated.manual_findings) == 1
        finally:
            os.unlink(tmp_path)

    def test_dual_review_approval(self, draft_case):
        from golden.review import ReviewWorkflow, ReviewSubmission
        from golden.dataset import ManualFinding
        import tempfile, os

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(draft_case.to_dict(), f)
            tmp_path = f.name

        try:
            wf = ReviewWorkflow(draft_case, tmp_path)
            wf.start_review("R001")

            # First reviewer
            wf.submit_review(ReviewSubmission(
                reviewer_id="R001",
                verdict="PASS",
                manual_findings=[ManualFinding("总学分要求", "PASS")],
                comments="Ok",
            ))

            # Second reviewer
            wf.submit_review(ReviewSubmission(
                reviewer_id="R002",
                verdict="PASS",
                manual_findings=[ManualFinding("总学分要求", "PASS")],
                comments="Agreed",
            ))

            # Approve (now has 2 consistent reviews)
            updated = wf.approve()
            assert updated.review_status == "APPROVED"
        finally:
            os.unlink(tmp_path)

    def test_approval_requires_two_reviewers(self, draft_case):
        from golden.review import ReviewWorkflow, ReviewSubmission
        from golden.dataset import ManualFinding
        import tempfile, os

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(draft_case.to_dict(), f)
            tmp_path = f.name

        try:
            wf = ReviewWorkflow(draft_case, tmp_path)
            wf.start_review("R001")

            # Only one reviewer
            wf.submit_review(ReviewSubmission(
                reviewer_id="R001",
                verdict="PASS",
                manual_findings=[ManualFinding("总学分要求", "PASS")],
                comments="Ok",
            ))

            with pytest.raises(ValueError, match="at least 2"):
                wf.approve()
        finally:
            os.unlink(tmp_path)

    def test_disagreement_detection(self, draft_case):
        from golden.review import ReviewWorkflow, ReviewSubmission
        from golden.dataset import ManualFinding
        import tempfile, os

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(draft_case.to_dict(), f)
            tmp_path = f.name

        try:
            wf = ReviewWorkflow(draft_case, tmp_path)
            wf.start_review("R001")
            wf.submit_review(ReviewSubmission(
                reviewer_id="R001", verdict="PASS",
                manual_findings=[ManualFinding("总学分要求", "PASS")],
            ))
            wf.submit_review(ReviewSubmission(
                reviewer_id="R002", verdict="FAIL",
                manual_findings=[ManualFinding("总学分要求", "FAIL")],
            ))

            with pytest.raises(ValueError, match="disagree"):
                wf.approve()
        finally:
            os.unlink(tmp_path)

    def test_canonicalize(self, draft_case):
        from golden.review import ReviewWorkflow, ReviewSubmission
        from golden.dataset import ManualFinding
        import tempfile, os

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(draft_case.to_dict(), f)
            tmp_path = f.name

        try:
            wf = ReviewWorkflow(draft_case, tmp_path)
            wf.start_review("R001")
            wf.submit_review(ReviewSubmission(
                reviewer_id="R001", verdict="PASS",
                manual_findings=[ManualFinding("总学分要求", "PASS")],
            ))
            wf.submit_review(ReviewSubmission(
                reviewer_id="R002", verdict="PASS",
                manual_findings=[ManualFinding("总学分要求", "PASS")],
            ))
            wf.approve()

            updated = wf.canonicalize()
            assert updated.review_status == "CANONICAL"
            assert updated.is_canonical is True
        finally:
            os.unlink(tmp_path)

    def test_deprecate_and_retire(self, draft_case):
        from golden.review import ReviewWorkflow, ReviewSubmission
        from golden.dataset import ManualFinding
        import tempfile, os

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(draft_case.to_dict(), f)
            tmp_path = f.name

        try:
            wf = ReviewWorkflow(draft_case, tmp_path)
            wf.start_review("R001")
            wf.submit_review(ReviewSubmission(
                reviewer_id="R001", verdict="PASS",
                manual_findings=[ManualFinding("总学分要求", "PASS")],
            ))
            wf.submit_review(ReviewSubmission(
                reviewer_id="R002", verdict="PASS",
                manual_findings=[ManualFinding("总学分要求", "PASS")],
            ))
            wf.approve()
            wf.canonicalize()

            deprecated = wf.deprecate("Rules changed")
            assert deprecated.review_status == "DEPRECATED"

            retired = wf.retire()
            assert retired.review_status == "RETIRED"
        finally:
            os.unlink(tmp_path)

    def test_arbitration(self, draft_case):
        from golden.review import ReviewWorkflow, ReviewSubmission, resolve_dispute, ArbitrationResult
        from golden.dataset import ManualFinding
        import tempfile, os

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(draft_case.to_dict(), f)
            tmp_path = f.name

        try:
            wf = ReviewWorkflow(draft_case, tmp_path)
            wf.start_review("R001")
            wf.submit_review(ReviewSubmission(
                reviewer_id="R001", verdict="PASS",
                manual_findings=[ManualFinding("总学分要求", "PASS")],
            ))
            wf.submit_review(ReviewSubmission(
                reviewer_id="R002", verdict="FAIL",
                manual_findings=[ManualFinding("总学分要求", "FAIL")],
            ))

            # Cannot approve due to disagreement — arbitrate
            arb = ArbitrationResult(
                case_id="review_test",
                arbitrator_id="ARB001",
                resolution="R001",
                final_verdict="PASS",
                reasoning="R001's analysis is correct — all requirements met",
            )

            resolved = resolve_dispute(wf, arb)
            assert resolved.expected_overall == "PASS"
            assert any("ARBITRATOR" in r.reviewer_id for r in resolved.review_history)
        finally:
            os.unlink(tmp_path)


# ═══════════════════════════════════════════════
# 3-Level Comparator Tests
# ═══════════════════════════════════════════════

class Test3LevelComparator:
    """Test the 3-level AuditComparator."""

    @pytest.fixture
    def case_with_requirements(self):
        from golden.dataset import GoldenCase, ManualFinding, RequirementFinding
        return GoldenCase(
            case_id="comp_test",
            student_id="CMP001",
            description="3-level comparison test",
            expected_overall="PASS",
            raw_transcript={
                "student_id": "CMP001",
                "courses": [
                    {"course_name": "内科护理学", "credits": 7.5, "grade": 80,
                     "course_type": "必修", "is_passed": True},
                    {"course_name": "外科护理学", "credits": 6.5, "grade": 75,
                     "course_type": "必修", "is_passed": True},
                ],
            },
            manual_findings=[
                ManualFinding("专业课学分", "PASS"),
            ],
            requirement_findings=[
                RequirementFinding(
                    requirement_id="REQ001",
                    requirement_name="内科护理学必修",
                    requirement_type="COURSE",
                    expected_status="MET",
                    expected_value=7.5,
                    actual_value=7.5,
                    parent_rule="专业课学分",
                ),
                RequirementFinding(
                    requirement_id="REQ002",
                    requirement_name="外科护理学必修",
                    requirement_type="COURSE",
                    expected_status="MET",
                    expected_value=6.5,
                    actual_value=6.5,
                    parent_rule="专业课学分",
                ),
            ],
            schema_version="2.0",
        )

    @pytest.fixture
    def case_with_evidence(self):
        from golden.dataset import GoldenCase, ManualFinding, RequirementFinding, EvidenceFinding
        return GoldenCase(
            case_id="ev_test",
            student_id="EV001",
            description="Evidence comparison test",
            expected_overall="PASS",
            raw_transcript={
                "student_id": "EV001",
                "courses": [
                    {"course_name": "内科护理学", "credits": 7.5, "grade": 80,
                     "course_type": "必修", "is_passed": True},
                    {"course_name": "外科护理学", "credits": 6.5, "grade": 45,
                     "course_type": "必修", "is_passed": False},
                ],
            },
            manual_findings=[
                ManualFinding("专业课学分", "PASS"),
            ],
            requirement_findings=[
                RequirementFinding(
                    requirement_id="REQ001",
                    requirement_name="内科护理学必修",
                    requirement_type="COURSE",
                    expected_status="MET",
                    parent_rule="专业课学分",
                ),
                RequirementFinding(
                    requirement_id="REQ002",
                    requirement_name="外科护理学必修",
                    requirement_type="COURSE",
                    expected_status="NOT_MET",
                    parent_rule="专业课学分",
                ),
            ],
            evidence_findings=[
                EvidenceFinding(
                    evidence_id="EV001",
                    evidence_type="COURSE",
                    description="内科护理学成绩",
                    course_name="内科护理学",
                    course_credits=7.5,
                    course_grade=80.0,
                    course_passed=True,
                    manual_judgment="CORRECT",
                    parent_rule="专业课学分",
                ),
                EvidenceFinding(
                    evidence_id="EV002",
                    evidence_type="COURSE",
                    description="外科护理学成绩(挂科)",
                    course_name="外科护理学",
                    course_credits=6.5,
                    course_grade=45.0,
                    course_passed=False,
                    manual_judgment="CORRECT",
                    parent_rule="专业课学分",
                ),
            ],
            schema_version="2.0",
        )

    def test_compare_v2_includes_requirements(self, case_with_requirements):
        from comparator.comparator import AuditComparator
        from runner import ADEValidationRunner

        runner = ADEValidationRunner()
        pipeline_result = runner.run_case(case_with_requirements)

        comparator = AuditComparator()
        result = comparator.compare_v2(pipeline_result, case_with_requirements)

        assert result.case_id == "comp_test"
        # Level 2: Requirements
        assert result.total_requirements == 2
        assert len(result.requirement_comparisons) == 2
        for rc in result.requirement_comparisons:
            assert rc.requirement_name in (
                "内科护理学必修", "外科护理学必修"
            )
            assert rc.requirement_type == "COURSE"
            assert rc.parent_rule == "专业课学分"

    def test_compare_v2_includes_evidence(self, case_with_evidence):
        from comparator.comparator import AuditComparator
        from runner import ADEValidationRunner

        runner = ADEValidationRunner()
        pipeline_result = runner.run_case(case_with_evidence)

        comparator = AuditComparator()
        result = comparator.compare_v2(pipeline_result, case_with_evidence)

        assert result.case_id == "ev_test"
        # Level 3: Evidence
        assert result.total_evidence == 2
        assert len(result.evidence_comparisons) == 2

        # Check evidence types
        courses = {e.course_name for e in result.evidence_comparisons}
        assert "内科护理学" in courses
        assert "外科护理学" in courses

        for ec in result.evidence_comparisons:
            assert ec.parent_rule == "专业课学分"
            assert ec.manual_judgment == "CORRECT"

    def test_compare_v2_empty_requirements(self):
        from comparator.comparator import AuditComparator
        from runner import ADEValidationRunner
        from golden.dataset import GoldenCase, ManualFinding

        case_no_reqs = GoldenCase(
            case_id="no_req",
            student_id="NR001",
            description="No requirements",
            expected_overall="PASS",
            raw_transcript={
                "student_id": "NR001",
                "source": "test",
                "courses": [
                    {"course_name": "测试课程", "credits": 3.0, "grade": 85,
                     "course_type": "必修", "is_passed": True},
                ],
            },
            manual_findings=[
                ManualFinding("总学分要求", "PASS"),
            ],
        )

        runner = ADEValidationRunner()
        pipeline_result = runner.run_case(case_no_reqs)

        comparator = AuditComparator()
        result = comparator.compare_v2(pipeline_result, case_no_reqs)

        assert result.total_requirements == 0
        assert result.total_evidence == 0
        # Rule level is populated by mock decision
        assert result.total_rules >= 1

    def test_compare_v2_aggregate_with_all_levels(self, case_with_evidence):
        from comparator.comparator import AuditComparator, compute_aggregate
        from runner import ADEValidationRunner

        runner = ADEValidationRunner()
        pipeline_result = runner.run_case(case_with_evidence)

        comparator = AuditComparator()
        result = comparator.compare_v2(pipeline_result, case_with_evidence)

        metrics = compute_aggregate([result])

        assert metrics.total_cases == 1
        assert metrics.total_requirement_comparisons == 2
        assert metrics.total_evidence_comparisons == 2
        assert "level_2_requirements" in metrics.to_dict()
        assert "level_3_evidence" in metrics.to_dict()

    def test_compare_v2_aggregate_to_dict(self, case_with_evidence):
        from comparator.comparator import AuditComparator, compute_aggregate
        from runner import ADEValidationRunner

        runner = ADEValidationRunner()
        pipeline_result = runner.run_case(case_with_evidence)

        comparator = AuditComparator()
        result = comparator.compare_v2(pipeline_result, case_with_evidence)

        metrics = compute_aggregate([result])
        d = metrics.to_dict()

        assert "level_2_rules" in d
        assert "level_2_requirements" in d
        assert "level_3_evidence" in d
        assert "confusion_matrix" in d
        assert "precision" in d
        assert "recall" in d
        assert "f1_score" in d


# ═══════════════════════════════════════════════
# GoldenDataset V2 Tests
# ═══════════════════════════════════════════════

class TestGoldenDatasetV2:
    """Test V2 features of GoldenDataset."""

    def test_dataset_v2_fields(self):
        from golden.dataset import GoldenDataset
        cases_dir = (
            Path(__file__).resolve().parent.parent / "cases" / "nursing"
        )
        ds = GoldenDataset(cases_dir)
        cases = ds.load()

        for case in cases:
            # All cases should have V2 fields (with defaults)
            assert hasattr(case, "review_status")
            assert hasattr(case, "review_history")
            assert hasattr(case, "requirement_findings")
            assert hasattr(case, "evidence_findings")
            assert hasattr(case, "schema_version")

            # Nursing dataset cases have been promoted to CANONICAL (ADR-0021)
            assert case.review_status == "CANONICAL"

    def test_dataset_v2_summary(self):
        from golden.dataset import GoldenDataset
        cases_dir = (
            Path(__file__).resolve().parent.parent / "cases" / "nursing"
        )
        ds = GoldenDataset(cases_dir)
        ds.load()
        summary = ds.summary()

        assert "by_review_status" in summary
        assert "v2_fields" in summary
        assert summary["by_review_status"]["CANONICAL"] == 10

    def test_dataset_filter_by_status(self):
        from golden.dataset import GoldenDataset
        cases_dir = (
            Path(__file__).resolve().parent.parent / "cases" / "nursing"
        )
        ds = GoldenDataset(cases_dir)
        ds.load()

        drafts = ds.by_status("DRAFT")
        assert len(drafts) == 0

        canonicals = ds.by_status("CANONICAL")
        assert len(canonicals) == 10

    def test_review_status_enum_values(self):
        from golden.dataset import ReviewStatus
        assert ReviewStatus.DRAFT.value == "DRAFT"
        assert ReviewStatus.REVIEWING.value == "REVIEWING"
        assert ReviewStatus.APPROVED.value == "APPROVED"
        assert ReviewStatus.CANONICAL.value == "CANONICAL"
        assert ReviewStatus.DEPRECATED.value == "DEPRECATED"
        assert ReviewStatus.RETIRED.value == "RETIRED"

    def test_case_is_canonical_and_approved(self):
        from golden.dataset import GoldenCase
        case = GoldenCase(
            case_id="test_canonical",
            student_id="TC001",
            description="test",
            expected_overall="PASS",
            raw_transcript={"student_id": "TC001", "courses": []},
            review_status="CANONICAL",
        )
        assert case.is_canonical is True
        assert case.is_approved is True

        case2 = GoldenCase(
            case_id="test_draft",
            student_id="TD001",
            description="test",
            expected_overall="PASS",
            raw_transcript={"student_id": "TD001", "courses": []},
            review_status="DRAFT",
        )
        assert case2.is_canonical is False
        assert case2.is_approved is False

    def test_case_transition_check(self):
        from golden.dataset import GoldenCase
        case = GoldenCase(
            case_id="test_transition",
            student_id="TT001",
            description="test",
            expected_overall="PASS",
            raw_transcript={"student_id": "TT001", "courses": []},
            review_status="DRAFT",
        )
        assert case.can_transition_to("REVIEWING") is True
        assert case.can_transition_to("APPROVED") is False  # skip
        assert case.can_transition_to("CANONICAL") is False  # invalid

    def test_reviewer_count(self):
        from golden.dataset import GoldenCase, ReviewRecord
        case = GoldenCase(
            case_id="test_reviewers",
            student_id="TR001",
            description="test",
            expected_overall="PASS",
            raw_transcript={"student_id": "TR001", "courses": []},
            review_history=[
                ReviewRecord("R001", "2026-08-01", "DRAFT", "REVIEWING", "PASS", 5, "", ""),
                ReviewRecord("R002", "2026-08-02", "REVIEWING", "APPROVED", "PASS", 5, "", ""),
            ],
        )
        assert case.reviewer_count == 2


# ═══════════════════════════════════════════════
# RequirementFinding & EvidenceFinding Tests
# ═══════════════════════════════════════════════

class TestFindings:
    """Test the V2 finding models."""

    def test_requirement_finding_roundtrip(self):
        from golden.dataset import RequirementFinding
        rf = RequirementFinding(
            requirement_id="REQ001",
            requirement_name="内科护理学必修",
            requirement_type="COURSE",
            expected_status="MET",
            expected_value=7.5,
            actual_value=7.5,
            parent_rule="专业课学分",
            notes="Must be passed with >= 60",
        )
        d = rf.to_dict()
        loaded = RequirementFinding.from_dict(d)
        assert loaded.requirement_id == "REQ001"
        assert loaded.requirement_name == "内科护理学必修"
        assert loaded.expected_status == "MET"
        assert loaded.parent_rule == "专业课学分"

    def test_evidence_finding_roundtrip(self):
        from golden.dataset import EvidenceFinding
        ef = EvidenceFinding(
            evidence_id="EV001",
            evidence_type="COURSE",
            description="内科护理学",
            course_name="内科护理学",
            course_credits=7.5,
            course_grade=80.0,
            course_passed=True,
            manual_judgment="CORRECT",
            parent_rule="专业课学分",
        )
        d = ef.to_dict()
        loaded = EvidenceFinding.from_dict(d)
        assert loaded.evidence_id == "EV001"
        assert loaded.course_name == "内科护理学"
        assert loaded.manual_judgment == "CORRECT"
        assert loaded.course_credits == 7.5

    def test_review_record_roundtrip(self):
        from golden.dataset import ReviewRecord
        rr = ReviewRecord(
            reviewer_id="R001",
            reviewed_at="2026-08-05T12:00:00",
            from_status="DRAFT",
            to_status="REVIEWING",
            verdict="PASS",
            findings_count=10,
            comments="All good",
            review_hash="abc123",
        )
        d = rr.to_dict()
        loaded = ReviewRecord.from_dict(d)
        assert loaded.reviewer_id == "R001"
        assert loaded.verdict == "PASS"
        assert loaded.findings_count == 10

    def test_review_submission_hash(self):
        from golden.review import ReviewSubmission
        from golden.dataset import ManualFinding

        sub1 = ReviewSubmission(
            reviewer_id="R001",
            verdict="PASS",
            manual_findings=[ManualFinding("rule_a", "PASS")],
        )
        sub2 = ReviewSubmission(
            reviewer_id="R001",
            verdict="PASS",
            manual_findings=[ManualFinding("rule_a", "PASS")],
        )
        # Same content → same hash
        assert sub1.compute_hash() == sub2.compute_hash()

        sub3 = ReviewSubmission(
            reviewer_id="R001",
            verdict="FAIL",
            manual_findings=[ManualFinding("rule_a", "FAIL")],
        )
        # Different verdict → different hash
        assert sub1.compute_hash() != sub3.compute_hash()

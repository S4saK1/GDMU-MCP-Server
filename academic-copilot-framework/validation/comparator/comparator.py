"""
ADE vs Manual Audit Comparator V2 — ADE Validation Workspace

Three-level comparison (ADR-0021):

  Level 1: PASS/FAIL overall comparison
    - Confusion matrix (TP, TN, FP, FN)
    - Aggregate accuracy metrics

  Level 2: Rule result comparison
    - Per-rule PASS/FAIL matching
    - Requirement-level matching (module/course requirements)
    - FP/FN tracking per rule

  Level 3: Evidence chain comparison
    - Per-evidence CORRECT/INCORRECT/MISSING/EXTRA
    - Course-level provenance verification
    - Evidence mismatch attribution

Pipeline:
  GoldenCase → ADEValidationRunner → PipelineResult
  → AuditComparator.compare_v2() → ComparisonResultV2
"""

from __future__ import annotations
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import sys

# Path resolution
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_ADE_ROOT = _PROJECT_ROOT / "packages" / "ade"
_VALIDATION_ROOT = Path(__file__).resolve().parent.parent
for p in [str(_VALIDATION_ROOT), str(_ADE_ROOT), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

from golden.dataset import (
    GoldenCase, ManualFinding, RequirementFinding, EvidenceFinding,
)


# ═══════════════════════════════════════════════
# Level 1: Overall Comparison (existing, preserved)
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class RuleComparison:
    """Comparison of a single rule between ADE and manual audit (Level 2)."""
    rule_name: str
    rule_id: str = ""
    ade_status: str = ""                # PASS | FAIL | SKIPPED
    manual_status: str = ""             # PASS | FAIL
    match: bool = False                 # do they agree?
    mismatch_type: str = ""             # false_positive | false_negative | ""
    ade_value: Optional[float] = None
    manual_value: Optional[float] = None
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "rule_name": self.rule_name,
            "rule_id": self.rule_id,
            "ade_status": self.ade_status,
            "manual_status": self.manual_status,
            "match": self.match,
            "mismatch_type": self.mismatch_type,
            "ade_value": self.ade_value,
            "manual_value": self.manual_value,
            "notes": self.notes,
        }


# ═══════════════════════════════════════════════
# Level 2: Requirement Comparison (NEW)
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class RequirementComparison:
    """Comparison of a single requirement between ADE and manual audit."""
    requirement_id: str
    requirement_name: str
    requirement_type: str               # CREDIT | COURSE | MODULE | CERTIFICATE
    match: bool                         # ADE vs manual agree?
    ade_status: str = ""                # from ADE evidence
    manual_status: str = ""             # from RequirementFinding
    ade_value: Optional[float] = None
    manual_value: Optional[float] = None
    parent_rule: str = ""
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "requirement_id": self.requirement_id,
            "requirement_name": self.requirement_name,
            "requirement_type": self.requirement_type,
            "match": self.match,
            "ade_status": self.ade_status,
            "manual_status": self.manual_status,
            "ade_value": self.ade_value,
            "manual_value": self.manual_value,
            "parent_rule": self.parent_rule,
            "notes": self.notes,
        }


# ═══════════════════════════════════════════════
# Level 3: Evidence Comparison (NEW)
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class EvidenceComparison:
    """Comparison of a single evidence item between ADE and manual audit."""
    evidence_id: str
    evidence_type: str                  # COURSE | CREDIT | MODULE | SOURCE
    course_name: str = ""
    course_credits: float = 0.0

    # Comparison result
    match: bool = False                 # ADE evidence matches manual expectation?
    mismatch_category: str = ""         # CORRECT | INCORRECT | MISSING | EXTRA

    # ADE side
    ade_course_found: bool = False      # did ADE find this course?
    ade_credits_used: float = 0.0       # credits ADE counted
    ade_passed: bool = True             # did ADE consider it passed?

    # Manual side
    manual_judgment: str = ""           # from EvidenceFinding
    manual_credits: float = 0.0
    manual_passed: bool = True

    parent_requirement: str = ""
    parent_rule: str = ""
    notes: str = ""

    def to_dict(self) -> dict:
        return {
            "evidence_id": self.evidence_id,
            "evidence_type": self.evidence_type,
            "course_name": self.course_name,
            "course_credits": self.course_credits,
            "match": self.match,
            "mismatch_category": self.mismatch_category,
            "ade_course_found": self.ade_course_found,
            "ade_credits_used": self.ade_credits_used,
            "ade_passed": self.ade_passed,
            "manual_judgment": self.manual_judgment,
            "manual_credits": self.manual_credits,
            "manual_passed": self.manual_passed,
            "parent_requirement": self.parent_requirement,
            "parent_rule": self.parent_rule,
            "notes": self.notes,
        }


# ═══════════════════════════════════════════════
# ComparisonResult V2 — all 3 levels
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class ComparisonResult:
    """Result of comparing one ADE audit with one manual audit (V2 — 3 levels)."""
    case_id: str
    student_id: str
    overall_match: bool                 # Level 1: ADE overall == manual overall?
    ade_overall: str                    # PASS | FAIL
    manual_overall: str                 # PASS | FAIL

    # Level 2: Rule comparisons
    rule_comparisons: list[RuleComparison] = field(default_factory=list)
    total_rules: int = 0
    matched_rules: int = 0
    mismatched_rules: int = 0
    false_positives: int = 0            # ADE FAIL, manual PASS
    false_negatives: int = 0            # ADE PASS, manual FAIL

    # Level 2: Requirement comparisons
    requirement_comparisons: list[RequirementComparison] = field(default_factory=list)
    total_requirements: int = 0
    matched_requirements: int = 0
    mismatched_requirements: int = 0

    # Level 3: Evidence comparisons
    evidence_comparisons: list[EvidenceComparison] = field(default_factory=list)
    total_evidence: int = 0
    matched_evidence: int = 0
    mismatched_evidence: int = 0
    evidence_correct: int = 0           # ADE correctly identified
    evidence_incorrect: int = 0         # ADE incorrectly identified
    evidence_missing: int = 0           # ADE missed this evidence
    evidence_extra: int = 0             # ADE included extra evidence

    description: str = ""
    compared_at: str = ""           # deterministic: no runtime timestamp
    comparator_version: str = "2.0.0"

    def to_dict(self) -> dict:
        return {
            "case_id": self.case_id,
            "student_id": self.student_id,
            "overall_match": self.overall_match,
            "ade_overall": self.ade_overall,
            "manual_overall": self.manual_overall,
            "description": self.description,
            # Level 1
            "total_rules": self.total_rules,
            "matched_rules": self.matched_rules,
            "mismatched_rules": self.mismatched_rules,
            "false_positives": self.false_positives,
            "false_negatives": self.false_negatives,
            # Level 2
            "total_requirements": self.total_requirements,
            "matched_requirements": self.matched_requirements,
            "mismatched_requirements": self.mismatched_requirements,
            # Level 3
            "total_evidence": self.total_evidence,
            "matched_evidence": self.matched_evidence,
            "mismatched_evidence": self.mismatched_evidence,
            "evidence_correct": self.evidence_correct,
            "evidence_incorrect": self.evidence_incorrect,
            "evidence_missing": self.evidence_missing,
            "evidence_extra": self.evidence_extra,
            # Detail
            "rule_comparisons": [r.to_dict() for r in self.rule_comparisons],
            "requirement_comparisons": [
                r.to_dict() for r in self.requirement_comparisons
            ],
            "evidence_comparisons": [
                e.to_dict() for e in self.evidence_comparisons
            ],
            "compared_at": self.compared_at,
            "comparator_version": self.comparator_version,
        }


# ═══════════════════════════════════════════════
# AuditComparator V2
# ═══════════════════════════════════════════════

class AuditComparator:
    """Compare ADE audit pipeline output with manual audit expectations.

    Three-level comparison (ADR-0021):
      Level 1: overall PASS/FAIL match
      Level 2: rule + requirement matching
      Level 3: evidence chain matching

    Usage:
        comparator = AuditComparator()
        result = comparator.compare(decision_result, golden_case)         # V1 compat
        result = comparator.compare_v2(pipeline_result, golden_case)      # V2 full
    """

    VERSION = "2.0.0"

    # ── V1 Compat: Level 1 + Level 2 (rules only) ──

    def compare(
        self,
        ade_decision_result,            # DecisionResult from run_decision()
        golden_case: GoldenCase,
    ) -> ComparisonResult:
        """V1-compatible comparison: Level 1 + rule-level Level 2."""
        # Build manual findings lookup by rule_name
        manual_map: dict[str, ManualFinding] = {}
        for mf in golden_case.manual_findings:
            manual_map[mf.rule_name] = mf

        # Build ADE results lookup by rule_name
        ade_map: dict[str, tuple[str, Optional[float], str]] = {}
        for rr in ade_decision_result.rule_results:
            ade_map[rr.rule_name] = (rr.status, rr.actual, rr.rule_id)

        # Compare each rule
        rule_comparisons: list[RuleComparison] = []
        false_positives = 0
        false_negatives = 0
        matched = 0
        mismatched = 0

        all_rule_names = set(ade_map.keys()) | set(manual_map.keys())
        for rule_name in sorted(all_rule_names):
            ade_info = ade_map.get(rule_name)
            manual_info = manual_map.get(rule_name)

            ade_status = ade_info[0] if ade_info else "MISSING"
            manual_status = manual_info.expected_status if manual_info else "MISSING"
            ade_value = ade_info[1] if ade_info else None
            manual_value = manual_info.expected_value if manual_info else None
            ade_rule_id = ade_info[2] if ade_info else ""

            match = ade_status == manual_status
            mismatch_type = ""

            if not match:
                if ade_status == "FAIL" and manual_status == "PASS":
                    mismatch_type = "false_positive"
                    false_positives += 1
                elif ade_status == "PASS" and manual_status == "FAIL":
                    mismatch_type = "false_negative"
                    false_negatives += 1
                mismatched += 1
            else:
                matched += 1

            rule_comparisons.append(RuleComparison(
                rule_name=rule_name,
                rule_id=ade_rule_id,
                ade_status=ade_status,
                manual_status=manual_status,
                match=match,
                mismatch_type=mismatch_type,
                ade_value=ade_value,
                manual_value=manual_value,
                notes=manual_info.notes if manual_info else "",
            ))

        total = len(rule_comparisons)
        overall_match = ade_decision_result.status == golden_case.expected_overall

        return ComparisonResult(
            case_id=golden_case.case_id,
            student_id=golden_case.student_id,
            overall_match=overall_match,
            ade_overall=ade_decision_result.status,
            manual_overall=golden_case.expected_overall,
            rule_comparisons=rule_comparisons,
            total_rules=total,
            matched_rules=matched,
            mismatched_rules=mismatched,
            false_positives=false_positives,
            false_negatives=false_negatives,
            description=golden_case.description,
        )

    # ── V2: Full 3-level comparison ──

    def compare_v2(
        self,
        pipeline_result,                # PipelineResult from ADEValidationRunner
        golden_case: GoldenCase,
    ) -> ComparisonResult:
        """Full 3-level comparison: PASS/FAIL + Rules + Requirements + Evidence.

        Args:
            pipeline_result: Output of ADEValidationRunner
            golden_case: GoldenCase with manual findings

        Returns:
            ComparisonResult with all 3 levels populated
        """
        # Level 1 + Level 2 (rules): use V1 logic
        if pipeline_result.decision_result:
            base = self.compare(pipeline_result.decision_result, golden_case)
        else:
            # No ADE decision — build empty comparison
            base = ComparisonResult(
                case_id=golden_case.case_id,
                student_id=golden_case.student_id,
                overall_match=False,
                ade_overall="ERROR",
                manual_overall=golden_case.expected_overall,
            )

        # Level 2: Requirement comparison
        req_comparisons = self._compare_requirements(
            golden_case.requirement_findings,
            pipeline_result,
        )

        # Level 3: Evidence comparison
        ev_comparisons = self._compare_evidence(
            golden_case.evidence_findings,
            pipeline_result,
        )

        # Build V2 result with all three levels
        return ComparisonResult(
            case_id=base.case_id,
            student_id=base.student_id,
            overall_match=base.overall_match,
            ade_overall=base.ade_overall,
            manual_overall=base.manual_overall,
            description=base.description,

            # Level 2: Rules
            rule_comparisons=base.rule_comparisons,
            total_rules=base.total_rules,
            matched_rules=base.matched_rules,
            mismatched_rules=base.mismatched_rules,
            false_positives=base.false_positives,
            false_negatives=base.false_negatives,

            # Level 2: Requirements
            requirement_comparisons=req_comparisons,
            total_requirements=len(req_comparisons),
            matched_requirements=sum(1 for r in req_comparisons if r.match),
            mismatched_requirements=sum(1 for r in req_comparisons if not r.match),

            # Level 3: Evidence
            evidence_comparisons=ev_comparisons,
            total_evidence=len(ev_comparisons),
            matched_evidence=sum(1 for e in ev_comparisons if e.match),
            mismatched_evidence=sum(1 for e in ev_comparisons if not e.match),
            evidence_correct=sum(
                1 for e in ev_comparisons
                if e.mismatch_category == "CORRECT"
            ),
            evidence_incorrect=sum(
                1 for e in ev_comparisons
                if e.mismatch_category == "INCORRECT"
            ),
            evidence_missing=sum(
                1 for e in ev_comparisons
                if e.mismatch_category == "MISSING"
            ),
            evidence_extra=sum(
                1 for e in ev_comparisons
                if e.mismatch_category == "EXTRA"
            ),
        )

    # ── Level 2: Requirement comparison ───────────

    def _compare_requirements(
        self,
        manual_requirements: list[RequirementFinding],
        pipeline_result,
    ) -> list[RequirementComparison]:
        """Compare ADE requirements against manual requirement findings."""
        if not manual_requirements:
            return []

        # Extract ADE requirement info from decision result
        ade_req_map: dict[str, dict] = {}
        if pipeline_result.decision_result:
            for ev in getattr(pipeline_result.decision_result, "evidence", []):
                try:
                    ev_dict = ev.to_dict() if hasattr(ev, "to_dict") else ev
                    req_name = ev_dict.get("description", "")
                    if req_name:
                        ade_req_map[req_name] = ev_dict
                except Exception:
                    pass

        comparisons = []
        for mr in manual_requirements:
            ade_info = ade_req_map.get(mr.requirement_name, {})
            ade_status = ade_info.get("status", "MISSING")

            match = (
                mr.expected_status == "MET" and ade_status == "PASS"
            ) or (
                mr.expected_status == "NOT_MET" and ade_status in ("FAIL", "MISSING")
            ) or (
                mr.expected_status == "PARTIAL" and ade_status == "PARTIAL"
            )

            comparisons.append(RequirementComparison(
                requirement_id=mr.requirement_id,
                requirement_name=mr.requirement_name,
                requirement_type=mr.requirement_type,
                match=match,
                ade_status=ade_status,
                manual_status=mr.expected_status,
                ade_value=ade_info.get("actual"),
                manual_value=mr.actual_value,
                parent_rule=mr.parent_rule,
                notes=mr.notes,
            ))

        return comparisons

    # ── Level 3: Evidence comparison ──────────────

    def _compare_evidence(
        self,
        manual_evidence: list[EvidenceFinding],
        pipeline_result,
    ) -> list[EvidenceComparison]:
        """Compare ADE evidence chain against manual evidence findings."""
        if not manual_evidence:
            return []

        # Build ADE course evidence map from decision
        ade_course_map: dict[str, dict] = {}
        if pipeline_result.decision_result:
            for rr in getattr(pipeline_result.decision_result, "rule_results", []):
                for ev in getattr(rr, "evidence", []):
                    try:
                        ev_dict = ev.to_dict() if hasattr(ev, "to_dict") else ev
                        course_name = ev_dict.get("value", {}).get("course", "")
                        # Also check description
                        if not course_name:
                            course_name = ev_dict.get("description", "")
                        if course_name:
                            ade_course_map[course_name] = ev_dict
                    except Exception:
                        pass

        # Also check transcript directly
        transcript_courses = {}
        if pipeline_result.transcript_snapshot:
            for c in pipeline_result.transcript_snapshot.courses:
                transcript_courses[c.course_name] = {
                    "credits": c.credits,
                    "grade": c.grade,
                    "passed": c.is_passed,
                }

        comparisons = []
        for me in manual_evidence:
            # Check ADE side
            ade_ev = ade_course_map.get(me.course_name, {})
            tc = transcript_courses.get(me.course_name, {})

            ade_found = me.course_name in ade_course_map
            ade_credits = tc.get("credits", 0.0) if ade_found else 0.0
            ade_passed = tc.get("passed", True)

            # Determine match category
            match = True
            category = "CORRECT"

            if me.manual_judgment == "CORRECT":
                if not ade_found:
                    match = False
                    category = "MISSING"
            elif me.manual_judgment == "INCORRECT":
                if ade_found:
                    match = False
                    category = "INCORRECT"
            elif me.manual_judgment == "MISSING":
                if ade_found:
                    match = False
                    category = "EXTRA"
            elif me.manual_judgment == "EXTRA":
                if not ade_found:
                    match = True  # ADE correctly didn't include this
                    category = "CORRECT"

            comparisons.append(EvidenceComparison(
                evidence_id=me.evidence_id,
                evidence_type=me.evidence_type,
                course_name=me.course_name,
                course_credits=me.course_credits,
                match=match,
                mismatch_category=category,
                ade_course_found=ade_found,
                ade_credits_used=ade_credits,
                ade_passed=ade_passed,
                manual_judgment=me.manual_judgment,
                manual_credits=me.course_credits,
                manual_passed=me.course_passed,
                parent_requirement=me.parent_requirement,
                parent_rule=me.parent_rule,
                notes=me.notes,
            ))

        return comparisons


# ═══════════════════════════════════════════════
# Aggregate Metrics (V2 — extended)
# ═══════════════════════════════════════════════

@dataclass(frozen=True)
class AggregateMetrics:
    """Aggregate metrics across all comparison results (V2)."""
    total_cases: int = 0
    overall_matches: int = 0
    overall_mismatches: int = 0
    overall_accuracy: float = 0.0

    # Level 2: Rules
    total_rule_comparisons: int = 0
    matched_rules: int = 0
    mismatched_rules: int = 0
    rule_accuracy: float = 0.0
    total_false_positives: int = 0
    total_false_negatives: int = 0

    # Level 2: Requirements
    total_requirement_comparisons: int = 0
    matched_requirements: int = 0
    requirement_accuracy: float = 0.0

    # Level 3: Evidence
    total_evidence_comparisons: int = 0
    matched_evidence: int = 0
    evidence_accuracy: float = 0.0
    evidence_correct: int = 0
    evidence_incorrect: int = 0
    evidence_missing: int = 0
    evidence_extra: int = 0

    # Confusion matrix
    true_positive: int = 0
    true_negative: int = 0
    false_positive: int = 0
    false_negative: int = 0

    precision: float = 0.0
    recall: float = 0.0
    f1_score: float = 0.0

    case_results: list[ComparisonResult] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "total_cases": self.total_cases,
            "overall_matches": self.overall_matches,
            "overall_mismatches": self.overall_mismatches,
            "overall_accuracy": round(self.overall_accuracy, 4),
            "confusion_matrix": {
                "true_positive": self.true_positive,
                "true_negative": self.true_negative,
                "false_positive": self.false_positive,
                "false_negative": self.false_negative,
            },
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1_score": round(self.f1_score, 4),
            "level_2_rules": {
                "total": self.total_rule_comparisons,
                "matched": self.matched_rules,
                "accuracy": round(self.rule_accuracy, 4),
                "false_positives": self.total_false_positives,
                "false_negatives": self.total_false_negatives,
            },
            "level_2_requirements": {
                "total": self.total_requirement_comparisons,
                "matched": self.matched_requirements,
                "accuracy": round(self.requirement_accuracy, 4),
            },
            "level_3_evidence": {
                "total": self.total_evidence_comparisons,
                "matched": self.matched_evidence,
                "accuracy": round(self.evidence_accuracy, 4),
                "correct": self.evidence_correct,
                "incorrect": self.evidence_incorrect,
                "missing": self.evidence_missing,
                "extra": self.evidence_extra,
            },
            "per_case": [cr.to_dict() for cr in self.case_results],
        }


def compute_aggregate(results: list[ComparisonResult]) -> AggregateMetrics:
    """Compute aggregate metrics from a list of ComparisonResults (V2)."""
    total_cases = len(results)
    overall_matches = sum(1 for r in results if r.overall_match)

    # Confusion matrix
    tp = sum(1 for r in results
             if r.ade_overall == "PASS" and r.manual_overall == "PASS")
    tn = sum(1 for r in results
             if r.ade_overall == "FAIL" and r.manual_overall == "FAIL")
    fp = sum(1 for r in results
             if r.ade_overall == "FAIL" and r.manual_overall == "PASS")
    fn = sum(1 for r in results
             if r.ade_overall == "PASS" and r.manual_overall == "FAIL")

    # Level 2: Rules
    total_rules = sum(r.total_rules for r in results)
    matched_rules = sum(r.matched_rules for r in results)
    total_fp = sum(r.false_positives for r in results)
    total_fn = sum(r.false_negatives for r in results)

    # Level 2: Requirements
    total_reqs = sum(r.total_requirements for r in results)
    matched_reqs = sum(r.matched_requirements for r in results)

    # Level 3: Evidence
    total_ev = sum(r.total_evidence for r in results)
    matched_ev = sum(r.matched_evidence for r in results)
    ev_correct = sum(r.evidence_correct for r in results)
    ev_incorrect = sum(r.evidence_incorrect for r in results)
    ev_missing = sum(r.evidence_missing for r in results)
    ev_extra = sum(r.evidence_extra for r in results)

    # Metrics
    overall_acc = overall_matches / total_cases if total_cases > 0 else 0.0
    rule_acc = matched_rules / total_rules if total_rules > 0 else 0.0
    req_acc = matched_reqs / total_reqs if total_reqs > 0 else 0.0
    ev_acc = matched_ev / total_ev if total_ev > 0 else 0.0

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )

    return AggregateMetrics(
        total_cases=total_cases,
        overall_matches=overall_matches,
        overall_mismatches=total_cases - overall_matches,
        overall_accuracy=overall_acc,
        total_rule_comparisons=total_rules,
        matched_rules=matched_rules,
        mismatched_rules=total_rules - matched_rules,
        rule_accuracy=rule_acc,
        total_false_positives=total_fp,
        total_false_negatives=total_fn,
        total_requirement_comparisons=total_reqs,
        matched_requirements=matched_reqs,
        requirement_accuracy=req_acc,
        total_evidence_comparisons=total_ev,
        matched_evidence=matched_ev,
        evidence_accuracy=ev_acc,
        evidence_correct=ev_correct,
        evidence_incorrect=ev_incorrect,
        evidence_missing=ev_missing,
        evidence_extra=ev_extra,
        true_positive=tp,
        true_negative=tn,
        false_positive=fp,
        false_negative=fn,
        precision=precision,
        recall=recall,
        f1_score=f1,
        case_results=results,
    )

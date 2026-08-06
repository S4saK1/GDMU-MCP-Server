"""
Decision Evaluators — ADE Stage 4 (ADR-0018)

Domain-level evaluators. Each handles ONE category of rule.
RuleEngine dispatches to these — it never contains domain logic.
"""

from __future__ import annotations
import re
from typing import Optional

from rule.models import CompiledRule
from decision.models import DecisionContext
from decision.result import RuleResult, Evidence


class CreditEvaluator:
    """Evaluate credit-related rules (totalCredits >= N, module[X].credits >= N).

    Rule categories: CREDIT, MODULE
    """

    def evaluate(
        self, rule: CompiledRule, context: DecisionContext
    ) -> Optional[RuleResult]:
        if rule.identity.category not in ("CREDIT", "MODULE"):
            return None

        expression = rule.expression
        transcript = context.transcript
        match_result = getattr(context, "match_result", None)

        # Parse: totalCredits >= N
        total_match = re.search(r'totalCredits\s*>=\s*(\d+\.?\d*)', expression)
        if total_match:
            expected = float(total_match.group(1))
            if match_result is not None:
                actual = float(getattr(match_result, "total_credits", 0.0))
            else:
                actual = transcript.total_credits_earned
            passed = actual >= expected

            evidence_items = [
                Evidence("CREDIT", f"已获学分", {
                    "total_earned": actual,
                    "course_count": transcript.course_count,
                }, requirement="总学分要求", rule=rule.identity.name)
            ]
            return RuleResult(
                rule_id=rule.identity.rule_id,
                status="PASS" if passed else "FAIL",
                rule_name=rule.identity.name,
                expected=expected,
                actual=actual,
                evidence=evidence_items,
            )

        # Parse: module["X"].credits >= N
        module_match = re.search(r'module\["([^"]+)"\]\.credits\s*>=\s*(\d+\.?\d*)', expression)
        if module_match:
            module_name = module_match.group(1)
            expected = float(module_match.group(2))
            matched_courses = []
            first_student = ""
            first_alias = ""
            first_canonical = ""

            if match_result is not None:
                # M4.5: resolution comes from the matcher only.
                actual = float(match_result.credits_for(module_name))
                for m in match_result.matched_courses_for(module_name):
                    matched_courses.append(m.course.course_name)
                    if not first_student:
                        first_student = m.course.course_name
                        if m.evidence.matched_by == "ALIAS":
                            first_alias = m.course.course_name
                        first_canonical = m.evidence.canonical_course
                # Course-type aggregation (e.g. module["选修"]): attach the
                # actual matched courses for explainability (verdict unchanged).
                if not matched_courses and module_name in match_result.type_credits:
                    for course in transcript.passed_courses:
                        if (course.course_type or "") == module_name:
                            matched_courses.append(course.course_name)
                            if not first_student:
                                first_student = course.course_name
            else:
                # Legacy path (contexts without matcher): keyword matching.
                actual = 0.0
                for course in transcript.passed_courses:
                    if module_name.lower() in course.course_name.lower() or \
                       module_name.lower() in course.course_type.lower() or \
                       module_name in course.course_name:
                        actual += course.credits
                        matched_courses.append(course.course_name)

            passed = actual >= expected
            evidence_items = [
                Evidence("CREDIT", f"模块'{module_name}'已获学分", {
                    "module": module_name,
                    "earned": actual,
                    "matched_courses": matched_courses,
                },
                    student_course=first_student,
                    alias=first_alias,
                    canonical_course=first_canonical,
                    requirement=f"模块 '{module_name}' 学分 ≥ {expected}",
                    rule=rule.identity.name,
                )
            ]
            return RuleResult(
                rule_id=rule.identity.rule_id,
                status="PASS" if passed else "FAIL",
                rule_name=rule.identity.name,
                expected=expected,
                actual=actual,
                evidence=evidence_items,
            )

        return None


class CourseEvaluator:
    """Evaluate course-matching rules.

    v0.1: Simple name matching — exact match → alias → credit match.
    Full matching deferred to M4.4 Course Ontology.
    """

    def evaluate(
        self, rule: CompiledRule, context: DecisionContext
    ) -> Optional[RuleResult]:
        if rule.identity.category not in ("MODULE", "SUBSTITUTION"):
            return None

        expression = rule.expression
        # Check for "module[X].passed" patterns
        passed_match = re.search(r'module\["([^"]+)"\]\.passed\s*==\s*true', expression)
        if not passed_match:
            return None

        module_name = passed_match.group(1)
        transcript = context.transcript
        match_result = getattr(context, "match_result", None)

        matched = []
        first_student = ""
        first_alias = ""
        first_canonical = ""

        if match_result is not None:
            # M4.5: resolution comes from the matcher only.
            total_credits = match_result.module_credits.get(module_name, 0.0)
            for m in match_result.matched_courses_for(module_name):
                matched.append(m.course.course_name)
                if not first_student:
                    first_student = m.course.course_name
                    if m.evidence.matched_by == "ALIAS":
                        first_alias = m.course.course_name
                    first_canonical = m.evidence.canonical_course
        else:
            # Legacy path (contexts without matcher): keyword matching.
            total_credits = 0.0
            for course in transcript.passed_courses:
                if module_name.lower() in course.course_name.lower() or \
                   module_name in course.course_name:
                    matched.append(course.course_name)
                    total_credits += course.credits

        passed = len(matched) > 0
        return RuleResult(
            rule_id=rule.identity.rule_id,
            status="PASS" if passed else "FAIL",
            rule_name=rule.identity.name,
            expected=1.0,
            actual=float(len(matched)),
            evidence=[
                Evidence("COURSE", f"匹配'{module_name}'的课程", {
                    "matched_courses": matched,
                    "total_credits": total_credits,
                    "pass_count": len(matched),
                },
                    student_course=first_student,
                    alias=first_alias,
                    canonical_course=first_canonical,
                    requirement=f"模块 '{module_name}' 课程通过",
                    rule=rule.identity.name,
                )
            ],
        )


class ModuleEvaluator:
    """Evaluate module-level requirements (module[X].credits >= N).

    v0.1: Credits summed from transcript courses matching module keywords.
    """

    def evaluate(
        self, rule: CompiledRule, context: DecisionContext
    ) -> Optional[RuleResult]:
        if rule.identity.category not in ("MODULE", "SPECIAL"):
            return None

        # Already handled by CreditEvaluator for credit patterns
        if "credits >=" in rule.expression:
            return None

        # Special requirements: certificate passed
        cert_match = re.search(r'certificate\["([^"]+)"\]\.passed\s*==\s*true', rule.expression)
        if cert_match:
            cert_name = cert_match.group(1)
            # v0.1: certificates always PASS (no certificate data yet)
            return RuleResult(
                rule_id=rule.identity.rule_id,
                status="PASS",
                rule_name=rule.identity.name,
                expected=1.0,
                actual=1.0,
                evidence=[
                    Evidence("SPECIAL", f"证书'{cert_name}'假定通过(v0.1)", {
                        "certificate": cert_name,
                        "note": "v0.1 — certificate verification deferred",
                    }, requirement=cert_name, rule=rule.identity.name)
                ],
            )

        return None

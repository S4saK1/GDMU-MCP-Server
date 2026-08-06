"""
Academic Matcher - ADE M4.4 (ADR-0025)

Pipeline (deterministic, pure functions):

    Normalize
        ↓
    Alias
        ↓
    Equivalent
        ↓
    Dependency
        ↓
    Alternative
        ↓
    Match
        ↓
    MatchEvidence

The matcher consumes only the OntologyRepository (single entry point);
it never reads JSON files or touches the knowledge database.
"""

from __future__ import annotations
from typing import Optional

from knowledge.ontology.normalizer import normalize_course_name
from knowledge.ontology.repository import OntologyRepository

from .models import (
    STAGE_ALIAS,
    STAGE_ALTERNATIVE,
    STAGE_CANONICAL,
    STAGE_DEPENDENCY,
    STAGE_EQUIVALENT,
    STAGE_EVIDENCE,
    STAGE_MATCH,
    STAGE_NONE,
    STAGE_NORMALIZE,
    MatchEvidence,
    MatchResult,
    ProgramMatchResult,
    RequiredCourseMatch,
    StudentCourseMatch,
)


class AcademicMatcher:
    """Deterministic course-name matcher over an OntologyRepository."""

    VERSION = "1.0.0"

    def match(self, query: str, repository: OntologyRepository) -> MatchResult:
        """Match one course name. Pure: same inputs -> same MatchResult."""
        trace: list[tuple[str, str]] = []

        # 1. Normalize
        normalized = normalize_course_name(query)
        trace.append((STAGE_NORMALIZE, normalized or "(empty)"))
        if not normalized:
            return MatchResult(
                query=query,
                normalized=normalized,
                matched=False,
                evidence=self._evidence(
                    STAGE_NONE, 0.0, "", "课程名为空", trace=trace
                ),
            )

        matched_by = ""
        canonical_course = ""
        confidence = 0.0
        reason = ""
        source = ""

        # 2. Alias
        alias = repository.find_alias(normalized)
        if alias is not None:
            target = repository.get_canonical(alias.canonical_course)
            if target is not None:
                matched_by = STAGE_ALIAS
                canonical_course = target.name
                confidence = alias.confidence
                reason = alias.reason or "别名匹配"
                source = alias.source
                trace.append((STAGE_ALIAS, f"{alias.canonical_course} (hit)"))
            else:
                trace.append(
                    (STAGE_ALIAS, f"{alias.canonical_course} (missing canonical)")
                )
        else:
            trace.append((STAGE_ALIAS, "(no alias)"))

        # 3. Equivalent
        equivalent = None
        if not matched_by:
            equivalent = repository.find_equivalent(normalized)
            if equivalent is not None:
                primary, rule = equivalent
                primary_canonical = repository.get_canonical(primary)
                if primary_canonical is not None:
                    matched_by = STAGE_EQUIVALENT
                    canonical_course = primary_canonical.name
                    confidence = rule.confidence
                    reason = rule.reason or "等价课程匹配"
                    source = rule.source
                    trace.append((STAGE_EQUIVALENT, canonical_course))
                else:
                    trace.append((STAGE_EQUIVALENT, "(missing canonical)"))
            else:
                trace.append((STAGE_EQUIVALENT, "(no equivalent)"))
        else:
            trace.append((STAGE_EQUIVALENT, "(skipped)"))

        # 4. Dependency: canonical/exact resolution check (attaches metadata)
        dependencies: tuple = ()
        if matched_by or repository.get_canonical(normalized) is not None:
            deps = repository.dependencies_of(
                canonical_course if canonical_course else normalized
            )
            dependencies = deps
            trace.append((STAGE_DEPENDENCY, f"dependencies={len(deps)}"))
        else:
            trace.append((STAGE_DEPENDENCY, "(no match context)"))

        # 5. Alternative
        alternative = None
        if not matched_by:
            alternative = repository.find_alternative(normalized)
            if alternative is not None:
                canonical_course, rule = alternative
                target = repository.get_canonical(canonical_course)
                if target is not None:
                    matched_by = STAGE_ALTERNATIVE
                    canonical_course = target.name
                    confidence = rule.confidence
                    reason = rule.reason or "替代课程匹配"
                    source = rule.source
                    trace.append((STAGE_ALTERNATIVE, canonical_course))
                else:
                    trace.append((STAGE_ALTERNATIVE, "(missing canonical)"))
            else:
                trace.append((STAGE_ALTERNATIVE, "(no alternative)"))
        else:
            trace.append((STAGE_ALTERNATIVE, "(skipped)"))

        # 6. Match: canonical exact hit resolves here (after Alias /
        #    Equivalent / Alternative all failed), then final verdict.
        if not matched_by:
            canonical = repository.get_canonical(normalized)
            if canonical is not None:
                matched_by = STAGE_CANONICAL
                canonical_course = canonical.name
                confidence = 1.0
                reason = "规范化后精确匹配培养方案课程"
                source = canonical.source
                trace.append((STAGE_MATCH, f"canonical={canonical.name}"))
            else:
                trace.append((STAGE_MATCH, "(no canonical)"))

        matched = bool(matched_by)
        if not matched:
            matched_by = STAGE_NONE
            reason = "Ontology 中无对应课程"
            trace.append((STAGE_MATCH, "unmatched"))
        else:
            trace.append((STAGE_MATCH, "matched"))

        # 7. MatchEvidence
        trace.append((STAGE_EVIDENCE, f"matched_by={matched_by}"))
        evidence = self._evidence(
            matched_by, confidence, canonical_course, reason, source, trace
        )

        return MatchResult(
            query=query,
            normalized=normalized,
            matched=matched,
            evidence=evidence,
            dependencies=dependencies,
        )

    @staticmethod
    def _evidence(
        matched_by: str,
        confidence: float,
        canonical_course: str,
        reason: str,
        source: str = "",
        trace: Optional[list] = None,
    ) -> MatchEvidence:
        return MatchEvidence(
            matched_by=matched_by,
            confidence=round(float(confidence), 4),
            canonical_course=canonical_course,
            reason=reason,
            source=source,
            stage_trace=tuple(trace or []),
        )


def build_program_match(
    transcript,
    repository: OntologyRepository,
    program_id: str = "",
) -> ProgramMatchResult:
    """Build the program-level MatchResult for a transcript.

    M4.5: this is the ONLY course-name resolution entry point consumed by
    the Decision Engine. Deterministic: same transcript + repository ->
    identical ProgramMatchResult.
    """
    matcher = AcademicMatcher()
    by_canonical: dict[str, list[StudentCourseMatch]] = {}
    module_credits: dict[str, float] = {}
    group_credits: dict[str, float] = {}
    course_credits: dict[str, float] = {}
    type_credits: dict[str, float] = {}

    for course in transcript.courses:
        if not course.is_passed:
            continue
        result = matcher.match(course.course_name, repository)
        if not result.matched:
            continue
        canonical_name = result.canonical_course
        canonical = repository.get_canonical(canonical_name)
        student_match = StudentCourseMatch(course=course, evidence=result.evidence)
        by_canonical.setdefault(canonical_name, []).append(student_match)

        module = canonical.module if canonical else ""
        group = canonical.group if canonical else ""
        credits = course.credits
        if module:
            module_credits[module] = module_credits.get(module, 0.0) + credits
        if group:
            group_credits[group] = group_credits.get(group, 0.0) + credits
        course_credits[canonical_name] = (
            course_credits.get(canonical_name, 0.0) + credits
        )
        course_type = course.course_type or ""
        if course_type:
            type_credits[course_type] = type_credits.get(course_type, 0.0) + credits

    required: list[RequiredCourseMatch] = []
    by_canonical_final: dict[str, RequiredCourseMatch] = {}
    for name in sorted(repository.canonical_names()):
        canonical = repository.get_canonical(name)
        if canonical is None:
            continue
        matches = tuple(by_canonical.get(canonical.name, ()))
        req = RequiredCourseMatch(
            canonical_course=canonical.name,
            module=canonical.module,
            group=canonical.group,
            matched_courses=matches,
            total_credits=course_credits.get(canonical.name, 0.0),
        )
        required.append(req)
        by_canonical_final[canonical.name] = req

    return ProgramMatchResult(
        program_id=program_id,
        transcript_hash=transcript.snapshot_hash(),
        total_credits=transcript.total_credits_earned,
        required_courses=tuple(required),
        module_credits=module_credits,
        group_credits=group_credits,
        course_credits=course_credits,
        type_credits=type_credits,
        by_canonical=by_canonical_final,
    )

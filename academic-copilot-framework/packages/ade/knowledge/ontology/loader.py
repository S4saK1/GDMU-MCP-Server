"""
Ontology Loader - ADE M4.4 (ADR-0024)

Pure data pipeline: TrainingProgram dict + seed dict -> ontology models.

  - Canonical courses come from the plan course table and the seed's
    module-level / direction extras.
  - Alias / equivalent / dependency / alternative rules come from the seed.

Deterministic: same inputs -> identical model collections.
No IO in the pure functions; JSON reading happens only in the repository
classmethods (the single entry point for external callers).
"""

from __future__ import annotations
from typing import Optional

from .models import (
    AlternativeCourse,
    CanonicalName,
    CourseAlias,
    Dependency,
    EquivalentCourse,
)


def _plan_canonicals(plan: dict) -> list[CanonicalName]:
    """Extract canonical courses from the TrainingProgram course table."""
    canonicals: list[CanonicalName] = []
    for mg in plan.get("module_groups", []):
        group = mg.get("group_name", "")
        for module in mg.get("modules", []):
            module_name = module.get("name", "")
            for course in module.get("courses", []):
                name = course.get("name") or ""
                if not name:
                    continue
                canonicals.append(
                    CanonicalName(
                        name=name,
                        course_code=course.get("code") or "",
                        module=module_name,
                        group=group,
                        credits=float(course.get("credits") or 0),
                        source="training_program",
                    )
                )
    return canonicals


def _seed_aliases(seed: dict) -> list[CourseAlias]:
    return [
        CourseAlias(
            alias=item.get("alias", ""),
            canonical_course=item.get("canonical_course", ""),
            confidence=float(item.get("confidence", 0.9)),
            source=item.get("source", "manual"),
            reason=item.get("reason", ""),
        )
        for item in seed.get("aliases", [])
        if item.get("alias") and item.get("canonical_course")
    ]


def _seed_equivalents(seed: dict) -> list[EquivalentCourse]:
    return [
        EquivalentCourse(
            course_a=item.get("course_a", ""),
            course_b=item.get("course_b", ""),
            confidence=float(item.get("confidence", 0.9)),
            source=item.get("source", "manual"),
            reason=item.get("reason", ""),
        )
        for item in seed.get("equivalents", [])
        if item.get("course_a") and item.get("course_b")
    ]


def _seed_dependencies(seed: dict) -> list[Dependency]:
    return [
        Dependency(
            course=item.get("course", ""),
            prerequisite=item.get("prerequisite", ""),
            requirement=item.get("requirement", "must_pass"),
            confidence=float(item.get("confidence", 1.0)),
            source=item.get("source", "manual"),
            reason=item.get("reason", ""),
        )
        for item in seed.get("dependencies", [])
        if item.get("course") and item.get("prerequisite")
    ]


def _seed_alternatives(seed: dict) -> list[AlternativeCourse]:
    return [
        AlternativeCourse(
            course=item.get("course", ""),
            alternative=item.get("alternative", ""),
            credits_treatment=item.get("credits_treatment", "use_original"),
            confidence=float(item.get("confidence", 0.9)),
            source=item.get("source", "manual"),
            reason=item.get("reason", ""),
        )
        for item in seed.get("alternatives", [])
        if item.get("course") and item.get("alternative")
    ]


def _seed_canonical_extras(seed: dict) -> list[CanonicalName]:
    return [
        CanonicalName(
            name=item.get("name", ""),
            course_code=item.get("course_code", ""),
            module=item.get("module", ""),
            group=item.get("group", ""),
            credits=float(item.get("credits", 0)),
            source=item.get("source", "manual_seed"),
        )
        for item in seed.get("canonical_extra", [])
        if item.get("name")
    ]


def build_ontology_data(
    plan: dict,
    seed: Optional[dict] = None,
) -> dict:
    """Build ontology model collections from plan + seed (pure function)."""
    seed = seed or {}
    canonicals = _plan_canonicals(plan) + _seed_canonical_extras(seed)

    # Deduplicate by normalized name; first occurrence wins (deterministic).
    from .normalizer import normalize_course_name

    seen: set[str] = set()
    unique: list[CanonicalName] = []
    for c in canonicals:
        key = normalize_course_name(c.name)
        if key and key not in seen:
            seen.add(key)
            unique.append(c)

    return {
        "canonicals": unique,
        "aliases": _seed_aliases(seed),
        "equivalents": _seed_equivalents(seed),
        "dependencies": _seed_dependencies(seed),
        "alternatives": _seed_alternatives(seed),
    }

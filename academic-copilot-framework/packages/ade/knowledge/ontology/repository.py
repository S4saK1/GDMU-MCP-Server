"""
Ontology Repository - ADE M4.4 (ADR-0024)

The single entry point for the Academic Ontology. External callers
(Matcher, Benchmark) must query through this repository and never read
JSON files directly.

Indexes are normalized with knowledge.ontology.normalizer so that
full/half-width variants resolve deterministically.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import Optional

from .models import (
    AlternativeCourse,
    CanonicalName,
    CourseAlias,
    CourseNode,
    Dependency,
    EquivalentCourse,
)
from .normalizer import normalize_course_name


class OntologyRepository:
    """Immutable, deterministic ontology lookup store."""

    def __init__(
        self,
        canonicals: list[CanonicalName],
        aliases: list[CourseAlias],
        equivalents: list[EquivalentCourse],
        dependencies: list[Dependency],
        alternatives: list[AlternativeCourse],
    ):
        self._canonical_by_norm: dict[str, CanonicalName] = {}
        self._canonical_by_raw: dict[str, CanonicalName] = {}
        for c in canonicals:
            norm = normalize_course_name(c.name)
            self._canonical_by_norm[norm] = c
            self._canonical_by_raw[c.name] = c

        self._aliases: dict[str, CourseAlias] = {}
        for a in aliases:
            self._aliases[normalize_course_name(a.alias)] = a

        # Equivalent index: member (non-canonical side) -> primary canonical.
        self._equivalent_index: dict[str, tuple[str, EquivalentCourse]] = {}
        for e in equivalents:
            a_norm = normalize_course_name(e.course_a)
            b_norm = normalize_course_name(e.course_b)
            if b_norm in self._canonical_by_norm:
                primary, member = b_norm, a_norm
            elif a_norm in self._canonical_by_norm:
                primary, member = a_norm, b_norm
            else:
                primary, member = b_norm, a_norm  # deterministic fallback
            self._equivalent_index[member] = (primary, e)

        # Alternative index: alternative name -> (canonical course, rule).
        self._alternative_index: dict[str, tuple[str, AlternativeCourse]] = {}
        for alt in alternatives:
            key = normalize_course_name(alt.alternative)
            self._alternative_index[key] = (alt.course, alt)

        # Dependency index: course -> dependencies.
        self._dependency_index: dict[str, list[Dependency]] = {}
        for d in dependencies:
            key = normalize_course_name(d.course)
            self._dependency_index.setdefault(key, []).append(d)

        # Alternative forward index: canonical -> alternatives.
        self._alternative_forward: dict[str, list[AlternativeCourse]] = {}
        for alt in alternatives:
            key = normalize_course_name(alt.course)
            self._alternative_forward.setdefault(key, []).append(alt)

        # Aggregate nodes.
        self._nodes: dict[str, CourseNode] = {}
        for norm, canonical in self._canonical_by_norm.items():
            node_aliases = tuple(
                a for a in aliases
                if normalize_course_name(a.canonical_course) == norm
            )
            node_equivalents = tuple(
                e for e in equivalents
                if normalize_course_name(e.course_b) == norm
                or normalize_course_name(e.course_a) == norm
            )
            node_dependencies = tuple(self._dependency_index.get(norm, []))
            node_alternatives = tuple(self._alternative_forward.get(norm, []))
            self._nodes[norm] = CourseNode(
                canonical=canonical,
                aliases=node_aliases,
                equivalents=node_equivalents,
                dependencies=node_dependencies,
                alternatives=node_alternatives,
            )

    # ------------------------------------------------------------------
    # Factories (the only places that read JSON)
    # ------------------------------------------------------------------

    @classmethod
    def from_program_dict(
        cls,
        plan: dict,
        seed: Optional[dict] = None,
    ) -> "OntologyRepository":
        from .loader import build_ontology_data

        data = build_ontology_data(plan, seed)
        return cls(**data)

    @classmethod
    def from_compiled_json(
        cls,
        plan_path: str | Path,
        seed_path: str | Path | None = None,
    ) -> "OntologyRepository":
        """Load from compiled TrainingProgram JSON (+ optional seed JSON)."""
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
        seed = None
        if seed_path is not None:
            seed = json.loads(Path(seed_path).read_text(encoding="utf-8"))
        return cls.from_program_dict(plan, seed)

    # ------------------------------------------------------------------
    # Lookups
    # ------------------------------------------------------------------

    def get_canonical(self, name: str) -> Optional[CanonicalName]:
        """Canonical by normalized name (exact after normalization)."""
        return self._canonical_by_norm.get(normalize_course_name(name))

    def has_raw_name(self, name: str) -> bool:
        """True when the raw (unnormalized) name is a canonical name."""
        return name in self._canonical_by_raw

    def find_alias(self, name: str) -> Optional[CourseAlias]:
        return self._aliases.get(normalize_course_name(name))

    def find_equivalent(self, name: str) -> Optional[tuple[str, EquivalentCourse]]:
        """Resolve a member name to (primary canonical, rule)."""
        return self._equivalent_index.get(normalize_course_name(name))

    def find_alternative(self, name: str) -> Optional[tuple[str, AlternativeCourse]]:
        """Resolve an alternative course name to (canonical course, rule)."""
        return self._alternative_index.get(normalize_course_name(name))

    def dependencies_of(self, name: str) -> tuple[Dependency, ...]:
        return tuple(self._dependency_index.get(normalize_course_name(name), []))

    def get_node(self, name: str) -> Optional[CourseNode]:
        return self._nodes.get(normalize_course_name(name))

    def canonical_names(self) -> tuple[str, ...]:
        """Raw canonical names (deterministic order)."""
        return tuple(c.name for c in self._canonical_by_raw.values())

    def alias_names(self) -> tuple[str, ...]:
        """All alias names (deterministic order)."""
        return tuple(sorted(a.alias for a in self._aliases.values()))

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    def stats(self) -> dict:
        return {
            "canonical_count": len(self._canonical_by_norm),
            "alias_count": len(self._aliases),
            "equivalent_count": len(self._equivalent_index),
            "dependency_count": sum(len(v) for v in self._dependency_index.values()),
            "alternative_count": len(self._alternative_index),
        }

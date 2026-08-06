"""
Tests: Course Ontology (ADE M4.4 / ADR-0024)

Covers:
  - normalizer determinism (full/half-width, roman numerals)
  - loader purity (plan + seed -> models)
  - OntologyRepository single-entry lookups
  - deterministic rebuild
"""

from __future__ import annotations
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from knowledge.ontology.normalizer import normalize_course_name
from knowledge.ontology.repository import OntologyRepository


PLAN_DIR = Path(__file__).resolve().parent.parent / "data" / "plans" / "gdmru"
SEED_PATH = (
    Path(__file__).resolve().parent.parent
    / "knowledge" / "ontology" / "data" / "nursing_seed.json"
)


@pytest.fixture(scope="module")
def plan_path():
    files = sorted(PLAN_DIR.glob("*.json"))
    assert files, "nursing compiled plan not found"
    return files[0]


@pytest.fixture(scope="module")
def repository(plan_path):
    return OntologyRepository.from_compiled_json(plan_path, SEED_PATH)


class TestNormalizer:
    def test_full_width_to_half_width(self):
        assert normalize_course_name("ＡＢＣ１２３") == "ABC123"

    def test_full_width_space_collapsed(self):
        assert normalize_course_name("大学 英语") == "大学 英语"

    def test_roman_numerals_unified(self):
        assert normalize_course_name("生理学（Ⅲ）") == "生理学(III)"
        assert normalize_course_name("微生物与免疫学(Ⅰ)") == "微生物与免疫学(I)"

    def test_deterministic(self):
        assert normalize_course_name("大学英语") == normalize_course_name("大学英语")

    def test_empty(self):
        assert normalize_course_name("") == ""


class TestLoader:
    def test_plan_canonical_extraction(self, plan_path):
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        from knowledge.ontology.loader import build_ontology_data

        data = build_ontology_data(plan, {})
        canonicals = data["canonicals"]
        assert len(canonicals) >= 55
        names = {c.name for c in canonicals}
        assert "内科护理学" in names
        assert "生理学(Ⅲ)" in names

    def test_seed_extras_and_rules(self, plan_path):
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
        from knowledge.ontology.loader import build_ontology_data

        data = build_ontology_data(plan, seed)
        canonical_names = {c.name for c in data["canonicals"]}
        assert "毕业实习" in canonical_names
        assert "军事训练" in canonical_names
        assert "心电监护" in canonical_names
        assert len(data["aliases"]) >= 4
        assert len(data["equivalents"]) >= 3
        assert len(data["dependencies"]) >= 5
        assert len(data["alternatives"]) >= 1


class TestRepository:
    def test_canonical_lookup(self, repository):
        canonical = repository.get_canonical("内科护理学")
        assert canonical is not None
        assert canonical.name == "内科护理学"
        assert canonical.module == "护理学"

    def test_normalized_lookup(self, repository):
        # half-width roman numeral in plan, full-width query resolves
        canonical = repository.get_canonical("生理学（Ⅲ）")
        assert canonical is not None
        assert canonical.name == "生理学(Ⅲ)"

    def test_alias_lookup(self, repository):
        alias = repository.find_alias("艺术鉴赏")
        assert alias is not None
        assert alias.canonical_course == "其他自选选修课程"
        assert 0 < alias.confidence <= 1.0

    def test_equivalent_lookup(self, repository):
        hit = repository.find_equivalent("医学统计学")
        assert hit is not None
        primary, rule = hit
        assert repository.get_canonical(primary).name == "卫生统计学(Ⅰ)"
        assert rule.confidence == 0.8

    def test_alternative_lookup(self, repository):
        hit = repository.find_alternative("老年康复护理")
        assert hit is not None
        canonical, rule = hit
        assert canonical == "康复护理学"
        assert rule.confidence == 0.7

    def test_dependencies_of(self, repository):
        deps = repository.dependencies_of("毕业实习")
        assert len(deps) == 2
        prereqs = {d.prerequisite for d in deps}
        assert "内科护理学" in prereqs
        assert "外科护理学" in prereqs

    def test_stats_deterministic(self, plan_path):
        repo1 = OntologyRepository.from_compiled_json(plan_path, SEED_PATH)
        repo2 = OntologyRepository.from_compiled_json(plan_path, SEED_PATH)
        assert repo1.stats() == repo2.stats()
        assert repo1.stats()["canonical_count"] >= 60

    def test_repository_is_single_entry(self, repository):
        # External queries go through the repository interface only.
        assert repository.get_node("内科护理学") is not None
        assert repository.has_raw_name("内科护理学") is True
        assert repository.has_raw_name("医学统计学") is False

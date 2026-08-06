"""Tests: Epic 5.3 - Simulation domain models (ADR-0028).

Covers SimulationOperation / SimulationScenario hashing and builders.
"""

import json
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from simulation.models import SimulationOperationType
from simulation.scenario import (
    add_course,
    build_scenario,
    remove_course,
    update_course_status,
)


def test_operation_types():
    assert SimulationOperationType.ADD_COURSE.value == "ADD_COURSE"
    assert {t.value for t in SimulationOperationType} == {
        "ADD_COURSE",
        "REMOVE_COURSE",
        "UPDATE_COURSE_STATUS",
    }


def test_add_course_operation():
    op = add_course("医学统计学", 2.0, grade=80.0)
    assert op.type == SimulationOperationType.ADD_COURSE
    assert op.course == "医学统计学"
    assert op.credits == 2.0
    assert op.grade == 80.0


def test_operation_is_frozen():
    op = add_course("A", 1.0)
    with pytest.raises(FrozenInstanceError):
        op.credits = 3.0


def test_operation_digest_deterministic():
    a = add_course("医学统计学", 2.0)
    b = add_course("医学统计学", 2.0)
    assert a.digest() == b.digest()
    assert hash(a) == hash(b)


def test_scenario_hash_deterministic_and_id_derived():
    s1 = build_scenario("a" * 16, [add_course("医学统计学", 2.0)])
    s2 = build_scenario("a" * 16, [add_course("医学统计学", 2.0)])
    assert s1.scenario_hash == s2.scenario_hash
    assert s1.scenario_id == s1.scenario_hash[:12]
    assert s1 == s2


def test_scenario_hash_changes_with_operations():
    s1 = build_scenario("a" * 16, [add_course("医学统计学", 2.0)])
    s2 = build_scenario("a" * 16, [add_course("医学统计学", 3.0)])
    assert s1.scenario_hash != s2.scenario_hash


def test_scenario_hash_binds_base_snapshot():
    s1 = build_scenario("a" * 16, [add_course("X", 1.0)])
    s2 = build_scenario("b" * 16, [add_course("X", 1.0)])
    assert s1.scenario_hash != s2.scenario_hash


def test_scenario_frozen_and_serializable():
    s = build_scenario("a" * 16, [remove_course("毕业实习")], description="demo")
    payload = s.to_dict()
    json.dumps(payload, ensure_ascii=False)
    assert payload["scenario_hash"] == s.scenario_hash
    assert payload["operations"][0]["type"] == "REMOVE_COURSE"
    assert s.digest() == s.scenario_hash


def test_update_course_status_operation():
    op = update_course_status("毕业论文（设计）", is_passed=True, grade=85.0, credits=8.0)
    assert op.type == SimulationOperationType.UPDATE_COURSE_STATUS
    assert op.is_passed is True
    assert op.grade == 85.0
    assert op.credits == 8.0

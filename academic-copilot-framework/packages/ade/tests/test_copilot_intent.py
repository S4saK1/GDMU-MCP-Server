"""Tests: Stage 5.5 - Intent detection (ADR-0030)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from copilot.intent import QueryIntent, build_query, detect_intent


def test_detect_graduation_status():
    assert detect_intent("我还能毕业吗？") == QueryIntent.GRADUATION_STATUS


def test_detect_risk_explanation():
    assert detect_intent("为什么风险高？") == QueryIntent.RISK_EXPLANATION


def test_detect_what_if():
    assert detect_intent("如果补医学统计学呢？") == QueryIntent.WHAT_IF_ANALYSIS
    assert detect_intent("补医学统计学会怎样？") == QueryIntent.WHAT_IF_ANALYSIS


def test_detect_recovery():
    assert detect_intent("我应该先修什么？") == QueryIntent.RECOVERY_PLAN
    assert detect_intent("我应该怎么办？") == QueryIntent.RECOVERY_PLAN


def test_detect_progress_and_missing():
    assert detect_intent("我现在进度如何？") == QueryIntent.PROGRESS_SUMMARY
    assert detect_intent("我还缺什么？") == QueryIntent.MISSING_REQUIREMENTS


def test_build_query_uses_detected_intent():
    query = build_query("q-1", "a" * 64, text="还能毕业吗？")
    assert query.intent == QueryIntent.GRADUATION_STATUS
    explicit = build_query(
        "q-2", "a" * 64, text="还能毕业吗？", intent=QueryIntent.PROGRESS_SUMMARY
    )
    assert explicit.intent == QueryIntent.PROGRESS_SUMMARY

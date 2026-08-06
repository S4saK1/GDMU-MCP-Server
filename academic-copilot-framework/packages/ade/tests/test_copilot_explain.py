"""Tests: Stage 5.5 - Explain renderer (ADR-0030)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from copilot.explain import (
    render_evidence_line,
    render_facts,
    render_recovery_advice,
    render_response,
    render_risk_explanation,
)
from copilot.response import CopilotResponse
from risk.models import RiskAssessment, RiskEvidence, RiskLevel


def _risk(reasons=(), level=RiskLevel.HIGH):
    return RiskAssessment(
        student_id_hash="a" * 64,
        program_id="prog-001",
        risk_level=level,
        reasons=reasons,
    )


def test_render_risk_high_with_numbered_reasons():
    risk = _risk(
        reasons=(
            RiskEvidence(
                evidence_type="missing_required_course",
                description="missing required course: 医学统计学",
                value={"course": "医学统计学"},
            ),
            RiskEvidence(
                evidence_type="practice_not_scheduled",
                description="practice requirement not scheduled: 毕业实习",
                value={"requirement": "毕业实习"},
            ),
        )
    )
    text = render_risk_explanation(risk)
    assert "当前风险等级：高" in text
    assert "1. 缺少课程：医学统计学" in text
    assert "2. 毕业实习 未安排" in text


def test_render_risk_low_empty():
    text = render_risk_explanation(_risk(reasons=(), level=RiskLevel.LOW))
    assert "当前风险等级：低" in text


def test_render_evidence_line_mapping():
    evidence = RiskEvidence(
        evidence_type="credit_gap",
        description="credit gap",
        value={"gap": 15.0},
    )
    assert render_evidence_line(evidence) == "学分缺口：15.0"


def test_render_response_contains_summary_and_facts():
    response = CopilotResponse(
        type="RISK_EXPLANATION",
        summary="当前风险等级：高",
        facts=("缺少课程：医学统计学",),
        evidence=({"type": "x"},),
        decision={"risk_level": "HIGH"},
    )
    text = render_response(response)
    assert "当前风险等级：高" in text
    assert "缺少课程：医学统计学" in text


def test_render_recovery_advice_mentions_action():
    from planner.actions import add_course_action
    from planner.models import RecoveryPlan

    plan = RecoveryPlan(
        base_snapshot_hash="a" * 16,
        actions=(add_course_action("医学统计学", 2.0),),
        final_simulation_hash="s" * 64,
        expected_result={"status": "PASS", "risk_level": "LOW"},
    )
    text = render_recovery_advice(plan)
    assert "方案" in text
    assert "补修 医学统计学" in text


def test_render_facts_deterministic():
    response = CopilotResponse(
        type="PROGRESS_SUMMARY",
        summary="完成进度 50%",
        facts=("已修学分：92.5", "总要求：185.0"),
    )
    assert render_facts(response) == render_facts(response)

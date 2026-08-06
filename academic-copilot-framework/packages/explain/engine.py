"""
Explain Engine — M4

Programmatic explanation generation.
Produces ExplainTree JSON from AnalysisReport.
LLM translates this tree to natural language; never constructs explanations itself.
"""

from __future__ import annotations
from domain.entities import (
    GraduationReport, RiskReport, CreditReport,
    ExplainStep, ExplainTree, ModuleResult,
)


def explain_graduation(report: GraduationReport, credit: CreditReport = None, risk: RiskReport = None) -> ExplainTree:
    """Generate an explain tree for a graduation report."""
    children: list[ExplainStep] = []

    # Overall status
    children.append(ExplainStep(
        conclusion=f"毕业状态: {report.status}",
        source={"analyzer": "GraduationAnalyzer", "total_earned": report.total_earned, "total_required": report.total_required},
    ))

    # Module breakdown
    for mod in report.modules:
        mod_children = []
        mod_children.append(ExplainStep(
            conclusion=f"{'✓' if mod.status == 'COMPLETE' else '✗'} {mod.module_name}: {mod.earned_credits}/{mod.required_credits} 学分",
            source={"module": mod.module_name, "status": mod.status},
        ))
        if mod.missing_courses:
            for mc in mod.missing_courses:
                mod_children.append(ExplainStep(
                    conclusion=f"缺失: {mc.get('course_name', mc.get('course_code', '?'))} ({mc.get('credits', 0)}学分) — {mc.get('reason', '未知')}",
                    source={"course_code": mc.get("course_code"), "plan_requirement": True},
                ))
        children.append(ExplainStep(
            conclusion=f"模块 {mod.module_name}: {mod.status}",
            source={"module": mod.module_name},
            children=mod_children,
        ))

    # Credit summary
    if credit:
        children.append(ExplainStep(
            conclusion=f"总学分: {credit.total_earned}/{credit.total_required} (缺口 {credit.total_missing})",
            source={"analyzer": "CreditAnalyzer"},
        ))

    # Risk assessment
    if risk:
        risk_children = [ExplainStep(
            conclusion=f"{f.name}: {f.score}/100 — {f.detail}",
            source={"weight": f.weight, "analyzer": "RiskAnalyzer"},
        ) for f in risk.factors]
        children.append(ExplainStep(
            conclusion=f"风险等级: {risk.level} (评分 {risk.score}/100)",
            source={"analyzer": "RiskAnalyzer"},
            children=risk_children,
        ))

    return ExplainTree(
        root_conclusion=f"毕业分析结果: {report.status}",
        children=children,
    )


def explain_risk(risk: RiskReport) -> ExplainTree:
    """Generate an explain tree for a risk report."""
    return ExplainTree(
        root_conclusion=f"毕业风险: {risk.level} (评分 {risk.score}/100)",
        children=[
            ExplainStep(conclusion=f"{f.name}: {f.score}/100 — {f.detail}", source={"weight": f.weight})
            for f in risk.factors
        ],
    )


def explain_to_text(tree: ExplainTree, indent: int = 0) -> str:
    """Convert an ExplainTree to a human-readable text (for LLM-free rendering)."""
    prefix = "  " * indent
    lines = [f"{prefix}• {tree.root_conclusion}"]
    for child in tree.children:
        lines.append(_explain_step_to_text(child, indent + 1))
    return "\n".join(lines)


def _explain_step_to_text(step: ExplainStep, indent: int) -> str:
    prefix = "  " * indent
    lines = [f"{prefix}↳ {step.conclusion}"]
    for child in step.children:
        lines.append(_explain_step_to_text(child, indent + 1))
    return "\n".join(lines)

"""Explain renderer - ADE Stage 5.5 (ADR-0030).

Turns internal domain objects into deterministic human language. LLMs may
only improve expression, never judgment.
"""

from __future__ import annotations

_RISK_LABELS = {"LOW": "低", "MEDIUM": "中", "HIGH": "高"}

_ACTION_LABELS = {
    "ADD_COURSE": "补修",
    "RETAKE_COURSE": "重修",
    "SCHEDULE_INTERNSHIP": "安排",
}


def risk_label(level: str) -> str:
    return _RISK_LABELS.get(level, level)


def render_evidence_line(evidence) -> str:
    """Map an evidence entry to a human-readable line."""
    value = evidence.value if hasattr(evidence, "value") else {}
    evidence_type = getattr(evidence, "evidence_type", "")
    if evidence_type == "missing_required_course":
        return f"缺少课程：{value.get('course', '')}"
    if evidence_type == "credit_gap":
        return f"学分缺口：{value.get('gap', 0)}"
    if evidence_type == "requirement_gap":
        return f"要求未满足：{value.get('requirement', '')}"
    if evidence_type == "practice_not_scheduled":
        name = value.get("requirement", value.get("course", ""))
        return f"{name} 未安排"
    if evidence_type == "status_blocked":
        return "学籍状态 BLOCKED"
    if evidence_type == "status_at_risk":
        return "学籍状态 AT_RISK"
    return getattr(evidence, "description", str(evidence))


def render_action(action) -> str:
    label = _ACTION_LABELS.get(action.kind, action.kind)
    text = f"{label} {action.course}"
    if getattr(action, "credits", 0):
        text += f"（{action.credits} 学分）"
    return text


def render_risk_explanation(risk) -> str:
    lines = [f"当前风险等级：{risk_label(risk.risk_level.value)}"]
    if risk.reasons:
        lines.append("原因：")
        lines.extend(f"{i}. {render_evidence_line(e)}" for i, e in enumerate(risk.reasons, 1))
    else:
        lines.append("原因：暂无显著风险")
    return "\n".join(lines)


def render_recovery_advice(plan, index: int = 1) -> str:
    lines = [f"方案{index}："]
    lines.extend(f"{i}. {render_action(a)}" for i, a in enumerate(plan.actions, 1))
    lines.append(
        f"预计状态：{plan.expected_result.get('status')}，"
        f"风险：{risk_label(plan.expected_result.get('risk_level', ''))}"
    )
    return "\n".join(lines)


def render_facts(response) -> str:
    lines = ["事实："]
    lines.extend(f"- {fact}" for fact in response.facts)
    return "\n".join(lines)


def render_response(response) -> str:
    lines = [response.summary]
    if response.facts:
        lines.append("事实：")
        lines.extend(f"{i}. {fact}" for i, fact in enumerate(response.facts, 1))
    if response.actions:
        lines.append("建议：")
        lines.extend(
            f"{i}. {action if isinstance(action, str) else action.get('course', action)}"
            for i, action in enumerate(response.actions, 1)
        )
    if response.evidence:
        sources = ", ".join(
            f"{s.get('kind', '')}:{str(s.get('id', ''))[:8]}"
            for s in response.sources
        )
        lines.append(f"证据：{len(response.evidence)} 条（来源 {sources}）")
    return "\n".join(lines)

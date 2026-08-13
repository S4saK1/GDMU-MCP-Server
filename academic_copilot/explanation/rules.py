"""Academic Explanation 确定性规则表（Commit 27 Step 4）。

把 Commit 26 AcademicPlan / Commit 25 Context 的派生输入解释为
**结构化 ExplanationItem**——全部纯函数、零副作用、确定性：

| type | 输入 | 触发条件 | title |
|---|---|---|---|
| CREDIT_GAP | required / completed / remaining | remaining >= 20 | 剩余学分超过风险阈值 |
| CORE_COURSE_MISSING | missing_courses | 非空 | 缺失核心课程 |
| GPA_RISK | gpa | gpa 非 None 且 < 2.5 | GPA 风险原因 |
| MANDATORY_COURSE_MISSING | shortfall | > 0 | 必修课程缺失 |
| KEEP_PACE | — | 无任何触发（兜底） | 学业状态良好 |

- 阈值**复用既有常量**（planning.rules.HIGH_REMAINING_CREDITS；GPA 2.5
  与 Commit 23 GPA_BELOW_THRESHOLD 同口径），不重写规则；
- evidence 为结构化 dict；rule 为可追溯规则标识；
- 所有文本由模板生成（无 LLM、无随机、无时间）。

本模块不 import ADE、不 import 任何仓库；输入鸭子类型（数字/序列/dict）。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.explanation.model import ExplanationItem
from academic_copilot.intelligence.model import AcademicRiskLevel
from academic_copilot.planning.rules import HIGH_REMAINING_CREDITS

__all__ = [
    "EXPLANATION_TYPES",
    "GPA_RISK_THRESHOLD",
    "build_explanations",
    "build_summary",
    "explain_core_course_missing",
    "explain_credit_gap",
    "explain_gpa_risk",
    "explain_mandatory_course_missing",
]

# 解释类型（确定性枚举）
EXPLANATION_TYPES = (
    "CREDIT_GAP",
    "CORE_COURSE_MISSING",
    "GPA_RISK",
    "MANDATORY_COURSE_MISSING",
    "KEEP_PACE",
)

# GPA 风险阈值（与 Commit 23 GPA_BELOW_THRESHOLD 同口径：<2.5 触发）
GPA_RISK_THRESHOLD = 2.5

# 规则标识（可追溯）
_RULE = {
    "credit_gap": "explanation.rules:credit_gap",
    "core_course_missing": "explanation.rules:core_course_missing",
    "gpa_risk": "explanation.rules:gpa_risk",
    "mandatory_course_missing": "explanation.rules:mandatory_course_missing",
    "keep_pace": "explanation.rules:keep_pace",
}


# ── 1. CREDIT_GAP ─────────────────────────────────────────


def explain_credit_gap(
    required_credit: float,
    completed_credit: float,
    remaining_credit: float,
) -> ExplanationItem | None:
    """剩余学分缺口解释：remaining >= 20 → 触发（与 plan HIGH 同阈值）。

    输出「剩余学分超过风险阈值」；evidence 含要求/已完成/剩余三个数字。
    """
    remaining = round(float(remaining_credit or 0.0), 2)
    if remaining < HIGH_REMAINING_CREDITS:
        return None
    return ExplanationItem(
        type="CREDIT_GAP",
        title="剩余学分超过风险阈值",
        description=(
            f"剩余学分 {remaining:.1f} 达到或超过风险阈值 "
            f"{HIGH_REMAINING_CREDITS:.0f}（毕业要求 {required_credit:.1f}，"
            f"已完成 {completed_credit:.1f}），存在毕业学分风险"
        ),
        evidence={
            "required_credit": round(float(required_credit or 0.0), 2),
            "completed_credit": round(float(completed_credit or 0.0), 2),
            "remaining_credit": remaining,
        },
        rule=_RULE["credit_gap"],
    )


# ── 2. CORE_COURSE_MISSING ────────────────────────────────


def explain_core_course_missing(missing_courses: Any) -> ExplanationItem | None:
    """缺失核心课程解释：missing_courses 非空 → 触发。

    输出缺失核心课程列表（确定性排序去重）；evidence 含完整清单。
    """
    courses = tuple(sorted({str(c) for c in (missing_courses or ())}))
    if not courses:
        return None
    return ExplanationItem(
        type="CORE_COURSE_MISSING",
        title="缺失核心课程",
        description=(
            f"有 {len(courses)} 门核心课程尚未修读通过：{'、'.join(courses)}"
        ),
        evidence={"missing_courses": list(courses)},
        rule=_RULE["core_course_missing"],
    )


# ── 3. GPA_RISK ───────────────────────────────────────────


def explain_gpa_risk(gpa: Any) -> ExplanationItem | None:
    """GPA 风险解释：gpa 非 None 且 < 2.5 → 触发（Commit 23 同阈值）。

    无数值成绩（gpa=None）→ 不触发（不臆造 GPA 数字）。
    """
    if gpa is None:
        return None
    gpa_value = float(gpa)
    if gpa_value >= GPA_RISK_THRESHOLD:
        return None
    return ExplanationItem(
        type="GPA_RISK",
        title="GPA 风险原因",
        description=(
            f"当前 GPA {gpa_value:.2f} 低于风险阈值 "
            f"{GPA_RISK_THRESHOLD:.1f}，学业成绩存在明显风险"
        ),
        evidence={"gpa": round(gpa_value, 4), "threshold": GPA_RISK_THRESHOLD},
        rule=_RULE["gpa_risk"],
    )


# ── 4. MANDATORY_COURSE_MISSING ───────────────────────────


def explain_mandatory_course_missing(shortfall: float) -> ExplanationItem | None:
    """必修课程缺失解释：必修学分缺口 > 0 → 触发。

    shortfall 来自 context.intelligence 段（MANDATORY_CREDITS risk，
    planning.rules.extract_mandatory_shortfall 复用）。
    """
    shortfall_value = round(float(shortfall or 0.0), 2)
    if shortfall_value <= 0.005:
        return None
    return ExplanationItem(
        type="MANDATORY_COURSE_MISSING",
        title="必修课程缺失",
        description=f"必修模块尚缺 {shortfall_value:.1f} 学分，必修课程存在缺口",
        evidence={"shortfall": shortfall_value},
        rule=_RULE["mandatory_course_missing"],
    )


# ── 聚合 + Summary ────────────────────────────────────────


def build_explanations(
    required_credit: float = 0.0,
    completed_credit: float = 0.0,
    remaining_credit: float = 0.0,
    missing_courses: Any = (),
    gpa: Any = None,
    mandatory_shortfall: float = 0.0,
) -> tuple[ExplanationItem, ...]:
    """聚合全部解释（固定顺序，确定性）。

    顺序：CREDIT_GAP → CORE_COURSE_MISSING → GPA_RISK →
    MANDATORY_COURSE_MISSING；无任何触发 → 单条 KEEP_PACE（兜底说明，
    保证 explanations 永不为空、summary 永远可读）。
    """
    items: list[ExplanationItem] = []
    credit_gap = explain_credit_gap(required_credit, completed_credit, remaining_credit)
    if credit_gap is not None:
        items.append(credit_gap)
    core_missing = explain_core_course_missing(missing_courses)
    if core_missing is not None:
        items.append(core_missing)
    gpa_risk = explain_gpa_risk(gpa)
    if gpa_risk is not None:
        items.append(gpa_risk)
    mandatory = explain_mandatory_course_missing(mandatory_shortfall)
    if mandatory is not None:
        items.append(mandatory)
    if not items:
        items.append(
            ExplanationItem(
                type="KEEP_PACE",
                title="学业状态良好",
                description="当前无学分缺口、无缺失课程、无 GPA 风险，建议保持学习节奏",
                evidence={},
                rule=_RULE["keep_pace"],
            )
        )
    return tuple(items)


def build_summary(
    risk_level: AcademicRiskLevel,
    explanations: Any,
) -> str:
    """一段话总结（确定性模板）。

    - 无解释项（理论兜底）→ 良好说明；
    - 有解释项 → 「学业风险等级 X。共识别 N 项需关注：T1、T2…」。
    """
    items = tuple(explanations or ())
    if not items:
        return "当前学业状态良好，无显著风险缺口。"
    titles = "、".join(
        str(getattr(e, "title", None) or (e.get("title", "") if isinstance(e, dict) else ""))
        for e in items
    )
    level = risk_level.value if hasattr(risk_level, "value") else str(risk_level)
    return f"学业风险等级 {level}。共识别 {len(items)} 项需关注：{titles}。"

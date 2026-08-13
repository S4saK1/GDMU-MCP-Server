"""Academic Planning 确定性规则表（Commit 26 Step 4）。

全部**纯函数、零副作用、确定性**——输入基础数字/清单，输出分级/缺口/建议：

1. credit gap analysis：credit_gap(required, completed) → remaining（clamp 0）；
2. mandatory course missing detection：extract_mandatory_shortfall(insight)
   ——MANDATORY_CREDITS risk 的 detail.shortfall（>0 即必修模块有缺口）；
3. core course missing detection：extract_missing_core(insight)
   ——intelligence 段 graduation_status.missing_core_courses（规范化名）；
4. risk classification：classify_risk(remaining, missing_core)
   ——HIGH：缺核心课程 **或** 剩余学分 >=20；MEDIUM：10 <= 剩余 <20；
   LOW：剩余 <10；
5. build_actions(remaining, mandatory_shortfall, missing_core)
   ——确定性建议（COMPLETE_CREDITS / COMPLETE_MANDATORY / COMPLETE_CORE /
   KEEP_PACE），**只读建议，不自动选课、不修改任何数据**。

insight 输入支持鸭子类型：AcademicInsight 对象（.to_dict()）或 dict 均可，
**不 import ADE、不 import 任何仓库**。
"""

from __future__ import annotations

from typing import Any

from academic_copilot.intelligence.model import AcademicRiskLevel

__all__ = [
    "HIGH_REMAINING_CREDITS",
    "MEDIUM_REMAINING_CREDITS",
    "build_actions",
    "classify_risk",
    "credit_gap",
    "extract_mandatory_shortfall",
    "extract_missing_core",
]

# 风险分级阈值（Commit 26 Step 4 规格）
HIGH_REMAINING_CREDITS = 20.0
MEDIUM_REMAINING_CREDITS = 10.0

# 必修风险类型（intelligence 层风险项标识）
_MANDATORY_RISK_TYPE = "MANDATORY_CREDITS"


# ── 1. Credit Gap Analysis ────────────────────────────────


def credit_gap(required_credits: float, completed_credits: float) -> float:
    """剩余学分缺口 = max(0, required - completed)（round 2，clamp 0）。

    - required < completed → 0（不产生负缺口，如实呈现「已达标」）；
    - round(…, 2)，保证 plan_hash 可复现。
    """
    required = float(required_credits or 0.0)
    completed = float(completed_credits or 0.0)
    return round(max(0.0, required - completed), 2)


# ── 4. Risk Classification ────────────────────────────────


def classify_risk(
    remaining_credits: float,
    missing_core: Any = (),
) -> AcademicRiskLevel:
    """规划风险分级（Commit 26 Step 4 规格，确定性）：

    - HIGH：缺核心课程 **或** 剩余学分 >= 20；
    - MEDIUM：10 <= 剩余 < 20；
    - LOW：剩余 < 10。

    注意：这是**本层规划规则**，与 intelligence 段整体风险（Commit 23
    规则表）不同口径——planner 用它计算 plan.risk_level。
    """
    remaining = float(remaining_credits or 0.0)
    if missing_core or remaining >= HIGH_REMAINING_CREDITS:
        return AcademicRiskLevel.HIGH
    if remaining >= MEDIUM_REMAINING_CREDITS:
        return AcademicRiskLevel.MEDIUM
    return AcademicRiskLevel.LOW


# ── 3. Core Course Missing Detection ──────────────────────


def extract_missing_core(insight: Any) -> tuple[str, ...]:
    """intelligence 段 → 缺失核心课程清单（规范化名，排序去重）。

    输入鸭子类型：AcademicInsight 对象或 dict（含 graduation_status 键）。
    无缺失 → 空元组（不臆造）。
    """
    data = insight.to_dict() if hasattr(insight, "to_dict") else dict(insight)
    graduation_status = data.get("graduation_status") or {}
    missing = graduation_status.get("missing_core_courses") or ()
    return tuple(sorted({str(c) for c in missing}))


# ── 2. Mandatory Course Missing Detection ─────────────────


def extract_mandatory_shortfall(insight: Any) -> float:
    """intelligence 段 → 必修模块学分缺口（round 4，clamp 0）。

    - 优先：MANDATORY_CREDITS risk 的 detail.shortfall（Commit 23 规则输出）；
    - 兜底：graduation_status.missing_mandatory_credits；
    - 无缺口 → 0.0（不臆造）。
    """
    data = insight.to_dict() if hasattr(insight, "to_dict") else dict(insight)
    for risk in data.get("risks", ()) or ():
        if str(risk.get("type", "")) == _MANDATORY_RISK_TYPE:
            detail = risk.get("detail") or {}
            shortfall = float(detail.get("shortfall", 0.0) or 0.0)
            return round(max(0.0, shortfall), 4)
    graduation_status = data.get("graduation_status") or {}
    missing = float(
        graduation_status.get("missing_mandatory_credits", 0.0) or 0.0
    )
    return round(max(0.0, missing), 4)


# ── 5. Recommended Actions（只读建议）─────────────────────


def build_actions(
    remaining_credits: float,
    mandatory_shortfall: float = 0.0,
    missing_core: Any = (),
    required_credits: float = 0.0,
    completed_credits: float = 0.0,
) -> tuple[dict, ...]:
    """由缺口/缺失生成确定性建议（Commit 26 Step 4）。

    - COMPLETE_CREDITS：剩余学分 > 0（含要求/已完成数字，可解释）；
    - COMPLETE_MANDATORY：必修模块缺口 > 0；
    - COMPLETE_CORE：逐门缺失核心课程（按课程名排序）；
    - 无任何缺口 → KEEP_PACE。

    **只读建议**：不自动选课、不修改成绩、不写任何存储。
    输出顺序固定（类型 + 课程名排序），保证 plan_hash 可复现。
    """
    remaining = round(float(remaining_credits or 0.0), 2)
    shortfall = round(float(mandatory_shortfall or 0.0), 2)
    actions: list[dict] = []
    if remaining > 0.005:
        actions.append(
            {
                "type": "COMPLETE_CREDITS",
                "text": (
                    f"尚缺 {remaining:.1f} 学分（要求 {required_credits:.1f}，"
                    f"已完成 {completed_credits:.1f}），建议按培养方案补修"
                ),
                "remaining_credits": remaining,
            }
        )
    if shortfall > 0.005:
        actions.append(
            {
                "type": "COMPLETE_MANDATORY",
                "text": (
                    f"必修模块尚缺 {shortfall:.1f} 学分，建议优先补修必修课程"
                ),
                "shortfall": shortfall,
            }
        )
    for course in sorted({str(c) for c in missing_core}):
        actions.append(
            {
                "type": "COMPLETE_CORE",
                "course": course,
                "text": f"核心课程「{course}」未通过，建议优先修读",
            }
        )
    if not actions:
        actions.append(
            {
                "type": "KEEP_PACE",
                "text": "当前学业进度良好，无学分/课程缺口，建议保持节奏",
            }
        )
    return tuple(actions)

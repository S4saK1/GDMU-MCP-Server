"""AcademicAnalyzer — 学业智能分析器（Commit 23 Step 3）。

第一版确定性规则引擎（**禁止 LLM / 自动修改数据 / 自动选课**）：

    analyze(student_profile, knowledge_context) → AcademicInsight

规则表（v1，全部确定性）：
1. GPA（4.0 标尺，学分加权，含不及格课程 = 0.0 分点）：
       >=3.5 excellent（>=90 ≈ 4.0 / 85-89 ≈ 3.7）
       >=3.0 good      （78-81 ≈ 3.0）
       >=2.5 normal    （72-74 ≈ 2.3 附近）
       < 2.5  risk     （触发 HIGH 风险项 GPA_BELOW_THRESHOLD）
2. 毕业风险：
       MANDATORY_CREDITS    未完成必修学分：shortfall>0 → MEDIUM；
                            shortfall>=15 → HIGH
       CORE_COURSE_MISSING  核心课程缺失（必修模块课程未通过）→ HIGH
       GPA_DROP             GPA 异常下降：最近学期 GPA 低于先前学期均值
                            超过 0.5 → MEDIUM；超过 1.0 → HIGH

输入：
- student_profile：鸭子类型（.completed_courses / .credits_earned），
  **不依赖 ADE**（intelligence 层可独立测试）；
- knowledge_context：只读知识上下文（必修学分要求 / 核心课程清单 /
  毕业判定回声），由 Kernel 装配（Commit 23 Step 4）。

本模块零副作用：不写任何仓库、不触发任何状态流转、不调外部服务。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from academic_copilot.intelligence.model import (
    AcademicInsight,
    AcademicRiskLevel,
    GpaClass,
)

__all__ = [
    "AcademicAnalyzer",
    "KnowledgeContext",
    "classify_gpa",
    "compute_gpa",
]

# GPA 阈值规则（第一版）：>=3.5 excellent / >=3.0 good / >=2.5 normal / else risk
_GPA_EXCELLENT = 3.5
_GPA_GOOD = 3.0
_GPA_NORMAL = 2.5
# 必修学分缺口阈值：>=15 学分视为 HIGH（约一学期课业量）
_MANDATORY_SHORTFALL_HIGH = 15.0
# GPA 异常下降阈值：>0.5 MEDIUM；>1.0 HIGH
_GPA_DROP_MEDIUM = 0.5
_GPA_DROP_HIGH = 1.0

# 百分制 → 4.0 绩点（标准分段表，确定性）
_GPA_SCALE: tuple[tuple[float, float], ...] = (
    (90.0, 4.0),
    (85.0, 3.7),
    (82.0, 3.3),
    (78.0, 3.0),
    (75.0, 2.7),
    (72.0, 2.3),
    (68.0, 2.0),
    (64.0, 1.5),
    (60.0, 1.0),
    (0.0, 0.0),
)


@dataclass(frozen=True)
class KnowledgeContext:
    """只读知识上下文（analyzer 的第二输入；Kernel 只读装配，Commit 23 Step 4）。

    Attributes:
        major / version: 专业 / 方案版本（上下文回声）。
        total_required_credits: 毕业要求总学分（ADE AcademicProgress 回声）。
        mandatory_required_credits: 必修模块要求学分（语义层 MANDATORY 汇总）。
        mandatory_completed_credits: 必修模块已完成学分（语义完成度汇总）。
        core_courses: 核心课程清单（规范化名；语义层必修模块课程）。
        course_aliases: 别名映射 {alias → canonical}（匹配逃逸口，可空）。
        graduation_status: ADE 毕业判定回声（PASS / FAIL / UNKNOWN——
            本层**不独立判定毕业**，只回声）。
    """

    major: str = ""
    version: str = ""
    total_required_credits: float = 0.0
    mandatory_required_credits: float = 0.0
    mandatory_completed_credits: float = 0.0
    core_courses: tuple = field(default_factory=tuple)
    course_aliases: dict = field(default_factory=dict)
    graduation_status: str = "UNKNOWN"

    def __post_init__(self):
        object.__setattr__(self, "core_courses", tuple(self.core_courses))
        object.__setattr__(self, "course_aliases", dict(self.course_aliases or {}))

    def to_dict(self) -> dict:
        return {
            "major": self.major,
            "version": self.version,
            "total_required_credits": self.total_required_credits,
            "mandatory_required_credits": self.mandatory_required_credits,
            "mandatory_completed_credits": self.mandatory_completed_credits,
            "core_courses": list(self.core_courses),
            "course_aliases": dict(sorted(self.course_aliases.items())),
            "graduation_status": self.graduation_status,
        }


# ── GPA（确定性，4.0 标尺）──────────────────────────────


def _normalize(name: Any) -> str:
    """课程名规范化（与 ADE normalizer 语义一致，纯 stdlib、确定性）。

    - 全角 → 半角（0xFF01-0xFF5E → 0x21-0x7E）；
    - 全角空格（U+3000）→ ASCII 空格；
    - CJK 罗马数字（Ⅰ-Ⅷ）→ ASCII（I-VIII）；
    - 空白折叠。
    幂等：对已规范化的名字再次应用不变。Kernel 装配 KnowledgeContext 时
    已用 ADE normalizer 规范化 core_courses；本函数让 profile 侧课程名
    与之对齐（intelligence 层不依赖 ADE）。
    """
    if name is None:
        return ""
    chars = []
    for ch in str(name):
        code = ord(ch)
        if ch == "\u3000":
            chars.append(" ")
        elif 0xFF01 <= code <= 0xFF5E:
            chars.append(chr(code - 0xFEE0))
        else:
            chars.append(ch)
    text = "".join(chars)
    for cjk, ascii_form in _ROMAN_TO_ASCII.items():
        text = text.replace(cjk, ascii_form)
    return " ".join(text.split())


_ROMAN_TO_ASCII = {
    "\u2160": "I",
    "\u2161": "II",
    "\u2162": "III",
    "\u2163": "IV",
    "\u2164": "V",
    "\u2165": "VI",
    "\u2166": "VII",
    "\u2167": "VIII",
}


def _score_to_gpa(score: float) -> float:
    """百分制 → 4.0 绩点（分段表；<60 → 0.0）。"""
    for threshold, gpa in _GPA_SCALE:
        if score >= threshold:
            return gpa
    return 0.0


def compute_gpa(profile: Any) -> float | None:
    """学分加权 GPA（4.0 标尺）。

    - 只统计有数值成绩（grade 非 None）的课程；无成绩课程不参与；
    - 不及格课程（<60）绩点 0.0，**参与**加权（如实反映学业表现）；
    - 无数值成绩 → None（不伪造数字）；
    - 结果 round(…, 4)，保证哈希可复现。
    """
    weighted = 0.0
    total_credits = 0.0
    for course in getattr(profile, "completed_courses", ()) or ():
        grade = getattr(course, "grade", None)
        if grade is None:
            continue
        credits = float(getattr(course, "credits", 0.0) or 0.0)
        weighted += credits * _score_to_gpa(float(grade))
        total_credits += credits
    if total_credits <= 0:
        return None
    return round(weighted / total_credits, 4)


def classify_gpa(gpa: float | None) -> str:
    """GPA 四档分类（第一版规则；None → unknown）。"""
    if gpa is None:
        return "unknown"
    if gpa >= _GPA_EXCELLENT:
        return GpaClass.EXCELLENT.value
    if gpa >= _GPA_GOOD:
        return GpaClass.GOOD.value
    if gpa >= _GPA_NORMAL:
        return GpaClass.NORMAL.value
    return GpaClass.RISK.value


def _semester_gpa(courses: list) -> float | None:
    """单个学期的学分加权 GPA（无数值成绩 → None）。"""
    weighted = 0.0
    total = 0.0
    for course in courses:
        grade = getattr(course, "grade", None)
        if grade is None:
            continue
        credits = float(getattr(course, "credits", 0.0) or 0.0)
        weighted += credits * _score_to_gpa(float(grade))
        total += credits
    if total <= 0:
        return None
    return weighted / total


def _gpa_drop(profile: Any) -> tuple[bool, dict]:
    """GPA 异常下降检测（>=2 个有数值成绩的学期）。

    最近学期 GPA vs 先前学期学分加权均值；drop = prev_avg - last。
    返回 (是否异常下降, detail{last_semester, last_gpa, previous_average, drop})。
    不足两个学期 / 无学期信息 → (False, {})。
    """
    by_semester: dict[str, list] = {}
    for course in getattr(profile, "completed_courses", ()) or ():
        semester = str(getattr(course, "semester", "") or "").strip()
        if not semester or getattr(course, "grade", None) is None:
            continue
        by_semester.setdefault(semester, []).append(course)
    if len(by_semester) < 2:
        return False, {}
    ordered = sorted(by_semester)
    last = ordered[-1]
    last_gpa = _semester_gpa(by_semester[last])
    if last_gpa is None:
        return False, {}
    prior_courses = [c for s in ordered[:-1] for c in by_semester[s]]
    prior_avg = _semester_gpa(prior_courses)
    if prior_avg is None:
        return False, {}
    drop = round(prior_avg - last_gpa, 4)
    return drop > _GPA_DROP_MEDIUM, {
        "last_semester": last,
        "last_gpa": round(last_gpa, 4),
        "previous_average": round(prior_avg, 4),
        "drop": drop,
    }


class AcademicAnalyzer:
    """学业智能分析器（确定性规则引擎，零副作用）。"""

    def analyze(
        self,
        profile: Any,
        context: KnowledgeContext,
    ) -> AcademicInsight:
        """分析学生学业状态 → AcademicInsight（只读，无 LLM、无写操作）。"""
        gpa = compute_gpa(profile)
        gpa_class = classify_gpa(gpa)
        earned = round(float(getattr(profile, "credits_earned", 0.0) or 0.0), 4)
        required_total = round(float(context.total_required_credits or 0.0), 4)
        shortfall = round(
            max(0.0, float(context.mandatory_required_credits or 0.0)
                - float(context.mandatory_completed_credits or 0.0)),
            4,
        )
        missing_core = self._missing_core(profile, context)

        risks = self._build_risks(
            gpa,
            shortfall,
            missing_core,
            profile,
            round(float(context.mandatory_required_credits or 0.0), 4),
            round(float(context.mandatory_completed_credits or 0.0), 4),
        )
        recommendations = self._build_recommendations(
            gpa, shortfall, missing_core, risks
        )
        risk_level = self._overall_risk(risks)

        credit_progress = {
            "completed_credits": earned,
            "required_credits": required_total,
            "completion_rate": (
                round(earned / required_total, 4) if required_total > 0 else None
            ),
        }
        graduation_status = {
            "status": str(context.graduation_status or "UNKNOWN"),
            "missing_required_credits": round(
                max(0.0, required_total - earned), 4
            ),
            "missing_mandatory_credits": shortfall,
            "missing_core_courses": list(missing_core),
        }

        return AcademicInsight(
            student_hash=str(getattr(profile, "student_id_hash", "") or ""),
            gpa=gpa,
            gpa_class=gpa_class,
            credit_progress=credit_progress,
            graduation_status=graduation_status,
            risks=tuple(risks),
            recommendations=tuple(recommendations),
            risk_level=risk_level,
        )

    # ── 内部规则（确定性）────────────────────────────────

    def _missing_core(self, profile: Any, context: KnowledgeContext) -> list[str]:
        """核心课程缺失：必修模块课程中未通过者（规范化名比对 + 别名映射）。"""
        missing = []
        for core in context.core_courses:
            core_name = _normalize(core)
            if not self._passed(profile, core_name, context.course_aliases):
                missing.append(core_name)
        return missing

    @staticmethod
    def _passed(profile: Any, core: str, aliases: dict) -> bool:
        """学生是否已通过某门核心课程（精确名或别名命中）。"""
        for course in getattr(profile, "completed_courses", ()) or ():
            if not getattr(course, "is_passed", True):
                continue
            raw = _normalize(getattr(course, "course_name", ""))
            if raw == core or str(aliases.get(raw, "")) == core:
                return True
        return False

    def _build_risks(
        self,
        gpa: float | None,
        shortfall: float,
        missing_core: list[str],
        profile: Any,
        mandatory_required: float = 0.0,
        mandatory_completed: float = 0.0,
    ) -> list[dict]:
        """风险项（v1 规则；按 type 升序，确定性输出）。"""
        risks: list[dict] = []
        if shortfall > 0:
            level = (
                AcademicRiskLevel.HIGH
                if shortfall >= _MANDATORY_SHORTFALL_HIGH
                else AcademicRiskLevel.MEDIUM
            )
            risks.append(
                {
                    "level": level.value,
                    "type": "MANDATORY_CREDITS",
                    "detail": {
                        "shortfall": shortfall,
                        "required": mandatory_required,
                        "completed": mandatory_completed,
                    },
                }
            )
        if missing_core:
            risks.append(
                {
                    "level": AcademicRiskLevel.HIGH.value,
                    "type": "CORE_COURSE_MISSING",
                    "detail": {"missing_courses": list(missing_core)},
                }
            )
        if gpa is not None and gpa < _GPA_NORMAL:
            risks.append(
                {
                    "level": AcademicRiskLevel.HIGH.value,
                    "type": "GPA_BELOW_THRESHOLD",
                    "detail": {"gpa": gpa, "threshold": _GPA_NORMAL},
                }
            )
        dropped, drop_detail = _gpa_drop(profile)
        if dropped:
            level = (
                AcademicRiskLevel.HIGH
                if drop_detail["drop"] > _GPA_DROP_HIGH
                else AcademicRiskLevel.MEDIUM
            )
            risks.append(
                {
                    "level": level.value,
                    "type": "GPA_DROP",
                    "detail": drop_detail,
                }
            )
        return sorted(risks, key=lambda r: str(r["type"]))

    def _build_recommendations(
        self,
        gpa: float | None,
        shortfall: float,
        missing_core: list[str],
        risks: list[dict],
    ) -> list[dict]:
        """建议（由风险触发；无任何风险 → KEEP_PACE，确定性）。"""
        recommendations: list[dict] = []
        if gpa is not None and gpa < _GPA_GOOD:
            recommendations.append(
                {
                    "type": "IMPROVE_GPA",
                    "text": f"当前 GPA {gpa:.2f}（{classify_gpa(gpa)}），"
                    f"建议提升成绩至 {_GPA_GOOD} 以上",
                }
            )
        if shortfall > 0:
            recommendations.append(
                {
                    "type": "COMPLETE_MANDATORY",
                    "text": f"尚缺必修学分 {shortfall:.1f}，建议按方案补修",
                }
            )
        if missing_core:
            recommendations.append(
                {
                    "type": "COMPLETE_CORE",
                    "text": "未通过核心课程: " + "、".join(missing_core),
                }
            )
        if any(r["type"] == "GPA_DROP" for r in risks):
            detail = next(r["detail"] for r in risks if r["type"] == "GPA_DROP")
            recommendations.append(
                {
                    "type": "WATCH_TREND",
                    "text": f"{detail['last_semester']} 学期 GPA "
                    f"({detail['last_gpa']:.2f}) 较先前均值"
                    f"({detail['previous_average']:.2f}) 下降 "
                    f"{detail['drop']:.2f}，建议关注学业下滑趋势",
                }
            )
        if not recommendations:
            recommendations.append(
                {
                    "type": "KEEP_PACE",
                    "text": "当前学业状态良好，建议保持学习节奏",
                }
            )
        return recommendations

    @staticmethod
    def _overall_risk(risks: list[dict]) -> AcademicRiskLevel:
        """整体风险 = risks 中最高级别；无风险 → LOW。"""
        if any(r["level"] == AcademicRiskLevel.HIGH.value for r in risks):
            return AcademicRiskLevel.HIGH
        if any(r["level"] == AcademicRiskLevel.MEDIUM.value for r in risks):
            return AcademicRiskLevel.MEDIUM
        return AcademicRiskLevel.LOW

    # ── 供 detail 回显的上下文数字（避免调用方重复传入）──

    def _mandatory_required(self, profile: Any) -> float:  # pragma: no cover
        # 占位：detail 的 required/completed 由 analyze 内联计算覆盖
        return 0.0

    def _mandatory_completed(self, profile: Any) -> float:  # pragma: no cover
        return 0.0

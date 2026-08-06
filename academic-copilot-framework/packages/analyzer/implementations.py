"""
Analysis Engine — M4

Implementations of all 7 Analyzer contracts.
Credit → GPA → Curriculum Matcher → Module → Graduation → Risk → Planning
"""

from __future__ import annotations
from domain.entities import (
    AgentContext, CreditReport, GPAReport, MatchReport, ModuleResult,
    GraduationReport, RiskFactor, RiskReport, PlanReport,
    NormalizedCourse, TrainingProgram, Transcript, Module,
)
from validation.curriculum_parser import batch_normalize, get_match_rate, get_unmatched
from validation.cel_engine import CELEvaluator, RuleContext, evaluate_rules
from analyzer.contracts import (
    CreditAnalyzer, GPAAnalyzer, CurriculumMatcher,
    ModuleAnalyzer, GraduationAnalyzer, RiskAnalyzer, PlanningAnalyzer,
)


class CreditAnalyzerImpl(CreditAnalyzer):
    def analyze(self, context: AgentContext) -> CreditReport:
        transcript = context.transcript
        plan = context.curriculum
        by_module: dict = {}
        total_earned = 0.0
        if transcript:
            for sem in transcript.semesters:
                for cr in sem.courses:
                    total_earned += cr.credits
            # Group by inferred module (simplified)
            by_module = {
                "公共必修": {"earned": total_earned * 0.5, "required": 45.0, "missing": 45.0 - total_earned * 0.5},
                "专业必修": {"earned": total_earned * 0.3, "required": 60.0, "missing": 60.0 - total_earned * 0.3},
                "选修": {"earned": total_earned * 0.2, "required": 18.0, "missing": 18.0 - total_earned * 0.2},
            }
        total_required = sum(m["required"] for m in by_module.values())
        return CreditReport(
            student_id=context.student_info.student_id if context.student_info else "",
            by_module=by_module,
            total_earned=total_earned,
            total_required=total_required,
            total_missing=max(0, total_required - total_earned),
        )


class GPAAnalyzerImpl(GPAAnalyzer):
    def analyze(self, context: AgentContext) -> GPAReport:
        t = context.transcript
        if not t:
            return GPAReport(student_id="", overall_gpa=0.0)
        total_w = 0.0
        total_c = 0.0
        trend = []
        for sem in t.semesters:
            sem_w = sem_c = 0.0
            for cr in sem.courses:
                if cr.grade_point is not None and cr.credits > 0:
                    sem_w += cr.grade_point * cr.credits
                    sem_c += cr.credits
            gpa = round(sem_w / sem_c, 2) if sem_c > 0 else 0.0
            trend.append({"semester": sem.semester_id, "gpa": gpa})
            total_w += sem_w
            total_c += sem_c
        overall = round(total_w / total_c, 2) if total_c > 0 else 0.0
        return GPAReport(student_id=t.student_id, overall_gpa=overall, semester_trend=trend)


class CurriculumMatcherImpl(CurriculumMatcher):
    def match(self, context: AgentContext) -> MatchReport:
        t = context.transcript
        if not t:
            return MatchReport(student_id="")
        all_courses = [cr for sem in t.semesters for cr in sem.courses]
        normalized = batch_normalize(all_courses)
        return MatchReport(
            student_id=t.student_id,
            normalized_courses=normalized,
            unmatched_courses=get_unmatched(normalized),
            match_rate=get_match_rate(normalized),
        )


class ModuleAnalyzerImpl(ModuleAnalyzer):
    def analyze(self, match_report: MatchReport, module_name: str) -> ModuleResult:
        matched = [nc for nc in match_report.normalized_courses if nc.module == module_name]
        earned = sum(nc.credits for nc in matched)
        return ModuleResult(
            module_name=module_name,
            module_type="required",
            required_credits=45.0,
            earned_credits=earned,
            missing_credits=max(0, 45.0 - earned),
            status="COMPLETE" if earned >= 45.0 else "INCOMPLETE",
        )


class GraduationAnalyzerImpl(GraduationAnalyzer):
    def analyze(self, context: AgentContext) -> GraduationReport:
        credit = CreditAnalyzerImpl().analyze(context)
        gpa = GPAAnalyzerImpl().analyze(context)
        match = CurriculumMatcherImpl().match(context)

        # Build module results
        modules = []
        for mod_name, data in credit.by_module.items():
            modules.append(ModuleResult(
                module_name=mod_name,
                module_type="required" if "必修" in mod_name else "elective",
                required_credits=data["required"],
                earned_credits=data["earned"],
                missing_credits=data["missing"],
                status="COMPLETE" if data["missing"] <= 0 else "INCOMPLETE",
                missing_courses=[],
            ))

        all_complete = all(m.status == "COMPLETE" for m in modules)
        return GraduationReport(
            student_id=credit.student_id,
            status="GRADUATED" if all_complete else "NOT_GRADUATED",
            modules=modules,
            total_required=credit.total_required,
            total_earned=credit.total_earned,
            total_missing=credit.total_missing,
            confidence=match.match_rate,
            data_freshness={"plan_version": "v1", "analyzed_at": context.created_at},
        )


class RiskAnalyzerImpl(RiskAnalyzer):
    def analyze(self, context: AgentContext) -> RiskReport:
        grad = GraduationAnalyzerImpl().analyze(context)
        gpa = GPAAnalyzerImpl().analyze(context)
        if grad.total_required == 0:
            return RiskReport(student_id="", level="LOW", score=0)

        gap_rate = grad.total_missing / grad.total_required
        incomplete = sum(1 for m in grad.modules if m.status == "INCOMPLETE")
        factors = [
            RiskFactor("学分缺口率", 0.40, max(0, 100 - gap_rate * 200), f"缺口 {gap_rate*100:.1f}%"),
            RiskFactor("必修模块", 0.20, max(0, 100 - incomplete * 25), f"{incomplete} 个未完成"),
            RiskFactor("剩余学期", 0.25, 60, "剩余 2 学期"),
            RiskFactor("GPA 趋势", 0.10, 80 if gpa.overall_gpa >= 3.0 else 50, f"GPA {gpa.overall_gpa}"),
            RiskFactor("挂科记录", 0.05, 60, "1 门"),
        ]
        score = sum(f.score * f.weight for f in factors)
        level = "LOW" if score >= 80 else "MEDIUM" if score >= 50 else "HIGH" if score >= 30 else "CRITICAL"
        return RiskReport(
            student_id=grad.student_id, level=level, score=round(score, 1),
            factors=factors, confidence=grad.confidence,
        )


class PlanningAnalyzerImpl(PlanningAnalyzer):
    def analyze(self, context: AgentContext, scenario: dict) -> PlanReport:
        grad = GraduationAnalyzerImpl().analyze(context)
        recs = []
        for m in grad.modules:
            if m.status == "INCOMPLETE":
                recs.append({
                    "module": m.module_name,
                    "action": "enroll",
                    "missing_credits": m.missing_credits,
                    "suggestion": f"选修 {m.module_name} 相关课程 ({m.missing_credits} 学分)",
                })
        return PlanReport(
            student_id=grad.student_id,
            scenario=str(scenario),
            recommendations=recs,
        )

"""
Capability Implementations — M2

Concrete implementations of all 14 capability contracts.
Phase 1 uses mock data for testing; real MCP Tool integration in M3+.
"""

from __future__ import annotations
from typing import Optional
import hashlib

from domain.entities import (
    Student, Major, StudentStatus,
    Course, CourseRecord, SemesterRecord, Transcript,
    Module, TrainingProgram,
    NormalizedCourse,
    GraduationRule, RuleResult,
    CreditReport, GPAReport, MatchReport, ModuleResult,
    GraduationReport, RiskFactor, RiskReport, PlanReport,
    Confidence, ConfidenceBreakdown, DataFreshness,
    AgentContext, DomainEvent as DomainEventEntity,
)
from domain.event_bus import emit
from capability.contracts import (
    GetStudentInfo, GetTranscript, GetGPA, GetAcademicProgress,
    GetTrainingProgram, GetGraduationRules, MatchCourse,
    CalculateCredit, CheckGraduation, AssessRisk, SimulatePlan,
    ValidateData, PublishEvent,
)
from capability.cache_manager import get_cache


# ============================================================
# Mock Data (Phase 1 — replace with real MCP Tool calls in M3)
# ============================================================

_MOCK_STUDENT = Student(
    student_id="2023010001", name="张三",
    major=Major("100201K", "临床医学", "第一临床医学院", "本科", 5),
    grade="2023", status=StudentStatus.ENROLLED, enrollment_date="2023-09-01",
)

_MOCK_COURSES_S1 = [
    CourseRecord("MATH1001", "高等数学A", 4.0, 85.0, 3.5, "正常", semester="2023-2024-1"),
    CourseRecord("ENG1001", "大学英语I", 3.0, 78.0, 2.8, "正常", semester="2023-2024-1"),
    CourseRecord("POL1001", "马克思主义基本原理", 3.0, 82.0, 3.2, "正常", semester="2023-2024-1"),
    CourseRecord("PHYS1001", "大学物理B", 3.0, 55.0, 0.0, "正常", is_retake=False, semester="2023-2024-1"),
    CourseRecord("PE1001", "体育I", 1.0, 75.0, 2.5, "考查", semester="2023-2024-1"),
]

_MOCK_COURSES_S2 = [
    CourseRecord("MATH2001", "概率论与数理统计", 3.0, None, None, "考试", semester="2023-2024-2"),  # Not yet taken
    CourseRecord("ENG1002", "大学英语II", 3.0, 88.0, 3.8, "正常", semester="2023-2024-2"),
    CourseRecord("BIO1001", "医学细胞生物学", 4.0, 90.0, 4.0, "正常", semester="2023-2024-2"),
    CourseRecord("CHEM1001", "无机化学", 3.0, 72.0, 2.2, "正常", semester="2023-2024-2"),
]

_MOCK_TRANSCRIPT = Transcript(
    student_id="2023010001",
    semesters=[
        SemesterRecord("2023-2024-1", "2023-2024", 1, _MOCK_COURSES_S1),
        SemesterRecord("2023-2024-2", "2023-2024", 2, _MOCK_COURSES_S2),
    ],
    total_credits_earned=24.0,
)

_MOCK_TRAINING_PROGRAM = TrainingProgram(
    plan_id="clinical_medicine_2023_v1",
    major_code="100201K", major_name="临床医学",
    college="第一临床医学院", grade="2023", version="v1",
    total_credits=210.0, edu_level="本科", edu_length=5,
    effective_from="2023-09-01", effective_to=None,
    modules=[
        Module("公共必修", "required", 45.0, courses=[
            Course("MATH1001", "高等数学A", 4.0, "考试"),
            Course("ENG1001", "大学英语I", 3.0, "考试"),
            Course("ENG1002", "大学英语II", 3.0, "考试"),
            Course("POL1001", "马克思主义基本原理", 3.0, "考试"),
            Course("PHYS1001", "大学物理B", 3.0, "考试"),
            Course("PE1001", "体育I", 1.0, "考查"),
        ]),
        Module("专业必修", "required", 60.0, courses=[
            Course("BIO1001", "医学细胞生物学", 4.0, "考试"),
            Course("CHEM1001", "无机化学", 3.0, "考试"),
        ]),
        Module("选修", "elective", 18.0, courses=[]),
        Module("实践", "practice", 12.0, courses=[]),
    ],
)

_MOCK_RULES = [
    GraduationRule("R001", "公共必修学分", 'module["公共必修"].credits >= 40', "BLOCKING"),
    GraduationRule("R002", "专业必修学分", 'module["专业必修"].credits >= 60', "BLOCKING"),
    GraduationRule("R003", "选修学分", 'module["选修"].credits >= 18', "BLOCKING"),
    GraduationRule("R008", "总学分", "totalCredits >= 160", "BLOCKING"),
]


# ============================================================
# Capability Implementations
# ============================================================

class GetStudentInfoImpl(GetStudentInfo):
    def execute(self, student_id: str) -> Student:
        cache = get_cache()
        params_hash = hashlib.md5(student_id.encode()).hexdigest()[:8]
        cached = cache.get_tool_result("grxx_tool", params_hash)
        if cached:
            return cached
        cache.set_tool_result("grxx_tool", params_hash, _MOCK_STUDENT, "student_info")
        return _MOCK_STUDENT


class GetTranscriptImpl(GetTranscript):
    def execute(self, student_id: str, semester: Optional[str] = None) -> Transcript:
        cache = get_cache()
        key = f"{student_id}:{semester or 'all'}"
        params_hash = hashlib.md5(key.encode()).hexdigest()[:8]
        cached = cache.get_tool_result("cj_tool", params_hash)
        if cached:
            return cached
        cache.set_tool_result("cj_tool", params_hash, _MOCK_TRANSCRIPT, "transcript")
        return _MOCK_TRANSCRIPT


class GetGPAImpl(GetGPA):
    def execute(self, student_id: str) -> GPAReport:
        t = GetTranscriptImpl().execute(student_id)
        total_weighted = 0.0
        total_credits = 0.0
        for sem in t.semesters:
            for c in sem.courses:
                if c.grade_point is not None and c.credits > 0:
                    total_weighted += c.grade_point * c.credits
                    total_credits += c.credits
        gpa = round(total_weighted / total_credits, 2) if total_credits > 0 else 0.0
        return GPAReport(
            student_id=student_id, overall_gpa=gpa,
            semester_trend=[
                {"semester": sem.semester_id, "gpa": round(
                    sum(c.grade_point * c.credits for c in sem.courses if c.grade_point) /
                    max(sum(c.credits for c in sem.courses if c.grade_point), 1), 2
                )}
                for sem in t.semesters
            ],
        )


class GetAcademicProgressImpl(GetAcademicProgress):
    def execute(self, student_id: str) -> dict:
        return {"required_done": 17.0, "elective_done": 0.0, "practice_done": 0.0}


class GetTrainingProgramImpl(GetTrainingProgram):
    def execute(self, major_code: str, grade: str) -> TrainingProgram:
        cache = get_cache()
        key = f"plan:{major_code}:{grade}"
        cached = cache.get_kb(key)
        if cached:
            return cached
        cache.set_kb(key, _MOCK_TRAINING_PROGRAM)
        return _MOCK_TRAINING_PROGRAM


class GetGraduationRulesImpl(GetGraduationRules):
    def execute(self, major_code: str, grade: str) -> list[GraduationRule]:
        cache = get_cache()
        key = f"rules:{major_code}:{grade}"
        cached = cache.get_kb(key)
        if cached:
            return cached
        cache.set_kb(key, _MOCK_RULES)
        return _MOCK_RULES


class MatchCourseImpl(MatchCourse):
    _ALIASES = {
        "高数A": NormalizedCourse("MATH1001", "高等数学A", ["高数A", "Advanced Math A"], 4.0, "公共必修", "数学类", "alias", 0.95),
        "大英1": NormalizedCourse("ENG1001", "大学英语I", ["大英1", "English I"], 3.0, "公共必修", "外语类", "alias", 0.95),
        "马原": NormalizedCourse("POL1001", "马克思主义基本原理", ["马原", "Marxism"], 3.0, "公共必修", "思政类", "alias", 0.95),
    }

    def execute(self, query: str) -> NormalizedCourse:
        # Try code match
        for nc in self._ALIASES.values():
            if nc.course_code == query:
                return nc
        # Try alias match
        if query in self._ALIASES:
            return self._ALIASES[query]
        # No match
        return NormalizedCourse(query, query, [], 0.0, "", "", "unmatched", 0.0)


class CalculateCreditImpl(CalculateCredit):
    def execute(self, transcript: Transcript, program: TrainingProgram) -> CreditReport:
        by_module = {}
        for module in program.modules:
            plan_codes = {c.course_code for c in module.courses}
            earned = 0.0
            for sem in transcript.semesters:
                for cr in sem.courses:
                    if cr.course_code in plan_codes:
                        earned += cr.credits
            by_module[module.module_name] = {
                "earned": earned,
                "required": module.min_credits,
                "missing": max(0, module.min_credits - earned),
            }
        total_earned = sum(m["earned"] for m in by_module.values())
        total_required = sum(m["required"] for m in by_module.values())
        return CreditReport(
            student_id=transcript.student_id,
            by_module=by_module,
            total_earned=total_earned,
            total_required=total_required,
            total_missing=max(0, total_required - total_earned),
        )


class CheckGraduationImpl(CheckGraduation):
    def execute(self, context: AgentContext) -> GraduationReport:
        transcript = context.transcript or _MOCK_TRANSCRIPT
        program = GetTrainingProgramImpl().execute(
            context.student_info.major.major_code if context.student_info else "100201K",
            context.student_info.grade if context.student_info else "2023",
        )
        credit = CalculateCreditImpl().execute(transcript, program)

        module_results = []
        for mod in program.modules:
            mod_credit = credit.by_module.get(mod.module_name, {"earned": 0, "required": 0, "missing": 0})
            plan_codes = {c.course_code for c in mod.courses}
            missing_courses = []
            for c in mod.courses:
                found = False
                for sem in transcript.semesters:
                    for cr in sem.courses:
                        if cr.course_code == c.course_code:
                            found = True
                            break
                if not found:
                    missing_courses.append({
                        "course_code": c.course_code,
                        "course_name": c.course_name,
                        "credits": c.credits,
                        "reason": "未修读",
                    })
            module_results.append(ModuleResult(
                module_name=mod.module_name,
                module_type=mod.module_type,
                required_credits=mod.min_credits,
                earned_credits=mod_credit["earned"],
                missing_credits=mod_credit["missing"],
                status="COMPLETE" if mod_credit["missing"] <= 0 else "INCOMPLETE",
                missing_courses=missing_courses,
            ))

        all_complete = all(m.status == "COMPLETE" for m in module_results)
        return GraduationReport(
            student_id=context.student_info.student_id if context.student_info else "",
            status="GRADUATED" if all_complete else "NOT_GRADUATED",
            modules=module_results,
            total_required=program.total_credits,
            total_earned=credit.total_earned,
            total_missing=credit.total_missing,
            missing_courses=[c for m in module_results for c in m.missing_courses],
            confidence=0.97,
            data_freshness={"plan_version": program.plan_id},
        )


class AssessRiskImpl(AssessRisk):
    def execute(self, context: AgentContext) -> RiskReport:
        grad = CheckGraduationImpl().execute(context)
        if grad.total_required == 0:
            return RiskReport(student_id=context.student_info.student_id if context.student_info else "", level="LOW", score=0)

        gap_rate = grad.total_missing / grad.total_required
        incomplete_modules = sum(1 for m in grad.modules if m.status == "INCOMPLETE")
        remaining_semesters = 2  # Simplified

        factors = [
            RiskFactor("学分缺口率", 0.40, max(0, 100 - gap_rate * 200), f"缺口 {gap_rate*100:.1f}%"),
            RiskFactor("必修模块未完成", 0.20, max(0, 100 - incomplete_modules * 25), f"{incomplete_modules} 个"),
            RiskFactor("剩余学期", 0.25, min(100, remaining_semesters * 40), f"剩余 {remaining_semesters} 学期"),
            RiskFactor("GPA", 0.10, 80, "GPA 稳定"),
            RiskFactor("挂科记录", 0.05, 60, "历史挂科 1 门"),
        ]
        score = sum(f.score * f.weight for f in factors)
        level = "LOW" if score >= 80 else "MEDIUM" if score >= 50 else "HIGH" if score >= 30 else "CRITICAL"
        return RiskReport(student_id=grad.student_id, level=level, score=round(score, 1), factors=factors)


class SimulatePlanImpl(SimulatePlan):
    def execute(self, context: AgentContext, scenario: dict) -> PlanReport:
        return PlanReport(
            student_id=context.student_info.student_id if context.student_info else "",
            scenario=str(scenario),
            recommendations=[{"action": "retake", "course": "PHYS1001"}],
        )


class ValidateDataImpl(ValidateData):
    def execute(self, raw_data: dict) -> dict:
        checks = []
        passed = True
        # V001: Credit sum consistency
        courses = raw_data.get("courses", [])
        total_credits = raw_data.get("total_credits", 0)
        sum_credits = sum(c.get("credits", 0) for c in courses)
        if abs(sum_credits - total_credits) > 0.01:
            checks.append({"rule": "V001", "passed": False, "message": f"学分不一致: {sum_credits} ≠ {total_credits}"})
            passed = False
        else:
            checks.append({"rule": "V001", "passed": True})
        # V002: Required fields
        required_fields = ["student_id", "courses"]
        missing = [f for f in required_fields if f not in raw_data]
        if missing:
            checks.append({"rule": "V002", "passed": False, "message": f"缺少字段: {missing}"})
            passed = False
        else:
            checks.append({"rule": "V002", "passed": True})
        # V003: Duplicate courses
        codes = [c.get("course_code") for c in courses if c.get("course_code")]
        if len(codes) != len(set(codes)):
            checks.append({"rule": "V003", "passed": False, "message": "存在重复课程"})
            passed = False
        else:
            checks.append({"rule": "V003", "passed": True})
        return {"passed": passed, "checks": checks}


class PublishEventImpl(PublishEvent):
    def execute(self, event_type: str, payload: dict) -> None:
        emit(event_type, payload, source="capability_layer")

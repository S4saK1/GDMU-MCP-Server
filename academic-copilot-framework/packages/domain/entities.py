"""
Domain Entities — ACF Core Contract (M0 Frozen)

All entities defined here are architecture-frozen.
Field additions require a new RFC. Field changes are forbidden.
"""

from dataclasses import dataclass, field
from typing import Optional, List
from enum import Enum


# ============================================================
# §1 Student & Academic Identity
# ============================================================

class StudentStatus(str, Enum):
    ENROLLED = "在读"
    SUSPENDED = "休学"
    GRADUATED = "毕业"
    WITHDRAWN = "退学"


@dataclass(frozen=True)
class Major:
    major_code: str          # "100201K"
    major_name: str          # "临床医学"
    college: str             # "第一临床医学院"
    edu_level: str           # "本科"
    edu_length: int          # 5


@dataclass(frozen=True)
class Student:
    student_id: str          # "2023010001"
    name: str
    major: Major
    grade: str               # "2023"
    status: StudentStatus
    enrollment_date: str     # "2023-09-01"


# ============================================================
# §2 Course & Transcript
# ============================================================

@dataclass(frozen=True)
class Course:
    course_code: str         # "MATH1001" (unique)
    course_name: str         # canonical name: "高等数学A"
    credits: float           # 4.0
    exam_type: str           # "考试" | "考查"


@dataclass(frozen=True)
class CourseAlias:
    alias: str               # "高数A"
    canonical_course_code: str
    confidence: float = 0.95


@dataclass(frozen=True)
class CourseRecord:
    course_code: str
    course_name: str         # raw name from transcript
    credits: float
    score: Optional[float]   # None for pass/fail courses
    grade_point: Optional[float]
    exam_type: str
    is_retake: bool = False
    semester: str = ""       # "2023-2024-1"


@dataclass(frozen=True)
class SemesterRecord:
    semester_id: str         # "2023-2024-1"
    year: str                # "2023-2024"
    term: int                # 1 or 2
    courses: List[CourseRecord] = field(default_factory=list)


@dataclass(frozen=True)
class Transcript:
    student_id: str
    semesters: List[SemesterRecord] = field(default_factory=list)
    total_credits_earned: float = 0.0


# ============================================================
# §3 Training Program
# ============================================================

@dataclass(frozen=True)
class Module:
    module_name: str         # "公共必修"
    module_type: str         # "required" | "elective" | "practice" | "innovation"
    min_credits: float
    max_credits: Optional[float] = None
    courses: List[Course] = field(default_factory=list)


@dataclass(frozen=True)
class TrainingProgram:
    plan_id: str             # "clinical_medicine_2023_v1"
    major_code: str
    major_name: str
    college: str
    grade: str
    version: str
    total_credits: float
    edu_level: str
    edu_length: int
    effective_from: str
    effective_to: Optional[str]  # None = currently active
    modules: List[Module] = field(default_factory=list)


# ============================================================
# §4 Normalized Course (from Curriculum Parser)
# ============================================================

@dataclass(frozen=True)
class NormalizedCourse:
    course_code: str
    canonical_name: str
    aliases: List[str] = field(default_factory=list)
    credits: float = 0.0
    module: str = ""
    sub_module: str = ""
    matched_by: str = ""        # "course_code" | "exact_name" | "alias" | "fuzzy" | "unmatched"
    match_confidence: float = 1.0


# ============================================================
# §5 Graduation Rules (CEL context)
# ============================================================

@dataclass(frozen=True)
class GraduationRule:
    rule_id: str             # "R001"
    name: str                # "公共必修学分要求"
    expression: str          # CEL: module["公共必修"].credits >= 40
    severity: str            # "BLOCKING" | "WARNING"


@dataclass(frozen=True)
class RuleResult:
    rule_id: str
    passed: bool
    actual: str              # string representation of evaluated value
    expected: str
    message: str             # human-readable failure message


# ============================================================
# §6 Analysis Results
# ============================================================

@dataclass(frozen=True)
class CreditReport:
    student_id: str
    by_module: dict          # { "公共必修": { "earned": 42.0, "required": 45.0, "missing": 3.0 } }
    total_earned: float
    total_required: float
    total_missing: float


@dataclass(frozen=True)
class GPAReport:
    student_id: str
    overall_gpa: float
    semester_trend: List[dict] = field(default_factory=list)  # [{ "semester": "...", "gpa": 3.30 }]
    ranking_percentile: Optional[float] = None


@dataclass(frozen=True)
class MatchReport:
    student_id: str
    normalized_courses: List[NormalizedCourse] = field(default_factory=list)
    unmatched_courses: List[CourseRecord] = field(default_factory=list)
    match_rate: float = 0.0


@dataclass(frozen=True)
class ModuleResult:
    module_name: str
    module_type: str
    required_credits: float
    earned_credits: float
    missing_credits: float
    status: str              # "COMPLETE" | "INCOMPLETE"
    missing_courses: List[dict] = field(default_factory=list)


@dataclass(frozen=True)
class GraduationReport:
    student_id: str
    status: str              # "GRADUATED" | "NOT_GRADUATED"
    modules: List[ModuleResult] = field(default_factory=list)
    total_required: float = 0.0
    total_earned: float = 0.0
    total_missing: float = 0.0
    missing_courses: List[dict] = field(default_factory=list)
    confidence: float = 1.0
    data_freshness: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RiskFactor:
    name: str
    weight: float
    score: float
    detail: str


@dataclass(frozen=True)
class RiskReport:
    student_id: str
    level: str               # "LOW" | "MEDIUM" | "HIGH" | "CRITICAL"
    score: float
    factors: List[RiskFactor] = field(default_factory=list)
    confidence: float = 1.0


@dataclass(frozen=True)
class PlanReport:
    student_id: str
    scenario: str
    recommendations: List[dict] = field(default_factory=list)


# ============================================================
# §7 Confidence & Data Freshness
# ============================================================

@dataclass(frozen=True)
class ConfidenceBreakdown:
    factor: str
    score: float
    weight: float


@dataclass(frozen=True)
class Confidence:
    overall: float
    course_match: float
    curriculum: float
    rule: float
    snapshot: float
    breakdown: List[ConfidenceBreakdown] = field(default_factory=list)


@dataclass(frozen=True)
class DataFreshness:
    transcript_as_of: str = ""
    plan_version: str = ""
    rule_version: str = ""
    plan_effective_from: str = ""
    snapshot_generated_at: str = ""


# ============================================================
# §8 Explain & Trace
# ============================================================

@dataclass(frozen=True)
class ExplainStep:
    conclusion: str
    source: dict              # { "rule": "R001", "tool": "cj_tool", "data_time": "..." }
    children: List["ExplainStep"] = field(default_factory=list)


@dataclass(frozen=True)
class ExplainTree:
    root_conclusion: str
    children: List[ExplainStep] = field(default_factory=list)


# ============================================================
# §9 Agent Context (Snapshot)
# ============================================================

@dataclass(frozen=True)
class AgentContext:
    context_id: str
    state: str               # from State Machine
    created_at: str
    ttl_seconds: int = 300

    student_info: Optional[Student] = None
    transcript: Optional[Transcript] = None
    gpa: Optional[GPAReport] = None
    credits: Optional[CreditReport] = None
    curriculum: Optional[MatchReport] = None
    graduation_status: Optional[GraduationReport] = None
    risk: Optional[RiskReport] = None

    validation: dict = field(default_factory=dict)
    confidence: Optional[Confidence] = None
    explain: Optional[ExplainTree] = None
    policy: dict = field(default_factory=dict)
    data_freshness: Optional[DataFreshness] = None
    metadata: dict = field(default_factory=dict)
    trace: dict = field(default_factory=dict)


# ============================================================
# §10 Domain Events
# ============================================================

class DomainEvent:
    event_id: str
    event_type: str
    timestamp: str
    source: str
    payload: dict
    metadata: dict

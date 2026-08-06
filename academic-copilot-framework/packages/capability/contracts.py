"""
Capability Layer — Contract (M0 Frozen)

All capabilities defined as abstract interfaces.
Implementations in M2.
"""

from abc import ABC, abstractmethod
from typing import Optional
from domain.entities import (
    Student, Transcript, GPAReport, TrainingProgram,
    GraduationRule, NormalizedCourse, CreditReport,
    GraduationReport, RiskReport, PlanReport, AgentContext,
)


class GetStudentInfo(ABC):
    """Capability: Fetch student identity info from grxx_tool."""
    @abstractmethod
    def execute(self, student_id: str) -> Student:
        ...


class GetTranscript(ABC):
    """Capability: Fetch full academic transcript from cj_tool."""
    @abstractmethod
    def execute(self, student_id: str, semester: Optional[str] = None) -> Transcript:
        ...


class GetGPA(ABC):
    """Capability: Fetch GPA data from gpa_tool."""
    @abstractmethod
    def execute(self, student_id: str) -> GPAReport:
        ...


class GetAcademicProgress(ABC):
    """Capability: Fetch raw academic progress from xsxyqk_tool."""
    @abstractmethod
    def execute(self, student_id: str) -> dict:
        ...


class GetTrainingProgram(ABC):
    """Capability: Load training plan from KB."""
    @abstractmethod
    def execute(self, major_code: str, grade: str) -> TrainingProgram:
        ...


class GetGraduationRules(ABC):
    """Capability: Load CEL graduation rules."""
    @abstractmethod
    def execute(self, major_code: str, grade: str) -> list[GraduationRule]:
        ...


class MatchCourse(ABC):
    """Capability: Normalize a course name/code via CurriculumParser."""
    @abstractmethod
    def execute(self, query: str) -> NormalizedCourse:
        ...


class CalculateCredit(ABC):
    """Capability: Compute credit breakdown."""
    @abstractmethod
    def execute(self, transcript: Transcript, program: TrainingProgram) -> CreditReport:
        ...


class CheckGraduation(ABC):
    """Capability: Full graduation check."""
    @abstractmethod
    def execute(self, context: AgentContext) -> GraduationReport:
        ...


class AssessRisk(ABC):
    """Capability: Multi-factor risk assessment."""
    @abstractmethod
    def execute(self, context: AgentContext) -> RiskReport:
        ...


class SimulatePlan(ABC):
    """Capability: What-if scenario simulation."""
    @abstractmethod
    def execute(self, context: AgentContext, scenario: dict) -> PlanReport:
        ...


class ValidateData(ABC):
    """Capability: Run Validation Layer checks."""
    @abstractmethod
    def execute(self, raw_data: dict) -> dict:
        ...


class PublishEvent(ABC):
    """Capability: Publish a domain event to Event Bus."""
    @abstractmethod
    def execute(self, event_type: str, payload: dict) -> None:
        ...

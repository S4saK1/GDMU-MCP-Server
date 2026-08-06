"""
Analyzer Contracts — M0 Frozen

All analyzers defined as interfaces. Implementations in M4.
"""

from abc import ABC, abstractmethod
from domain.entities import (
    CreditReport, GPAReport, MatchReport, ModuleResult,
    GraduationReport, RiskReport, PlanReport, AgentContext,
)


class CreditAnalyzer(ABC):
    @abstractmethod
    def analyze(self, context: AgentContext) -> CreditReport:
        """Compute credit breakdown by module/type/semester."""
        ...


class GPAAnalyzer(ABC):
    @abstractmethod
    def analyze(self, context: AgentContext) -> GPAReport:
        """Compute GPA with 2 decimal precision, semester trend."""
        ...


class CurriculumMatcher(ABC):
    @abstractmethod
    def match(self, context: AgentContext) -> MatchReport:
        """Match transcript courses to training plan modules."""
        ...


class ModuleAnalyzer(ABC):
    @abstractmethod
    def analyze(self, match_report: MatchReport, module_name: str) -> ModuleResult:
        """Deep analysis of a single module."""
        ...


class GraduationAnalyzer(ABC):
    @abstractmethod
    def analyze(self, context: AgentContext) -> GraduationReport:
        """Determine graduation eligibility."""
        ...


class RiskAnalyzer(ABC):
    @abstractmethod
    def analyze(self, context: AgentContext) -> RiskReport:
        """Multi-factor risk assessment."""
        ...


class PlanningAnalyzer(ABC):
    @abstractmethod
    def analyze(self, context: AgentContext, scenario: dict) -> PlanReport:
        """What-if scenario and course planning."""
        ...

"""Application Service layer - ADE Stage 5.6 (ADR-0031).

The single business entry point for external systems. Contains no domain
logic: it only orchestrates the Copilot layer, the Simulator, and the
Planner, and never touches repositories or engines directly.
"""

from .academic_service import AcademicCopilotApplication
from .facade import AcademicCopilotFacade
from .session import StudentSession

__all__ = ["AcademicCopilotApplication", "AcademicCopilotFacade", "StudentSession"]

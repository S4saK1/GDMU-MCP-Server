"""What-if Simulation Engine - ADE Stage 5.3 (Epic 5.3 / ADR-0028).

Simulation never mutates the real academic state: it projects a virtual
transcript through the frozen Decision Pipeline and diffs the resulting
AuditSnapshot with ReplayEngine.
"""

from .models import SimulationOperation, SimulationOperationType, SimulationScenario
from .result import SimulationResult
from .scenario import add_course, build_scenario, remove_course, update_course_status
from .simulator import SimulationContext, WhatIfSimulator

__all__ = [
    "SimulationContext",
    "SimulationOperation",
    "SimulationOperationType",
    "SimulationResult",
    "SimulationScenario",
    "WhatIfSimulator",
    "add_course",
    "build_scenario",
    "remove_course",
    "update_course_status",
]

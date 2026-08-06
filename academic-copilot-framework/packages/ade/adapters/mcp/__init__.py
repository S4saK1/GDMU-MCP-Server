"""MCP adapter - ADE Stage 5.6 (ADR-0031).

The MCP layer may ONLY call AcademicCopilotApplication. It must never call
DecisionEngine / AuditEngine / Simulation / Planner directly.
"""

from .schemas import TOOL_SPECS, tool_names
from .tools import MCPToolset

__all__ = ["TOOL_SPECS", "MCPToolset", "tool_names"]

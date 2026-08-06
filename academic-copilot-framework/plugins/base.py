"""Plugin base classes - deterministic extension contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod


class Plugin(ABC):
    """Base class for all ADE plugins."""

    name: str = "plugin"
    version: str = "0.1.0"

    @property
    def plugin_id(self) -> str:
        return f"{self.name}@{self.version}"


class NotificationPlugin(Plugin):
    """Push academic notifications (risk change, graduation, plan ready)."""

    @abstractmethod
    def notify(self, event: dict) -> dict:
        """Handle one event dict; return a delivery receipt."""


class RulePlugin(Plugin):
    """Contribute rule expressions to a rule bundle."""

    @abstractmethod
    def rules(self, program_id: str) -> list:
        """Return [(expression, name, severity), ...] for the program."""


class PlannerPlugin(Plugin):
    """Contribute candidate recovery actions."""

    @abstractmethod
    def candidate_actions(self, context: dict) -> list:
        """Return candidate action dicts for a recovery context."""


class MatcherPlugin(Plugin):
    """Contribute alias / equivalent rules to the ontology."""

    @abstractmethod
    def aliases(self) -> list:
        """Return [{alias, canonical_course, confidence, reason}, ...]."""

    @abstractmethod
    def equivalents(self) -> list:
        """Return [{course_a, course_b, confidence, reason}, ...]."""

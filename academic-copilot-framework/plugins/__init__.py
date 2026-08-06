"""ADE Plugin SDK (RC-8).

Extension points:
  NotificationPlugin - push academic events
  RulePlugin         - contribute compiled rules
  PlannerPlugin      - contribute recovery actions
  MatcherPlugin      - contribute alias/equivalent rules
"""

from .base import (
    MatcherPlugin,
    NotificationPlugin,
    PlannerPlugin,
    RulePlugin,
)
from .registry import PluginRegistry, register

__all__ = [
    "MatcherPlugin",
    "NotificationPlugin",
    "PlannerPlugin",
    "PluginRegistry",
    "RulePlugin",
    "register",
]

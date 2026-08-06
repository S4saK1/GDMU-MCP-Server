"""Example MatcherPlugin: add one alias rule."""

from plugins.base import MatcherPlugin
from plugins.registry import register


@register
class NursingAliasPlugin(MatcherPlugin):
    name = "nursing_alias"
    version = "1.0.0"

    def aliases(self) -> list:
        return [
            {
                "alias": "基础护理",
                "canonical_course": "基础护理学(Ⅰ)",
                "confidence": 0.8,
                "reason": "示例插件别名",
            }
        ]

    def equivalents(self) -> list:
        return []

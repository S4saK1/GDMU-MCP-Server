"""Plugin registry - deterministic registration and discovery."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

from .base import Plugin


@dataclass
class PluginRegistry:
    """In-memory plugin registry (single entry for plugin lookup)."""

    _plugins: dict = field(default_factory=dict)

    def register(self, plugin: Plugin) -> None:
        if not isinstance(plugin, Plugin):
            raise TypeError(f"not a Plugin: {plugin}")
        self._plugins[plugin.plugin_id] = plugin

    def get(self, plugin_id: str) -> Plugin | None:
        return self._plugins.get(plugin_id)

    def by_type(self, plugin_type: type) -> list:
        return [p for p in self._plugins.values()
                if isinstance(p, plugin_type)]

    def load_module(self, module_name: str) -> int:
        """Import a module and register every Plugin instance in it."""
        module = importlib.import_module(module_name)
        count = 0
        for attr in vars(module).values():
            if isinstance(attr, Plugin):
                self.register(attr)
                count += 1
        return count

    def __len__(self) -> int:
        return len(self._plugins)


_GLOBAL = PluginRegistry()


def register(plugin: Plugin) -> Plugin:
    """Register a plugin into the global registry."""
    if isinstance(plugin, type) and issubclass(plugin, Plugin):
        plugin = plugin()
    _GLOBAL.register(plugin)
    return plugin


def registry() -> PluginRegistry:
    return _GLOBAL

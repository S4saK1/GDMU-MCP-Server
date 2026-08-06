"""
Cache Strategy — M2

Three-level cache:
  L1: AgentContext     TTL=5min   同一会话复用
  L2: ToolResponse     TTL varies 按 Tool 差异化
  L3: KB + Rules       TTL=1hour  启动时加载
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Optional
import time
import threading


@dataclass
class CacheEntry:
    key: str
    value: Any
    created_at: float = field(default_factory=time.time)
    ttl_seconds: int = 300


class CacheStore:
    """Thread-safe in-memory cache with TTL."""

    def __init__(self):
        self._store: dict[str, CacheEntry] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            if time.time() - entry.created_at > entry.ttl_seconds:
                del self._store[key]
                return None
            return entry.value

    def set(self, key: str, value: Any, ttl_seconds: int = 300) -> None:
        with self._lock:
            self._store[key] = CacheEntry(key=key, value=value, ttl_seconds=ttl_seconds)

    def invalidate(self, key: str) -> None:
        with self._lock:
            self._store.pop(key, None)

    def invalidate_prefix(self, prefix: str) -> None:
        with self._lock:
            keys = [k for k in self._store if k.startswith(prefix)]
            for k in keys:
                del self._store[k]

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    @property
    def size(self) -> int:
        with self._lock:
            return len(self._store)


# TTL configuration (seconds)
TTL_CONFIG = {
    "agent_context":    300,    # 5 minutes
    "transcript":       86400,  # 24 hours
    "schedule":         21600,  # 6 hours
    "exam":             7200,   # 2 hours
    "student_info":     3600,   # 1 hour
    "training_plan":    3600,   # 1 hour
    "rules":            3600,   # 1 hour
    "aliases":          3600,   # 1 hour
    "gpa":              3600,   # 1 hour
    "academic_progress": 3600,  # 1 hour
    "classrooms":       1800,   # 30 minutes
}


class CacheManager:
    """Multi-level cache manager."""

    def __init__(self):
        self.l1 = CacheStore()  # AgentContext
        self.l2 = CacheStore()  # Tool responses
        self.l3 = CacheStore()  # KB data

    def get_agent_context(self, student_id: str) -> Optional[Any]:
        return self.l1.get(f"snapshot:{student_id}")

    def set_agent_context(self, student_id: str, context: Any) -> None:
        self.l1.set(f"snapshot:{student_id}", context, TTL_CONFIG["agent_context"])

    def get_tool_result(self, tool_name: str, params_hash: str) -> Optional[Any]:
        return self.l2.get(f"tool:{tool_name}:{params_hash}")

    def set_tool_result(self, tool_name: str, params_hash: str, result: Any, ttl_key: str = "transcript") -> None:
        ttl = TTL_CONFIG.get(ttl_key, 3600)
        self.l2.set(f"tool:{tool_name}:{params_hash}", result, ttl)

    def get_kb(self, key: str) -> Optional[Any]:
        return self.l3.get(f"kb:{key}")

    def set_kb(self, key: str, value: Any) -> None:
        self.l3.set(f"kb:{key}", value, TTL_CONFIG["training_plan"])

    def invalidate_student(self, student_id: str) -> None:
        """Invalidate all caches for a student (e.g., after TranscriptUpdated event)."""
        self.l1.invalidate(f"snapshot:{student_id}")
        self.l2.invalidate_prefix(f"tool:")  # blunt but safe

    def clear_all(self) -> None:
        self.l1.clear()
        self.l2.clear()
        self.l3.clear()

    @property
    def stats(self) -> dict:
        return {
            "l1_size": self.l1.size,
            "l2_size": self.l2.size,
            "l3_size": self.l3.size,
        }


# Global singleton
_cache_manager: CacheManager | None = None


def get_cache() -> CacheManager:
    global _cache_manager
    if _cache_manager is None:
        _cache_manager = CacheManager()
    return _cache_manager

"""
Event Bus — M2

Domain event publish/subscribe mechanism.
Phase 1: In-memory asyncio.Queue (single process).
Phase 2 (v4): Redis Pub-Sub for distributed deployment.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Callable, Any
import asyncio
import uuid
from datetime import datetime, timezone


@dataclass
class DomainEvent:
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    event_type: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    source: str = ""
    payload: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)


# Event type registry
EVENT_TYPES = {
    "StudentProfileUpdated":    "学籍信息变更",
    "TranscriptUpdated":        "新成绩录入",
    "CurriculumChanged":        "培养方案版本更新",
    "RuleUpdated":              "毕业规则变更",
    "CookieExpired":            "认证 Session 过期",
    "SnapshotBuilt":            "AgentContext 构建完成",
    "ValidationFailed":         "数据校验不通过",
    "AnalysisFinished":         "毕业分析完成",
    "PolicyBlocked":            "策略拦截",
    "GraduationStatusChanged":  "毕业状态变更",
}

EventHandler = Callable[[DomainEvent], None]


class EventBus:
    """In-memory event bus with topic-based subscription."""

    def __init__(self):
        self._subscribers: dict[str, list[EventHandler]] = {t: [] for t in EVENT_TYPES}
        self._queue: asyncio.Queue[DomainEvent] = asyncio.Queue()
        self._running = False

    def subscribe(self, event_type: str, handler: EventHandler) -> None:
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        self._subscribers[event_type].append(handler)

    def publish(self, event: DomainEvent) -> None:
        """Publish event synchronously (fire handlers immediately)."""
        if event.event_type in self._subscribers:
            for handler in self._subscribers[event.event_type]:
                try:
                    handler(event)
                except Exception:
                    pass  # One handler failure shouldn't break others

    async def publish_async(self, event: DomainEvent) -> None:
        """Publish event asynchronously via queue."""
        await self._queue.put(event)

    async def start(self) -> None:
        """Start async event processing loop."""
        self._running = True
        while self._running:
            try:
                event = await asyncio.wait_for(self._queue.get(), timeout=1.0)
                self.publish(event)
            except asyncio.TimeoutError:
                continue

    def stop(self) -> None:
        self._running = False


# Global singleton event bus
_event_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    global _event_bus
    if _event_bus is None:
        _event_bus = EventBus()
    return _event_bus


# Convenience publish helper
def emit(event_type: str, payload: dict, source: str = "", metadata: dict = None) -> None:
    event = DomainEvent(
        event_type=event_type,
        source=source,
        payload=payload,
        metadata=metadata or {},
    )
    get_event_bus().publish(event)

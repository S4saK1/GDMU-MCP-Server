"""Example NotificationPlugin: log events to stdout."""

from plugins.base import NotificationPlugin
from plugins.registry import register


@register
class LoggerNotification(NotificationPlugin):
    name = "logger_notification"
    version = "1.0.0"

    def notify(self, event: dict) -> dict:
        print(f"[plugin:{self.name}] {event.get('type', 'event')} -> {event}")
        return {"receipt": f"{self.name}:{event.get('type', '')}", "delivered": True}

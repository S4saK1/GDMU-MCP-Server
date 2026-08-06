# 09 - SDK

## 1. Python SDK

The facade is the SDK entry point:

```python
from application.facade import AcademicCopilotFacade
facade = AcademicCopilotFacade(knowledge_repo, matcher_service)
session = facade.create_session(student_profile)
answer = facade.answer_session(session, student_profile, "我能毕业吗？")
```

## 2. Examples

See `examples/` for runnable scenarios (status, risk, plan, what-if,
MCP, REST, SDK, dashboard).

## 3. Plugins

See `plugins/` for the extension SDK (Notification / Rule / Planner /
Matcher plugins).

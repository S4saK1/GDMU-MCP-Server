"""
RC-2 API Reference generator.

Produces:
  docs/api/openapi.json        (OpenAPI 3.0)
  docs/api/README.md           (index)
  docs/api/{student,copilot,planner,simulation,session,notification}.md

Each endpoint doc includes: Request, Response, Example, Errors, Hash, Replay.

Run:  python scripts/generate_api.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_SCRIPT = Path(__file__).resolve()
_PROJECT_ROOT = _SCRIPT.parent.parent
_API_DOCS = _PROJECT_ROOT / "docs" / "api"


ENDPOINTS = {
    "session": {
        "title": "Session",
        "summary": "Create a session and answer natural-language queries.",
        "endpoints": [
            {
                "name": "create_session",
                "method": "POST",
                "path": "/session",
                "request": {
                    "student_hash": "nursing_2023_0001",
                    "query": "",
                    "intent": "STATUS",
                    "parameters": {},
                },
                "response": {
                    "status": "OK",
                    "summary": "session created",
                    "facts": ["student_hash", "context_hash"],
                    "evidence": [],
                    "actions": [],
                    "hash": "a1b2c3d4...",
                },
            },
            {
                "name": "answer_session",
                "method": "POST",
                "path": "/session/{session_id}/query",
                "request": {
                    "student_hash": "nursing_2023_0001",
                    "query": "我能毕业吗？",
                    "intent": "STATUS",
                    "parameters": {"year": "2026"},
                },
                "response": {
                    "status": "OK",
                    "summary": "学业状态：当前达标 3/5 项毕业要求",
                    "facts": ["total_credits=184.5", "required=185.0"],
                    "evidence": [{"rule": "总学分要求", "status": "FAIL"}],
                    "actions": [],
                    "hash": "e4f5a6b7...",
                },
            },
        ],
    },
    "student": {
        "title": "Student",
        "summary": "Student status, progress and academic state.",
        "endpoints": [
            {
                "name": "get_student_status",
                "method": "GET",
                "path": "/students/{student_hash}/status",
                "request": {"student_hash": "nursing_2023_0001"},
                "response": {
                    "status": "OK",
                    "summary": "status=AT_RISK",
                    "facts": ["completion=76.4%", "credits=184.5/185.0"],
                    "evidence": ["总学分要求 FAIL"],
                    "actions": [],
                    "hash": "b1c2d3e4...",
                },
            }
        ],
    },
    "copilot": {
        "title": "Copilot",
        "summary": "Natural-language academic queries.",
        "endpoints": [
            {
                "name": "copilot_query",
                "method": "POST",
                "path": "/copilot/query",
                "request": {
                    "student_hash": "nursing_2023_0001",
                    "query": "我差多少学分毕业？",
                    "intent": "STATUS",
                    "parameters": {},
                },
                "response": {
                    "status": "OK",
                    "summary": "还差 0.5 学分达到总学分要求",
                    "facts": ["current=184.5", "required=185.0", "gap=0.5"],
                    "evidence": [{"rule": "总学分要求", "actual": 184.5}],
                    "actions": [],
                    "hash": "c2d3e4f5...",
                },
            }
        ],
    },
    "planner": {
        "title": "Planner",
        "summary": "Recovery plan generation.",
        "endpoints": [
            {
                "name": "generate_plan",
                "method": "POST",
                "path": "/students/{student_hash}/plan",
                "request": {
                    "student_hash": "nursing_2023_0002",
                    "query": "帮我制定补修计划",
                    "intent": "PLAN",
                    "parameters": {"goal": "graduate_2027"},
                },
                "response": {
                    "status": "OK",
                    "summary": "补修计划：3 个行动",
                    "facts": ["missing_credits=12.0"],
                    "evidence": [],
                    "actions": [
                        {"kind": "RETAKE", "course": "选修课", "credits": 6.0},
                        {"kind": "ADD", "course": "毕业实习", "credits": 40.0},
                    ],
                    "hash": "d3e4f5a6...",
                },
            }
        ],
    },
    "simulation": {
        "title": "Simulation",
        "summary": "What-if simulation over a virtual transcript.",
        "endpoints": [
            {
                "name": "simulate",
                "method": "POST",
                "path": "/students/{student_hash}/simulate",
                "request": {
                    "student_hash": "nursing_2023_0002",
                    "query": "如果我补修内科学，能毕业吗？",
                    "intent": "WHAT_IF",
                    "parameters": {"operations": [{"type": "ADD_COURSE", "course": "内科护理学", "credits": 7.5}]},
                },
                "response": {
                    "status": "OK",
                    "summary": "补修后可以毕业",
                    "facts": ["before=FAIL", "after=PASS", "credits_gain=7.5"],
                    "evidence": [{"rule": "专业课学分", "before": "FAIL", "after": "PASS"}],
                    "actions": [],
                    "hash": "e4f5a6b7...",
                },
            }
        ],
    },
    "notification": {
        "title": "Notification",
        "summary": "Push notifications for academic events (planned).",
        "endpoints": [
            {
                "name": "notify_event",
                "method": "POST",
                "path": "/notifications",
                "request": {
                    "student_hash": "nursing_2023_0001",
                    "query": "",
                    "intent": "",
                    "parameters": {"event": "risk_changed", "channel": "email"},
                },
                "response": {
                    "status": "OK",
                    "summary": "notification queued",
                    "facts": ["event=risk_changed", "channel=email"],
                    "evidence": [],
                    "actions": [],
                    "hash": "f5a6b7c8...",
                },
            }
        ],
    },
}


def _build_openapi() -> dict:
    paths = {}
    for group, spec in ENDPOINTS.items():
        for ep in spec["endpoints"]:
            path = ep["path"]
            method = ep["method"].lower()
            paths.setdefault(path, {})[method] = {
                "summary": f"{group}: {ep['name']}",
                "description": "Deterministic academic decision endpoint.",
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "student_hash": {"type": "string"},
                                    "query": {"type": "string"},
                                    "intent": {"type": "string"},
                                    "parameters": {"type": "object"},
                                },
                            },
                            "example": ep["request"],
                        }
                    },
                },
                "responses": {
                    "200": {
                        "description": "OK",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "status": {"type": "string"},
                                        "summary": {"type": "string"},
                                        "facts": {"type": "array", "items": {"type": "string"}},
                                        "evidence": {"type": "array"},
                                        "actions": {"type": "array"},
                                        "hash": {"type": "string"},
                                    },
                                },
                                "example": ep["response"],
                            }
                        },
                    },
                    "400": {"description": "invalid request (session/context mismatch)"},
                    "404": {"description": "student not found"},
                    "409": {"description": "session context mismatch"},
                    "500": {"description": "internal error"},
                },
            }
    return {
        "openapi": "3.0.3",
        "info": {
            "title": "ADE API",
            "version": "1.0.0",
            "description": "Academic Decision Engine API - deterministic, explainable, replayable.",
        },
        "paths": paths,
    }


def _render_endpoint_md(group, ep) -> str:
    return f"""## {ep['name']}

`{ep['method']} {ep['path']}`

### Request

```json
{json.dumps(ep['request'], ensure_ascii=False, indent=2)}
```

### Response

```json
{json.dumps(ep['response'], ensure_ascii=False, indent=2)}
```

### Example

```bash
curl -X {ep['method']} http://localhost:8000{ep['path'].replace('{session_id}', 's-123').replace('{student_hash}', 'nursing_2023_0001')} \\
  -H "Content-Type: application/json" \\
  -d '{json.dumps(ep['request'], ensure_ascii=False)}'
```

### Errors

| Code | Meaning |
|------|---------|
| 400 | invalid request payload |
| 404 | student not found |
| 409 | session/context mismatch (ADR-0031) |
| 500 | internal error |

### Hash

Every request/response carries a SHA-256 content hash
(`request_hash` / `hash`). Identical payloads produce identical hashes.

### Replay

Send the same request again -> identical `hash` and identical response,
because the decision pipeline is deterministic (ADR-0026).
"""


def write_all() -> int:
    _API_DOCS.mkdir(parents=True, exist_ok=True)
    openapi = _build_openapi()
    (_API_DOCS / "openapi.json").write_text(
        json.dumps(openapi, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    index_lines = [
        "# API Reference",
        "",
        "OpenAPI: [`openapi.json`](./openapi.json)",
        "",
        "| Module | Summary |",
        "|---|---|",
    ]
    for key in ("session", "student", "copilot", "planner", "simulation", "notification"):
        spec = ENDPOINTS[key]
        body = [f"# {key} - {spec['title']}", "", spec["summary"], ""]
        for ep in spec["endpoints"]:
            body.append(_render_endpoint_md(key, ep))
        (_API_DOCS / f"{key}.md").write_text(
            "\n".join(body), encoding="utf-8"
        )
        index_lines.append(f"| [{key}](./{key}.md) | {spec['summary']} |")
    (_API_DOCS / "README.md").write_text(
        "\n".join(index_lines) + "\n", encoding="utf-8"
    )
    print(f"api docs generated: openapi.json + {len(ENDPOINTS)} module docs")
    return 0


if __name__ == "__main__":
    sys.exit(write_all())

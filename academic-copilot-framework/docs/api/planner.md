# planner - Planner

Recovery plan generation.

## generate_plan

`POST /students/{student_hash}/plan`

### Request

```json
{
  "student_hash": "nursing_2023_0002",
  "query": "帮我制定补修计划",
  "intent": "PLAN",
  "parameters": {
    "goal": "graduate_2027"
  }
}
```

### Response

```json
{
  "status": "OK",
  "summary": "补修计划：3 个行动",
  "facts": [
    "missing_credits=12.0"
  ],
  "evidence": [],
  "actions": [
    {
      "kind": "RETAKE",
      "course": "选修课",
      "credits": 6.0
    },
    {
      "kind": "ADD",
      "course": "毕业实习",
      "credits": 40.0
    }
  ],
  "hash": "d3e4f5a6..."
}
```

### Example

```bash
curl -X POST http://localhost:8000/students/nursing_2023_0001/plan \
  -H "Content-Type: application/json" \
  -d '{"student_hash": "nursing_2023_0002", "query": "帮我制定补修计划", "intent": "PLAN", "parameters": {"goal": "graduate_2027"}}'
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

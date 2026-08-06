# simulation - Simulation

What-if simulation over a virtual transcript.

## simulate

`POST /students/{student_hash}/simulate`

### Request

```json
{
  "student_hash": "nursing_2023_0002",
  "query": "如果我补修内科学，能毕业吗？",
  "intent": "WHAT_IF",
  "parameters": {
    "operations": [
      {
        "type": "ADD_COURSE",
        "course": "内科护理学",
        "credits": 7.5
      }
    ]
  }
}
```

### Response

```json
{
  "status": "OK",
  "summary": "补修后可以毕业",
  "facts": [
    "before=FAIL",
    "after=PASS",
    "credits_gain=7.5"
  ],
  "evidence": [
    {
      "rule": "专业课学分",
      "before": "FAIL",
      "after": "PASS"
    }
  ],
  "actions": [],
  "hash": "e4f5a6b7..."
}
```

### Example

```bash
curl -X POST http://localhost:8000/students/nursing_2023_0001/simulate \
  -H "Content-Type: application/json" \
  -d '{"student_hash": "nursing_2023_0002", "query": "如果我补修内科学，能毕业吗？", "intent": "WHAT_IF", "parameters": {"operations": [{"type": "ADD_COURSE", "course": "内科护理学", "credits": 7.5}]}}'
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

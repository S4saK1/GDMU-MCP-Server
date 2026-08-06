# copilot - Copilot

Natural-language academic queries.

## copilot_query

`POST /copilot/query`

### Request

```json
{
  "student_hash": "nursing_2023_0001",
  "query": "我差多少学分毕业？",
  "intent": "STATUS",
  "parameters": {}
}
```

### Response

```json
{
  "status": "OK",
  "summary": "还差 0.5 学分达到总学分要求",
  "facts": [
    "current=184.5",
    "required=185.0",
    "gap=0.5"
  ],
  "evidence": [
    {
      "rule": "总学分要求",
      "actual": 184.5
    }
  ],
  "actions": [],
  "hash": "c2d3e4f5..."
}
```

### Example

```bash
curl -X POST http://localhost:8000/copilot/query \
  -H "Content-Type: application/json" \
  -d '{"student_hash": "nursing_2023_0001", "query": "我差多少学分毕业？", "intent": "STATUS", "parameters": {}}'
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

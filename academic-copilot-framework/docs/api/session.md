# session - Session

Create a session and answer natural-language queries.

## create_session

`POST /session`

### Request

```json
{
  "student_hash": "nursing_2023_0001",
  "query": "",
  "intent": "STATUS",
  "parameters": {}
}
```

### Response

```json
{
  "status": "OK",
  "summary": "session created",
  "facts": [
    "student_hash",
    "context_hash"
  ],
  "evidence": [],
  "actions": [],
  "hash": "a1b2c3d4..."
}
```

### Example

```bash
curl -X POST http://localhost:8000/session \
  -H "Content-Type: application/json" \
  -d '{"student_hash": "nursing_2023_0001", "query": "", "intent": "STATUS", "parameters": {}}'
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

## answer_session

`POST /session/{session_id}/query`

### Request

```json
{
  "student_hash": "nursing_2023_0001",
  "query": "我能毕业吗？",
  "intent": "STATUS",
  "parameters": {
    "year": "2026"
  }
}
```

### Response

```json
{
  "status": "OK",
  "summary": "学业状态：当前达标 3/5 项毕业要求",
  "facts": [
    "total_credits=184.5",
    "required=185.0"
  ],
  "evidence": [
    {
      "rule": "总学分要求",
      "status": "FAIL"
    }
  ],
  "actions": [],
  "hash": "e4f5a6b7..."
}
```

### Example

```bash
curl -X POST http://localhost:8000/session/s-123/query \
  -H "Content-Type: application/json" \
  -d '{"student_hash": "nursing_2023_0001", "query": "我能毕业吗？", "intent": "STATUS", "parameters": {"year": "2026"}}'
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

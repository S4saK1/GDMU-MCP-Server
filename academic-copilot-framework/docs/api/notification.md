# notification - Notification

Push notifications for academic events (planned).

## notify_event

`POST /notifications`

### Request

```json
{
  "student_hash": "nursing_2023_0001",
  "query": "",
  "intent": "",
  "parameters": {
    "event": "risk_changed",
    "channel": "email"
  }
}
```

### Response

```json
{
  "status": "OK",
  "summary": "notification queued",
  "facts": [
    "event=risk_changed",
    "channel=email"
  ],
  "evidence": [],
  "actions": [],
  "hash": "f5a6b7c8..."
}
```

### Example

```bash
curl -X POST http://localhost:8000/notifications \
  -H "Content-Type: application/json" \
  -d '{"student_hash": "nursing_2023_0001", "query": "", "intent": "", "parameters": {"event": "risk_changed", "channel": "email"}}'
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

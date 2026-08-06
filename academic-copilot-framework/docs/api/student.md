# student - Student

Student status, progress and academic state.

## get_student_status

`GET /students/{student_hash}/status`

### Request

```json
{
  "student_hash": "nursing_2023_0001"
}
```

### Response

```json
{
  "status": "OK",
  "summary": "status=AT_RISK",
  "facts": [
    "completion=76.4%",
    "credits=184.5/185.0"
  ],
  "evidence": [
    "总学分要求 FAIL"
  ],
  "actions": [],
  "hash": "b1c2d3e4..."
}
```

### Example

```bash
curl -X GET http://localhost:8000/students/nursing_2023_0001/status \
  -H "Content-Type: application/json" \
  -d '{"student_hash": "nursing_2023_0001"}'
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

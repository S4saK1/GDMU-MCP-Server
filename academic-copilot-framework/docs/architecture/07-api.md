# 07 - API

## 1. Contracts

`api/schemas.py` defines framework-free frozen contracts:

- `ApiRequest`  - student_hash + query + intent + parameters (+ hash)
- `ApiResponse` - status + summary + facts + evidence + actions (+ hash)

## 2. Conversion

`api/contracts.py` converts JSON payloads to Copilot queries and maps
Copilot responses back to the unified response contract.

## 3. Hash & replay

Every request/response carries a content hash; identical requests produce
identical hashes, enabling replay verification.

See `docs/api/` for the full OpenAPI reference.

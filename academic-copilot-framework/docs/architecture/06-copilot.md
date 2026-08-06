# 06 - Academic Copilot

## 1. Role

The Copilot maps natural-language queries to structured intents and
answers with facts, evidence and actions (ADR-0030).

## 2. Flow

```text
Query text -> detect_intent -> CopilotQuery
    -> AcademicCopilot.answer(context) -> CopilotResponse
```

## 3. Intents

- STATUS  - current academic status
- RISK    - graduation risk
- PLAN    - recovery plan
- WHAT_IF - simulation

## 4. Production boundary

The Copilot is a deterministic wrapper over ADE; it never delegates
calculation to an LLM (ADR-0002, ADR-0031).

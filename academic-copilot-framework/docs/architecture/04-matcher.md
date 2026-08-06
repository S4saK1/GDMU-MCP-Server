# 04 - Academic Matcher

## 1. Purpose

The matcher resolves transcript course names to canonical courses using
the Academic Ontology (ADR-0024/0025). It is the only course-resolution
service the Decision Engine consumes.

## 2. Pipeline

```text
Normalize -> Alias -> Equivalent -> Dependency -> Alternative
    -> Match -> MatchEvidence
```

## 3. MatchEvidence

Every match outputs:

```json
{ "matched_by": "ALIAS", "confidence": 0.85,
  "canonical_course": "其他自选选修课程", "reason": "..." }
```

## 4. Ontology

`OntologyRepository` (knowledge/ontology) is the single entry point for
canonical courses, aliases, equivalents, dependencies and alternatives.

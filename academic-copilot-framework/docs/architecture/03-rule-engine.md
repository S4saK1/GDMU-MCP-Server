# 03 - Rule Engine

## 1. Rule model

Rules are compiled once by `RuleCompiler` into frozen `CompiledRule`
objects (ADR-0016). Rule text uses a CEL-like expression subset:

```text
totalCredits >= 185
module["护理学"].credits >= 33
module["实习"].passed == true
certificate["第二课堂成绩单"].passed == true
```

## 2. RuleRepository

`RuleRepository` is the only rule entry point: compile -> register ->
query. The Rule Engine never parses rule files.

## 3. Rule bundle

`RuleBundle` groups rules for one program and is content-hashed
(`bundle_hash`) for deterministic context hashing.

## 4. Golden rule vocabulary

Rule names are aligned with the golden-case vocabulary so the comparator
can evaluate rule-level accuracy (ADR-0021).

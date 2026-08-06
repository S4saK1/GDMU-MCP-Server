# 02 - Decision Engine

## 1. Contract

`DecisionContext` is the single frozen input (ADR-0017):

```python
DecisionContext(
    student_id, program_id,
    transcript,      # TranscriptSnapshot
    training_program,# ProgramContext
    rules,           # RuleBundle
    match_result,    # ProgramMatchResult (M4.5)
)
```

## 2. Pipeline

```text
Transcript + Program + Rules + MatchResult
    -> DecisionContext
    -> RuleEngine.evaluate()
    -> DecisionResult (status + rule_results + evidence)
```

## 3. RuleEngine

`RuleEngine` is a dispatcher only (ADR-0018). It delegates to evaluators
by rule category and never parses CEL text or course names:

- `CreditEvaluator`  - totalCredits / module credits
- `CourseEvaluator`  - module course-passed rules
- `ModuleEvaluator`  - module-level and certificate rules

## 4. MatchResult integration (M4.5)

Course resolution is owned by `MatcherService`. The engine consumes
`ProgramMatchResult` only; it never resolves aliases or course names.

## 5. Evidence

Every rule emits evidence with the five-layer chain
(Student Course -> Alias -> Canonical -> Requirement -> Rule).

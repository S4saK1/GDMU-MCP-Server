# ADR-0020: Evidence Provenance Model

- **Status**: Accepted
- **Date**: 2026-08-05
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0018 (Evaluation), ADR-0019 (Audit Snapshot)

---

## Context

ADE 的决策可追溯性来自于"每个结论都可以追溯到来源"。Evidence Model 定义了这条追溯链的结构。

## Decision

### 五级证据链

```
Decision
   ↓
 Rule            ← CompiledRule (哪个规则判定的)
   ↓
 Requirement     ← TrainingProgram module (培养方案要求什么)
   ↓
 Course          ← Transcript CourseRecord (学生有什么)
   ↓
 Source          ← 数据来源 (transcript/program/rule/snapshot hash)
```

### EvidenceLink 模型

```python
@dataclass(frozen=True)
class EvidenceLink:
    link_id: str                  # SHA256 of chain
    level: str                    # RULE | REQUIREMENT | COURSE | SOURCE
    rule_id: Optional[str]        # CompiledRule.rule_id
    requirement: Optional[str]    # module.course name
    course: Optional[str]         # Transcript course_name
    source_type: str              # transcript | training_program | compiled_rule
    source_hash: str              # content hash of the source
    value: dict                   # {required:, actual:, gap:, ...}
    children: list[EvidenceLink]  # recursive sub-evidence
```

### 可追溯示例

```
Rule R001 (毕业学分 ≥ 185)
 ├── Requirement: 总学分 ≥ 185 [source: training_program sha256:abc]
 └── Actual: 172 credits [source: transcript sha256:def]
      └── Gap: -13 credits
           ├── Course: 内科学 0/5.0 [source: transcript, semester 5]
           └── Course: 外科学 0/4.0 [source: transcript, semester 6]
```

## Consequences

**正面**：
- 每个结论的"为什么"沿 EvidenceLink 树向下追溯即可
- Audit Engine 不需要重新查询数据库——证据已嵌入 Snapshot
- LLM Copilot 可以直接消费 EvidenceLink 树生成自然语言解释

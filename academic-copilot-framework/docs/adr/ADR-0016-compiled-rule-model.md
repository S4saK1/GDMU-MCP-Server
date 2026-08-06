# ADR-0016: Compiled Rule Model

- **Status**: Accepted
- **Date**: 2026-08-05
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0001 (CEL), ADR-0006 (Compiler MVP), ADR-0015 (Knowledge DB)

---

## Context

ADE 已经证明了培养方案的编译管线：`PDF → Compiler → TrainingProgram`。Compiler 不直接给 Matcher 用——中间有 Identity、KQA、Promotion、Projection 五层加工。

但规则层目前只有一个方向性的决定（ADR-0001：用 CEL，不自造 DSL）。缺少的是：**规则应该走同样的编译管线**。

如果 Rule Engine 直接解析 CEL 文本并执行：
- 每次审核都要重新解析所有规则
- Rule Schema 升级（2026→2027）时，需要重新解析所有历史规则
- 规则验证（语法错误、语义冲突）在运行时才能发现

这和当初 Compiler 不做增量、不做运行时解析的原因一致。

## Decision

### 核心原则

> **Rule Engine 永远不解析文本规则，只消费已编译规则。**

### 四层规则管线

```
Rule Files (CEL)
     ↓
 Rule Loader       ← 读取 .cel 文件
     ↓
 Rule Compiler     ← CEL → CompiledRule (验证 + 优化)
     ↓
 CompiledRule      ← 不可变执行单元
     ↓
 Rule Repository   ← 存储 + 版本管理
     ↓
 Rule Engine       ← 只消费 CompiledRule, 不解析文本
```

### CompiledRule 模型

```python
@dataclass(frozen=True)
class CompiledRule:
    """Compiled CEL rule — the executable unit for Rule Engine."""
    rule_id: str                     # e.g. "GDMU_NURSING_R01"
    program_id: str                  # which TrainingProgram this applies to
    name: str                        # human-readable name
    expression: str                  # original CEL text (for provenance)
    compiled_ast: dict               # parsed AST (for execution)
    severity: str                    # BLOCKING | WARNING | INFO
    category: str                    # CREDIT | MODULE | PRACTICE | SPECIAL | SUBSTITUTION
    rule_schema: str                 # "2026.1"
    compiled_at: str                 # ISO timestamp
    compiled_by: str                 # compiler_version "0.1.0"
```

### 为什么必须编译

| 运行时解析 | 编译后执行 |
|-----------|-----------|
| 每次 Audit 重新解析所有 CEL | 一次编译，多次执行 |
| Rule Schema 升级需重新解析历史 | 历史 CompiledRule 保持原版本 |
| 错误在审核时才发现 | 编译时即可验证语法 |
| 规则依赖关系运行时推断 | 编译时构建依赖图 |

这和 Compiler 不增量处理 PDF 的原因完全一致——确定性、可复现、可审计。

### 三条对称管线

```
培养方案                  规则                     学生成绩
─────────                ──────                   ────────
PDF                      CEL                      Transcript
 │                        │                        │
 ▼                        ▼                        │
Compiler                  Rule Compiler             │
 │                        │                        │
 ▼                        ▼                        ▼
TrainingProgram           CompiledRule             Snapshot
(Source of Truth)         (Source of Truth)        (Decision Output)
 │                        │                        ▲
 ▼                        ▼                        │
Repository ←────────────── Repository ←────────────┘
```

三条管线共享相同的确定性原则：纯函数、不可变输出、版本可追溯。

## Consequences

**正面**：
- Rule Engine 不再依赖 CEL 解析器——换规则语言只改 Compiler，不改 Engine
- Rule Schema 升级不影响历史审核——历史 CompiledRule 保持原版本
- 编译时即可验证规则语法和语义冲突
- 与 TrainingProgram 管线形成对称——ADE 内部一致性极强

**负面**：
- 需要维护 Rule Compiler 和 CompiledRule 模型
- 规则变更需要重新编译（和培养方案一致——不是 Bug，是 Feature）

## References

- [ADR-0001: Why CEL](./ADR-0001-why-cel.md)
- [ADR-0006: Compiler MVP](./ADR-0006-compiler-mvp.md)
- [ADR-0015: Knowledge DB Persistence Model](./ADR-0015-knowledge-database-persistence-model.md)

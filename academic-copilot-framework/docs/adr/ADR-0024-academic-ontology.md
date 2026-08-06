# ADR-0024: Academic Ontology

- **Status**: Accepted
- **Date**: 2026-08-06
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0011 (Program Identity), ADR-0020 (Evidence Provenance), ADR-0025 (Academic Matching Architecture)

---

## Context

Real Benchmark（ADR-0022）显示 Rule Accuracy 仅 46%，根因是当前课程匹配停留在
keyword level：Decision Engine 用子串判断课程是否属于模块，无法处理课程别名、
等价课程、替代课程与先修依赖。M4.4 需要建立 **Academic Ontology**，为课程匹配
提供确定性的规范数据层。

约束：

- Compiler / Knowledge / Rule / Decision / Audit 全部冻结，不修改。
- 仅新增 `knowledge/ontology/` 与 `matcher/`。
- 全部纯函数、确定性；Repository 是唯一入口，禁止直接访问 JSON。

---

## Decision

### 1. Ontology 概念模型

```
CanonicalName       课程规范名（培养方案课程表的规范身份）
CourseNode          一门规范课程的聚合视图
CourseAlias         别名 -> 规范课程（含 confidence / source / reason）
EquivalentCourse    两门课程学分等价（course_a <-> course_b）
Dependency          先修依赖（course 需要 prerequisite）
AlternativeCourse   替代课程（course 可由 alternative 满足）
```

全部为 frozen dataclass，可哈希、可序列化、确定性构建。

### 2. 数据源

`OntologyRepository` 是唯一入口，从两个数据源构建：

1. **TrainingProgram JSON**（compiled plan）：
   - `module_groups` 课程表 -> canonical（55 门）。
   - 模块级实践课程（毕业实习 / 毕业论文（设计） / 军事训练）与特殊要求
     （第二课堂成绩单）-> canonical 补充。
2. **Seed 规则 JSON**（`knowledge/ontology/data/nursing_seed.json`）：
   - 方向课补充 canonical（心电监护 / 实用老年照护技术）。
   - Alias / Equivalent / Dependency / Alternative 手工领域规则，
     每条带 confidence、source、reason，可审计、可追溯。

### 3. 规范化

`normalize_course_name` 纯函数：

- 全角 -> 半角
- 全角空格 -> ASCII 空格
- CJK 罗马数字（Ⅰ/Ⅱ/Ⅲ）-> ASCII（I/II/III）
- 空白折叠

仓库索引与查询统一走规范化，`生理学（Ⅲ）` 与 `生理学(Ⅲ)` 确定性命中同一 canonical。

### 4. 唯一入口约束

Matcher 与 Benchmark 只允许通过 `OntologyRepository` 查询；JSON 读取仅发生在
Repository 的工厂方法内。违反此约束 = 架构违规（ADR-0015 同源）。

---

## Consequences

### 正面

- 课程匹配从 keyword 提升为 ontology 驱动，可解释、可审计。
- 别名 / 等价 / 替代 / 依赖规则可增量维护，每一条都有来源与置信度。
- 全角/半角、罗马数字等写法差异被规范化消除。

### 负面

- 需要维护 seed 规则，领域知识投入随课程规模增长。
- 低置信度规则（如文献检索 -> 护理研究）可能引入误匹配，需人工复核。

---

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 在 Decision Engine 内扩展匹配逻辑 | 违反冻结约束，且匹配逻辑与数据耦合 |
| 直接用课程名子串匹配 | 无法处理别名/等价/替代，当前 46% 根因 |
| 把 transcript 课程直接作为 canonical | 循环验证，ontology 失去计划侧真值 |

---

## References

- [ADR-0020: Evidence Provenance Model](./ADR-0020-evidence-provenance-model.md)
- [ADR-0025: Academic Matching Architecture](./ADR-0025-academic-matching-architecture.md)
- Implementation: `packages/ade/knowledge/ontology/`

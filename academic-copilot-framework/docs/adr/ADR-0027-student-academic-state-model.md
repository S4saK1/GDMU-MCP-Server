# ADR-0027: Student Academic State Model

- **Status**: Accepted
- **Date**: 2026-08-06
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0017 (Decision Context), ADR-0018 (Decision Evaluation), ADR-0019 (Audit Snapshot), ADR-0020 (Evidence Provenance), ADR-0025 (Academic Matching Architecture), ADR-0026 (Deterministic Runtime)

---

## Context

现有的 `TranscriptSnapshot` 是一次性的输入快照，只回答「这次能不能毕业」。Academic Copilot 需要持续性的学业状态：还差哪些必修课、差多少学分、有没有可能毕不了业、后续补救从哪入手。

约束：

1. 不得修改冻结模块：Compiler、Knowledge、Rule、Matcher、DecisionEngine、AuditEngine。
2. 所有决策必须复用 KnowledgeRepository、RuleRepository、MatcherService、DecisionPipeline、AuditSnapshot。
3. 确定性运行时（ADR-0026）继续适用：无运行时时钟、无随机、无进程级哈希依赖。

## Decision

### 1. 学生身份最小化（no PII）

`StudentProfile` 只存储 `student_id_hash`（原始学号 SHA-256 确定性哈希，64 位 hex）。构造时拒绝任何非哈希字符串，杜绝把真实学号带入档案。`from_transcript()` 提供从既有 `TranscriptSnapshot` 升级的路径，升级时只保留哈希。

### 2. 包结构

```
packages/ade/student/
├── __init__.py     # 导出 CourseRecord/TranscriptSnapshot + Stage 5.0 新模型
├── profile.py      # StudentProfile + StudentStatus + hash_student_id
├── progress.py     # AcademicProgress + ProgressBuilder
└── timeline.py     # AcademicTimeline（剩余状态投影，为 5.3/5.4 提供 state_hash）

packages/ade/risk/
├── __init__.py
├── models.py       # RiskLevel / RiskEvidence / RiskAssessment
├── rules.py        # 纯函数规则集（固定顺序）
└── analyzer.py     # RiskAnalyzer：聚合证据 -> LOW/MEDIUM/HIGH
```

Epic 5.1 草案中的 `student/risk.py` 由独立 `risk/` 包取代，避免「学生档案层」与「风险引擎」职责混在一起。

### 3. 进度计算（Epic 5.1 Task 2）

`ProgressBuilder.build(profile, program, match_result=None, audit_snapshot=None)`：

- 核心输入：`StudentProfile` + `ProgramContext`（KnowledgeRepository 的领域对象）。
- 缺失课程：来自 `MatcherService.resolve()` 的 `ProgramMatchResult.required_courses`（未匹配的 canonical 课程）。
- 要求级缺口：来自 `DecisionPipeline` 产出的 `AuditSnapshot.coverage`（MISSING/PARTIAL 项）。
- 输出：`total_required` / `completed` / `remaining` / `progress` / `completion_percentage` / `missing_courses` / `missing_requirements` / `audit_snapshot_id`。

### 4. 风险引擎（Epic 5.2，本阶段最重要）

从「判断能不能毕业」升级为「预测可能不能毕业」。固定规则集、固定顺序：

| 规则 | evidence_type | 权重 |
|------|--------------|------|
| 学籍状态（BLOCKED/AT_RISK） | status_blocked / status_at_risk | 5 / 1 |
| 缺必修课 | missing_required_course | 2/条 |
| 学分缺口 | credit_gap | 3（≥50）/ 2（≥20）/ 1 |
| 非实践要求缺口（来自 AuditSnapshot） | requirement_gap | 2/条 |
| 实习/论文未安排 | practice_not_scheduled | 3/条 |

分数映射：`≥6 → HIGH`，`≥3 → MEDIUM`，否则 `LOW`。GRADUATED 恒为 LOW，BLOCKED 恒为 HIGH。

每条风险都是 `RiskEvidence`：`evidence_id`（内容哈希）、`evidence_type`、`description`、结构化 `value`、`weight`、`rule`、`snapshot_id`。`RiskAssessment` 携带 `AuditSnapshot.snapshot_id/context_hash`，保证「结论可追溯到某次审计快照」（快照兼容）。

### 5. 确定性

所有新对象（StudentProfile / AcademicProgress / AcademicTimeline / RiskEvidence / RiskAssessment）的 digest 一律用 SHA-256 + `sort_keys` 规范化 JSON，不依赖 Python 进程级字符串哈希随机化。`__hash__` 全部基于 digest 覆写，跨进程稳定。

### 6. 时间线（为 5.3/5.4 打地基）

`AcademicTimeline.from_progress(progress)` 输出剩余学分、剩余课程、剩余要求的确定性投影与 `state_hash`。Epic 5.3 What-if 将以「Snapshot A（当前）+ 场景改动 → Snapshot B + ReplayEngine.diff」的方式复用该哈希；Epic 5.4 在其上产出补救路径（补修/替代课程），本阶段不做推荐。

## Consequences

### 正面

- 档案层零 PII：学号只在入口处哈希一次，可安全存储与比对。
- 风险结论可解释、可追溯、可复现：每条理由都带证据与快照链接。
- 冻结模块零改动：新增层只消费既有仓库与管线，现有 235 个测试不受影响。
- 确定性由测试锁定：跨进程哈希稳定、两次分析 to_dict 逐字节一致。

### 负面

- 缺失课程按条产出证据，低年级学生天然倾向 HIGH——当前模型是「证据优先」，尚未做学期节奏校准；留待 Epic 5.4 引入年级/学期因子。
- 要求级缺口依赖 AuditSnapshot（必须先跑 Decision Pipeline）；无快照时进度与风险只输出课程级与学分级结论。
- 风险权重与阈值是显式常量，后续调整需要重新评审本 ADR 的对应表格。

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 扩展 AuditSnapshot 增加预测字段 | 修改冻结的 AuditEngine，违反约束 1 |
| StudentProfile 存储原始 student_id | 违反 no PII 要求 |
| 风险评分用 ML/统计模型 | 破坏确定性（ADR-0026）与可解释性（ADR-0020） |
| 直接解析培养方案 JSON 取模块最低学分 | 违反 Repository 边界（ADR-0026：仅 knowledge/rule 允许数据访问）；改为复用 AuditSnapshot 的 coverage 证据 |

## References

- [ADR-0019: Audit Snapshot Contract](./ADR-0019-audit-snapshot-contract.md)
- [ADR-0020: Evidence Provenance Model](./ADR-0020-evidence-provenance-model.md)
- [ADR-0025: Academic Matching Architecture](./ADR-0025-academic-matching-architecture.md)
- [ADR-0026: Deterministic Runtime](./ADR-0026-deterministic-runtime.md)
- 测试：`packages/ade/tests/test_student_profile.py`、`test_student_progress.py`、`test_risk_engine.py`、`test_academic_copilot_integration.py`

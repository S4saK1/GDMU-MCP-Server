# Layout Coverage Matrix

> Compiler v0.1.0 — 38 Programs
> Goal: 5-10 layout families, not 38 profiles

## Legend

| State | Meaning |
|-------|---------|
| COMPILED | PDF → TrainingProgram JSON succeeded |
| VALIDATED | Passed schema + credit + rule validation |
| READY_FOR_AUDIT | Can enter graduation audit pipeline |

## Layout Families

### layout_001 — Standard 18-Column GDMU

18 columns, header: 序号|课程类别|课程模块|课程性质|课程名称|学分|...

| Major | Courses | State | Notes |
|-------|---------|-------|-------|
| 护理学 | 59 | **READY** | Golden standard |
| 医疗保险 | 63 | **READY** | |
| 康复物理治疗 | 49 | **READY** | |
| 卫生检验与检疫 | 49 | **READY** | |
| 医学检验技术 | 58 | VALIDATED | Credit mismatch |
| 药学 | 39 | VALIDATED | |
| 药物分析 | 52 | VALIDATED | |

**Coverage: 7 / 35 (20%)** | Status: 🔒 **STABLE (FROZEN)** per M4.0 audit. Future changes → `layout_001_v1.1.yaml`

---

### layout_002 — Multi-Section 18-Column

18 columns with sub-tables (direction courses, elective lists)

| Major | Courses | State | Notes |
|-------|---------|-------|-------|
| 英语 | 15 | COMPILED | Only 公共基础课程 parsed |

**Coverage: 1 / 35 (3%)** | Status: ⚠ needs continuation force_classify

---

### layout_004 — 19-Column Clinical

19 columns, header variant: 课程名称（中文）

| Major | Courses | State | Notes |
|-------|---------|-------|-------|
| 临床医学 | 50 | COMPILED | 5-year, 248 credits |
| 麻醉学 | 57 | COMPILED | |
| 医学影像学 | 52 | COMPILED | |
| 儿科学 | 52 | COMPILED | |

**Coverage: 4 / 35 (11%)** | Status: ⚠ partial course parsing

---

### layout_005 — Medical Extensions (Priority Batch 1) ⏳

Likely similar to layout_001 or layout_004. 0c programs to fix first.

| Major | Priority | Expected Courses | Notes |
|-------|----------|-----------------|-------|
| 口腔医学 | **P1** | ~60 | Medical — likely 18/19 col |
| 眼视光学 | **P1** | ~50 | Medical |
| 助产学 | **P1** | ~60 | Medical — nursing-adjacent |

---

### layout_006 — Management/Social Science (Priority Batch 2) ⏳

Different table structure from medical programs.

| Major | Priority | Expected Courses | Notes |
|-------|----------|-----------------|-------|
| 信息管理与信息系统 | **P2** | ~50 | Management |
| 健康服务与管理 | **P2** | ~50 | Management |
| 公共事业管理 | **P2** | ~50 | Management |

---

### layout_007 — Edge Cases (Priority Batch 3) ⏳

| Major | Priority | Expected Courses | Notes |
|-------|----------|-----------------|-------|
| 社会工作 | **P3** | ~50 | Social science |
| 化妆品科学与技术 | **P3** | ~50 | Unique layout |
| 生物统计学 | **P3** | ~50 | Math/stat |
| 口腔医学技术 | **P3** | ~50 | Technical |

---

## Summary

```
38 raw compiler outputs (3 duplicates deduped → 35 unique programs)
├── 4  READY_FOR_AUDIT         11%  可直接进入毕业审核
├── 20 VALIDATED_WITH_WARNING  57%  已解析，需规则层处理 WARNING
├── 11 COMPILED_PENDING_REVIEW 31%  需新增 Layout Profile (0 courses parsed)
└── 0  FAILED                   0%
```

> **M4.0 Audit修正 (2026-08-04):** 目录名从数字前缀改为稳定状态标签。
> `5_ready`→`READY_FOR_AUDIT`, `23_validated`→`VALIDATED_WITH_WARNING`, `10_pending`→`COMPILED_PENDING_REVIEW`。
> 编译输出中 nursing/护理学、clinical/临床医学、english/英语 各计2次，去重后READY=4, VALIDATED=20, PENDING=11。

**ADE 状态 (M4.2 实现启动):**

```
                 Academic Knowledge Infrastructure

                PDF
                 │
                 ▼
        ┌────────────────┐
        │    Compiler    │
        │  Reproducible  │
        └────────────────┘
                 │
                 ▼
        TrainingProgram JSON
          (Source Truth)
                 │
      ┌──────────┼──────────┐
      ▼                     ▼
  Identity                 KQA
      │                     │
      └──────────┬──────────┘
                 │
                 ▼
           Promotion
                 │
                 ▼
          SQLite Projection
                 │
                 ▼
          Rule Engine
                 │
                 ▼
            Matcher
                 │
                 ▼
          Audit Engine

Compiler         ██████████ 100%
Identity         ██████████ 100%
KQA              ██████████ 100%
Promotion        ██████████ 100%
Knowledge DB     ███████░░░  70%   ← 实现中 (7 tables + Rebuild A/B/C/D)
Rule Engine      ░░░░░░░░░░   0%
Matcher          ░░░░░░░░░░   0%
Audit            ░░░░░░░░░░   0%
```

## ADE Stage 里程碑

```
Stage 1  Compiler                      ✅ Frozen (M0-M3)
Stage 2  Knowledge Infrastructure      ✅ Frozen (M4.0-M4.2)
Stage 3  Rule Infrastructure           ✅ Frozen (M4.3)
Stage 3.5 Decision Context Contract    ✅ (ADR-0017, 146 tests)
Stage 4  Decision Engine v0.1          ✅ (ADR-0018, 157 tests)
Stage 4.5 Audit Engine                 ✅ (ADR-0019/0020, 183 tests)
Stage 5  Academic Copilot              ⏳ Next  (M7+)
```

**ADR 清单: 20 份 (0001~0020).**
**三条确定性管线 + 五级证据链.**
**三条管线汇聚点: DecisionContext (ADR-0017).**

**Stage 2 验证 (5/5):** ①Compiler retired ②Knowledge=SoT ③Repository sole entry ④Projection pure ⑤Determinism closed

**ADR 清单: 16 份 (0001~0016).** ADR-0016: Compiled Rule Model — Rule Engine 不解析文本，只消费 CompiledRule.

### 三条确定性对称管线 (ADR-0016)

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
(SoT)                     (SoT)                    (Decision)
 ```

### M4.3 Rule Engine 四层管线

```
Rule Files (CEL) → Rule Loader → Rule Compiler → CompiledRule → Rule Repository → Rule Engine
```

**Quality Gates (ADR-0014 冻结):** READY(≥90, blocking=0) | ACCEPT(70-89) | REVIEW(<70)

**M4.1 Priority:** P0 医学类 → P1 管理类 → P2 边界类. 临床医学=Stress Test

**M4.1 验收:** 35 unique → 100% COMPILED → ≥90% RULE_ENGINE_READY → 全部含 provenance

**M4.2 验收:** 108/108 tests. Projection Builder = Pure Function. Determinism closed.

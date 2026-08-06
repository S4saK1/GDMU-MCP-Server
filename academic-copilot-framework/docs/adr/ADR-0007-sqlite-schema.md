# ADR-0007: Knowledge Database SQLite Schema Design

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None

---

## Context

ADE 需要 SQLite 作为培养方案的查询加速层（JSON 是 Source of Truth）。需要设计表结构，确保支持：按 major+grade+version 查询方案、课程-模块关联查询、别名匹配、替代课程查找、手动规则映射。同时需要与已有 `domain/entities.py` 中的 `TrainingProgram`、`Module`、`Course` 实体对齐。

## Decision

### 完整 DDL（v0.1 生产 Schema）

```sql
-- ============================================================
-- 核心表
-- ============================================================

-- 培养方案主表
CREATE TABLE IF NOT EXISTS training_plans (
    plan_id         TEXT PRIMARY KEY,           -- "clinical_medicine_2023_v1"
    school_code     TEXT NOT NULL,              -- "gdmru"
    school_name     TEXT NOT NULL,              -- "广东医科大学"
    college_name    TEXT NOT NULL,              -- "第一临床医学院"
    major_code      TEXT NOT NULL,              -- "100201K"
    major_name      TEXT NOT NULL,              -- "临床医学"
    grade           TEXT NOT NULL,              -- "2023"
    version         TEXT NOT NULL,              -- "2023.1"
    edu_level       TEXT NOT NULL DEFAULT '本科',
    edu_length      INTEGER NOT NULL DEFAULT 4,
    degree          TEXT,                       -- "医学学士"
    total_credits_min REAL NOT NULL,           -- 260.0
    effective_from  TEXT NOT NULL,              -- "2023-09-01"
    effective_to    TEXT,                       -- NULL = 当前有效
    json_path       TEXT NOT NULL,              -- "data/plans/gdmru/clinical_medicine_2023_v1.json"
    review_status   TEXT NOT NULL DEFAULT 'draft', -- draft | approved | deprecated
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 索引：按学校和专业查询
CREATE INDEX IF NOT EXISTS idx_plan_school_major
    ON training_plans(school_code, major_code, grade);

-- 索引：按生效时间查询（版本选择）
CREATE INDEX IF NOT EXISTS idx_plan_effective
    ON training_plans(major_code, effective_from, effective_to);

-- ============================================================
-- 模块表
-- ============================================================

CREATE TABLE IF NOT EXISTS modules (
    module_id           TEXT PRIMARY KEY,       -- "M01_01"
    plan_id             TEXT NOT NULL REFERENCES training_plans(plan_id),
    module_group_name   TEXT NOT NULL,          -- "通识教育课程"
    module_name         TEXT NOT NULL,           -- "公共必修"
    module_type         TEXT NOT NULL,           -- "required" | "elective" | "practice" | "innovation"
    short_code          TEXT,                    -- "public_required"
    min_credits         REAL NOT NULL,
    max_credits         REAL,                    -- NULL = 无上限
    allow_substitute    INTEGER NOT NULL DEFAULT 0,  -- 是否允许替代课程 0/1
    substitute_max_ratio REAL DEFAULT 0.0,       -- 替代课程最大比例
    prerequisite_check  TEXT DEFAULT 'strict',   -- "strict" | "warning" | "none"
    course_selection_strategy TEXT DEFAULT 'any', -- "any" | "sequential" | "custom"
    sort_order          INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_module_plan ON modules(plan_id);

-- ============================================================
-- 计划课程表
-- ============================================================

CREATE TABLE IF NOT EXISTS plan_courses (
    course_code         TEXT NOT NULL,
    plan_id             TEXT NOT NULL,
    module_id           TEXT NOT NULL,
    course_name         TEXT NOT NULL,            -- 规范名称
    credits             REAL NOT NULL,
    requirement_type    TEXT NOT NULL,            -- "required" | "elective"
    exam_type           TEXT,                     -- "考试" | "考查"
    recommended_semester INTEGER,
    notes               TEXT,
    PRIMARY KEY (course_code, plan_id),
    FOREIGN KEY (plan_id) REFERENCES training_plans(plan_id),
    FOREIGN KEY (module_id) REFERENCES modules(module_id)
);

CREATE INDEX IF NOT EXISTS idx_pc_module ON plan_courses(module_id);
CREATE INDEX IF NOT EXISTS idx_pc_name ON plan_courses(course_name);

-- ============================================================
-- 课程别名表（跨方案、跨学校共享）
-- ============================================================

CREATE TABLE IF NOT EXISTS course_aliases (
    alias                   TEXT NOT NULL,        -- "高数A"
    canonical_course_code   TEXT NOT NULL,        -- "MATH1001"
    canonical_course_name   TEXT NOT NULL,        -- "高等数学A"
    school_code             TEXT NOT NULL,        -- "gdmru" (跨学校隔离)
    confidence              REAL NOT NULL DEFAULT 0.95,
    source                  TEXT NOT NULL DEFAULT 'manual',  -- "manual" | "learned" | "imported"
    usage_count             INTEGER DEFAULT 0,    -- 命中次数（用于别名排序）
    created_at              TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (alias, school_code)
);

CREATE INDEX IF NOT EXISTS idx_alias_code ON course_aliases(canonical_course_code);

-- ============================================================
-- 替代课程表
-- ============================================================

CREATE TABLE IF NOT EXISTS course_substitutes (
    plan_id                 TEXT NOT NULL,
    original_course_code    TEXT NOT NULL,
    substitute_course_code  TEXT NOT NULL,
    substitute_course_name  TEXT NOT NULL,
    substitute_credits      REAL NOT NULL,
    credit_treatment        TEXT NOT NULL DEFAULT 'use_original',  -- use_original | use_substitute | use_minimum
    condition               TEXT,               -- 替代条件描述
    notes                   TEXT,
    PRIMARY KEY (plan_id, original_course_code, substitute_course_code),
    FOREIGN KEY (plan_id) REFERENCES training_plans(plan_id)
);

-- ============================================================
-- 前置课程表
-- ============================================================

CREATE TABLE IF NOT EXISTS course_prerequisites (
    plan_id                     TEXT NOT NULL,
    course_code                 TEXT NOT NULL,
    prerequisite_course_code    TEXT NOT NULL,
    prerequisite_course_name    TEXT NOT NULL,
    requirement                 TEXT NOT NULL DEFAULT 'must_pass',  -- must_pass | must_enroll | recommended
    notes                       TEXT,
    PRIMARY KEY (plan_id, course_code, prerequisite_course_code),
    FOREIGN KEY (plan_id) REFERENCES training_plans(plan_id)
);

-- ============================================================
-- 人工课程映射规则表
-- ============================================================

CREATE TABLE IF NOT EXISTS manual_rules (
    rule_id             TEXT PRIMARY KEY,        -- "MR001"
    school_code         TEXT NOT NULL,
    description         TEXT,
    mapping_type        TEXT NOT NULL,           -- split | merge | rename | recode | cross
    source_course       TEXT NOT NULL,           -- 源课程代码（旧）
    source_course_name  TEXT NOT NULL,
    targets_json        TEXT NOT NULL,           -- JSON 数组: [{"code":"...","ratio":0.5,"credits":4.0}]
    effective_from      TEXT,
    effective_to        TEXT,
    created_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ============================================================
-- 特殊毕业要求表（跨模块条件）
-- ============================================================

CREATE TABLE IF NOT EXISTS special_requirements (
    requirement_id      TEXT PRIMARY KEY,        -- "SR01"
    plan_id             TEXT NOT NULL REFERENCES training_plans(plan_id),
    name                TEXT NOT NULL,           -- "大学英语四级"
    description         TEXT,
    severity            TEXT NOT NULL DEFAULT 'BLOCKING',  -- BLOCKING | WARNING
    rule_expression     TEXT,                    -- CEL 表达式
    sort_order          INTEGER DEFAULT 0
);
```

### 关键设计决策

| 决策 | 理由 |
|------|------|
| `alias` 表用 `(alias, school_code)` 复合主键 | 同一简称在不同学校含义不同（如"内科"在临床医学 vs 护理学），按学校隔离 |
| `course_aliases.usage_count` | 别名被匹配命中的次数，用于优先级排序——常用别名排前面 |
| `manual_rules.targets_json` 存 JSON 字符串 | 拆分/合并规则的 targets 数量不定，JSON 灵活（如 1→3 拆分） |
| `special_requirements` 独立表 | 四级/体测/论文不属任何模块，独立的跨模块条件 |
| `review_status` 支持 draft/approved/deprecated | 支持数据录入工作流——Compile 后为 draft，人工确认后改 approved |

### 查询示例（v0.1 核心查询）

```sql
-- 1. 查询某专业的当前有效方案
SELECT * FROM training_plans
WHERE major_code = '100201K'
  AND grade = '2023'
  AND effective_from <= '2023-09-01'
  AND (effective_to IS NULL OR effective_to >= '2023-09-01')
ORDER BY version DESC LIMIT 1;

-- 2. 查询某模块的所有课程（含学分、考试类型）
SELECT pc.course_code, pc.course_name, pc.credits, pc.requirement_type, pc.exam_type
FROM plan_courses pc
JOIN modules m ON pc.module_id = m.module_id
WHERE m.plan_id = 'clinical_medicine_2023_v1'
  AND m.short_code = 'major_core'
ORDER BY pc.course_name;

-- 3. 通过课程名查别名
SELECT canonical_course_code, canonical_course_name, confidence, usage_count
FROM course_aliases
WHERE alias = '大英3' AND school_code = 'gdmru';

-- 4. 查询课程在方案中的层级路径（KG 遍历）
SELECT pc.course_code, pc.course_name,
       m.module_name, m.module_type,
       mg.module_group_name,
       tp.major_name, tp.college_name
FROM plan_courses pc
JOIN modules m ON pc.module_id = m.module_id
JOIN training_plans tp ON m.plan_id = tp.plan_id
WHERE pc.course_code = 'ENG1003'
  AND tp.plan_id = 'clinical_medicine_2023_v1';

-- 5. 查询某方案的特殊毕业要求
SELECT * FROM special_requirements
WHERE plan_id = 'clinical_medicine_2023_v1'
ORDER BY sort_order;
```

### Migration 机制

Schema 变更通过版本化 SQL 文件管理，不使用"删库重建"：

```
packages/knowledge/migrations/
├── 0001_init.sql              # 初始 Schema（本 ADR 的完整 DDL）
├── 0002_add_alias_usage.sql   # course_aliases 增加 usage_count 字段
├── 0003_add_code_status.sql   # plan_courses 增加 code_status 字段
└── migrate.py                 # 迁移执行器
```

`migrate.py` 核心逻辑：

```python
def migrate(db_path: str) -> None:
    """按序执行未应用的 migration，记录到 _migrations 表。"""
    CREATE TABLE IF NOT EXISTS _migrations (
        version INTEGER PRIMARY KEY,
        filename TEXT NOT NULL,
        applied_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    # 1. 查询已应用的版本号
    # 2. 扫描 migrations/ 目录，找到未应用的文件
    # 3. 按版本号升序执行
    # 4. 每个成功执行后记录到 _migrations
```

**迁移铁律**：
- 每个 migration 文件不可修改、不可删除——只能新增
- 版本号递增（0001, 0002, ...），永不复用
- 执行失败的 migration 回滚到执行前状态

## Consequences

**正面**：
- SQLite DDL 直接与 `domain/entities.py` 的 `TrainingProgram`/`Module`/`Course` 对齐
- `alias` 按学校隔离避免跨校别名冲突
- `manual_rules` 的 JSON 存储灵活适应拆分/合并等复杂映射
- `review_status` 支持 Compiler 输出后的工作流
- Migration 机制保证 Schema 升级可追溯、可回滚——不再"删库重建"

**负面**：
- `targets_json` 存储 JSON 字符串无法做 SQL 级关联查询——但 manual_rules 只用于 Matcher P5 层，由代码反序列化后处理
- 表结构复杂（7 张表），需配套 ORM 或 DAO 层简化 CRUD

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| JSON 直接查询，不建 SQLite | JSON 无法高效做跨表查询（如"课程属于哪个模块"） |
| ORM（SQLAlchemy） | v0.1 可以直接用 `sqlite3` 标准库，ORM 增加依赖和学习成本。v0.2 再考虑迁移 |
| alias 不区分学校 | 同名简称在不同学校含义不同，全局表会导致误匹配 |

## References

- [ADE 架构设计 v3.0 §5: Knowledge Database](../../../../docs/training-program-kb-architecture.md)
- [ACF Domain Model: TrainingProgram, Module, Course](../../packages/domain/entities.py)

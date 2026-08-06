-- Migration 0001: Initial Schema
-- Creates all 7 core tables + _migrations tracking.
-- See ADR-0007 for full design rationale.

-- ============================================================
-- Migration tracking
-- ============================================================
CREATE TABLE IF NOT EXISTS _migrations (
    version     INTEGER PRIMARY KEY,
    filename    TEXT NOT NULL,
    applied_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ============================================================
-- 1. training_plans — 培养方案主表
-- ============================================================
CREATE TABLE IF NOT EXISTS training_plans (
    plan_id             TEXT PRIMARY KEY,
    school_code         TEXT NOT NULL,
    school_name         TEXT NOT NULL,
    college_name        TEXT NOT NULL,
    major_code          TEXT NOT NULL,
    major_name          TEXT NOT NULL,
    grade               TEXT NOT NULL,
    version             TEXT NOT NULL,
    edu_level           TEXT NOT NULL DEFAULT '本科',
    edu_length          INTEGER NOT NULL DEFAULT 4,
    degree              TEXT,
    total_credits_min   REAL NOT NULL,
    effective_from      TEXT NOT NULL,
    effective_to        TEXT,
    json_path           TEXT NOT NULL,
    review_status       TEXT NOT NULL DEFAULT 'draft',
    created_at          TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_plan_school_major
    ON training_plans(school_code, major_code, grade);

CREATE INDEX IF NOT EXISTS idx_plan_effective
    ON training_plans(major_code, effective_from, effective_to);

-- ============================================================
-- 2. modules — 模块表
-- ============================================================
CREATE TABLE IF NOT EXISTS modules (
    module_id               TEXT PRIMARY KEY,
    plan_id                 TEXT NOT NULL REFERENCES training_plans(plan_id),
    module_group_name       TEXT NOT NULL,
    module_name             TEXT NOT NULL,
    module_type             TEXT NOT NULL,
    short_code              TEXT,
    min_credits             REAL NOT NULL,
    max_credits             REAL,
    allow_substitute        INTEGER NOT NULL DEFAULT 0,
    substitute_max_ratio    REAL DEFAULT 0.0,
    prerequisite_check      TEXT DEFAULT 'strict',
    course_selection_strategy TEXT DEFAULT 'any',
    sort_order              INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_module_plan ON modules(plan_id);

-- ============================================================
-- 3. plan_courses — 计划课程表
-- ============================================================
CREATE TABLE IF NOT EXISTS plan_courses (
    course_code             TEXT NOT NULL,
    plan_id                 TEXT NOT NULL,
    module_id               TEXT NOT NULL,
    course_name             TEXT NOT NULL,
    credits                 REAL NOT NULL,
    requirement_type        TEXT NOT NULL,
    exam_type               TEXT,
    recommended_semester    INTEGER,
    notes                   TEXT,
    PRIMARY KEY (course_code, plan_id),
    FOREIGN KEY (plan_id) REFERENCES training_plans(plan_id),
    FOREIGN KEY (module_id) REFERENCES modules(module_id)
);

CREATE INDEX IF NOT EXISTS idx_pc_module ON plan_courses(module_id);
CREATE INDEX IF NOT EXISTS idx_pc_name ON plan_courses(course_name);

-- ============================================================
-- 4. course_aliases — 课程别名表
-- ============================================================
CREATE TABLE IF NOT EXISTS course_aliases (
    alias                   TEXT NOT NULL,
    canonical_course_code   TEXT NOT NULL,
    canonical_course_name   TEXT NOT NULL,
    school_code             TEXT NOT NULL,
    confidence              REAL NOT NULL DEFAULT 0.95,
    source                  TEXT NOT NULL DEFAULT 'manual',
    usage_count             INTEGER DEFAULT 0,
    created_at              TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (alias, school_code)
);

CREATE INDEX IF NOT EXISTS idx_alias_code ON course_aliases(canonical_course_code);

-- ============================================================
-- 5. course_substitutes — 替代课程表
-- ============================================================
CREATE TABLE IF NOT EXISTS course_substitutes (
    plan_id                 TEXT NOT NULL,
    original_course_code    TEXT NOT NULL,
    substitute_course_code  TEXT NOT NULL,
    substitute_course_name  TEXT NOT NULL,
    substitute_credits      REAL NOT NULL,
    credit_treatment        TEXT NOT NULL DEFAULT 'use_original',
    condition               TEXT,
    notes                   TEXT,
    PRIMARY KEY (plan_id, original_course_code, substitute_course_code),
    FOREIGN KEY (plan_id) REFERENCES training_plans(plan_id)
);

-- ============================================================
-- 6. course_prerequisites — 前置课程表
-- ============================================================
CREATE TABLE IF NOT EXISTS course_prerequisites (
    plan_id                     TEXT NOT NULL,
    course_code                 TEXT NOT NULL,
    prerequisite_course_code    TEXT NOT NULL,
    prerequisite_course_name    TEXT NOT NULL,
    requirement                 TEXT NOT NULL DEFAULT 'must_pass',
    notes                       TEXT,
    PRIMARY KEY (plan_id, course_code, prerequisite_course_code),
    FOREIGN KEY (plan_id) REFERENCES training_plans(plan_id)
);

-- ============================================================
-- 7. manual_rules — 人工课程映射规则表
-- ============================================================
CREATE TABLE IF NOT EXISTS manual_rules (
    rule_id              TEXT PRIMARY KEY,
    school_code          TEXT NOT NULL,
    description          TEXT,
    mapping_type         TEXT NOT NULL,
    source_course        TEXT NOT NULL,
    source_course_name   TEXT NOT NULL,
    targets_json         TEXT NOT NULL,
    effective_from       TEXT,
    effective_to         TEXT,
    created_at           TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ============================================================
-- 8. special_requirements — 特殊毕业要求表
-- ============================================================
CREATE TABLE IF NOT EXISTS special_requirements (
    requirement_id      TEXT PRIMARY KEY,
    plan_id             TEXT NOT NULL REFERENCES training_plans(plan_id),
    name                TEXT NOT NULL,
    description         TEXT,
    severity            TEXT NOT NULL DEFAULT 'BLOCKING',
    rule_expression     TEXT,
    sort_order          INTEGER DEFAULT 0
);

-- ============================================================
-- Record this migration
-- ============================================================
INSERT INTO _migrations (version, filename) VALUES (1, '0001_init.sql');

-- Migration 0002: Knowledge Database — ADR-0015 v5 Frozen
-- Supersedes ADR-0007 schema. 7 core tables + _projection_meta.
-- Designed for Stage 2 Implementation Phase (v0.1 Foundation).

-- ============================================================
-- Cleanup: drop ADR-0007 tables (superseded)
-- ============================================================
DROP TABLE IF EXISTS special_requirements;
DROP TABLE IF EXISTS manual_rules;
DROP TABLE IF EXISTS course_prerequisites;
DROP TABLE IF EXISTS course_substitutes;
DROP TABLE IF EXISTS course_aliases;
DROP TABLE IF EXISTS plan_courses;
DROP TABLE IF EXISTS modules;
DROP TABLE IF EXISTS training_plans;

-- ============================================================
-- 1. program_identity — 实体身份 (SHA256 PK)
-- ============================================================
CREATE TABLE IF NOT EXISTS program_identity (
    program_id       TEXT PRIMARY KEY,
    identity_key     TEXT NOT NULL UNIQUE,      -- gdmru:护理学院:护理学:2023:2023
    school_code      TEXT NOT NULL,
    college_name     TEXT,
    major_name       TEXT NOT NULL,
    grade            TEXT NOT NULL,
    effective_year   TEXT NOT NULL,
    schema_version   TEXT NOT NULL DEFAULT '1.0',
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_pi_school_major
    ON program_identity(school_code, major_name, grade);

-- ============================================================
-- 2. compiler_build — 构建记录
-- ============================================================
CREATE TABLE IF NOT EXISTS compiler_build (
    build_id         TEXT PRIMARY KEY,
    compiler_version TEXT NOT NULL,
    profile          TEXT NOT NULL,
    profile_version  TEXT NOT NULL,
    sha256           TEXT NOT NULL,
    schema_version   TEXT NOT NULL DEFAULT '1.0',
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ============================================================
-- 3. artifact — 构建产物 + 文件溯源
-- ============================================================
CREATE TABLE IF NOT EXISTS artifact (
    artifact_id      TEXT PRIMARY KEY,
    program_id       TEXT NOT NULL REFERENCES program_identity(program_id),
    build_id         TEXT NOT NULL REFERENCES compiler_build(build_id),
    source_file      TEXT NOT NULL,
    sha256           TEXT NOT NULL,
    file_size        INTEGER,
    mime_type        TEXT,
    source_url       TEXT,
    download_time    TEXT,
    compiled_json_path TEXT,
    is_canonical     INTEGER DEFAULT 0,
    schema_version   TEXT NOT NULL DEFAULT '1.0',
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_artifact_program ON artifact(program_id);
CREATE INDEX IF NOT EXISTS idx_artifact_sha256 ON artifact(sha256);

-- ============================================================
-- 4. training_program — 索引视图
-- ============================================================
CREATE TABLE IF NOT EXISTS training_program (
    artifact_id      TEXT PRIMARY KEY REFERENCES artifact(artifact_id),
    program_id       TEXT NOT NULL REFERENCES program_identity(program_id),
    total_credits    REAL,
    course_count     INTEGER,
    module_count     INTEGER,
    data_schema      TEXT NOT NULL DEFAULT '1.0',
    compiler_schema  TEXT NOT NULL DEFAULT '0.1.0',
    rule_schema      TEXT NOT NULL DEFAULT '2026.1',
    json_path        TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'COMPILED',
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_tp_program ON training_program(program_id);
CREATE INDEX IF NOT EXISTS idx_tp_status ON training_program(status);

-- ============================================================
-- 5. quality_report — KQA 结果
-- ============================================================
CREATE TABLE IF NOT EXISTS quality_report (
    report_id        TEXT PRIMARY KEY,
    artifact_id      TEXT NOT NULL REFERENCES artifact(artifact_id),
    program_id       TEXT NOT NULL REFERENCES program_identity(program_id),
    score            INTEGER NOT NULL,
    quality_status   TEXT NOT NULL,
    confidence_level TEXT NOT NULL,
    blocking_issues  INTEGER DEFAULT 0,
    issues_json      TEXT,
    schema_version   TEXT NOT NULL DEFAULT '1.0',
    graded_at        TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_qr_program ON quality_report(program_id);
CREATE INDEX IF NOT EXISTS idx_qr_status ON quality_report(quality_status);

-- ============================================================
-- 6. promotion_event — 状态迁移日志 (IMMUTABLE)
-- ============================================================
CREATE TABLE IF NOT EXISTS promotion_event (
    event_id         TEXT PRIMARY KEY,
    program_id       TEXT NOT NULL REFERENCES program_identity(program_id),
    artifact_id      TEXT NOT NULL REFERENCES artifact(artifact_id),
    from_status      TEXT NOT NULL,
    to_status        TEXT NOT NULL,
    gate             TEXT NOT NULL,
    reason           TEXT DEFAULT '',
    operator         TEXT DEFAULT 'ADE_PIPELINE',
    quality_policy   TEXT NOT NULL DEFAULT '1.0',
    schema_version   TEXT NOT NULL DEFAULT '1.0',
    approved_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_pe_program ON promotion_event(program_id);
CREATE INDEX IF NOT EXISTS idx_pe_approved ON promotion_event(approved_at);

-- ============================================================
-- 7. build_manifest — 批量导入元数据
-- ============================================================
CREATE TABLE IF NOT EXISTS build_manifest (
    build_id              TEXT PRIMARY KEY,
    compiler_version      TEXT NOT NULL,
    source_count          INTEGER NOT NULL,
    success_count         INTEGER NOT NULL,
    failed_count          INTEGER DEFAULT 0,
    source_snapshot_hash  TEXT,
    manifest_hash         TEXT NOT NULL,
    projection_version    TEXT NOT NULL DEFAULT '1.0',
    created_at            TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ============================================================
-- _projection_meta — 投影版本跟踪
-- ============================================================
CREATE TABLE IF NOT EXISTS _projection_meta (
    key             TEXT PRIMARY KEY,
    value           TEXT NOT NULL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Bootstrap projection version
INSERT OR REPLACE INTO _projection_meta (key, value) VALUES ('projection_version', '1.0');
INSERT OR REPLACE INTO _projection_meta (key, value) VALUES ('generated_at', datetime('now'));
INSERT OR REPLACE INTO _projection_meta (key, value) VALUES ('data_schema', '1.0');
INSERT OR REPLACE INTO _projection_meta (key, value) VALUES ('compiler_schema', '0.1.0');
INSERT OR REPLACE INTO _projection_meta (key, value) VALUES ('rule_schema', '2026.1');

-- ============================================================
-- Record migration
-- ============================================================
INSERT INTO _migrations (version, filename) VALUES (2, '0002_knowledge_db.sql');

# ADR-0015: Knowledge Database Persistence Model

- **Status**: Accepted
- **Frozen**: Yes — M4.2 implementation baseline
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: ADR-0007 (SQLite Schema)
- **Related**: ADR-0011 (Identity), ADR-0013 (Lifecycle), ADR-0014 (Quality Gates)

---

## Context

ADE 已经建立了从 Compiler → Identity → KQA → Promotion 的完整知识管线。下一步需要将可信的 Academic Knowledge 持久化，使 Rule Engine、Matcher、Audit 可以直接查询。

ADR-0007 设计了 8 张表的 SQLite Schema，但那是基于"培养方案数据库"的视角——把存储作为核心。现在架构已经演进：JSON 是 Canonical Source of Truth，SQLite 是 Queryable Projection。

**核心矛盾：存储模型 vs. 知识管线模型。**

## Decision

### 原则 1: JSON = Source of Truth, SQLite = Queryable Projection

```
┌──────────────────────────────────────┐
│  JSON (Canonical Knowledge Artifact) │
│  - Source of Truth                   │
│  - Git versioned                     │
│  - Immutable once compiled           │
│  - Full fidelity (IR + validation)   │
├──────────────────────────────────────┤
│  SQLite (Queryable Projection)       │
│  - Index / fast query                │
│  - Can be rebuilt from JSON anytime  │
│  - NOT the authority                 │
│  - Stores derived fields for query   │
└──────────────────────────────────────┘
```

**永远不要反过来**——SQLite 不可以独立于 JSON 存在。数据库迁移如果出错，从 JSON 重建即可。

### 原则 2: 七张核心表，不是几十张

M4.2 MVP 只需要 7 张表。

```sql
-- ═══ 1. program_identity ═══
-- 存实体身份，永不改变
CREATE TABLE program_identity (
    program_id       TEXT PRIMARY KEY,    -- SHA256[:16] per ADR-0013
    school_code      TEXT NOT NULL,
    college_name     TEXT,
    major_name       TEXT NOT NULL,
    grade            TEXT NOT NULL,
    effective_year   TEXT NOT NULL,
    schema_version   TEXT NOT NULL DEFAULT '1.0',
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

-- ═══ 2. compiler_build ═══
-- 每次编译的记录，独立于 program
CREATE TABLE compiler_build (
    build_id         TEXT PRIMARY KEY,    -- hash(compiler_version + profile + timestamp)
    compiler_version TEXT NOT NULL,
    profile          TEXT NOT NULL,
    profile_version  TEXT NOT NULL,
    sha256           TEXT NOT NULL,       -- of the compiled JSON output
    schema_version   TEXT NOT NULL DEFAULT '1.0',
    created_at       TEXT NOT NULL
);

-- ═══ 3. artifact ═══
-- 一个 program 可以有多个 artifact
-- 记录原始文件完整信息，用于版本溯源
CREATE TABLE artifact (
    artifact_id      TEXT PRIMARY KEY,    -- hash(source_file + sha256)
    program_id       TEXT NOT NULL REFERENCES program_identity(program_id),
    build_id         TEXT NOT NULL REFERENCES compiler_build(build_id),
    source_file      TEXT NOT NULL,       -- original PDF/DOCX filename
    sha256           TEXT NOT NULL,       -- of the source file content
    file_size        INTEGER,             -- bytes
    mime_type        TEXT,                -- application/pdf | application/vnd.openxmlformats...
    source_url       TEXT,                -- original download URL (for audit trail)
    download_time    TEXT,                -- when the source file was acquired
    compiled_json_path TEXT,              -- path to compiled JSON on disk
    is_canonical     INTEGER DEFAULT 0,
    created_at       TEXT NOT NULL
);

-- ═══ 4. training_program ═══
-- 编译产物元数据索引
CREATE TABLE training_program (
    artifact_id      TEXT PRIMARY KEY REFERENCES artifact(artifact_id),
    program_id       TEXT NOT NULL REFERENCES program_identity(program_id),
    total_credits    REAL,
    course_count     INTEGER,
    module_count     INTEGER,
    schema_version   TEXT NOT NULL DEFAULT '1.0',
    status           TEXT NOT NULL,        -- READY_FOR_AUDIT | VALIDATED_WITH_WARNING | ...
    created_at       TEXT NOT NULL
);

-- ═══ 5. quality_report ═══
-- KQA 结果，per artifact
CREATE TABLE quality_report (
    report_id        TEXT PRIMARY KEY,     -- hash(artifact_id + graded_at)
    artifact_id      TEXT NOT NULL REFERENCES artifact(artifact_id),
    program_id       TEXT NOT NULL REFERENCES program_identity(program_id),
    score            INTEGER NOT NULL,
    quality_status   TEXT NOT NULL,        -- READY | ACCEPT_WITH_WARNING | REVIEW_REQUIRED
    confidence_level TEXT NOT NULL,        -- high | medium | low
    blocking_issues  INTEGER DEFAULT 0,
    issues_json      TEXT,                 -- full issue list as JSON
    graded_at        TEXT NOT NULL
);

-- ═══ 6. promotion_event ═══
-- 状态迁移历史（IMMUTABLE — INSERT only, no UPDATE, no DELETE）
-- 最终状态由 event replay 得到，不存储 current_status
CREATE TABLE promotion_event (
    event_id         TEXT PRIMARY KEY,     -- hash(program_id + from_status + to_status + timestamp)
    program_id       TEXT NOT NULL REFERENCES program_identity(program_id),
    artifact_id      TEXT NOT NULL REFERENCES artifact(artifact_id),
    from_status      TEXT NOT NULL,        -- COMPILED | VALIDATED | KQA_COMPLETED | ...
    to_status        TEXT NOT NULL,        -- PROMOTED | RULE_ENGINE_READY | REVIEW_REQUIRED
    gate             TEXT NOT NULL,        -- READY | ACCEPT_WITH_WARNING | REVIEW_REQUIRED
    quality_policy   TEXT NOT NULL,        -- policy version, e.g. "1.0" per ADR-0014
    approved_at      TEXT NOT NULL,
    approved_by      TEXT DEFAULT 'ADE_PIPELINE',
    schema_version   TEXT NOT NULL DEFAULT '1.0'
);

-- IMMUTABLE constraint: no UPDATE or DELETE on promotion_event.
-- Application-layer enforcement: INSERT-only, only SELECT allowed.
-- To "revise" a promotion decision → INSERT a new event with a corrected status.

-- ═══ 7. build_manifest ═══
-- 每次批量导入的元数据记录 — 回答"这批培养方案是什么时候用什么Compiler导入的"
CREATE TABLE build_manifest (
    build_id         TEXT PRIMARY KEY,    -- hash(compiler_version + timestamp + manifest_hash)
    compiler_version TEXT NOT NULL,
    source_count     INTEGER NOT NULL,    -- JSON 文件总数
    success_count    INTEGER NOT NULL,    -- 成功导入数
    failed_count     INTEGER DEFAULT 0,   -- 失败数
    manifest_hash    TEXT NOT NULL,       -- 所有 source JSON sha256 的聚合 hash
    projection_version TEXT NOT NULL DEFAULT '1.0',
    created_at       TEXT NOT NULL
);
```

### 原则 3: promotion_event 是 Event Sourcing 日志，不是状态字段

每次状态迁移都是一条不可变日志——**禁止 UPDATE，禁止 DELETE，只能 INSERT**。

最终状态由 event replay 得到：

```python
def current_status(program_id: str) -> str:
    events = db.execute(
        "SELECT to_status FROM promotion_event WHERE program_id = ? ORDER BY approved_at",
        [program_id]
    ).fetchall()
    return events[-1]["to_status"] if events else "COMPILED"
```

不要：

```sql
-- ❌ 错误设计
UPDATE program SET status = 'READY' WHERE id = ?
```

而要：

```sql
-- ✅ Event Sourcing
INSERT INTO promotion_event (from_status, to_status, ...) VALUES ('KQA_COMPLETED', 'PROMOTED', ...)
```

以后 Audit Engine 需要回答：

> "这个护理学培养方案什么时候被认定为 RULE_ENGINE_READY？基于哪个质量策略？"

答案来自 promotion_event 的历史记录，不是来自 quality_report.score 的重新计算。

### 原则 4: JSON Path 是唯一的 Canonical Artifact 引用

`training_program` 表不存编译后的 JSON 内容——只存路径引用和统计字段（course_count, module_count）。完整 JSON 始终在文件系统，Git 版本管理。

### 原则 5: schema_version 三层分离

`schema_version` 不是单一数字，而是三层独立版本：

```
data_schema:     JSON 结构版本 (当前: "1.0")
                 — 变更影响: training_program 列的解析方式

compiler_schema: 生成此 JSON 的 Compiler 版本 (当前: "0.1.0")
                 — 同一 data_schema 可由不同 compiler 版本生成

rule_schema:     解释此程序的规则版本 (当前: "2026.1")
                 — 2025 年调整毕业规则 → 只更新 rule_schema，不重新编译
```

**为什么需要三层**：

- `data_schema = 1.0` + `compiler_schema = 0.1`：Compiler 0.1 生成的数据
- `data_schema = 1.0` + `compiler_schema = 0.2`：Compiler 0.2 生成同一数据格式
- `data_schema = 1.0` + `rule_schema = 2027.2`：同一培养方案，2027 年新规则

**表结构更新**：

```sql
CREATE TABLE training_program (
    -- ... existing columns ...
    data_schema      TEXT NOT NULL DEFAULT '1.0',    -- JSON 结构版本
    compiler_schema  TEXT NOT NULL DEFAULT '0.1.0',  -- Compiler 版本
    rule_schema      TEXT NOT NULL DEFAULT '2026.1', -- 规则版本
    -- ...
);
```

### 原则 6: projection_version 独立于 schema_version

SQLite 是 Projection——未来可能改变投影方式（如新增计算字段、索引优化），而不改变底层数据 Schema。

```sql
-- Projection 元数据表（单行）
CREATE TABLE _projection_meta (
    projection_version TEXT PRIMARY KEY,  -- "1.0"
    data_schema        TEXT NOT NULL,     -- 依赖的 data_schema 版本
    created_at         TEXT NOT NULL,
    build_hash         TEXT NOT NULL      -- 整个 SQLite 的校验 hash
);
```

projection_version ≠ schema_version：
- schema_version 描述"培养方案 JSON 长什么样"
- projection_version 描述"SQLite 投影长什么样——哪些字段被索引、哪些计算列被预存"

### 原则 7: Rebuild From Truth — 三个验收案例

**SQLite 可以随时删除并重建，结果必须一致。**

这是 ADR-0015 的基石约束。三个验收案例：

#### Case A: 正常重建 (Rebuild Integrity)

```python
def test_rebuild_integrity():
    original = sqlite_query("SELECT sha256 FROM artifact ORDER BY artifact_id")
    delete_sqlite()
    rebuild_from_json("data/plans/gdmru/")
    rebuilt = sqlite_query("SELECT sha256 FROM artifact ORDER BY artifact_id")
    assert original == rebuilt, "Rebuild must produce identical artifact records"
```

#### Case B: 顺序无关 (Order Independence)

```python
def test_rebuild_order_independent():
    import random
    files = list_json_files("data/plans/gdmru/")
    results = []

    for _ in range(3):
        random.shuffle(files)
        delete_sqlite()
        rebuild_from_files(files)  # same files, different order
        results.append(db_hash())
    # All 3 runs → same hash
    assert len(set(results)) == 1, "Import order must not affect projection"
```

防止 `list.append` 导致数据库顺序污染。

#### Case C: 幂等性 (Idempotency)

```python
def test_rebuild_idempotent():
    hashes = []
    for i in range(10):
        delete_sqlite()
        rebuild_from_json("data/plans/gdmru/")
        hashes.append(db_hash())
    # 10 rebuilds → identical result
    assert len(set(hashes)) == 1, "Rebuild must be deterministic"
```

类似 Compiler 的 Reproducible Build，形成上下游一致的确定性链：

```
PDF → Compiler → JSON (deterministic)  ← ADR-0005
JSON → SQLite → Projection (deterministic) ← ADR-0015
```

#### Case D: Partial Failure Recovery

```python
def test_partial_failure_rollback():
    # Import 35 JSONs, inject failure at #20
    # Result: ALL or NOTHING — no partial state
    with sqlite.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            for i, json_file in enumerate(files):
                import_one(conn, json_file)
                if i == 20:
                    raise RuntimeError("simulated failure")
            conn.execute("COMMIT")
        except:
            conn.execute("ROLLBACK")

    # After rollback: database is empty (before first import) or fully imported
    count = query("SELECT COUNT(*) FROM program_identity")
    assert count == 0 or count == 35, f"Partial state: {count}/35 — must be all or nothing"
```

半知识库状态是毕业审核系统不可接受的——要么全有，要么全无。

### M4.3+ Repository Interface（提前冻结）

Rule Engine 不应该直接查 SQLite。应该通过 Repository Interface：

```python
class KnowledgeRepository:
    """M4.3+ 使用的查询接口 — 隔离 SQLite 实现细节."""

    def get_training_program(
        self, school_code: str, major: str, grade: str
    ) -> dict:
        """返回聚合视图，而非原始 SQL 行."""
        return {
            "program_id": "a1b2c3d4e5f6a7b8",
            "status": "RULE_ENGINE_READY",
            "artifact": {
                "sha256": "0c7b63871b74",
                "compiler_version": "0.1.0",
            },
            "quality": {
                "score": 95,
                "quality_status": "READY",
            },
            "schema": {
                "data_schema": "1.0",
                "rule_schema": "2026.1",
            },
        }

    def list_audit_ready(self) -> list[dict]:
        """所有可直接进入 Audit Engine 的程序."""
        ...

    def get_promotion_history(self, program_id: str) -> list[dict]:
        """Replay promotion events."""
        ...
```

### M4.2 实现优先级

```
1. SQLite migration system    ← _migrations 表 + init_db()
2. Repository layer (stub)    ← KnowledgeRepository 空实现
3. JSON loader                ← 读 data/plans/gdmru/*.json
4. Projection builder         ← JSON → 7 表 INSERT
5. Rebuild tests (A/B/C/D)    ← 四案例全部验证
6. 35 programs import         ← 实际数据导入
7. Acceptance suite           ← 12 项验收检查
```

**先打通确定性链，再写业务查询。**

### M4.2 工程约束 (Implementation Mandates)

#### P0-01: Repository 层是唯一数据库入口

**ADE 内任何模块（Rule Engine、Matcher、Audit）禁止直接访问 SQLite。**

统一通过 Repository Interface：

```python
class TrainingProgramRepository:
    def get_program(self, program_id: str) -> dict: ...
    def list_ready_programs(self) -> list[dict]: ...
    def find_by_major(self, school: str, major: str, grade: str) -> dict: ...
    def get_module(self, program_id: str, module_name: str) -> dict: ...
    def get_course(self, program_id: str, course_code: str) -> dict: ...

class ArtifactRepository:
    def get_artifact(self, artifact_id: str) -> dict: ...
    def list_by_program(self, program_id: str) -> list[dict]: ...

class QualityRepository:
    def get_quality(self, program_id: str) -> dict: ...
    def list_issues(self, program_id: str) -> list[dict]: ...

class PromotionRepository:
    def get_history(self, program_id: str) -> list[dict]: ...
    def current_status(self, program_id: str) -> str: ...
```

以后换 PostgreSQL 或 DuckDB，只改 Repository 实现，不改业务层。

#### P0-02: Projection Builder 是纯函数

```
Input:  TrainingProgram JSON[]
Output: Projection Database
```

**v0.1 不允许增量导入。** 流程：

```
Delete Projection → Rebuild → Swap
```

这保证了 Rebuild 的 Deterministic 性质。增量导入留到 v0.2。

#### P0-03: Rule Engine Repository Contract 提前冻结

Rule Engine 开始前，`TrainingProgramRepository` 的接口冻结为 Contract。Rule Engine 只依赖 Repository Interface，不依赖 SQLite 实现。

Rule Engine 代码中 **禁止** `import sqlite3`、`import SQLAlchemy Session`，只能 `import KnowledgeRepository`。

#### P1-01: build_manifest 增加 source_snapshot_hash

```sql
ALTER TABLE build_manifest ADD COLUMN source_snapshot_hash TEXT;
```

计算方式：

```
所有 artifact.sha256 → sort() → sha256(concat) → batch_hash
```

整个 Knowledge Base 拥有唯一身份——比较 batch_hash 即可判断是否为同一批知识。

#### P1-02: Projection Builder 增加 Dry Run

```
ade projection build    ← 写入数据库
ade projection verify   ← 验证现有投影完整性
ade projection rebuild  ← 删除 + 重建
ade projection dry-run  ← 验证但不写入 (CI)
```

Dry Run 在 CI 中验证 JSON → Projection 合法性，不写数据库。

### Definition of Done (M4.2)

```
M4.2 完成的代码中:

  ✅ 所有模块不 import sqlite3 (除 Knowledge DB package 本身)
  ✅ 所有模块不 import SQLAlchemy Session
  ✅ Rule Engine / Matcher / Audit 只 import Repository Interface
  ✅ Projection Builder 是纯函数 (Input → Output)
  ✅ Rebuild 四案例全部通过 (A/B/C/D)
  ✅ batch_hash 可复现 (sort + concat + sha256)
```

### ADE 演化阶段

```
Stage 0: PDF Parser
Stage 1: Compiler
Stage 2: Knowledge Infrastructure  ← 当前 (M4.2)
Stage 3: Decision Engine           ← M4.3-M6
Stage 4: Academic Copilot          ← M7+
```

```
M4.2 Knowledge Database

Input: 35 TrainingProgram JSON + Registry Manifest

Process:
  Identity Resolve      → program_identity INSERT (dedup by identity_key)
  Artifact Register     → artifact + compiler_build INSERT
  KQA Persist           → quality_report INSERT
  Promotion Persist     → promotion_event INSERT (IMMUTABLE)
  SQLite Projection     → VIEW: queryable_programs

Acceptance:
  ✅ 35 programs imported (program_identity rows = 35)
  ✅ program_identity dedup correct (同一 school+major+grade 不重复)
  ✅ artifact sha256 stored + file metadata (size, mime_type, source_url)
  ✅ data_schema / compiler_schema / rule_schema 三层分离存储
  ✅ _projection_meta 表存在，projection_version 独立于 schema_version
  ✅ KQA report queryable (quality_report JOIN artifact)
  ✅ promotion history immutable (0 UPDATE, 0 DELETE)
  ✅ Rebuild Case A: 正常重建 — result identical
  ✅ Rebuild Case B: 顺序无关 — 3 random shuffles all same hash
  ✅ Rebuild Case C: 幂等 — 10 rebuilds all same result
  ✅ DB hash deterministic — Compiler Reproducible Build 的 SQLite 对应
```

### 核心查询

```sql
-- 查询所有可进入 Rule Engine 的程序
SELECT pi.*, qr.score
FROM program_identity pi
JOIN quality_report qr ON pi.program_id = qr.program_id
JOIN artifact a ON qr.artifact_id = a.artifact_id AND a.is_canonical = 1
WHERE qr.quality_status = 'READY';

-- 查询某个程序的完整历史
SELECT pe.*
FROM promotion_event pe
WHERE pe.program_id = ?
ORDER BY pe.approved_at;
```

## Consequences

**正面**：
- JSON 始终是权威——SQLite 可以随时从 JSON 重建，消除数据库迁移风险
- promotion_event 不可变日志——每一次状态变更可追溯
- 6 张表足够支撑 M4-M6——不需要预先设计课程细节表
- 表结构与 ADR-0011~0014 的领域模型一一对应——不引入额外的概念映射

**负面**：
- JSON Path 引用依赖文件系统一致性——路径变更需要同步更新
- quality_report 的 issues_json 是 JSON blob——结构化查询问题列表需要额外处理
- 需要维护 JSON → SQLite 的导入逻辑——双向同步的复杂度

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 在 SQLite 中直接存储编译后的完整 JSON | 数据库膨胀（一个培养方案 JSON 可达 50KB+），Git diff 只能在文件系统 |
| 8+ 张表（含 courses/aliases/substitutes） | 课程级数据是 Rule Engine 的输入，不是 Registry 的职责。预留到 M5 |
| 不设计 promotion_event 表 | 无法回答"何时被认定可信"——审计失效 |
| 让 SQLite 成为 Source of Truth | 迁移风险——JSON 作为不可变 SnapShot 远比 SQL Migration 安全 |
| artifact 不存 file_size/mime_type/source_url | 无法区分"同名不同内容"的 PDF 替换——sha256 是唯一可靠的版本指纹 |
| promotion_event 允许 UPDATE | Event Sourcing 的核心：历史不可改。修正 = INSERT 新 event |

## Post-M4.2: Next Stage Roadmap

```
M4.2 Knowledge DB (当前)
  ↓
M4.3 Rule Engine — CEL 规则解析 + 执行
  ↓
M4.4 Course Ontology — 课程标准化 + 别名 + 替代关系
  ↓
M5 Matcher — 学生成绩 × 培养方案 首次连接
  ↓
M6 Audit Engine — 毕业审核 (reason + evidence + provenance)
  ↓
Snapshot API — 对外暴露的 Student Snapshot
```

**不要跳过 Rule Engine 直接进 Matcher**——Matcher 是两个稳定输入（Transcript + TrainingProgram）的首次碰撞。如果 Rule Layer 不稳定，Matcher 会不断返工。

## References

- [ADR-0007: SQLite Schema (superseded)](./ADR-0007-sqlite-schema.md)
- [ADR-0011: Program Identity](./ADR-0011-training-program-identity-dedup.md)
- [ADR-0013: Identity Lifecycle](./ADR-0013-program-identity-lifecycle.md)
- [ADR-0014: KQA Confidence Policy](./ADR-0014-kqa-confidence-policy.md)

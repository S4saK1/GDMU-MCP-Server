# ADR-0013: Program Identity Lifecycle

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0011 (Program Identity & Dedup), ADR-0009 (Compiler Implementation Contract)

---

## Context

ADR-0011 定义了 TrainingProgram Identity 的复合键模型。但 Identity 不仅是一个去重工具——它有自己的生命周期。

当前链路中，Program、Artifact、CompilerBuild、Manifest 之间的关系是隐式的：

- 升级 Compiler 版本后，旧 TrainingProgram 的 provenance 丢失
- SQLite 主键未与 Identity 对齐——用自增 ID 而非 program_id
- 版本演进（v1 → v2）没有明确的 artifact 继承关系
- 同一个 TrainingProgram 的不同构建之间没有"canonical artifact"概念

**核心问题：Program Identity 需要自己的生命周期规则，确保 ADE 在 Compiler/Profile/Schema 升级时不会丢失历史决策的 provenance。**

## Decision

### 1. Program Identity → program_id (确定性 hash)

ProgramIdentity 不使用字符串拼接作为 key，而是通过确定性 hash 生成 `program_id`。

```python
@dataclass(frozen=True)
class ProgramIdentity:
    school_code: str
    college_name: Optional[str]
    major_name: str
    grade: str
    effective_year: str
    schema_version: str

    def hash(self) -> str:
        """Deterministic hash → program_id for SQLite PK."""
        canonical = f"{self.school_code}:{self.college_name or '_'}:{self.major_name}:{self.grade}:{self.effective_year}"
        return hashlib.sha256(canonical.encode()).hexdigest()[:16]
```

**program_id 成为 SQLite 主键**，不再用自动生成的整数 ID。

每个表引用 TrainingProgram 时使用 `program_id TEXT PRIMARY KEY`。

### 2. 四层实体生命周期

```
┌─────────────────────────────────────────┐
│  Layer 1: ProgramIdentity               │
│  - 永不改变（复合键冻结）                  │
│  - program_id = hash(复合键)             │
│  - 创建时间: 首次 Compiler 生成 IR       │
│  - 删除: 仅当培养方案作废（软删除）        │
├─────────────────────────────────────────┤
│  Layer 2: ArtifactRecord                │
│  - 可追加，不可修改                       │
│  - artifact_id = hash(source_file + sha256)
│  - 同一 Identity 下可有多 Artifact       │
│  - Canonical Artifact: 最新通过 KQA 的   │
├─────────────────────────────────────────┤
│  Layer 3: CompilerBuild                 │
│  - 每次编译产生一个 Build                │
│  - 记录 compiler_version + profile      │
│  - Build 绑定到 Artifact                 │
│  - 历史 Build 不可变                     │
├─────────────────────────────────────────┤
│  Layer 4: Manifest Entry                │
│  - Registry 中的可查询视图               │
│  - 聚合一个 ProgramIdentity + 所有 Artifacts
│  - KQA score 是 Manifest 的属性          │
│  - Manifest 随新 Artifact 自动更新       │
└─────────────────────────────────────────┘
```

### 3. 升级安全规则

| 升级类型 | 对历史 TrainingProgram 的影响 | 新 program_id? |
|----------|------------------------------|----------------|
| Compiler 版本升级 (0.1.0 → 0.2.0) | 无影响——旧 Build 保留，新 Build 产生新 Artifact | ❌ 同一 program_id |
| Layout Profile 版本升级 (v1.0 → v1.1) | 无影响——旧 Build 引用 v1.0，新 Build 引用 v1.1 | ❌ 同一 program_id |
| Schema Version 升级 (1.0 → 2.0) | **有影响**——schema_version 是复合键的一部分 | ✅ 新 program_id |
| 培养方案实质修订 (2023 v1 → 2023 v2) | 同一 Identity，不同 Artifact | ❌ 同一 program_id |
| 学校代码变更 (合并/分立) | 新学校 → 新 Identity | ✅ 新 program_id |

关键约束：**只有 Schema 不兼容变更才产生新的 program_id**。编译器升级、Profile 改进等不影响 Identity。

### 4. Canonical Artifact（规范构建产物）

一个 ProgramIdentity 下可以有多个 Artifact。ADE 需要知道"当前应该用哪个"。

规则：
```
Canonical Artifact = 最新通过 KQA (score ≥ 70) 的 Artifact
如果多个 Artifact 都通过 KQA → 取 compiler_version 最新者
如果所有 Artifact 都未通过 KQA → 无 Canonical，状态标记为 NEEDS_REVIEW
```

```python
@dataclass
class ProgramEntry:
    identity: ProgramIdentity
    artifacts: list[ArtifactRecord] = field(default_factory=list)
    kqa_results: dict[str, KQAResult] = field(default_factory=dict)

    @property
    def canonical_artifact(self) -> Optional[ArtifactRecord]:
        qualified = [
            a for a in self.artifacts
            if self.kqa_results.get(a.artifact_id) and
            self.kqa_results[a.artifact_id].score >= 70
        ]
        if not qualified:
            return None
        # Highest compiler_version wins
        return max(qualified, key=lambda a: a.compiler_version)
```

### 5. Snapshot Metadata 冻结

Snapshot 的完整实现在 M6 阶段，但 metadata schema **现在冻结**，确保后续所有构建产物携带一致的元数据头。

```json
{
  "snapshot_metadata": {
    "snapshot_version": "1.0",
    "program_id": "a1b2c3d4e5f6a7b8",
    "program_identity": {
      "school_code": "gdmru",
      "college_name": "护理学院",
      "major_name": "护理学",
      "grade": "2023",
      "effective_year": "2023",
      "schema_version": "1.0"
    },
    "artifact": {
      "artifact_id": "build_0001",
      "source_file": "护理学2023版.pdf",
      "sha256": "0c7b63871b74",
      "compiler_version": "0.1.0",
      "profile": "layout_001",
      "profile_version": "1.0.0"
    },
    "kqa": {
      "score": 92,
      "confidence_level": "high"
    },
    "generated_by": "ADE v0.1.0",
    "generated_at": "2026-08-04T19:00:00+08:00"
  }
}
```

此 metadata 是所有 Snapshot（graduation/risk/reason/evidence）的公共头。
后续 M6 只需追加业务字段，不需要改 Schema。

### 6. SQLite Schema 对齐

ADR-0007 的 SQLite Schema 需要调整主键：

```sql
-- 之前 (ADR-0007)
CREATE TABLE training_plans (
    plan_id TEXT PRIMARY KEY,  -- 自增或手动指定
    ...
);

-- 之后 (ADR-0013)
CREATE TABLE training_programs (
    program_id TEXT PRIMARY KEY,  -- = ProgramIdentity.hash()
    school_code TEXT NOT NULL,
    college_name TEXT,
    major_name TEXT NOT NULL,
    grade TEXT NOT NULL,
    effective_year TEXT NOT NULL,
    schema_version TEXT NOT NULL DEFAULT '1.0',
    status TEXT NOT NULL,           -- READY_FOR_AUDIT | VALIDATED_WITH_WARNING | ...
    kqa_score INTEGER,
    kqa_confidence TEXT,            -- high | medium | low
    canonical_artifact_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE program_artifacts (
    artifact_id TEXT PRIMARY KEY,   -- = hash(source_file + sha256)
    program_id TEXT NOT NULL REFERENCES training_programs(program_id),
    source_file TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    compiler_version TEXT NOT NULL,
    profile TEXT NOT NULL,
    profile_version TEXT NOT NULL,
    is_canonical INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);
```

## Consequences

**正面**：
- `program_id` 是确定性 hash——同一复合键永远生成同一 ID，无需中心注册服务
- Compiler 升级不破坏历史 provenance——旧 Build 的 compiler_version 保留在 artifact 记录中
- Schema 不兼容变更产生新 program_id——旧程序不会被意外覆盖
- Canonical Artifact 规则明确——Audit Engine 不需要猜测"用哪个培养方案"
- Snapshot Metadata 提前冻结——M6 工作不会因为 metadata 设计而阻塞

**负面**：
- program_id 作为 hash 不可读——人工调试时需要查表反查 identity 字段
- Canonical Artifact 规则依赖 KQA score——KQA 误报可能导致合法程序被降为非 canonical
- Artifact 数量增长需要管理——每个 Compiler 版本升级都可能为 35 个程序各创建 1 个新 Artifact

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| program_id 使用自增整数 | 跨环境不一致——开发环境和生产环境的同一程序 ID 不同。hash 确保可复现 |
| program_id 使用可读字符串拼接 | 字符集、空格、特殊字符容易导致不一致。hash 避免编码问题 |
| 不区分 Canonical Artifact | Audit Engine 需要自己决定用哪个 artifact——增加决策复杂度和出错风险 |
| Snapshot Metadata 等到 M6 再设计 | 迟设计 = 前期所有构建产物缺少元数据头，后续补录成本高 |

## References

- [ADR-0007: SQLite Schema](./ADR-0007-sqlite-schema.md)
- [ADR-0011: Program Identity & Dedup](./ADR-0011-training-program-identity-dedup.md)
- [ADR-0012: Knowledge Quality Assurance](./ADR-0012-knowledge-quality-assurance.md)

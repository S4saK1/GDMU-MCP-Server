# ADR-0011: TrainingProgram Identity & Deduplication

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Related**: ADR-0005 (ADE Identity), ADR-0006 (Compiler MVP), ADR-0009 (Compiler Implementation Contract)

---

## Context

M4.0 Knowledge Intake audit 发现：编译器处理 38 个 PDF 输入，但 registry 中实际只存在 35 个唯一 TrainingProgram。3 个重复来自：

| 编译条目 1 | 编译条目 2 | 根因 |
|-----------|-----------|------|
| `nursing.pdf` (PASS) | `护理学2023版.pdf` (PASS) | 同一培养方案的英文/中文文件名 |
| `clinical.pdf` (WARNING) | `临床医学2023版.pdf` (WARNING) | 同上 |
| `english.pdf` (WARNING) | `英语2023版.pdf` (WARNING) | 同上 |

这暴露了一个架构漏洞：**ADE 当前把 Compiler Artifact 等同于 Program Identity**。

如果持续这个假设：
- Registry 数量虚高——`batch_report.passed: 5` 实际只有 4 个唯一程序
- Audit Engine 后续可能对同一培养方案加载重复规则
- 毕业审核的 Provenance 不可信——"基于哪个培养方案？"没有唯一答案

更一般地，同一 TrainingProgram 可能存在多种 artifact 来源：
- 同一 PDF 的不同文件名（中/英文、带/不带年份后缀）
- PDF 重复上传（官网镜像、多个下载入口）
- 同一培养方案的 PDF 版和 Word 版各编译一次
- 版本修订：`护理学2023-v1` 和 `护理学2023-v2`

## Decision

### 核心原则

**TrainingProgram Identity 不由文件决定。Identity 是一个复合键。**

```yaml
TrainingProgramIdentity:
  school_code:    "gdmru"          # ADR-0005 定义
  college_name:   "护理学院"        # 可为 null（部分 PDF 不含学院信息）
  major_name:     "护理学"          # 标准中文名
  grade:          "2023"           # 入学年级
  effective_year: "2023"           # 培养方案生效年份（默认 = grade）
  schema_version: "1.0"            # IR schema 版本
```

**Artifact 属于 Identity 的下层产物：**

```
TrainingProgram Identity
├── Artifact A: nursing.pdf     → Compiler Build #1 → SHA256 aaa
├── Artifact B: 护理学2023.pdf   → Compiler Build #2 → SHA256 bbb
└── Artifact C: 护理学2023.docx  → Compiler Build #3 → SHA256 ccc
```

### 身份判定规则（Dedup Logic）

```
当 compiler 返回编译结果时：
  1. 从 IR/AST 提取 identity 字段（school, major, grade）
  2. 计算 identity_key = f(school_code, college_name, major_name, grade, effective_year, schema_version)
  3. 若 identity_key 已存在于 registry：
     → 此为同一 TrainingProgram 的额外 artifact
     → 不新建 program entry，追加 artifact 记录
  4. 若 identity_key 不存在：
     → 新建 program entry
```

### 身份 vs. 产物的关系模型

```
┌─────────────────────────────────────┐
│     TrainingProgram Entity          │
│  program_id: "nursing_2023"         │
│  major: "护理学", grade: "2023"     │
│  school: "gdmru"                    │
├─────────────────────────────────────┤
│            Artifacts                │
│  ┌─────────────────────────────┐    │
│  │ artifact_id: "build_001"    │    │
│  │ source: "nursing.pdf"       │    │
│  │ sha256: "0c7b63871b74"      │    │
│  │ compiler_version: "0.1.0"   │    │
│  │ profile: "layout_001"       │    │
│  │ created_at: 2026-08-04T09:15│    │
│  └─────────────────────────────┘    │
│  ┌─────────────────────────────┐    │
│  │ artifact_id: "build_002"    │    │
│  │ source: "护理学2023版.pdf"   │    │
│  │ sha256: "0c7b63871b74"      │    │
│  │ compiler_version: "0.1.0"   │    │
│  │ profile: "layout_001"       │    │
│  │ created_at: 2026-08-04T09:20│    │
│  └─────────────────────────────┘    │
└─────────────────────────────────────┘
```

注意：两个 artifact 的 sha256 相同（`0c7b63871b74`）——意味着同一个 PDF 内容，仅文件名不同。这是最强的"相同实体"信号。

### Provenance 契约

Audit Engine 回答毕业审核时必须引用的是 **artifact SHA256**，不是 program_id：

> "基于广东医科大学护理学专业 2023 级培养方案，Compiler 0.1.0 构建产物 SHA256 `0c7b63871b74`"

而不是：

> "基于 nursing_2023"

### Registry Manifest 支持

Manifest 结构（已在 M4.0 Audit 中实现）支持此模型：

```json
{
  "program_id": "nursing_2023",
  "major": "护理学",
  "grade": "2023",
  "status": "READY_FOR_AUDIT",
  "training_program": {
    "path": "data/plans/gdmru/护理学_2023_v1.json",
    "sha256": "0c7b63871b74"
  },
  "compiler_build": {
    "profile": "layout_001",
    "profile_version": "1.0.0"
  }
}
```

## Consequences

**正面**：

- Registry 统计数据从"编译事件"变为"领域实体"——batch_report 从 `PASS:5` 变为 `READY:4`，准确反映真实状态
- Audit Engine 的 Provenance 可追溯——每个毕业判断可精确到具体 artifact 版本
- 同一培养方案的多个 artifact（PDF 中英文版、重复上传）不会创建重复 program entry
- 版本演进安全：`v1` → `v2` 是同一 Identity 下的两个 artifact，历史审计结果可复现
- Dedup 逻辑在 Registry 层执行，不影响 Compiler 的独立性

**负面**：

- 增加 Identity 判定复杂度——需要从 IR 中提取足够字段构造复合键
- 同名专业但不同学院的边缘情况需要处理（如"临床医学"可能属于不同临床医学院）
- `college_name` 字段在某些 PDF 中缺失——需要 fallback 策略
- 如果以后一个学校存在同名专业但不同培养方案（如"临床医学（5 年制）"和"临床医学（5+3 一体化）"），
  `major_name` 需要携带方向后缀以区分

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 文件名即身份 | 中英文名、大小写、空格差异导致同一方案产生多个 program entry。M4.0 audit 已证实此问题 |
| PDF 内容 Hash 即身份 | 同一 PDF 的正确性无法保证——两个不同时期的 PDF 内容可能不同但描述同一方案版本。Hash 应用于 artifact，不应用于 identity |
| 人工分配 `program_id` | 不可扩展——38 个程序尚可，100+ 程序不可维护。需要程序化判定 |
| 编译时去重 | Compiler 的职责是 PDF → IR → JSON Pipeline，不应承担 identity 管理。Registry 层是最自然的去重点 |

## References

- [ADR-0005: ADE Identity & Scope](./ADR-0005-ade-identity-scope.md)
- [ADR-0006: Compiler MVP](./ADR-0006-compiler-mvp.md)
- [ADR-0009: Compiler Implementation Contract](./ADR-0009-compiler-implementation-contract.md)
- M4.0 Audit 修正记录 (2026-08-04)

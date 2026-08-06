# ADE Phase A — Milestone 0 实施设计

> **定位**：从架构文档到可运行系统的工程转换  
> **日期**：2026-08-04  
> **前提**：ADE v3.0 架构文档、ADR-0005/0006/0007 已 Accepted

---

## 目录

1. [Phase A 目标](#1-phase-a-目标)
2. [第一个 PDF 目标](#2-第一个-pdf-目标)
3. [Compiler Pipeline 实现计划](#3-compiler-pipeline-实现计划)
4. [SQLite 初始化与数据导入](#4-sqlite-初始化与数据导入)
5. [Phase C-F 衔接计划](#5-phase-c-f-衔接计划)
6. [测试数据集设计](#6-测试数据集设计)
7. [验证策略：如何确保审核结果正确](#7-验证策略如何确保审核结果正确)
8. [技术选型与依赖](#8-技术选型与依赖)

---

## 1. Phase A 目标

> **一棵树上结的果子只摘一个——先摘最熟的。**

```
Phase A 交付物：
  ┌─────────────────────────────────────────┐
  │  护理学 2023 版培养方案 JSON              │
  │    ↓                                    │
  │  通过 Schema Validator (V-S01~V-S06)     │
  │    ↓                                    │
  │  导入 SQLite (7 张表数据就位)             │
  │    ↓                                    │
  │  一条命令即可重现整个 Compile → DB 流程    │
  │    ↓                                    │
  │  可重复构建验证：两次运行 → Hash 一致      │
  └─────────────────────────────────────────┘
```

**验收标准**：
1. `python -m compiler compile 护理学2023版.pdf` 执行成功（exit code 0）
2. Schema Validator 全部通过（V-S01~V-S06）
3. SQLite 7 张表中护理学数据就位
4. **Reproducible Build**: 同一 PDF 运行两次，输出 JSON 的 SHA256 一致（除 `compiled_at` 字段）

**不包含**：Matcher、Audit、Snapshot、Knowledge Graph、Execution Graph。（这些在 Phase C-F）

---

## 2. 第一个 PDF 目标

### 2.1 目标文档（v1.1 修订）

**广东医科大学 2023 版 护理学专业 本科培养方案**

| 属性 | 值 |
|------|-----|
| 来源 | 广东医科大学教务处官网或教务系统 |
| 格式 | PDF（可复制文本，非扫描件） |
| 预期结构 | 学院→专业→学制→总学分→模块→课程表→毕业要求 |
| 预期课程数 | 约 40-50 门（4 年制护理学） |
| 预期模块数 | 3-5 个模块组（通识/专业/实践 + 子模块） |
| 选择理由 | 4 年制、课程数适中、结构清晰——Compiler 的 Hello World |

**目标阶梯**：
```
MVP (v0.1):     护理学 2023 版     ← Compiler Hello World
Regression:     临床医学 2023 版    ← 复杂场景验证
Stress:         口腔医学 2023 版    ← 边界案例
```

### 2.2 如果找不到 PDF

**降级方案**：使用已有的培养方案文本 + 手工构造 JSON 作为 Phase A 的第一份数据。

理由：
- 即使没有 PDF，手写第一份 JSON 也是必要的——用于验证 Schema 和 SQLite 结构
- Phase A 的核心交付是"数据就位"，不一定是"Compiler 全自动"
- 手写第一份 → Compiler 第一条测试用例（用于验证 Parser 正确性）

### 2.3 当前现实

**广东医科大官网培养方案页面**：`https://jw.gdmu.edu.cn` → 培养方案栏目。

需要确认：
- PDF 是否包含课程代码列？（通常没有——这是 Parser 的主要挑战）
- 是否有表格结构？（通常有——这是 Parser 的主要抓手）
- 是否为扫描件？（如果教务处的 PDF 是 Word 转的，则可编辑；如果是印刷版扫描，则需 OCR）

---

## 3. Compiler Pipeline 实现计划

### 3.1 文件结构

```
academic-copilot-framework/packages/compiler/
├── __init__.py
├── ocr.py            # PDF/Word → 文本 + 表格
├── parser.py         # 文本 → Token → AST
├── ast_nodes.py      # AST 节点类型定义（dataclass）
├── normalizer.py     # AST → IR（标准化）
├── validator.py      # IR 校验（V-S01~V-S06）
├── compiler.py       # IR → training_program.json + SQLite
├── pipeline.py       # 流水线编排（主入口）
└── cli.py            # 命令行入口：python -m compiler compile input.pdf
```

### 3.2 AST 节点类型定义（`ast_nodes.py`）

```python
from dataclasses import dataclass, field
from typing import Optional

@dataclass
class ASTNode:
    node_type: str          # "module_section" | "course_entry" | ...
    raw_text: str           # PDF 中的原始文本
    parser_confidence: float

@dataclass
class DocumentNode(ASTNode):
    node_type: str = "document"
    school_name: Optional[str] = None
    college_name: Optional[str] = None
    major_name: Optional[str] = None
    grade: Optional[str] = None
    meta: dict = field(default_factory=dict)

@dataclass
class MetaSectionNode(ASTNode):
    node_type: str = "meta_section"
    total_credits: Optional[float] = None
    edu_length: Optional[int] = None
    degree: Optional[str] = None

@dataclass
class ModuleGroupNode(ASTNode):
    node_type: str = "module_group"
    group_name: str = ""

@dataclass
class ModuleSectionNode(ASTNode):
    node_type: str = "module_section"
    module_name: str = ""
    module_type: str = "unknown"  # "required" | "elective" | "practice" | "innovation" | "unknown"
    min_credits: Optional[float] = None
    children: list = field(default_factory=list)

@dataclass
class CourseEntryNode(ASTNode):
    node_type: str = "course_entry"
    course_name: str = ""
    course_code: Optional[str] = None
    credits: Optional[float] = None
    exam_type: str = "unknown"
    recommended_semester: Optional[int] = None

@dataclass
class SpecialRequirementNode(ASTNode):
    node_type: str = "special_requirement"
    req_name: str = ""
    req_detail: str = ""
```

### 3.3 Pipeline 主入口（`pipeline.py` 伪代码）

```python
def compile(input_path: str) -> dict:
    """
    PDF/Word → JSON + SQLite

    返回: {"plan_id": "...", "json_path": "...", "warnings": [...]}
    """

    # Step 1: OCR — 提取文本 + 表格
    text, tables = extract_text(input_path)   # ocr.py

    # Step 2: Parser — Token → AST
    ast_root = parse_to_ast(text, tables)      # parser.py

    # Step 3: Normalizer — AST → IR
    ir = normalize_ast(ast_root)               # normalizer.py

    # Step 4: Validator — 校验 IR
    errors, warnings = validate_ir(ir)         # validator.py
    if has_blocking_errors(errors):
        return {"status": "BLOCKED", "errors": errors, "warnings": warnings}

    # Step 5: Compiler — IR → JSON + SQLite
    plan_id = compile_to_json(ir, output_dir)   # compiler.py
    sync_to_sqlite(plan_id)                     # compiler.py → knowledge/store.py

    return {
        "status": "OK",
        "plan_id": plan_id,
        "json_path": f"data/plans/gdmru/{plan_id}.json",
        "warnings": warnings
    }
```

### 3.4 关键实现细节

| 模块 | 关键挑战 | 处理方式 |
|------|----------|----------|
| `ocr.py` | PDF 表格跨页 | pdfplumber 的 `extract_tables()` 对跨页表格有原生支持 |
| `parser.py` | 课程代码列缺失 | 代码留 null → Normalizer 从别名库反查 → 人工复核补全 |
| `normalizer.py` | 模块类型推断 | "必修/选修" 关键词 + 位置上下文（页码/层级） |
| `validator.py` | 学分一致性自检 | Σmin_credits ≈ total_credits（> 5% 偏差则阻断） |
| `compiler.py` | plan_id 生成 | `{major}_{grade}_{version}` 规则 |

---

## 4. SQLite 初始化与数据导入

### 4.1 文件位置

```
academic-copilot-framework/
├── packages/knowledge/
│   ├── __init__.py
│   ├── store.py        # SQLite CRUD 封装
│   ├── loader.py       # JSON → SQLite 导入
│   ├── querier.py      # 查询接口（复用 ADR-0007 的 5 条查询）
│   └── sync.py         # JSON ↔ SQLite 同步
│
├── data/
│   ├── kb/
│   │   └── ade.sqlite      # ★ 生产数据库（按 school_code 隔离，单文件）
│   ├── plans/
│   │   └── gdmru/
│   │       └── clinical_medicine_2023_v1.json  # ★ 第一份方案
│   └── schemas/
│       └── training_program_v1.json  # JSON Schema（用于校验）
```

### 4.2 `store.py` 接口

```python
# 核心操作
def init_db(db_path: str = "data/kb/ade.sqlite") -> None
    """创建所有表（DDL from ADR-0007）"""

def insert_training_plan(plan: dict) -> str
    """插入完整方案（含 modules, courses, substitutes, prerequisites, special_requirements）"""

def get_plan(plan_id: str) -> Optional[dict]
    """按 plan_id 查询方案"""

def get_plan_by_major_grade(major_code: str, grade: str) -> Optional[dict]
    """按专业+年级查询当前有效方案（含 effective_from/to 过滤）"""

def list_plans(school_code: str) -> list[dict]
    """列出某学校的所有方案"""
```

### 4.3 `loader.py` 接口

```python
def load_json_to_db(json_path: str, db_path: str) -> str:
    """
    读取 JSON → 校验 Schema → 插入 SQLite → 返回 plan_id
    这是 Compiler 输出后调用的入口
    """
```

---

## 5. Phase C-F 衔接计划

### 5.1 Phase A 输出如何被下游消费

```
Phase A 输出:
  data/plans/gdmru/clinical_medicine_2023_v1.json
  data/kb/ade.sqlite (含完整方案数据)

       ↓

Phase C (Schema Validator):
  输入: training_program_v1.json (JSON Schema)
  输入: data/plans/gdmru/clinical_medicine_2023_v1.json
  输出: ValidationResult { passed: bool, errors: [], warnings: [] }
  位置: packages/schemas/validator.py

       ↓

Phase D (Matcher):
  输入: Transcript (成绩单 JSON) + TrainingProgram (from SQLite)
  输出: MatchReport { normalized_courses, unmatched, match_rate }
  位置: packages/matcher/matcher_pipeline.py

       ↓

Phase E (Audit):
  输入: MatchReport + TrainingProgram + CEL Rules
  输出: GraduationReport { status, modules, missing_courses, ... }
  位置: packages/audit/audit_orchestrator.py

       ↓

Phase F (Snapshot):
  输入: Transcript + MatchReport + GraduationReport
  输出: StudentSnapshot (含 reason + evidence + provenance)
  位置: packages/snapshot/builder.py
```

### 5.2 Phase C 为什么在 Phase D 之前

```
如果跳过 Phase C：
  Matcher 读取的培养方案 JSON 可能有：
    - 学分不一致（声明 260 vs 模块累计 258）
    - 30% 课程无代码
    → Matcher 基于脏数据产生脏结果
    → Audit 基于脏匹配产生脏结论
    → Snapshot 输出脏快照
    → LLM 读到脏快照，但不知道它是脏的 ❌

有了 Phase C：
  Validator 在 Matcher 之前拦截所有脏数据
  → Matcher 永远只读取校验通过的方案
  → 全链路数据干净 ✅
```

---

## 6. 测试数据集设计

### 6.1 模拟成绩单（10 个场景）

针对临床医学 2023 版（把方案 JSON 写好后），构造 10 个模拟学生成绩单：

| # | 场景 | 毕业状态 | 关键特征 |
|---|------|----------|----------|
| 1 | 正常毕业 | GRADUATED | 全部模块完成，总学分达标，所有规则通过 |
| 2 | 缺 1 门必修 | NOT_GRADUATED | 概率论与数理统计(MATH2001)未修，公共必修差 3 学分 |
| 3 | 挂科未重修 | NOT_GRADUATED | 大学物理B 55 分未通过，无重修记录 |
| 4 | 挂科已重修通过 | GRADUATED | 大学物理B 原始 55 → 重修 72，以重修成绩为准 |
| 5 | 选修不足 | NOT_GRADUATED | 公共选修需 8，已修 4，差 4 学分 |
| 6 | 使用替代课程 | GRADUATED | MATH1001→MATH1002 替代，credit_treatment=use_original |
| 7 | 实践未完成 | NOT_GRADUATED | 临床实习(INT5001)尚未开始（大四学生） |
| 8 | 创新学分不足 | NOT_GRADUATED | 创新创业需 2，已得 0，差 2 学分 |
| 9 | 四级未过 | NOT_GRADUATED | 学分全部修满，但 CET-4 < 425（特殊要求阻断） |
| 10 | 大一新生 | NOT_GRADUATED | 仅修约 40 学分，大量课程未修（正常状态） |
| 11 | 方案版本升级 | NOT_GRADUATED | 学生入学时适用 2023 版方案，2024 年方案升级——验证 Version Manager 是否选对方案 |
| 12 | 课程改名(别名) | GRADUATED | 成绩单中"大学英语III"对应方案中"高级英语III"——验证 Alias Matcher 是否正确匹配 |

> Case 11-12 是 v1.1 新增：验证版本管理和别名匹配，这两个是最容易出现边界 bug 的模块。

### 6.2 测试数据文件

```
data/test/
├── transcripts/
│   ├── case_01_normal_graduated.json
│   ├── case_02_missing_required.json
│   ├── ...
│   ├── case_10_freshman.json
│   ├── case_11_version_upgrade.json
│   └── case_12_alias_rename.json
│
├── expectations/
│   ├── case_01_expected.json     # 预期 GraduationReport
│   ├── case_02_expected.json
│   ├── ...
│   ├── case_11_expected.json
│   └── case_12_expected.json
│
└── README.md
```

### 6.3 测试夹具

每条成绩单记录的最小字段：

```json
{
  "student_id": "2023010001",
  "semesters": [
    {
      "semester_id": "2023-2024-1",
      "courses": [
        {
          "course_code": "MATH1001",
          "course_name": "高等数学A",
          "credits": 4.0,
          "score": 88.0,
          "grade_point": 3.7,
          "passed": true,
          "is_retake": false
        }
      ]
    }
  ]
}
```

不需要模拟完整的教务系统 JSON——只需包含 Matcher + Audit 需要的字段。

---

## 7. 验证策略：如何确保审核结果正确

### 7.1 核心原则

> 毕业审核的正确性 = 程序输出 vs 人工逐条核对的 100% 一致。

不依赖"大概对"的主观判断。每条结论必须可验证。

### 7.2 三层验证

```
Layer 1: 单元测试验证（开发阶段）
  - 每个 Analyzer 独立测试
  - 输入 Mock 数据 → 输出断言
  - 覆盖: CreditAnalyzer, GPAAnalyzer, Matcher, ModuleAccumuator, GraduationDecider, RiskScorer

Layer 2: 黄金数据集验证（集成阶段）
  - 10 个模拟场景，手工计算预期结果
  - 程序输出 vs 手工预期 → 逐字段比对
  - 覆盖: 10/10 → 通过

Layer 3: 人工逐条审核（验收阶段）
  - 真实学生成绩单（脱敏）+ 培养方案
  - 程序输出 + Explain Tree → 人工逐条核对
  - 覆盖: 至少 3 个真实学生（不同学业状态）

Layer 4: 可重复构建验证（Reproducible Build）
  - 同一 PDF 运行 Compiler 两次
  - 输出 JSON 的 SHA256 一致（除 compiled_at 时间戳外）
  - 验证标准: `diff <(python -m compiler compile input.pdf) <(python -m compiler compile input.pdf)` → 无差异
  - 失败即 Bug——违反 ADR-0005 的"相同输入 → 相同输出"核心契约
```

### 7.3 黄金数据集的构建方法

```
对每个测试场景：

Step 1: 人工阅读培养方案 JSON + 成绩单
Step 2: 人工计算：
  - 每门课匹配哪个模块
  - 每个模块的 earned / required / missing
  - 总学分 earned / required / missing
  - 特殊要求是否满足
  - 毕业状态：GRADUATED / NOT_GRADUATED
Step 3: 将人工计算结果写为 expected.json
Step 4: 程序运行 → 输出实际 GraduationReport
Step 5: 逐字段比对 → 不一致 → 定位是程序错误还是人工计算错误
Step 6: 修正后重新比对 → 直到 10/10 全部一致
```

### 7.4 验证检查清单

```
□ 每门成绩单课程是否被正确匹配到培养方案模块？
□ 每个模块的 earned_credits 是否正确累计？
□ 替代课程是否按正确的 credit_treatment 处理？
□ 重修成绩是否覆盖了原始成绩？
□ 补考通过的成绩是否替代了原成绩？
□ 选修课是否按 min_credits 策略正确选择最优组合？
□ 特殊要求（四级/体测/论文）是否被正确判定？
□ CEL 规则是否全部评估？每条规则的实际值是否与人工计算一致？
□ missing_courses 列表是否完整且无冗余？
□ reason 列表是否与 missing_courses 一致？
□ evidence 列表是否可溯源至成绩单的每条记录？
```

---

## 8. 技术选型与依赖

### 8.1 Phase A 的 Python 依赖

```
# PDF 解析
pdfplumber>=0.10.0      # 文本 + 表格提取（主力）
PyMuPDF>=1.23.0         # 备选（pdfplumber 无法处理时）

# Word 解析
python-docx>=1.0.0      # .docx 直接解析

# JSON Schema 校验
jsonschema>=4.20.0      # JSON Schema 验证器

# 文本标准化
# 无需额外依赖 — 纯 Python str 操作 + 正则

# SQLite
# 使用 Python 标准库 sqlite3 — 零额外依赖
```

### 8.2 已有可复用资产

| 资产 | 位置 | 用途 |
|------|------|------|
| Domain Entities (15 个) | `packages/domain/entities.py` | Compiler 输出的 JSON 必须符合这些实体 |
| Serialization | `packages/domain/serialization.py` | JSON ↔ dataclass 互转 |
| SchoolProvider (GDMU) | `packages/adapters/school_provider.py` | GDMU 字段映射（用于交叉引用） |
| Curriculum Parser | `packages/validation/curriculum_parser.py` | 别名库（10 门课已有别名） |
| CEL Engine | `packages/validation/cel_engine.py` | Rule Engine（Phase E 使用） |

---

> **Phase A 开始信号**：当广东医科大临床医学 2023 版 PDF 到手时，执行：  
> `python -m compiler compile 临床医学2023版.pdf`  
> 预期输出：`data/plans/gdmru/clinical_medicine_2023_v1.json`  
> 状态：`Schema Validator: ALL_PASSED | SQLite: 7 张表数据就位`

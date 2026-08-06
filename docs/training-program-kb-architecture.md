# Academic Decision Engine (ADE) — 软件架构设计文档

> **文档状态**：Draft v3.0（第三轮评审修订）  
> **日期**：2026-08-04  
> **作者**：ACF 架构组  
> **依赖**：[ACF v3.1 Final 架构文档](./architecture-design.md)  
> **定位**：ACF 的确定性业务核心引擎——不是"知识库"，而是"决策引擎"  
> **v3.0 修订**：项目更名 ADE；Compiler 新增 AST 层；Execution Graph 升级为依赖声明 + TypedCapability；KG 增加 Dependency+Simulation；Confidence 增加 Provenance；Capability 增加 Cache；新增 Validation Pipeline + Single Source of Truth 原则；Phase A-J 路线图

---

## 目录

1. [引言：Academic Decision Engine](#1-引言academic-decision-engine)
2. [Curriculum Compiler：知识引擎的入口](#2-curriculum-compiler知识引擎的入口)
3. [培养方案 JSON Schema](#3-培养方案-json-schema)
4. [成绩单 JSON Schema（Academic Transcript Model）](#4-成绩单-json-schemaacademic-transcript-model)
5. [Knowledge Database：JSON + SQLite + Rules 统一存储](#5-knowledge-databasejson--sqlite--rules-统一存储)
6. [课程匹配算法](#6-课程匹配算法)
7. [毕业审核引擎（Graduation Audit Engine）](#7-毕业审核引擎graduation-audit-engine)
8. [Validation Pipeline：多层校验管线](#8-validation-pipeline多层校验管线)
9. [Academic Knowledge Graph：依赖 · 解释 · 模拟](#9-academic-knowledge-graph依赖--解释--模拟)
10. [学生数据快照（Student Snapshot）](#10-学生数据快照student-snapshot)
11. [Confidence：多维可信度 + Provenance](#11-confidence多维可信度--provenance)
12. [Execution Graph：依赖声明 + Typed Capability](#12-execution-graph依赖声明--typed-capability)
13. [Capability Layer：Cache + 类型系统](#13-capability-layercache--类型系统)
14. [MCP 协作方案](#14-mcp-协作方案)
15. [目录结构设计](#15-目录结构设计)
16. [扩展性设计](#16-扩展性设计)
17. [风险分析与缓解](#17-风险分析与缓解)
18. [开发路线图：Phase A → J](#18-开发路线图phase-a--j)
19. [总结：ADE 架构与设计理由](#19-总结ade-架构与设计理由)

---

## 1. 引言：Academic Decision Engine

### 1.1 项目定位

> **这不是一个"知识库"。这是一个"确定性决策引擎"。**

真正决定毕业条件的是各专业、各年级的人才培养方案——而本引擎的职责不是"存储这些知识"，而是**基于确定性规则完成学业评估和决策**。未来它不仅支撑毕业审核，还将支撑：

- 学分预警
- 奖学金资格评估
- 保研资格初筛
- 考研课程缺口分析
- 转专业可行性分析
- 培养方案版本迁移分析

它是整个 **Academic Copilot Framework** 的"业务核心引擎"。MCP 只是数据入口，LLM 只是自然语言交互层。

### 1.2 设计四原则

```
┌──────────────────────────────────────────────────────────┐
│  原则 1：Deterministic First（确定性优先）                 │
│                                                          │
│  ✅ 确定性程序做：匹配课程、统计算分、判定毕业、评估风险    │
│  ❌ LLM 不做：上述任何一项                                 │
│  ✅ LLM 做：总结、解释、给建议、回答用户                   │
│                                                          │
│  从架构层面消除 AI 幻觉的空间，不靠 Prompt 约束。          │
├──────────────────────────────────────────────────────────┤
│  原则 2：Compiler Driven Architecture（编译器驱动）       │
│                                                          │
│  所有培养方案统一通过 Compiler 进入系统。                  │
│  GDMU、深圳大学、中山大学... 走同一个 Compiler 流水线。    │
│  不直接手工写 JSON——永远走 PDF→AST→IR→JSON 路径。        │
├──────────────────────────────────────────────────────────┤
│  原则 3：Single Source of Truth（单一真相来源）            │
│                                                          │
│  成绩 → 只能来自教务系统（MCP Tool）                       │
│  培养方案 → 只能来自 Compiler 输出                         │
│  Snapshot → 只能来自 Audit Engine 构建                    │
│  LLM → 永远不能自己产生 Truth，只能转述 Snapshot           │
├──────────────────────────────────────────────────────────┤
│  原则 4：LLM 不决策调用（LLM Does Not Orchestrate）        │
│                                                          │
│  Planner 识别意图 → Execution Graph 选择执行链             │
│  → Capability Layer 编排一切 → LLM 只读 Snapshot           │
│  LLM 不决定调哪些 Tool，不参与任何计算决策。               │
└──────────────────────────────────────────────────────────┘

核心数据流（v3.0）：

  PDF → Compiler(AST→IR→JSON) → Knowledge DB → Matcher → Audit
    ↑                              ↑              ↗         ↓
  Word/网页                   JSON+SQLite      Validator  Snapshot
                                   +Rules     Pipeline     ↓
                                                        LLM Agent
                                                     (只读·只解释)
```

### 1.3 在 ACF 架构中的定位

```mermaid
graph TB
    subgraph "★ v3.0 — Academic Decision Engine"
        CC[Curriculum Compiler<br/>PDF → AST → IR → JSON]
        VP[Validation Pipeline<br/>Schema → Rule → Consistency]
        AKG[Academic Knowledge Graph<br/>Depend + Explain + Simulate]
        EG[Execution Graph<br/>依赖声明 · TypedCapability]
        SS[Student Snapshot<br/>含 reason+evidence+provenance]
    end

    subgraph "已有 ACF 核心"
        KB[Knowledge Database<br/>JSON Source + SQLite Index + Rules]
        CP[课程匹配引擎<br/>五层匹配策略]
        AE[毕业审核引擎<br/>Grad Audit Engine]
    end

    subgraph "已有 ACF 基础设施"
        MCP[MCP Tool Layer]
        VL[Validation Layer]
        RE[CEL Rule Engine]
        EE[Explain Engine]
        PY[Policy Layer]
        CA[Capability Cache<br/>TTL 差异化]
    end

    CC --> KB
    KB --> VP
    VP --> CP
    CP --> AE
    AE --> SS
    AKG --> EE
    AKG --> CP
    EG --> AE
    EG --> SS
    MCP --> CA
    CA --> SS
    VL --> SS
    RE --> AE
    PY --> AE

    SS --> LLM[LLM Agent<br/>只读 Snapshot<br/>只做解释]

    style CC fill:#ffcc80,stroke:#e65100
    style VP fill:#ffcdd2,stroke:#c62828
    style AKG fill:#d1c4e9,stroke:#512da8
    style EG fill:#f8bbd0,stroke:#c2185b
    style SS fill:#c8e6c9,stroke:#2e7d32
    style CA fill:#b3e5fc,stroke:#0277bd
```

---

## 2. Curriculum Compiler：知识引擎的入口

> **这是整个 ADE 最被低估、却最重要的模块。**
> 没有它，1000 个培养方案需要 1000 次手工录入 JSON。
> 有了它，PDF/Word 拖进去，JSON 吐出来。
> **Compiler Driven Architecture**：所有学校走同一条流水线。

### 2.1 编译流水线（v3.0 含 AST）

```mermaid
flowchart LR
    INPUT[PDF / Word / 网页] --> OCR[OCR 层<br/>文本提取 + 表格识别]
    OCR --> PARSER[Parser 层<br/>文本 → Token → AST]
    PARSER --> AST[AST 层<br/>结构化语法树<br/>已知：专业核心模块]
    AST --> IR[IR 层<br/>中间表示<br/>标准化的培养方案结构]
    IR --> NORM[Normalizer 层<br/>名称标准化 + 代码推测]
    NORM --> VALID[Validator 层<br/>Schema 校验 + 一致性自检]
    VALID --> COMPILER[Compiler 层<br/>IR → JSON + SQLite]
    COMPILER --> OUTPUT[Knowledge Database]

    VALID -->|校验失败| REVIEW[人工复核界面]
    REVIEW --> COMPILER

    style INPUT fill:#ffcc80,stroke:#e65100
    style AST fill:#d1c4e9,stroke:#512da8
    style COMPILER fill:#c8e6c9,stroke:#2e7d32
```

### 2.2 各层详细设计

#### OCR 层（不变）

```
输入：PDF 文件 / Word 文件 / 网页 HTML
输出：纯文本 + 结构化表格

处理策略：
  1. PDF → pdfplumber（表格优先）/ PyMuPDF（文本优先）
  2. Word → python-docx（直接解析 XML 结构）
  3. 网页 → BeautifulSoup（提取 <table> + 标题层级）

关键挑战：
  - 培养方案 PDF 中"表格跨页"的处理
  - 中文竖排/双栏布局的识别
  - 扫描版 PDF 需要真正的 OCR（Tesseract / PaddleOCR）

降级策略：
  PDF 可正常提取文本 → 直接解析
  PDF 为扫描件 → OCR → 低 confidence + 标记"需人工复核"
  PDF 完全无法解析 → 输出原始图片 + 提示"请提供可编辑版本"
```

#### Parser 层

```
输入：OCR 输出的文本 + 表格
输出：Token 流 → AST（语法树）

解析策略：
  - 关键词匹配："培养方案""专业名称""毕业要求""必修""选修""实践"
  - 表格解析："序号 | 课程代码 | 课程名称 | 学分 | 学时 | 开课学期 | 考核方式"
  - 层级推断：标题字号/缩进 → 模块层级
  - 正则提取：学分数字模式（"\\d+\\.?\\d*\\s*学分"）
```

#### AST 层（v3.0 新增）

> **AST 是 Parser 和 IR 之间的"语义层"。Parser 只产 Token，AST 已经知道"这是专业核心模块"。**

```
输入：Parser 输出的 Token 流
输出：结构化语法树（已知模块类型、课程归属、学分含义）

为什么需要 AST？

  PDF: "专业核心课程：A, B, C (各 4 学分)"
  
  Parser Token: ["专业核心课程", "A", "B", "C", "各", "4", "学分"]
  → Parser 不知道这些 Token 之间的关系

  AST 知道：
    {
      "node_type": "module_section",
      "module_type": "required",     ← 已推断出这是必修模块
      "module_name": "专业核心",
      "courses": [
        {"name": "A", "credits": 4.0, "is_required": true},
        {"name": "B", "credits": 4.0, "is_required": true},
        {"name": "C", "credits": 4.0, "is_required": true}
      ],
      "parser_confidence": 0.95     ← 对这段解析的置信度
    }

AST 的设计原则：
  1. 每个节点标注 node_type（module_section / course_entry / credit_requirement / ...）
  2. 已知语义就标注（module_type: "required"），不确定就标"unknown"
  3. 每个节点携带 parser_confidence（用于后续人工复核优先级排序）
  4. AST → IR 的转换是机械映射，不丢失语义信息
```

#### IR 层

```
输入：AST
输出：标准化的中间表示（IR）

IR 结构（从 AST 机械映射而来，不再手动构造）：
  {
    "school_name": "广东医科大学",
    "college_name": "第一临床医学院",
    "major_name": "临床医学",
    "major_code": null,  // 待 Validator 补充或人工确认
    "grade": "2023",
    "total_credits": 260.0,
    "module_groups": [
      {
        "name": "通识教育课程",
        "sub_modules": [
          {
            "name": "公共必修",
            "type": "required",
            "min_credits": 45.0,
            "courses": [
              {"code": null, "name": "高等数学A", "credits": 4.0, "type": "required"}
            ]
          }
        ]
      }
    ],
    "parser_confidence": 0.92,
    "warnings": ["课程代码未提取（PDF 中缺失）"]
  }
```

#### Normalizer 层

```
输入：Parser IR
输出：标准化 IR

标准化操作：
  1. 课程名称标准化：
     "高等数学（A）" → "高等数学A"
     "大学英语Ⅲ"    → "大学英语III"
     "马原"         → "马克思主义基本原理"（通过别名库反查）

  2. 模块名称标准化：
     "公共基础课" → "公共必修"
     "通识必修"   → "公共必修"
     建立学校特定的模块名映射表

  3. 学分格式标准化：
     "4.0" / "4" / "4学分" / "4 学分" → 4.0

  4. 课程代码推测：
     如果 PDF 中无课程代码 → 通过课程名称在已有别名库中反查
     如果反查不到 → 标记为 "需人工分配课程代码"
```

#### Validator 层

```
输入：标准化 IR
输出：校验通过 / 校验失败（含错误列表）

校验规则：
  V-C01: 总学分一致性
    所有模块 min_credits 之和 ≈ 文档声明的 total_credits（允许 ±5%）

  V-C02: 学院专业匹配
    college_name + major_name 是否在学校已有专业列表中

  V-C03: 必修课学分合理性
    每个 required 模块中 declared courses 学分之和 ≥ min_credits

  V-C04: 选修课容量
    每个 elective 模块中 declared courses 学分之和 ≥ min_credits
    （否则学生无法修满）

  V-C05: 课程代码完整性
    缺失课程代码的课程数 / 总课程数 < 20%

  V-C06: 重复课程检测
    同一课程代码是否在多个模块中出现（如出现 → 标记但允许）

  校验结果：
    ALL_PASSED   → 直接进入 Compiler
    WARNINGS     → 进入 Compiler，但标记 confidence 降低
    BLOCKING     → 阻断，进入人工复核界面
```

#### Compiler 层

```
输入：校验通过的 IR
输出：标准 training_program.json（符合 §3 Schema）+ 写入 SQLite

编译步骤：
  1. 为每条课程自动分配 course_code（如果 IR 中缺失）
     → 基于命名规则：YYYYMMDD-HHMMSS 生成临时代码
     → 标记为 "临时代码，待人工确认"

  2. 构建完整的 plan_id
     → 格式: {major}_{grade}_{version}
     → 示例: clinical_medicine_2023_v1

  3. 填充 aliases 字段
     → 从全局别名库中查找已有别名
     → 从课程名称中自动生成常见缩写（如"高等数学A"→"高数A"）

  4. 生成 meta 信息
     → source_document: 原始 PDF 文件名
     → compiler_version: "1.0.0"
     → compiled_at: 当前时间戳

  5. 写入 Knowledge Database
     → JSON: data/plans/{school}/{plan_id}.json
     → SQLite: INSERT INTO training_plans
```

### 2.4 为什么 Compiler 必须优先开发

```
错误的开发顺序：
  Matcher → Audit → Snapshot → ... → (发现没数据) → Compiler

正确的开发顺序：
  Compiler → 录入临床医学 2023 版 → Knowledge Database
       → Matcher → Audit → Snapshot

原因：
  1. 没有 Compiler，第一个培养方案需要纯手工写 500+ 行 JSON
  2. 没有 Compiler，扩展到 10 个专业需要 5000+ 行手工 JSON（不可持续）
  3. Compiler 开发过程中的测试数据（IR、解析日志）直接用于完善 Parser 和 Alias
  4. 手工录入的 JSON 质量远低于 "Compiler + 人工复核" 的质量
```

### 2.5 Compiler 的"渐进式自动化"策略

```
Phase A: 半自动（人工辅助）
  - Compiler 运行 → 输出 IR → 人工在 UI 中核对修正 → 确认生成 JSON
  - 目标：减少 80% 手工工作量
  - 适用：第一批 5-10 个专业

Phase B: 自动 + 人工复核
  - Compiler 运行 → 自动生成 JSON → 仅异常项 (BLOCKING) 弹出人工确认
  - 目标：减少 95% 手工工作量
  - 适用：扩展到 20-50 个专业

Phase C: 全自动 + 抽样复核
  - Compiler 运行 → 自动生成 JSON → 仅抽样 10% 人工复核
  - 目标：零手工
  - 适用：扩展到全专业（100+）
```

---

## 3. 培养方案 JSON Schema

### 3.1 总体结构

```mermaid
erDiagram
    School ||--o{ College : "contains"
    College ||--o{ Major : "offers"
    Major ||--o{ TrainingProgram : "defines"
    TrainingProgram ||--o{ TrainingProgramVersion : "has versions"
    TrainingProgramVersion ||--o{ ModuleGroup : "contains"
    ModuleGroup ||--o{ Module : "groups"
    Module ||--o{ CourseRequirement : "requires"
    CourseRequirement }o--|| Course : "references"
    Course ||--o{ CourseSubstitute : "has substitutes"
    Course ||--o{ CoursePrerequisite : "has prerequisites"
    TrainingProgramVersion ||--o{ SpecialRequirement : "has"
```

### 3.2 完整 JSON Schema

```json
{
  "$schema": "https://acf.gdmu.edu.cn/schemas/training-program-v1.json",
  "schema_version": "1.0.0",

  "plan_id": "clinical_medicine_2023_v1",
  "school": {
    "code": "gdmru",
    "name": "广东医科大学",
    "provider": "zhengfang_v9"
  },
  "college": {
    "code": "01",
    "name": "第一临床医学院"
  },
  "major": {
    "code": "100201K",
    "name": "临床医学",
    "edu_level": "本科",
    "edu_length": 5,
    "degree": "医学学士"
  },

  "grade": "2023",
  "version": "2023.1",
  "effective_from": "2023-09-01",
  "effective_to": "2027-07-01",

  "total_credits_min": 260.0,
  "total_courses_min": 62,

  "modules": [
    {
      "module_group_id": "MG01",
      "module_group_name": "通识教育课程",
      "description": "公共必修 + 公共选修",

      "sub_modules": [
        {
          "module_id": "M01_01",
          "module_name": "公共必修",
          "module_type": "required",
          "short_code": "public_required",

          "credit_rules": {
            "min_credits": 45.0,
            "max_credits": null
          },

          "courses": [
            {
              "course_code": "MATH1001",
              "course_name": "高等数学A",
              "credits": 4.0,
              "requirement_type": "required",
              "exam_type": "考试",
              "recommended_semester": 1,

              "substitutes": [
                {
                  "course_code": "MATH1002",
                  "course_name": "高等数学B",
                  "credits": 5.0,
                  "condition": "高考数学 ≥ 120 分的学生可替换",
                  "credit_treatment": "use_original",
                  "notes": "替代课程学分按 MATH1001(4.0) 计"
                }
              ],

              "prerequisites": [],
              "aliases": ["高数A", "Advanced Mathematics A", "高等数学（A）", "高数（A）"],
              "tags": ["数学", "基础"],
              "notes": ""
            }
          ],

          "completion_rules": {
            "all_required_courses_must_pass": true,
            "allow_substitute": true,
            "substitute_max_ratio": 0.3
          }
        },
        {
          "module_id": "M01_02",
          "module_name": "公共选修",
          "module_type": "elective",
          "short_code": "public_elective",

          "credit_rules": {
            "min_credits": 8.0,
            "max_credits": 12.0
          },

          "courses": [
            {
              "course_code": "ART1001",
              "course_name": "艺术鉴赏",
              "credits": 2.0,
              "requirement_type": "elective",
              "exam_type": "考查",
              "recommended_semester": 2,
              "substitutes": [],
              "prerequisites": [],
              "aliases": ["艺术欣赏"],
              "tags": ["艺术", "人文"],
              "notes": ""
            }
          ],

          "completion_rules": {
            "all_required_courses_must_pass": false,
            "allow_substitute": true,
            "substitute_max_ratio": 1.0,
            "course_selection_strategy": "any"
          }
        }
      ]
    },
    {
      "module_group_id": "MG02",
      "module_group_name": "专业教育课程",
      "sub_modules": [
        {
          "module_id": "M02_01",
          "module_name": "专业核心",
          "module_type": "required",
          "short_code": "major_core",

          "credit_rules": {
            "min_credits": 120.0,
            "max_credits": null
          },

          "courses": [
            {
              "course_code": "CLI2001",
              "course_name": "内科学",
              "credits": 12.0,
              "requirement_type": "required",
              "exam_type": "考试",
              "recommended_semester": 5,

              "substitutes": [
                {
                  "course_code": "CLI2001A",
                  "course_name": "内科学（双语）",
                  "credits": 14.0,
                  "condition": "英语四级 ≥ 550 分",
                  "credit_treatment": "use_substitute"
                }
              ],

              "prerequisites": [
                {
                  "course_code": "BIO1001",
                  "course_name": "医学细胞生物学",
                  "requirement": "must_pass"
                },
                {
                  "course_code": "BIO2002",
                  "course_name": "生理学",
                  "requirement": "must_pass"
                }
              ],

              "aliases": ["Internal Medicine", "内科"],
              "tags": ["临床", "核心"],
              "notes": "含 4 周临床见习"
            }
          ],

          "completion_rules": {
            "all_required_courses_must_pass": true,
            "allow_substitute": true,
            "substitute_max_ratio": 0.2,
            "prerequisite_check": "strict"
          }
        }
      ]
    },
    {
      "module_group_id": "MG03",
      "module_group_name": "实践教学",
      "sub_modules": [
        {
          "module_id": "M03_01",
          "module_name": "毕业实习",
          "module_type": "practice",
          "short_code": "internship",

          "credit_rules": {
            "min_credits": 48.0,
            "max_credits": 48.0
          },

          "courses": [
            {
              "course_code": "INT5001",
              "course_name": "临床实习",
              "credits": 48.0,
              "requirement_type": "required",
              "exam_type": "考查",
              "recommended_semester": 9,
              "substitutes": [],
              "prerequisites": [],
              "aliases": ["实习"],
              "tags": ["实践", "必修"],
              "notes": "48 周，不可替代"
            }
          ],

          "completion_rules": {
            "all_required_courses_must_pass": true,
            "allow_substitute": false
          }
        }
      ]
    },
    {
      "module_group_id": "MG04",
      "module_group_name": "创新创业",
      "sub_modules": [
        {
          "module_id": "M04_01",
          "module_name": "创新创业学分",
          "module_type": "innovation",
          "short_code": "innovation",

          "credit_rules": {
            "min_credits": 2.0,
            "max_credits": 4.0
          },

          "courses": [
            {
              "course_code": "INN1001",
              "course_name": "创新创业基础",
              "credits": 2.0,
              "requirement_type": "elective",
              "exam_type": "考查",
              "recommended_semester": 3,
              "substitutes": [],
              "prerequisites": [],
              "aliases": ["创新课", "创业课"],
              "tags": ["创新"],
              "notes": "可通过竞赛获奖、论文发表、专利等认定学分"
            }
          ],

          "completion_rules": {
            "all_required_courses_must_pass": false,
            "allow_substitute": true,
            "substitute_max_ratio": 1.0,
            "external_credit_sources": [
              {
                "source_type": "competition",
                "source_name": "学科竞赛获奖",
                "max_credits": 2.0,
                "mapping_rules": "参见《广东医科大学创新创业学分认定办法》"
              },
              {
                "source_type": "publication",
                "source_name": "论文发表",
                "max_credits": 2.0
              },
              {
                "source_type": "patent",
                "source_name": "专利",
                "max_credits": 2.0
              }
            ]
          }
        }
      ]
    }
  ],

  "special_requirements": [
    {
      "requirement_id": "SR01",
      "name": "大学英语四级",
      "description": "CET-4 ≥ 425 分 或 校内四级 ≥ 60 分",
      "severity": "BLOCKING",
      "rule_expression": "certificate[\"CET-4\"].score >= 425 || certificate[\"校内四级\"].score >= 60"
    },
    {
      "requirement_id": "SR02",
      "name": "体质健康测试",
      "description": "毕业年度体质测试 ≥ 50 分",
      "severity": "BLOCKING",
      "rule_expression": "certificate[\"体质测试\"].score >= 50"
    },
    {
      "requirement_id": "SR03",
      "name": "毕业论文/设计",
      "description": "毕业论文通过答辩",
      "severity": "BLOCKING",
      "rule_expression": "certificate[\"毕业论文\"].passed == true"
    }
  ],

  "meta": {
    "created_at": "2023-07-15T00:00:00+08:00",
    "updated_at": "2024-01-10T00:00:00+08:00",
    "author": "教务处",
    "source_document": "2023版临床医学专业人才培养方案.pdf",
    "compilation_method": "manual",
    "compiler_version": null,
    "review_status": "approved"
  }
}
```

### 3.3 版本管理：为什么必须显式定义

```
同一专业的培养方案会随时间演变：

┌──────────────┬─────────────────┬─────────────────┐
│ 入学年级      │ 适用方案版本      │ effective       │
├──────────────┼─────────────────┼─────────────────┤
│ 2020 级      │ nursing_2020_v1 │ 2020-09 → 2024-07│
│ 2021 级      │ nursing_2020_v1 │ 2020-09 → 2024-07│
│ 2022 级      │ nursing_2022_v1 │ 2022-09 → 2026-07│
│ 2023 级      │ nursing_2023_v1 │ 2023-09 → 2027-07│
│ 2024 级      │ nursing_2024_v1 │ 2024-09 → 2028-07│
└──────────────┴─────────────────┴─────────────────┘

查询逻辑：
  给定 major_code + grade → 找 effective_from ≤ 入学年份 ≤ effective_to 的版本

  如果 grade=2021, major=nursing →
    → 匹配 nursing_2020_v1（因为 2021 级仍适用 2020 版方案）

  如果 grade=2023, major=nursing →
    → 匹配 nursing_2023_v1（新版方案）
```

### 3.4 替代课程的四种策略

| 策略 | 含义 | 示例 |
|------|------|------|
| `use_original` | 按原课程学分计 | MATH1001(4学分) 替代 MATH1002(5学分) → 计 4 学分 |
| `use_substitute` | 按替代课程学分计 | ENG1003A(4学分) 替代 ENG1003(2学分) → 计 4 学分 |
| `use_minimum` | 取两者较小值 | 外校转入(3学分) 替代 本校(4学分) → 计 3 学分 |
| 禁止替代 | 方案级 `allow_substitute: false` | 临床实习、毕业论文 不可替代 |

---

## 4. 成绩单 JSON Schema（Academic Transcript Model）

### 4.1 设计原则

> **不修改教务系统原始数据。** Transcript Model 是对 MCP Tool 返回数据的结构化包装，保持与原始数据的 1:1 映射，附加元数据。

### 4.2 完整 JSON Schema

```json
{
  "$schema": "https://acf.gdmu.edu.cn/schemas/transcript-v1.json",
  "schema_version": "1.0.0",

  "student_id": "2023010001",
  "data_source": "zhengfang_v9_cj_tool",
  "fetched_at": "2026-08-04T06:30:00+08:00",
  "data_as_of": "2026-08-04",
  "request_id": "uuid-cj-001",

  "semesters": [
    {
      "semester_id": "2023-2024-1",
      "academic_year": "2023-2024",
      "term": 1,
      "semester_label": "大一上",
      "total_credits_this_semester": 22.0,
      "gpa_this_semester": 3.45,

      "courses": [
        {
          "course_code": "MATH1001",
          "course_name": "高等数学A",
          "course_name_raw": "高等数学A",
          "credits": 4.0,
          "score": 88.0,
          "grade_point": 3.7,
          "exam_type": "考试",

          "passed": true,
          "pass_condition": "score >= 60",

          "is_retake": false,
          "retake_count": 0,
          "retake_records": [],

          "is_makeup": false,
          "makeup_score": null,

          "category_code": "01",
          "category_name": "公共必修",
          "category_source": "transcript",

          "elective_flag": false,
          "course_nature": "必修",

          "teacher": "王教授",
          "class_hours": 64,
          "has_lab": false,

          "original_fields": {}
        },
        {
          "course_code": "PHYS2001",
          "course_name": "大学物理B",
          "credits": 3.0,
          "score": 55.0,
          "grade_point": 1.0,
          "exam_type": "考试",

          "passed": false,
          "pass_condition": "score >= 60",

          "is_retake": false,
          "retake_count": 1,
          "retake_records": [
            {
              "semester_id": "2024-2025-1",
              "score": 72.0,
              "grade_point": 2.0,
              "passed": true
            }
          ],

          "is_makeup": false,
          "makeup_score": null,

          "category_code": "02",
          "category_name": "专业必修",
          "category_source": "transcript",

          "elective_flag": false,
          "course_nature": "必修",

          "teacher": "李教授",
          "class_hours": 48,
          "has_lab": true,

          "original_fields": {}
        },
        {
          "course_code": "ART1001",
          "course_name": "艺术鉴赏",
          "credits": 2.0,
          "score": 92.0,
          "grade_point": 4.0,
          "exam_type": "考查",

          "passed": true,
          "pass_condition": "grade >= 通过",

          "is_retake": false,
          "retake_count": 0,
          "retake_records": [],

          "is_makeup": false,
          "makeup_score": null,

          "category_code": "03",
          "category_name": "公共选修",
          "category_source": "transcript",

          "elective_flag": true,
          "course_nature": "选修",

          "teacher": "赵讲师",
          "class_hours": 32,
          "has_lab": false,

          "original_fields": {}
        }
      ]
    }
  ],

  "summary": {
    "total_courses_taken": 62,
    "total_courses_passed": 58,
    "total_courses_failed": 4,
    "total_credits_earned": 142.0,
    "total_credits_attempted": 155.0,
    "overall_gpa": 3.12,
    "retake_courses": 3,
    "makeup_courses": 1
  },

  "warnings": [
    {
      "type": "FAILED_COURSE",
      "course_code": "PHYS2001",
      "course_name": "大学物理B",
      "severity": "WARNING",
      "message": "该课程未通过（55 分），已有重修记录并通过（72 分），以重修成绩为准。"
    }
  ],

  "meta": {
    "tool_name": "cj_tool",
    "tool_version": "2.0.0",
    "execution_time_ms": 234,
    "data_freshness": "2026-08-04T06:30:00+08:00",
    "stale_after": "2026-08-05T06:30:00+08:00"
  }
}
```

### 4.3 重修 / 补考的数据处理规则

```
重修记录处理优先级（由 Validation Layer 保证）：

1. 优先使用最新一次记录的成绩
2. 如果最新一次未通过但历史有通过 → 标记 WARNING，使用最新一次
3. 如果最后一次是通过 → 覆盖旧记录
4. 如果全部未通过 → 保留最后一次未通过记录
5. 所有历史重修记录保留在 retake_records 中（用于 Explain 溯源）

补考记录：
- 补考成绩替代原始成绩（如果补考通过）
- 原始成绩保留在 original_score 字段
```

---

## 5. Knowledge Database：JSON + SQLite + Rules 统一存储

### 5.1 为什么不只用一种格式

```
┌─────────────────────────────────────────────────────────────┐
│                      Knowledge Database                      │
│                                                             │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │    JSON       │  │    SQLite    │  │    Rules     │      │
│  │              │  │              │  │              │      │
│  │  职责：       │  │  职责：       │  │  职责：       │      │
│  │  人类可读      │  │  高性能查询    │  │  业务逻辑     │      │
│  │  Git 版本控制  │  │  关联查询     │  │  跨模块条件    │      │
│  │  Schema 校验  │  │  增量更新     │  │  文字规则     │      │
│  │  数据交换      │  │  FK 约束      │  │  人工可维护    │      │
│  │              │  │              │  │              │      │
│  │  位置：       │  │  位置：       │  │  位置：       │      │
│  │  data/plans/  │  │  data/kb/    │  │  rules/      │      │
│  └──────────────┘  └──────────────┘  └──────────────┘      │
│                                                             │
│  同步机制：JSON 是 Source of Truth → Compiler 写入 →         │
│            SQLite 同步更新 ←→ rules 独立引用                  │
└─────────────────────────────────────────────────────────────┘
```

### 5.2 JSON 目录结构

```
data/plans/
├── gdmru/
│   ├── clinical_medicine_2023_v1.json      # 临床医学 2023 版
│   ├── clinical_medicine_2020_v1.json      # 临床医学 2020 版（历史）
│   ├── nursing_2023_v1.json                # 护理学 2023 版
│   ├── pharmacy_2023_v1.json               # 药学 2023 版
│   └── ...
├── other_school/
│   └── ...
└── README.md                               # 培养方案录入指南
```

### 5.3 SQLite 表结构

```sql
-- 核心表
CREATE TABLE training_plans (
    plan_id TEXT PRIMARY KEY,
    school_code TEXT NOT NULL,
    college_name TEXT NOT NULL,
    major_code TEXT NOT NULL,
    major_name TEXT NOT NULL,
    grade TEXT NOT NULL,
    version TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_to TEXT,
    total_credits_min REAL NOT NULL,
    edu_level TEXT,
    edu_length INTEGER,
    json_path TEXT NOT NULL,        -- 对应 JSON 文件路径
    review_status TEXT DEFAULT 'draft',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE modules (
    module_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES training_plans(plan_id),
    module_group_name TEXT NOT NULL,
    module_name TEXT NOT NULL,
    module_type TEXT NOT NULL,       -- required / elective / practice / innovation
    short_code TEXT,
    min_credits REAL NOT NULL,
    max_credits REAL,
    FOREIGN KEY (plan_id) REFERENCES training_plans(plan_id)
);

CREATE TABLE plan_courses (
    course_code TEXT NOT NULL,
    plan_id TEXT NOT NULL,
    module_id TEXT NOT NULL,
    course_name TEXT NOT NULL,
    credits REAL NOT NULL,
    requirement_type TEXT NOT NULL,  -- required / elective
    exam_type TEXT,
    recommended_semester INTEGER,
    PRIMARY KEY (course_code, plan_id),
    FOREIGN KEY (plan_id) REFERENCES training_plans(plan_id),
    FOREIGN KEY (module_id) REFERENCES modules(module_id)
);

-- 别名库（跨方案共享）
CREATE TABLE course_aliases (
    alias TEXT NOT NULL,
    canonical_course_code TEXT NOT NULL,
    school_code TEXT NOT NULL,
    confidence REAL DEFAULT 0.95,
    source TEXT DEFAULT 'manual',    -- manual / learned / imported
    created_at TEXT,
    PRIMARY KEY (alias, school_code)
);

-- 替代课程
CREATE TABLE course_substitutes (
    plan_id TEXT NOT NULL,
    original_course_code TEXT NOT NULL,
    substitute_course_code TEXT NOT NULL,
    credit_treatment TEXT NOT NULL,  -- use_original / use_substitute / use_minimum
    condition TEXT,
    PRIMARY KEY (plan_id, original_course_code, substitute_course_code)
);

-- 前置课程
CREATE TABLE course_prerequisites (
    plan_id TEXT NOT NULL,
    course_code TEXT NOT NULL,
    prerequisite_course_code TEXT NOT NULL,
    requirement TEXT DEFAULT 'must_pass',
    PRIMARY KEY (plan_id, course_code, prerequisite_course_code)
);

-- 人工匹配规则
CREATE TABLE manual_rules (
    rule_id TEXT PRIMARY KEY,
    school_code TEXT NOT NULL,
    description TEXT,
    mapping_type TEXT NOT NULL,      -- split / merge / rename / recode / cross
    source TEXT,
    targets TEXT,                    -- JSON array
    effective_from TEXT,
    effective_to TEXT
);
```

### 5.4 Rules 目录结构

```
rules/
├── cel/
│   ├── gdmru_graduation_2023.cel      # 毕业规则（2023 版·通用）
│   ├── gdmru_graduation_2020.cel      # 毕业规则（2020 版·历史）
│   ├── gdmru_innovation_2023.cel      # 创新创业规则（文字→CEL）
│   ├── gdmru_thesis_2023.cel          # 论文规则
│   └── gdmru_english_2023.cel         # 英语/四级规则
│
├── manual_rules.json                  # 人工课程映射规则
└── rule_registry.py                   # 规则注册与加载器
```

**按领域拆分 Rule 的理由**：

```
不拆分（单文件）：
  graduation.cel（所有规则混在一起）
    → 四级规则、论文规则、创新规则、课程规则 ... 全部混在 200 行里
    → 某条规则出问题时："在哪里改？"
    → 某学校特例：无法局部覆盖

拆分（多文件）：
  graduation.cel      ← 核心毕业规则（模块学分、总学分）
  innovation.cel      ← 创新创业规则（课程+竞赛+论文+专利）
  thesis.cel          ← 论文规则
  english.cel         ← 英语/四级规则

  → 每条规则来源清晰
  → 学校特例：只需替换对应文件
  → 规则出问题：立刻定位到具体文件
```

### 5.5 三者的协作方式

```mermaid
flowchart LR
    COMPILER[Curriculum Compiler] -->|写入| JSON[JSON 文件<br/>data/plans/]
    COMPILER -->|同步写入| SQLITE[(SQLite<br/>data/kb/)]

    JSON -->|Schema 校验| SCHEMA[JSON Schema]

    RULES[Rules 文件<br/>rules/cel/] --> RULE_ENGINE[CEL Rule Engine]
    SQLITE --> RULE_ENGINE

    SQLITE --> MATCHER[Matcher]
    SQLITE --> AUDIT[Audit Engine]
    RULE_ENGINE --> AUDIT

    JSON -->|Git diff| REVIEW[版本对比<br/>方案变更可视化]
```

---

## 6. 课程匹配算法

### 6.1 五层匹配策略

```
P1: Exact Match      ─── course_code 精确匹配 ─── confidence: 1.0
         ↓ (未匹配)
P2: Normalize Match  ─── 名称标准化后精确匹配 ─── confidence: 1.0
         ↓ (未匹配)
P3: Alias Match      ─── 别名表匹配 ──────────── confidence: 0.95
         ↓ (未匹配)
P4: Fuzzy Match      ─── 字符串相似度 + 学分校验 ── confidence: 0.70~0.90
         ↓ (未匹配)
P5: Manual Rule      ─── 人工规则映射 ─────────── confidence: 0.80
         ↓ (仍未匹配)
       UNMATCHED      ─── 标记为无法匹配 ──────── confidence: 0.0
```

### 6.2 各策略优缺点分析

| 策略 | 优点 | 缺点 | 适用比例 |
|------|------|------|----------|
| **P1 Exact** | 100% 准确，零歧义 | 课程代码变更即失效 | ~60% |
| **P2 Normalize** | 处理格式差异，准确度极高 | 无法处理缩写/简称 | ~15% |
| **P3 Alias** | 覆盖常见缩写、简称、历史名称 | 别名库需持续维护 | ~18% |
| **P4 Fuzzy** | 自动化最高 | 可能误匹配，confidence 需降低 | ~5% |
| **P5 Manual** | 处理拆分/合并/跨专业 | 每条规则需人工定义 | ~2% |

> 完整匹配流程 Mermaid 图见 v1.0 文档 §4.2-4.4。

### 6.3 模糊匹配的混合策略

```
P4 推荐混合策略：
  1. Levenshtein 筛选候选（threshold ≥ 0.80）
  2. 学分校验过滤（|候选学分 - 学生课程学分| ≤ 0.5）
  3. 唯一候选 → confidence 0.85
  4. 多候选 → 取最高分，confidence 0.70
  5. 无候选 → 进入 P5
```

---

## 7. 毕业审核引擎（Graduation Audit Engine）

### 7.1 完整审核流程

```mermaid
flowchart TD
    subgraph "Phase 1: 数据加载与校验"
        L1[加载 Transcript] --> L2[加载 TrainingProgram<br/>从 Knowledge Database]
        L2 --> L3[加载 Rules<br/>graduation.cel + innovation.cel + ...]
        L3 --> V1{Validation Check}
        V1 -->|P0 阻断| ABORT1[终止: 数据校验失败]
        V1 -->|通过| P2
    end

    subgraph "Phase 2: 课程匹配"
        P2[遍历 Transcript 中每门课程]
        P2 --> M1[执行五层匹配策略]
        M1 --> M2{match_rate < 50%?}
        M2 -->|是| ABORT2[终止: Policy P004]
        M2 -->|否| P3
    end

    subgraph "Phase 3: 模块累计"
        P3[遍历每个 Module]
        P3 --> C1{Module 类型?}
        C1 -->|required| CR[必修累计:<br/>检查所有 required 课程]
        C1 -->|elective| CE[选修累计:<br/>贪心选择至 min_credits]
        C1 -->|practice| CP[实践累计]
        C1 -->|innovation| CI[创新累计:<br/>课程 + 外部学分源]

        CR --> CS[检查替代课程]
        CE --> CS
        CP --> CS
        CI --> CS
        CS --> P4
    end

    subgraph "Phase 4: 毕业条件判定"
        P4[汇总 ModuleResult[]]
        P4 --> R1{全部模块 COMPLETE?}
        R1 -->|否| NG[NOT_GRADUATED]
        R1 -->|是| R2{总学分达标?}
        R2 -->|否| NG
        R2 -->|是| R3{所有 CEL 规则通过?}
        R3 -->|否| NG
        R3 -->|是| R4{特殊要求满足?}
        R4 -->|否| NG
        R4 -->|是| OK[GRADUATED]
    end

    subgraph "Phase 5: 风险 + 解释"
        NG --> RA[风险评估]
        OK --> RA
        RA --> EX[构建 Explain Tree<br/>via Academic KG]
        EX --> P5
    end

    subgraph "Phase 6: 输出"
        P5[构建 Snapshot<br/>含 reason + evidence]
        P5 --> OUTPUT[输出]
    end

    style ABORT1 fill:#ffcdd2,stroke:#c62828
    style ABORT2 fill:#ffcdd2,stroke:#c62828
    style OK fill:#c8e6c9,stroke:#2e7d32
    style NG fill:#ffcc80,stroke:#e65100
```

### 7.2 风险评分

| 因子 | 权重 | 评分逻辑 |
|------|------|----------|
| 学分缺口率 | 0.30 | `missing / required` |
| 学期容量 | 0.25 | `剩余学期 × 容量` vs `缺口` |
| 挂科记录 | 0.20 | 挂科门数 |
| 替代课比例 | 0.10 | `替代数 / 总课数` |
| 数据置信度 | 0.10 | `match.confidence × audit.confidence` |
| GPA 趋势 | 0.05 | 最近两学期趋势 |

```
综合评级：
  score = Σ(factor.score × factor.weight) × 100
  0-25  → LOW       | 26-50  → MEDIUM
  51-75 → HIGH      | 76-100 → CRITICAL
```

---

## 8. Validation Pipeline：多层校验管线

> **这不是一个 Validation Layer，而是一条 Validation Pipeline。**
> 每一层校验在其专门的阶段运行，发现不一致时在进入下一阶段前阻断。

### 8.1 为什么需要 Validation Pipeline

```
Validation Layer（已有 ACF）：
  职责：分析前校验数据完整性（学分一致、字段完整、重复检测）
  位置：Transcript → Snapshot 之间

Validation Pipeline（v3.0 新增）：
  职责：全链路多层校验，从 Compiler 输出一直到 Snapshot 生成
  位置：贯穿整个 ADE 流程

区别：
  Layer 是"关卡"——分析前过一次。
  Pipeline 是"管线"——每个阶段都有专属的校验，阻断脏数据传播。
```

### 8.2 Pipeline 四阶段

```mermaid
flowchart TD
    subgraph "Stage 1: Schema Validate"
        S1[Compiler 输出 JSON]
        S1 --> S1A{JSON Schema 校验}
        S1A -->|通过| S1B[学分一致性自检<br/>∑模块学分 ≈ total_credits]
        S1B -->|通过| S1C[课程代码完整性<br/>缺失率 < 20%]
        S1C -->|失败| REVIEW1[阻断: 人工复核]
    end

    subgraph "Stage 2: Rule Validate"
        S2[CEL 规则加载]
        S2 --> S2A{规则语法校验}
        S2A --> S2B{规则完备性检查<br/>所有模块都有对应规则?}
        S2B --> S2C{规则冲突检测<br/>两条规则互相矛盾?}
        S2C -->|失败| REVIEW2[阻断: 修正规则]
    end

    subgraph "Stage 3: Consistency Validate"
        S3[培养方案 + 成绩单]
        S3 --> S3A{课程代码交叉校验<br/>方案中的课程在教务中存在?}
        S3A --> S3B{学分总和二次确认<br/>计算值 vs 教务声明值}
        S3B --> S3C{方案版本与学期匹配<br/>学生年级 vs effective_from/to}
        S3C -->|失败| WARN3[WARNING + 降 confidence]
    end

    subgraph "Stage 4: Audit Validate"
        S4[审核引擎输出]
        S4 --> S4A{审核结果合理性检查<br/>missing == required - earned?}
        S4A --> S4B{missing_courses 不为空则 status != COMPLETE?}
        S4B --> S4C{reason 与 evidence 一致性}
        S4C -->|失败| BLOCK4[阻断: 不生成 Snapshot]
        S4C -->|通过| S4D[进入 Snapshot 构建]
    end

    S1C -->|通过| S2
    S2C -->|通过| S3
    S3C -->|通过| S4

    style REVIEW1 fill:#ffcdd2,stroke:#c62828
    style REVIEW2 fill:#ffcdd2,stroke:#c62828
    style BLOCK4 fill:#ffcdd2,stroke:#c62828
    style S4D fill:#c8e6c9,stroke:#2e7d32
```

### 8.3 各阶段详细校验规则

#### Stage 1: Schema Validate（编译器出口）

```
V-S01: JSON Schema 结构校验
  → 必须符合 training_program_v1.json Schema

V-S02: 学分总和一致性
  → abs(∑所有模块 min_credits - total_credits_min) ≤ total_credits_min × 5%
  → 例如: 160 学分声明，模块累计 159 → Error（161 也 Error）

V-S03: 必修课学分合理性
  → 每个 required 模块中，所有 required 课程的 credits 之和 ≥ min_credits
  → 否则学生不可能通过必修课程满足学分要求

V-S04: 选修课容量充足性
  → 每个 elective 模块中，所有课程的 credits 之和 ≥ min_credits
  → 否则学生无法选修足够的课程

V-S05: 课程代码完整性
  → missing_code_count / total_courses < 0.20
  → 超过 20% 课程无代码 → 阻断，需人工补充

V-S06: 重复课程代码
  → 同一 course_code 在同一 plan 中出现多次 → WARNING
```

#### Stage 2: Rule Validate（规则加载时）

```
V-R01: CEL 语法校验
  → 每条 CEL 表达式是否可被 Rule Engine 正确解析

V-R02: 规则变量校验
  → 表达式中引用的 module["xxx"] 是否在培养方案中存在
  → 引用的 certificate["xxx"] 是否在已知证书列表中

V-R03: 规则覆盖率检查
  → 培养方案中的每个必修模块是否都有对应的 CEL 规则
  → 缺失规则 → WARNING（可能漏检毕业条件）

V-R04: 规则冲突检测
  → module["公共必修"].credits >= 40 && module["公共必修"].credits >= 45
  → 同模块两条规则，取严格那条 → WARNING（可能是冗余）
  → module["体育"].credits >= 4 && module["体育"].credits <= 2
  → 矛盾规则 → BLOCKING
```

#### Stage 3: Consistency Validate（分析前）

```
V-C01: 方案版本与学生匹配
  → student.grade 对应的入学时间 ∈ [plan.effective_from, plan.effective_to]
  → 不匹配 → 降 confidence，可能选错了方案版本

V-C02: 课程代码交叉校验
  → 方案中的 course_code 是否在近年的教务系统课程列表中
  → 不在 → WARNING（可能是旧代码或录入错误）

V-C03: 学分总和二次确认
  → Capability 层计算的 total_earned ≈ 教务系统声明的 total_credits_earned
  → 不一致 → BLOCKING

V-C04: 模块类型分布合理性
  → (required + elective + practice + innovation) 的学分之和合理
  → required/practice 总学分 > 总学分的 50% → WARNING（可能录入错误）
```

#### Stage 4: Audit Validate（审核后）

```
V-A01: 算术验证
  → missing_credits == required_credits - earned_credits (每个模块)
  → total_missing == ∑每个模块的 missing_credits

V-A02: 状态一致性
  → module.status == "COMPLETE" 则 missing_credits == 0
  → missing_courses 不为空 则 status 不能是 "COMPLETE"

V-A03: reason ↔ evidence 一致性
  → reason 中提到的"专业核心差 52 学分" ↔ evidence 中有对应的 module 条目
  → 不一致 → BLOCKING（数据构造错误）

V-A04: 毕业条件完整性
  → graduation.status == "GRADUATED" 则所有模块 COMPLETE + 所有 CEL 通过
  → 不满足 → BLOCKING
```

### 8.4 Validation Pipeline 的核心原则

```
1. 阻断优先于警告
   任何可能产生错误结论的数据问题 → 阻断，不传播

2. 越早发现越早阻断
   Stage 1 的问题在导入时就阻断，不等到 Audit 才发现

3. LLM 不应看到未通过校验的数据
   只有通过全部四阶段校验的 Snapshot 才能交给 LLM

4. 每个阶段的失败都有明确的修复指引
   "学分不一致: 模块累计 159 ≠ 声明 160" → 而不是 "Validation failed"
```

---

## 9. Academic Knowledge Graph：依赖 · 解释 · 模拟

### 9.1 三个维度的能力

Academic KG 不仅是 Explain 的工具。它有三个维度：

```
1. Explain（解释）
   "这门课为什么影响毕业？"
   → 沿关系边正向遍历，生成上下文链

2. Dependency（依赖分析）
   "如果挂了大学英语III，会影响哪些模块？"
   → 从课程出发，反向遍历依赖图
   → 找到所有受影响的模块、规则、毕业条件
   → 输出 "影响范围：专业核心模块 → 总学分 → 毕业条件 R003"

3. Simulation（假设模拟）
   "如果下个学期补修内科学并通过，毕业状态会变吗？"
   → 在 KG 上注入假设数据（+内科学通过, 12 学分）
   → 重新触发 Audit Engine 计算
   → 输出 "模拟结果 vs 当前状态" 的差异
```

### 9.2 概念图（含依赖边）

```
课程 (Course)
  │
  ├── BELONGS_TO ──→ 模块 (Module)
  │                       │
  │                       ├── PART_OF ──→ 模块组 (ModuleGroup)
  │                       │                    │
  │                       │                    └── PART_OF ──→ 培养方案 (TrainingProgram)
  │                       │                                         │
  │                       │                                         ├── DEFINED_BY ──→ 专业 (Major)
  │                       │                                         │                       │
  │                       │                                         │                       └── OFFERED_BY ──→ 学院 (College)
  │                       │                                         │                                               │
  │                       │                                         │                                               └── PART_OF ──→ 学校 (School)
  │                       │                                         │
  │                       │                                         └── GOVERNED_BY ──→ 毕业规则 (GraduationRule)
  │                       │
  │                       └── REQUIRES ──→ 前置课程 (Prerequisite)
  │
  ├── SUBSTITUTED_BY ──→ 替代课程 (Substitute)
  │
  └── ALIAS_OF ──→ 课程别名 (Alias)


学生 (Student)
  │
  ├── ENROLLED_IN ──→ 专业 (Major)
  ├── ENROLLED_AT ──→ 年级 (Grade)
  │
  └── HAS_TAKEN ──→ 成绩记录 (CourseRecord)
                         │
                         └── REFERENCES ──→ 课程 (Course)
```

### 9.3 它如何让 Explain 变得漂亮

```
没有 Academic KG：

  User: "为什么大学英语III 还不够毕业？"
  System: "因为专业核心模块还差 6 学分。"
  结果：只有事实，没有上下文。

有了 Academic KG：

  User: "为什么大学英语III 还不够毕业？"
  System:
    """
    大学英语III（ENG1003, 3学分）属于：
      专业核心模块 → 专业教育课程 → 临床医学专业 → 第一临床医学院

    当前状态：
      专业核心模块要求 120 学分，你已完成 114 学分，还差 6 学分。

    差距来源：
      1. 内科学（CLI2001）未通过 → 欠 12 学分
      2. 病理生理学（CLI3002）未修读 → 欠 4 学分
      3. 大学英语III 已通过（+3 学分），但不足以填补其它缺口
    """

  Explain Tree 的构建方式：
    不是 LLM 推理 ╳
    而是沿 Academic KG 的关系边遍历 √
```
### 9.4 Dependency 示例：影响范围分析

```
User: "如果大学英语III 挂了，会影响什么？"

KG 反向遍历：
  Course(ENG1003) → Module(专业核心)
      → TrainingProgram(临床医学2023) → GraduationRule(R003: 专业核心≥120)
      → Prerequisite(BIO2002 生理学的前置课是 ENG1003)

输出：
  """
  大学英语III（ENG1003, 3学分）挂科的影响范围：

  直接影响：
    1. 专业核心模块缺少 3 学分（当前 114/120 → 变成 111/120）
    2. 缺口从 6 学分扩大到 9 学分

  间接影响：
    3. 生理学（BIO2002）的前置条件是 ENG1003 通过
       → 如果 ENG1003 未通过，即使修了生理学也可能不被认可
    4. 总学分要求的压力增大
    5. 毕业风险从 HIGH 升级到 CRITICAL（学分缺口率 > 50%）
  """
```

### 9.5 Simulation 示例：假设情景模拟

```
User: "如果我下学期补修内科学 + 外科学，毕业状态会变吗？"

KG Simulation：
  1. 注入假设: CLI2001(内科学, 12学分, passed) + CLI2002(外科学, 10学分, passed)
  2. 重新触发 Audit Engine
  3. 输出差异:

  """
  当前状态：
    专业核心 114/120（差 6 学分），毕业状态 NOT_GRADUATED (at_risk)

  模拟结果（假设内科学+外科学均通过）：
    专业核心 136/120（超出 16 学分），毕业状态 NOT_GRADUATED (at_risk)
    
  变化：
    ✅ 专业核心模块：COMPLETE（+22 学分）
    ❌ 实践教学：仍差 32 学分（临床实习未开始）
    ❌ 总学分 164/260 → 仍差 96 学分
    
  结论：
    即使补修并通过两门核心课程，毕业状态不变——主要瓶颈是实践教学。
    建议优先关注第九学期开始的临床实习。
  """
```

### 9.6 实现方式

```
Academic KG 的实现不是一个新系统，而是对已有 Knowledge Database 的一种查询视角：

  SQLite 中已有：
    training_plans ← plan_courses → modules → course_substitutes → course_prerequisites

  利用 SQL JOIN 即可实现图遍历：
    -- "找出课程 X 在方案中的层级路径"
    SELECT pc.course_code,
           m.module_name,
           mg.module_group_name,
           tp.major_name,
           tp.college_name
    FROM plan_courses pc
    JOIN modules m ON pc.module_id = m.module_id
    JOIN training_plans tp ON m.plan_id = tp.plan_id
    WHERE pc.course_code = 'ENG1003' AND tp.plan_id = '...'

  通过这种查询，Explain Engine 可以：
    - 定位任何课程在培养方案层级中的位置
    - 回答"这门课属于哪个模块？→ 哪个模块组？→ 哪个方案？→ 哪个专业？"
    - 为 Explain Tree 提供完整的上下文链
```

---

## 9. 学生数据快照（Student Snapshot）

### 9.1 设计目标

> **AI 永远只读取一个统一的 Student Snapshot。**
> Snapshot 不是"结果集合"，而是 LLM 的**唯一数据入口**。
> LLM 不需要决定调用哪些 Tool —— Capability Layer 决定一切。

### 9.2 完整数据模型（v2.0 增强版）

```json
{
  "context_id": "snap-20260804-063000-abc123",
  "snapshot_version": "2.0.0",
  "state": "ANALYZED",
  "created_at": "2026-08-04T06:30:00+08:00",
  "ttl_seconds": 300,

  "student": {
    "student_id": "2023010001",
    "name": "张三",
    "college": "第一临床医学院",
    "major": "临床医学",
    "major_code": "100201K",
    "grade": "2023",
    "edu_level": "本科",
    "edu_length": 5,
    "current_semester": 4,
    "status": "在读"
  },

  "transcript": {
    "total_courses_taken": 62,
    "total_passed": 58,
    "total_failed": 4,
    "total_credits_earned": 142.0,
    "overall_gpa": 3.12,

    "by_category": {
      "公共必修": { "earned": 42.0, "required": 45.0, "missing": 3.0 },
      "专业必修": { "earned": 68.0, "required": 120.0, "missing": 52.0 },
      "公共选修": { "earned": 8.0, "required": 8.0, "missing": 0.0 },
      "专业选修": { "earned": 6.0, "required": 12.0, "missing": 6.0 },
      "实践教学": { "earned": 16.0, "required": 48.0, "missing": 32.0 },
      "创新创业": { "earned": 2.0, "required": 2.0, "missing": 0.0 }
    },

    "gpa_trend": [
      { "semester": "大一上", "gpa": 3.45 },
      { "semester": "大一下", "gpa": 3.30 },
      { "semester": "大二上", "gpa": 2.98 }
    ],

    "failed_courses": [
      {
        "course_code": "PHYS2001",
        "course_name": "大学物理B",
        "semester": "大一下",
        "original_score": 55,
        "retake_status": "passed",
        "retake_score": 72
      }
    ]
  },

  "curriculum_match": {
    "total_matched": 58,
    "total_unmatched": 4,
    "match_rate": 0.935,

    "matched_by_method": {
      "course_code": 37,
      "exact_name": 10,
      "alias": 8,
      "fuzzy": 2,
      "manual_rule": 1
    },

    "unmatched_courses": [
      {
        "course_code": "X9999",
        "course_name_raw": "未知课程X",
        "credits": 2.0,
        "reason": "不在当前培养方案中"
      }
    ]
  },

  "graduation": {
    "status": "NOT_GRADUATED",
    "sub_status": "at_risk",
    "total_required": 260.0,
    "total_earned": 142.0,
    "total_missing": 118.0,
    "completion_percentage": 54.6,

    "reason": [
      "专业核心模块还差 52 学分（必修为 120，已得 68）",
      "实践教学模块还差 32 学分（毕业实习未完成）",
      "公共必修模块还差 3 学分（概率论与数理统计未修读）",
      "专业选修模块还差 6 学分"
    ],

    "evidence": [
      {
        "type": "course_missing",
        "course_code": "MATH2001",
        "course_name": "概率论与数理统计",
        "credits": 3.0,
        "module": "公共必修",
        "status": "not_taken"
      },
      {
        "type": "course_missing",
        "course_code": "CLI2002",
        "course_name": "外科学",
        "credits": 10.0,
        "module": "专业核心",
        "status": "not_taken"
      },
      {
        "type": "course_failed",
        "course_code": "PHYS2001",
        "course_name": "大学物理B",
        "credits": 3.0,
        "module": "专业必修",
        "status": "failed_but_retake_passed"
      },
      {
        "type": "module_incomplete",
        "module_name": "实践教学",
        "missing_credits": 32.0,
        "reason": "临床实习（INT5001, 48学分）尚未开始（第 9 学期）"
      }
    ],

    "module_results": [
      {
        "module_name": "公共必修",
        "status": "INCOMPLETE",
        "required": 45.0,
        "earned": 42.0,
        "missing": 3.0,
        "missing_courses": [
          { "course_code": "MATH2001", "course_name": "概率论与数理统计", "credits": 3.0, "status": "not_taken" }
        ]
      },
      {
        "module_name": "公共选修",
        "status": "COMPLETE",
        "required": 8.0,
        "earned": 8.0,
        "missing": 0.0,
        "missing_courses": []
      }
    ],

    "special_requirements": [
      {
        "name": "大学英语四级",
        "status": "NOT_CHECKED"
      },
      {
        "name": "体质健康测试",
        "status": "PASSED",
        "score": 72
      }
    ]
  },

  "risk": {
    "level": "HIGH",
    "score": 62,
    "factors": [
      { "name": "学分缺口率", "weight": 0.30, "score": 85, "detail": "缺口 118 / 260 = 45.4%" },
      { "name": "学期容量", "weight": 0.25, "score": 70, "detail": "剩余 6 学期 × 25 = 150 > 118，容量紧张" },
      { "name": "挂科记录", "weight": 0.20, "score": 30, "detail": "1 门挂科已重修通过" }
    ]
  },

  "confidence": {
    "match": 0.94,
    "audit": 1.0,
    "risk": 0.86,
    "overall": 0.93
  },

  "validation": {
    "passed": true,
    "warnings": []
  },

  "data_freshness": {
    "transcript_as_of": "2026-08-04",
    "plan_id": "clinical_medicine_2023_v1",
    "plan_version": "2023.1",
    "plan_effective_from": "2023-09-01",
    "plan_effective_to": "2027-07-01",
    "snapshot_generated_at": "2026-08-04T06:30:00+08:00",
    "snapshot_expires_at": "2026-08-04T06:35:00+08:00"
  },

  "meta": {
    "school_code": "gdmru",
    "provider": "zhengfang_v9"
  }
}
```

### 9.3 reason 和 evidence 的设计逻辑

```
reason（原因）：
  人类可读的摘要列表，每一条指向一个具体问题。
  目标：LLM 可以直接引用，无需"理解"底层数据结构。

  "专业核心模块还差 52 学分"
  "公共必修模块还差 3 学分"
  ...

evidence（证据）：
  结构化的证据列表，每条证据包含来源溯源信息。
  目标：前端可渲染为可展开的卡片；Explain Engine 可据此构建 Explain Tree。
  每一条都有 course_code / module_name / status / detail —— 完全可审计。

分工：
  reason  → LLM 读，转述给用户（"你还差 52 学分"）
  evidence → Explain Engine 读，构建 Explain Tree
          → 前端读，渲染详情卡片
          → Trace Engine 读，记录审计日志
```

---

## 11. Confidence：多维可信度 + Provenance

### 10.1 为什么不能只有一个数字

```
❌ 单一置信度：
  { "confidence": 0.92 }

  问题：
  - 课程 100% 匹配（match=1.0）
  - 审核逻辑 100% 可靠（audit=1.0）
  - 风险预测只有 86%（risk=0.86，预测本质不是 100%）
  → 三者混为一个 0.92，丢失关键信息

✅ 多维置信度：
  {
    "confidence": {
      "match": 0.97,
      "audit": 1.0,
      "risk": 0.86,
      "overall": 0.94
    }
  }

  含义：
  - match=0.97：课程匹配率 97%，3% 未匹配
  - audit=1.0：审核逻辑 100% 确定（所有规则可评估）
  - risk=0.86：风险预测本质上是统计推断，不可能 100%
  - overall=0.94：加权综合
```

### 10.2 各维度计算方式

| 维度 | 含义 | 计算方式 | 可独立为 1.0？ |
|------|------|----------|--------------|
| `match` | 课程匹配置信度 | `match_rate × alias_coverage`，反映匹配质量 | 是（所有课程精确匹配） |
| `audit` | 审核逻辑置信度 | 所有 CEL 规则是否可评估、无 UNKNOWN 状态 | 是（所有规则可评估） |
| `risk` | 风险预测置信度 | `1 - (uncertainty_factor)`，预测天然有不确定性 | **否**（预测不可能是 1.0） |
| `overall` | 综合可信度 | 加权平均，用于 Policy Layer 决策 | 仅参考 |

### 11.4 Provenance：数据来源溯源

> **Confidence 告诉 LLM "有多可信"。Provenance 告诉 LLM "数据从哪来"。**

```
❌ 没有 Provenance：
  { "course_name": "大学英语III", "score": 88 }

  → LLM 不知道这个数据从哪来的 → 无法回答"这个数据可靠吗？"

✅ 有 Provenance：
  {
    "course_name": "大学英语III",
    "score": 88,
    "provenance": {
      "source": "jw.gdmu.edu.cn",
      "source_type": "zhengfang_v9_cj_tool",
      "fetched_at": "2026-08-04T06:30:00+08:00",
      "data_as_of": "2026-08-04",
      "request_id": "uuid-cj-001",
      "confidence": 1.0
    }
  }

  → LLM 可以自信地说："根据今天从教务系统获取的数据，大学英语III 成绩为 88 分。"
```

**Provenance 在 Snapshot 中的位置**：

```json
{
  "transcript": {
    "provenance": {
      "source": "jw.gdmu.edu.cn",
      "source_type": "zhengfang_v9_cj_tool",
      "fetched_at": "2026-08-04T06:30:00+08:00",
      "data_as_of": "2026-08-04"
    },
    "courses": [...]
  },

  "curriculum_match": {
    "provenance": {
      "source": "ADE Knowledge Database",
      "plan_id": "clinical_medicine_2023_v1",
      "plan_version": "2023.1",
      "compiled_at": "2026-07-15T00:00:00+08:00",
      "compiler_version": "1.0.0"
    }
  },

  "graduation": {
    "provenance": {
      "source": "ADE Audit Engine",
      "engine_version": "1.0.0",
      "rule_set_id": "gdmru_v2023.1",
      "computed_at": "2026-08-04T06:30:01+08:00"
    }
  },

  "risk": {
    "provenance": {
      "source": "ADE Risk Scorer",
      "model_version": "1.0.0",
      "computed_at": "2026-08-04T06:30:01+08:00"
    }
  }
}
```

### 11.5 Policy Layer 如何使用

```
Policy 决策矩阵：

  if match.confidence < 0.50 → 阻断（匹配率太低）
  if audit.confidence < 0.80 → 阻断（审核逻辑不可靠）
  if risk.confidence < 0.60 → 降级为 WARNING（风险预测不可靠但仍可展示）
  if overall < 0.80 → 阻断（综合不可靠）
```

---

## 11. Execution Graph：超越毕业的多场景复用

### 11.1 为什么需要 Execution Graph

```
当前架构：
  Planner → Capability → Analyzer → Snapshot

问题：
  这个链路只适用于"毕业审核"一个场景。
  但未来还有：
    · 考研评估（成绩 + 四六级 + GPA 趋势 + 科研经历）
    · 就业分析（技能课程 + 绩点 + 实习 + 证书）
    · 保研资格（排名 + GPA + 竞赛 + 论文）
    · 奖学金评定（综合成绩 + 第二课堂 + 志愿服务）
    · 选课建议（缺口分析 + 兴趣偏好 + 容量约束）
    · 学业预警（挂科检测 + 趋势分析 + 毕业倒计时）

如果每个场景都单独写一条 Planner→Analyzer 链路 → 大量重复代码
```

### 11.2 Execution Graph 架构

```mermaid
flowchart TB
    PL[Planner<br/>识别意图] --> EG[Execution Graph<br/>选择执行图]

    subgraph "Execution Graph 仓库"
        G1[graduation_check.graph<br/>FETCH→VALIDATE→MATCH→AUDIT→RISK→EXPLAIN→SNAPSHOT]
        G2[postgrad_eval.graph<br/>FETCH→VALIDATE→GPA_TREND→CET→RESEARCH→RANK→SNAPSHOT]
        G3[employment_analysis.graph<br/>FETCH→VALIDATE→SKILL_MATCH→INTERNSHIP→CERT→SNAPSHOT]
        G4[scholarship_check.graph<br/>FETCH→VALIDATE→GPA→SECOND_CLASS→VOLUNTEER→SNAPSHOT]
        G5[course_planning.graph<br/>FETCH→VALIDATE→GAP_ANALYSIS→CAPACITY→PREFERENCE→PLAN]
    end

    EG --> G1
    EG --> G2
    EG --> G3
    EG --> G4
    EG --> G5

    G1 --> CL[Capability Layer<br/>执行图中定义的 Capability 链]
    CL --> SS[Snapshot]
    SS --> LLM[LLM 解释]

    style EG fill:#f8bbd0,stroke:#c2185b
```

### 11.3 Execution Graph 定义

```json
{
  "graph_id": "graduation_check",
  "description": "毕业资格审核",
  "version": "1.0.0",

  "steps": [
    { "id": "fetch_transcript",  "capability": "GetTranscript",     "params": { "student_id": "$input.sid" }, "depends": [] },
    { "id": "fetch_info",        "capability": "GetStudentInfo",    "params": { "student_id": "$input.sid" }, "depends": [] },
    { "id": "validate",          "capability": "ValidateData",      "params": { "data": ["$fetch_transcript", "$fetch_info"] }, "depends": ["fetch_transcript", "fetch_info"] },
    { "id": "load_plan",         "capability": "GetTrainingProgram","params": { "major": "$fetch_info.major_code", "grade": "$fetch_info.grade" }, "depends": ["fetch_info"] },
    { "id": "match",             "capability": "MatchCourse",       "params": { "transcript": "$fetch_transcript", "plan": "$load_plan" }, "depends": ["fetch_transcript", "load_plan"] },
    { "id": "audit",             "capability": "CheckGraduation",   "params": { "context": "$match" }, "depends": ["match", "validate"] },
    { "id": "risk",              "capability": "AssessRisk",        "params": { "context": "$audit" }, "depends": ["audit"] },
    { "id": "build_snapshot",    "capability": "BuildSnapshot",     "params": { "context": "$risk" }, "depends": ["risk"] }
  ],

  "parallel_groups": [["fetch_transcript", "fetch_info"], ["validate"], ["load_plan"], ["match"], ["audit"], ["risk"], ["build_snapshot"]],

  "output": "StudentSnapshot",
  "on_failure": "ABORT_WITH_REASON"
}
```

### 11.4 Execution Graph 的价值

```
没有 Execution Graph：
  每个场景写一条 Planner 逻辑
  → 考研评估的逻辑写在考研模块里
  → 就业分析的逻辑写在就业模块里
  → 毕业审核的逻辑写在审核模块里
  → 10 个场景 = 10 套类似的 Planner 代码

有了 Execution Graph：
  每个场景定义一个 .graph JSON
  → Planner 读取 .graph → 执行
  → 新场景 = 写一个新 .graph 文件（声明式）
  → Capability 层完全复用
```

---

## 12. MCP 协作方案

### 12.1 数据来源矩阵

```
┌──────────────────┬───────────────┬───────────────┬──────────────┐
│ 数据              │ 来源           │ 更新频率       │ 获取方式      │
├──────────────────┼───────────────┼───────────────┼──────────────┤
│ 学生基本信息       │ MCP Tool      │ 按需           │ grxx_tool    │
│ 成绩单            │ MCP Tool      │ 按需           │ cj_tool      │
│ GPA              │ MCP Tool      │ 按需           │ gpa_tool     │
│ 课表              │ MCP Tool      │ 按需           │ kb_tool      │
│ 考试信息          │ MCP Tool      │ 按需           │ ks_tool      │
│ 学业进展          │ MCP Tool      │ 按需           │ xsxyqk_tool  │
├──────────────────┼───────────────┼───────────────┼──────────────┤
│ 培养方案           │ Knowledge DB  │ Compiler 写入   │ Capability   │
│ 课程别名           │ Knowledge DB  │ 渐进完善         │ Capability   │
│ 毕业规则(CEL)      │ Rules 文件     │ 版本更新         │ Capability   │
│ 人工映射规则       │ Rules 文件     │ 渐进完善         │ Capability   │
├──────────────────┼───────────────┼───────────────┼──────────────┤
│ 毕业分析           │ Audit Engine  │ 按需计算         │ Capability   │
│ 风险评估           │ Risk Scorer   │ 按需计算         │ Capability   │
│ 解释              │ Explain Engine│ 按需生成         │ Capability   │
└──────────────────┴───────────────┴───────────────┴──────────────┘
```

### 12.2 核心原则：LLM 不决定调用什么

```
❌ 反模式（LLM 决策 Tool 调用）：

  User → LLM → "我需要调 grxx_tool + cj_tool + gpa_tool"
              → 调三个 Tool
              → "然后我自己算毕业条件..."
              → 幻觉风险极高

✅ 正确模式（Execution Graph 决策）：

  User → Planner → Execution Graph → Capability Layer
       └─ LLM 只负责识别意图 "这是毕业审核"
       └─ Execution Graph 决定执行哪些 Capability
       └─ Capability Layer 编排 Tool + KB + Engine
       └─ LLM 最后只读 Snapshot

对于毕业审核这种高可靠场景：
  → Capability Layer 完成整个审核流程
  → 只把 StudentSnapshot 交给 LLM 做解释
  → 从架构层面消除 AI 幻觉空间
```

### 12.3 推荐架构

```
┌─────────────────────────────────────────────────────────┐
│                    LLM Agent                             │
│  职责: 意图识别 → 交给 Planner → 读取 Snapshot → 解释     │
│  禁止: 直接调 MCP Tool, 自行计算, 构造数据                │
└────────────────────┬────────────────────────────────────┘
                     │
┌────────────────────▼────────────────────────────────────┐
│                 Planner + Execution Graph                │
│  职责: 意图 → 选择 Graph → 执行 Capability 链            │
└────────────────────┬────────────────────────────────────┘
                     │
┌────────────────────▼────────────────────────────────────┐
│                 Capability Layer                         │
│  职责: 编排 MCP Tool + Knowledge DB + Audit Engine       │
│        构建 Snapshot                                     │
└────┬──────────────┬─────────────────┬───────────────────┘
     │              │                 │
     ▼              ▼                 ▼
┌─────────┐  ┌─────────────┐  ┌──────────────────┐
│MCP Tool │  │Knowledge DB │  │Graduation Audit  │
│ Layer   │  │JSON+SQLite+ │  │Engine            │
│         │  │Rules        │  │                  │
└─────────┘  └─────────────┘  └──────────────────┘
```

---

## 13. 目录结构设计

### 13.1 推荐目录结构

```
academic-copilot-framework/
│
├── packages/
│   │
│   ├── compiler/                        # ★ Curriculum Compiler（新增）
│   │   ├── __init__.py
│   │   ├── ocr.py                       #   PDF/Word → 文本 + 表格
│   │   ├── parser.py                    #   文本 → IR
│   │   ├── normalizer.py                #   IR → 标准化 IR
│   │   ├── validator.py                 #   校验 IR
│   │   ├── compiler.py                  #   IR → JSON + SQLite
│   │   └── pipeline.py                  #   流水线编排（主入口）
│   │
│   ├── domain/                          # 领域模型（已有）
│   │   ├── entities.py                  #   15 frozen dataclasses
│   │   ├── serialization.py
│   │   └── event_bus.py
│   │
│   ├── knowledge/                       # Knowledge Database（增强）
│   │   ├── __init__.py
│   │   ├── store.py                     #   SQLite CRUD
│   │   ├── loader.py                    #   JSON → SQLite 导入
│   │   ├── querier.py                   #   查询接口
│   │   ├── version_manager.py           #   版本管理
│   │   ├── exporter.py                  #   SQLite → JSON 导出
│   │   └── sync.py                      #   JSON ↔ SQLite 同步
│   │
│   ├── schemas/                         # JSON Schema（已有）
│   │   ├── training_program_v1.json
│   │   ├── transcript_v1.json
│   │   ├── snapshot_v2.json             #   v2: 含 reason + evidence
│   │   ├── validator.py
│   │   └── migration.py
│   │
│   ├── matcher/                         # 课程匹配引擎（已有）
│   │   ├── exact_matcher.py
│   │   ├── normalize_matcher.py
│   │   ├── alias_matcher.py
│   │   ├── fuzzy_matcher.py
│   │   ├── manual_rule_matcher.py
│   │   ├── matcher_pipeline.py
│   │   ├── alias_store.py
│   │   └── manual_rule_store.py
│   │
│   ├── audit/                           # 毕业审核引擎（已有）
│   │   ├── module_accumulator.py
│   │   ├── graduation_decider.py
│   │   ├── risk_scorer.py
│   │   ├── prerequisite_checker.py
│   │   ├── substitute_resolver.py
│   │   └── audit_orchestrator.py
│   │
│   ├── graph/                           # ★ Academic Knowledge Graph（新增）
│   │   ├── __init__.py
│   │   ├── traversal.py                 #   关系遍历（SQL JOIN 实现）
│   │   ├── path_finder.py               #   课程→模块→方案→专业的路径查询
│   │   └── context_builder.py           #   为 Explain Engine 构建上下文
│   │
│   ├── execution_graph/                 # ★ Execution Graph（新增）
│   │   ├── __init__.py
│   │   ├── loader.py                    #   加载 .graph 定义
│   │   ├── executor.py                  #   执行 Graph 中的 Capability 链
│   │   └── registry.py                  #   Graph 注册表
│   │
│   ├── snapshot/                        # 快照构建器（增强）
│   │   ├── __init__.py
│   │   ├── builder.py                   #   组装 Snapshot（含 reason+evidence 构建）
│   │   ├── reason_builder.py            #   ★ 从 Audit 结果生成 reason
│   │   ├── evidence_builder.py          #   ★ 从 Audit + KG 生成 evidence
│   │   └── freshness_tracker.py
│   │
│   ├── adapters/                        # 适配器层（已有）
│   │   ├── school_provider.py
│   │   ├── knowledge_provider.py
│   │   └── tool_schema.py
│   │
│   ├── rules/                           # 规则存储（已有，重组）
│   │   ├── cel/
│   │   │   ├── gdmru_graduation_2023.cel
│   │   │   ├── gdmru_graduation_2020.cel
│   │   │   ├── gdmru_innovation_2023.cel
│   │   │   ├── gdmru_thesis_2023.cel
│   │   │   └── gdmru_english_2023.cel
│   │   ├── manual_rules.json
│   │   └── rule_registry.py
│   │
│   ├── validation/ explanation/ policy/ capability/ planner/ analyzer/ sdk/
│
├── data/                                # 数据文件
│   ├── plans/                           #   JSON 培养方案
│   │   └── gdmru/
│   │       ├── clinical_medicine_2023_v1.json
│   │       └── ...
│   │
│   ├── kb/                              #   SQLite 数据库
│   │   └── gdmru_kb.sqlite
│   │
│   └── aliases/                         #   别名库
│       └── gdmru_aliases.json
│
├── graphs/                              # ★ Execution Graph 定义（新增）
│   ├── graduation_check.graph
│   ├── postgrad_eval.graph
│   ├── employment_analysis.graph
│   ├── scholarship_check.graph
│   └── course_planning.graph
│
├── tests/
└── docs/
```

### 13.2 关键目录职责

| 目录 | 职责 | v2.0 变化 |
|------|------|-----------|
| `compiler/` | 培养方案 PDF/Word → JSON → SQLite | **新增** |
| `knowledge/` | JSON + SQLite 统一存储与同步 | 增强（新增 sync.py） |
| `graph/` | Academic Knowledge Graph 概念模型 | **新增** |
| `execution_graph/` | 多场景 Capability 链编排 | **新增** |
| `snapshot/` | Snapshot 构建，含 reason/evidence 生成 | 增强（新增 reason/evidence builder） |
| `rules/` | CEL 规则按领域拆分 | 重组（拆分 graduation/innovation/thesis/english） |
| `data/plans/` | JSON 培养方案文件 | 明确职责：Source of Truth |
| `data/kb/` | SQLite 数据库文件 | 明确职责：查询加速 |
| `graphs/` | Execution Graph 定义文件 | **新增** |

---

## 14. 扩展性设计

### 14.1 多学校 · 多教务系统

```
SchoolProvider 接口：
  · get_config()        → SchoolConfig
  · map_fields()        → 字段映射
  · parse_semester()    → 学期格式
  · compute_gpa()       → GPA 公式
  · get_kb_source()     → KB 数据来源（Compiler 输出 / API / 手动）

支持：
  - 正方教务 V9（GDMU）
  - 青果教务（预留）
  - 强智教务（预留）
```

### 14.2 新学校接入清单

```
Step 1: 创建 SchoolProvider（~2h）
Step 2: Compiler 导入培养方案（~4h）
Step 3: 编写 CEL 规则（~2h）
Step 4: 补充别名（~1h）
Step 5: 编写 manual_rules（~1h）
Step 6: 回归测试（~4h）
─────────────────────────
合计: ~1.5 人日 / 学校
```

### 14.3 扩展点总结

| 扩展维度 | 机制 | 工作量 |
|----------|------|--------|
| 新学校 | SchoolProvider + Compiler 导入 | ~1.5 人日 |
| 新教务系统 | SchoolProvider 实现 | ~2 小时 |
| 新专业 | Compiler 导入 | ~1 小时（自动） |
| 新方案版本 | Compiler 导入 + CEL rules | ~2 小时 |
| 新场景（考研/就业） | 新增 Execution Graph 定义 | ~0.5 人日 |
| 新规则类型 | 新增 .cel 文件 | ~1 小时 |

---

## 15. 风险分析与缓解

| 风险 | 概率 | 影响 | 缓解 |
|------|------|------|------|
| Compiler OCR 准确率不足 | 中 | 高 | 人工复核界面 + 渐进式自动化（Phase A→B→C） |
| JSON 录入错误 | 高 | 极高 | Schema 校验 + 学分一致性自检 + 人工双审 |
| 课程代码不一致 | 中 | 高 | P1→P5 渐进降级 + 反馈驱动补充别名 |
| 模糊匹配误匹配 | 中 | 中 | confidence 降级 + Policy P004 阻断 |
| 方案版本选择错误 | 低 | 极高 | effective_from/to 精确窗口 |
| 毕业审核误判 | 低 | 极高 | Policy 低置信度阻断 + Explain 溯源 |
| match/audit/risk 置信度混用 | 中 | 中 | Confidence 三维拆分 + Policy 矩阵 |

---

## 16. 开发路线图：Phase A → J

### 16.1 Phase 规划

> **核心原则：Phase C（Schema Validator）必须在 Phase D（Matcher）之前——否则后续所有匹配和审核可能建立在错误数据上。**

```
Phase A:  Compiler MVP          目标: 临床医学 PDF → 第一份 JSON
          预计: ~8 天
          验收: Schema 校验通过 + 学分一致性自检通过

Phase B:  Knowledge Database    目标: JSON + SQLite + Rules 统一存储
          预计: ~5 天
          验收: JSON ↔ SQLite 同步机制 + 版本查询

Phase C:  Schema Validator      目标: 培养方案 JSON Schema 严格校验
          预计: ~3 天
          验收: V-S01~V-S06 全部校验规则通过

Phase D:  Curriculum Matcher    目标: 五层匹配（P1→P5）
          预计: ~5 天
          验收: 方案全量课程 match_rate ≥ 90%

Phase E:  Audit Engine          目标: 毕业审核（Module→Credit→CEL→Special）
          预计: ~6 天
          验收: 10 个案例人工验证 100% 准确

Phase F:  Snapshot Builder      目标: 含 reason + evidence + provenance
          预计: ~4 天
          验收: Snapshot JSON 符合 v2 Schema

Phase G:  Execution Graph       目标: 声明式 DAG Graph 执行器
          预计: ~4 天
          验收: graduation_check.graph 端到端执行

Phase H:  Capability Layer      目标: TypedCapability + Cache 集成
          预计: ~5 天
          验收: 14 个 Capability 类型安全 + TTL 差异化

Phase I:  MCP Adapter           目标: 对接已有 GDMU MCP Server
          预计: ~3 天
          验收: Transcript 端到端获取 + Snapshot 构建

Phase J:  Copilot               目标: LLM 集成 + 端到端测试
          预计: ~5 天
          验收: 10 个真实对话场景通过
```

### 16.2 为什么 Phase C 必须在 Phase D 之前

```
Phase D (Matcher) 需要读取培养方案的 module/course/credits 数据。
如果这些数据有错误（学分不一致、课程代码缺失），Matcher 会基于错误数据产生错误匹配。

Phase C (Schema Validator) 的职责就是在 Matcher 之前拦截这些错误：
  - "模块累计 159 ≠ 声明 160" → 阻断，修正方案
  - "30% 课程无代码" → 阻断，补充代码
  - "选修课容量不足" → 阻断，检查录入

只有通过 Phase C 校验的方案，才能进入 Phase D 匹配。


---

## 19. 总结：ADE 架构与设计理由

### 19.1 推荐架构总览（v3.0）

```
                    ┌──────────────────────────┐
                    │   Curriculum Compiler     │
                    │   PDF → AST → IR → JSON   │
                    └────────────┬─────────────┘
                                 │
                    ┌────────────▼─────────────┐
                    │    Knowledge Database     │
                    │  (JSON + SQLite + Rules)  │
                    └────────────┬─────────────┘
                                 │
              ┌──────────────────┼──────────────────┐
              │                  │                  │
    ┌─────────▼──────┐  ┌───────▼───────┐  ┌───────▼───────┐
    │Schema Validate │  │ Rule Validate │  │  Consistency  │
    │   (Stage 1)    │  │   (Stage 2)   │  │   (Stage 3)   │
    └─────────┬──────┘  └───────┬───────┘  └───────┬───────┘
              │                  │                  │
              └──────────────────┼──────────────────┘
                                 │
                         Validation Pipeline
                                 │
              ┌──────────────────┼──────────────────┐
              │                  │                  │
    ┌─────────▼──────┐  ┌───────▼───────┐  ┌───────▼───────┐
    │    Matcher     │  │ Audit Engine  │  │  CEL Rules    │
    │   (P1 → P5)    │  │               │  │               │
    └─────────┬──────┘  └───────┬───────┘  └───────┬───────┘
              │                  │                  │
              └──────────────────┼──────────────────┘
                                 │
              ┌──────────────────┼──────────────────┐
              │                  │                  │
    ┌─────────▼──────┐  ┌───────▼───────┐
    │Academic KG     │  │  Execution    │
    │Explain+Depend  │  │  Graph        │
    │ +Simulation    │  │  (TypedCap)   │
    └─────────┬──────┘  └───────┬───────┘
              │                  │
              └──────────────────┼──────────────────┘
                                 │
                    ┌────────────▼─────────────┐
                    │      Student Snapshot     │
                    │  (reason+evidence+provenance)│
                    └────────────┬─────────────┘
                                 │
              ┌──────────────────┼──────────────────┐
              │                  │                  │
    ┌─────────▼──────┐  ┌───────▼───────┐  ┌───────▼───────┐
    │  Confidence    │  │   Explain     │  │    Audit       │
    │ match/audit/   │  │   Engine      │  │   Validate     │
    │ risk+provenance│  │               │  │   (Stage 4)    │
    └─────────┬──────┘  └───────┬───────┘  └───────┬───────┘
              │                  │                  │
              └──────────────────┼──────────────────┘
                                 │
                          LLM Agent
                    （只读 Snapshot · 只做解释）
```

### 19.2 十四条设计理由

1. **Deterministic First**：所有计算由确定性程序完成，LLM 只做解释。从架构层面消除 AI 幻觉，不靠 Prompt 约束。

2. **Single Source of Truth**：成绩只能来自教务、培养方案只能来自 Compiler、Snapshot 只能来自 Audit。LLM 永远不能自己产生 Truth。

3. **Compiler Driven Architecture**：所有学校走同一条 PDF → AST → IR → JSON 流水线。GDMU、深圳大学、中山大学——一个 Compiler 搞定。

4. **JSON → SQLite，不是 SQLite → JSON**：JSON 是 Source of Truth（Git），SQLite 是查询加速层（Index）。不犯方向性错误。

5. **Validation Pipeline 贯穿全流程**：四阶段管线（Schema→Rule→Consistency→Audit），每阶段阻断脏数据。LLM 永远不会看到未通过校验的数据。

6. **五层匹配的渐进降级**：P1 (100%) → P5 (80%)，每层独立可测，confidence 逐层标注。

7. **Confidence 三维 + Provenance**：match/audit/risk 分别计算；每个数据点标注来源和时间。LLM 能自信地说"数据来自教务系统，今天刚更新"。

8. **Snapshot 含 reason + evidence**：reason 给 LLM 直接用，evidence 给 Explain Engine 构建可追溯的解释树。

9. **Academic KG 三维能力**：Explain（解释）+ Dependency（影响分析）+ Simulation（假设模拟）。基于 SQL JOIN，不是 Neo4j。

10. **Execution Graph 声明式 DAG**：每个步骤声明 `depends`，Graph 自动推断执行顺序。新场景 = 新 .graph 文件。

11. **Typed Capability<I,O>**：每个 Capability 有明确的输入输出类型。`GetTranscript → Transcript`，编译期可检查。

12. **Capability + Cache**：Transcript 24h、Schedule 30min、Exam 2h——TTL 差异化，不每次都打 MCP。

13. **CEL Rules 按领域拆分**：graduation.cel / innovation.cel / thesis.cel / english.cel。问题定位秒级，学校特例只换文件不动代码。

14. **LLM 不决策调用**：Planner 识别意图 → Execution Graph 选择执行链 → Capability Layer 编排一切 → LLM 只读 Snapshot。

### 19.3 现在可以进入开发：Phase A → J

> 架构已足够成熟。建议按以下顺序推进——每个 Phase 都有明确的验收标准。

```
Phase A:  Compiler MVP          ← 把临床医学 PDF 变成第一份 JSON
Phase B:  Knowledge Database    ← JSON + SQLite + Rules 统一存储
Phase C:  Schema Validator      ← 培养方案 JSON Schema 校验（在 Matcher 之前！）
Phase D:  Curriculum Matcher    ← 五层匹配（用 Phase C 确保数据干净）
Phase E:  Audit Engine           ← 毕业审核（Module→Credit→CEL→Special）
Phase F:  Snapshot Builder       ← 含 reason + evidence + provenance
Phase G:  Execution Graph        ← 声明式 DAG（先做 graduation_check.graph）
Phase H:  Capability Layer       ← TypedCapability + Cache 集成
Phase I:  MCP Adapter            ← 对接已有 GDMU MCP Server
Phase J:  Copilot                ← LLM 集成 + 端到端测试
```

> Phase C（Schema Validator）必须在 Phase D（Matcher）之前——否则后续所有匹配和审核可能建立在错误数据上。

---

> **文档结束（v3.0 — 第二轮评审修订版）**  
> *v3.0 修订：项目更名 Academic Decision Engine (ADE)；Compiler 新增 AST 层；新增 Validation Pipeline（4 阶段）；Knowledge Graph 升级为 Explain + Dependency + Simulation；Confidence 增加 Provenance；Execution Graph 升级为声明式 DAG + TypedCapability<I,O>；Capability 增加 Cache 层；新增 Single Source of Truth 原则（四原则）；开发路线改为 Phase A→J。*  
> *核心哲学：Deterministic First + Single Source of Truth + Compiler Driven + LLM 不决策。*  
> *ADE 是整个 Academic Copilot Framework 的确定性业务核心引擎——MCP 是数据入口，LLM 是交互层。*

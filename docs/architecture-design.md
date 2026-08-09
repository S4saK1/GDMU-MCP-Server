# Academic Copilot Framework (ACF) — 软件架构设计文档

> **文档版本**：v3.1 Final（架构冻结）  
> **作者**：ACF 架构组  
> **日期**：2026-08-04  
> **状态**：✅ 架构冻结 — 进入 M0 契约定义阶段  
> **核心目标**：最大限度避免 AI 幻觉，确保成绩、学分、毕业审核、培养方案等结果均来自可信数据源。  
> **第一原则**：宁可拒绝回答，也绝不猜测。  
> **v3.1 最终冻结**：Domain Model、Planner、Capability、Explain Engine、Policy Layer、Event Bus、Rule DSL（兼容 CEL）；GDMU 为第一个 Adapter；ACF 面向所有正方 V9 高校。

---

## 目录

1. [项目目标](#1-项目目标)
2. [总体架构](#2-总体架构)
3. [Domain Model — 领域模型](#3-domain-model--领域模型)
4. [数据流 & State Machine](#4-数据流--state-machine)
5. [模块设计](#5-模块设计)
6. [Tool 设计规范](#6-tool-设计规范)
7. [Capability Layer — 能力层](#7-capability-layer--能力层)
8. [Planner — 规划器](#8-planner--规划器)
9. [Student Snapshot — Agent Context](#9-student-snapshot--agent-context)
10. [Validation Layer — 验证层](#10-validation-layer--验证层)
11. [Curriculum Parser — 课程解析器](#11-curriculum-parser--课程解析器)
12. [Rule Engine — 规则引擎（兼容 CEL DSL）](#12-rule-engine--规则引擎兼容-cel-dsl)
13. [培养方案知识库设计](#13-培养方案知识库设计)
14. [Analysis Engine — 分析引擎体系](#14-analysis-engine--分析引擎体系)
15. [Explain Engine — 解释引擎](#15-explain-engine--解释引擎)
16. [Policy Layer — 策略层](#16-policy-layer--策略层)
17. [Event Bus — 领域事件](#17-event-bus--领域事件)
18. [Confidence & Data Freshness](#18-confidence--data-freshness)
19. [Cache Strategy — 缓存策略](#19-cache-strategy--缓存策略)
20. [Prompt 设计规范](#20-prompt-设计规范)
21. [幻觉防御体系](#21-幻觉防御体系)
22. [Trace 机制](#22-trace-机制)
23. [Failure Strategy](#23-failure-strategy)
24. [扩展性设计](#24-扩展性设计)
25. [风险分析](#25-风险分析)
26. [开发 Milestone（含 M0 契约冻结）](#26-开发-milestone含-m0-契约冻结)
27. [RFC 流程](#27-rfc-流程)

---

## 1. 项目目标

### 1.1 愿景

构建一个**高可靠、可验证、可追溯**的毕业分析系统。LLM 负责**规划与解释**，所有数据、计算与结论由确定性程序生成。

### 1.2 核心目标

| 优先级 | 目标 | 衡量标准 |
|--------|------|----------|
| P0 | **零幻觉** | 100% 数据来自 Tool/KB |
| P0 | **先验证，再分析** | Validation Layer 覆盖率 100% |
| P0 | **可追溯** | Trace 覆盖率 100% |
| P0 | **可解释** | 每条结论附带 Explain 链路 |
| P0 | **Fail Closed** | 异常路径 100% 覆盖 |
| P1 | **可验证** | 确定性计算，相同输入→相同输出 |
| P1 | **可扩展** | 新专业 ≤ 1 人日，新学校 ≤ 1.5 人日 |
| P2 | **可维护** | 核心模块覆盖率 ≥ 90% |

### 1.3 现状基础

| 资产 | 说明 |
|------|------|
| **GDMU-MCP-Server v2.0** | 19 个 MCP Tool，覆盖成绩/学籍/课表/考试/GPA/学业进展 |
| **正方 V-9.0 教务系统** | CAS + MFA 认证，API 全打通 |
| **gdmu-agent** | 工具实现层 |
| **待构建** | 培养方案 KB、五大新核心层 |

---

## 2. 总体架构

### 2.1 架构全景（v3.0）

```mermaid
graph TB
    User((学生)) -->|自然语言| LLM

    subgraph "LLM 层"
        LLM[LLM Agent<br/>角色：规划 + 解释 + 交互<br/>禁止：计算、猜测、构造数据]
    end

    subgraph "核心引擎层"
        direction TB
        PL[Planner / Orchestrator<br/>任务规划 · Tool Chain 编排]
        CL[Capability Layer<br/>原子能力封装：GetTranscript · MatchCourse · CalculateCredit · ...]
        SB[Snapshot Builder<br/>统一 Agent Context 构建]
        VL[Validation Layer<br/>数据校验 · 一致性检查]
        CP[Curriculum Parser<br/>课程标准化 · 别名解析]
        RE[Rule Engine<br/>毕业规则 DSL · 条件判定]
        AE[Analysis Engine<br/>Credit · GPA · Matcher · Module · Graduation · Risk · Planning]
        EE[Explain Engine<br/>结论可解释 · Why/How 溯源]
        PY[Policy Layer<br/>系统行为约束 · 降级策略]
        TE[Trace Engine<br/>全链路溯源 · 不可变日志]
    end

    subgraph "数据层"
        MCP[MCP Tool Layer]
        KB[培养方案 SQLite]
        RULES[毕业规则 DSL]
        ALIASES[课程别名库]
        CACHE[多级缓存]
    end

    LLM --> PL
    PL --> CL
    CL --> MCP
    CL --> KB
    CL --> RULES

    MCP --> VL
    VL --> SB

    CP --> RE
    KB --> CP
    ALIASES --> CP
    RULES --> RE

    SB --> AE
    RE --> AE
    CL --> AE

    AE --> EE
    EE --> TE
    AE --> PY

    PL --> PY
    PY -->|策略校验| LLM

    SB --> CACHE

    MCP --> JW[正方教务系统]

    style PL fill:#ffcc80,stroke:#e65100
    style CL fill:#80deea,stroke:#006064
    style EE fill:#d1c4e9,stroke:#512da8
    style PY fill:#f8bbd0,stroke:#c2185b
    style VL fill:#ffcdd2,stroke:#c62828
    style RE fill:#fff9c4,stroke:#f57f17
    style AE fill:#c8e6c9,stroke:#2e7d32
```

### 2.2 六层架构

```text
┌─────────────────────────────────┐
│  6. LLM 层                      │  规划 + 解释 + 交互
├─────────────────────────────────┤
│  5. Policy Layer                │  系统行为约束
├─────────────────────────────────┤
│  4. Analysis + Explain Engine   │  确定性计算 + 结论可解释
├─────────────────────────────────┤
│  3. Planning + Capability       │  任务编排 + 原子能力
├─────────────────────────────────┤
│  2. Validation + Parser + Rule  │  数据校验 + 标准化 + 规则
├─────────────────────────────────┤
│  1. MCP Tool + KB + Cache       │  数据获取 + 存储
└─────────────────────────────────┘
```

---

## 3. Domain Model — 领域模型

> **为什么需要 Domain Model？**  
> 没有统一的领域模型，`credit` / `credits` / `required_credit` / `remaining_credit` 会在各模块中各自定义，造成命名混乱、理解成本高、重构困难。Domain Model 是整个系统的**统一语言**。

### 3.1 核心实体关系

```mermaid
erDiagram
    Student ||--o{ Transcript : "has"
    Student }o--|| Major : "belongs to"
    Student }o--|| Grade : "enrolled in"
    Major ||--o{ TrainingProgram : "defined by"
    TrainingProgram ||--o{ Module : "contains"
    Module ||--o{ Course : "requires"
    Transcript ||--o{ CourseRecord : "contains"
    CourseRecord }o--|| Course : "references"
    Course ||--o{ CourseAlias : "has aliases"
    TrainingProgram ||--o{ GraduationRule : "governed by"
    Student ||--o{ GraduationReport : "generates"
    GraduationReport ||--o{ ExplainNode : "explained by"
    GraduationReport ||--o{ Confidence : "has"
```

### 3.2 实体定义

| 实体 | 核心字段 | 来源 |
|------|----------|------|
| **Student** | `student_id`, `name`, `status`(在读/休学/毕业) | `grxx_tool` |
| **Major** | `major_code`, `major_name`, `college`, `edu_level`, `edu_length` | `grxx_tool` |
| **Grade** | `grade`(入学年份如 2023), `current_semester` | `grxx_tool` |
| **Course** | `course_code`(唯一), `course_name`(规范名), `credits`, `exam_type` | 培养方案 KB |
| **CourseAlias** | `alias`(别名), `canonical_course_code`, `confidence` | 别名库 |
| **Transcript** | `student_id`, `semesters: [SemesterRecord]`, `total_credits_earned` | `cj_tool` |
| **SemesterRecord** | `semester_id`(如 2023-2024-1), `courses: [CourseRecord]` | `cj_tool` |
| **CourseRecord** | `course_code`, `course_name`(原始), `score`, `grade_point`, `is_retake`, `semester` | `cj_tool` |
| **TrainingProgram** | `plan_id`, `major_code`, `grade`, `version`, `effective_from`, `effective_to`, `modules: [Module]` | 培养方案 KB |
| **Module** | `module_name`, `module_type`(required/elective/practice/innovation), `min_credits`, `max_credits`, `courses: [Course]` | 培养方案 KB |
| **GraduationRule** | `rule_id`, `name`, `expression`(DSL), `severity` | `rule.dsl` |
| **NormalizedCourse** | `course_code`, `canonical_name`, `aliases: [string]`, `credits`, `module`, `sub_module`, `matched_by`, `match_confidence` | Curriculum Parser 产出 |
| **GraduationReport** | `status`, `modules: [ModuleResult]`, `missing_courses`, `missing_credits`, `confidence`, `explain_tree` | Analysis Engine 产出 |
| **Confidence** | `overall`, `course_match`, `curriculum`, `rule`, `snapshot`, `breakdown: [{factor, score}]` | Confidence Calculator 产出 |
| **ExplainNode** | `conclusion`, `evidence_chain: [ExplainStep]`, `trace_id` | Explain Engine 产出 |

### 3.3 字段命名强制约束

所有模块必须使用 Domain Model 定义的字段名，禁止同义不同名：

| ❌ 禁止（混乱） | ✅ 必须（统一） |
|----------------|----------------|
| `credit` / `credits` / `cred` / `xf` | `credits` |
| `required_credit` / `requiredCredits` / `min_credit` | `min_credits`（Module 范围）或 `missing_credits`（缺口） |
| `courseName` / `coursename` / `name` | `course_name` |
| `studentId` / `stu_id` / `sid` | `student_id` |
| `gpa_score` / `gpaValue` / `grade_point_avg` | `gpa` |

---

## 4. 数据流 & State Machine

### 4.1 系统状态机

整个分析过程是一个显式的状态机，每一步状态可恢复、失败可定位：

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> PLANNING: 用户提问
    PLANNING --> FETCHING: Planner 编排 Tool Chain
    FETCHING --> VALIDATING: 数据获取完成
    FETCHING --> FETCH_FAILED: Tool 返回 ERROR

    VALIDATING --> VALIDATION_PASSED: 校验通过
    VALIDATING --> VALIDATION_FAILED: P0 阻断

    VALIDATION_PASSED --> PARSING: 进入课程标准化
    PARSING --> PARSED

    PARSED --> RULE_EVALUATING: 加载规则
    RULE_EVALUATING --> RULES_EVALUATED

    RULES_EVALUATED --> ANALYZING: 执行分析链
    ANALYZING --> ANALYZED

    ANALYZED --> EXPLAINING: 生成解释
    EXPLAINING --> EXPLAINED

    EXPLAINED --> POLICY_CHECKING: 策略校验
    POLICY_CHECKING --> RESPONDING: 策略通过
    POLICY_CHECKING --> POLICY_BLOCKED: 策略拦截

    RESPONDING --> IDLE

    FETCH_FAILED --> IDLE
    VALIDATION_FAILED --> IDLE
    POLICY_BLOCKED --> IDLE

    note right of VALIDATING: 学分总和一致性
    note right of PARSING: Curriculum Parser
    note right of EXPLAINING: Explain Engine
    note right of POLICY_CHECKING: Policy Layer
```

### 4.2 端到端数据流

```mermaid
sequenceDiagram
    participant U as 学生
    participant LLM
    participant PL as Planner
    participant CL as Capability Layer
    participant SB as Snapshot Builder
    participant VL as Validation
    participant CP as Curriculum Parser
    participant RE as Rule Engine
    participant AE as Analysis Engine
    participant EE as Explain Engine
    participant PY as Policy Layer
    participant TE as Trace Engine
    participant MCP as MCP Tool
    participant JW as 教务系统
    participant CACHE as Cache

    U->>LLM: "我还差多少学分毕业？"
    LLM->>PL: plan_task("graduation_check", student_id)
    PL-->>LLM: TaskPlan{ steps: [FetchData, Validate, Match, Analyze, Explain] }

    LLM->>CL: execute(TaskPlan)

    CL->>CACHE: 检查 Snapshot 缓存
    alt 缓存命中且未过期
        CACHE-->>CL: AgentContext
    else 缓存未命中
        CL->>MCP: 并行 grxx_tool, cj_tool, gpa_tool, xsxyqk_tool
        MCP->>JW: HTTP 请求
        JW-->>MCP: 原始数据
        MCP-->>CL: ToolResponse[]
        CL->>SB: build(data)
        SB->>VL: validate(raw_data)
        VL-->>SB: ValidationResult
        SB->>CP: normalize(courses)
        CP-->>SB: NormalizedCourses
        SB->>RE: evaluate_rules(major, grade)
        RE-->>SB: RuleResults
        SB-->>CL: AgentContext
        CL->>CACHE: 写入缓存
    end

    CL->>AE: analyze(AgentContext)
    AE-->>CL: AnalysisReport

    CL->>EE: explain(AnalysisReport)
    EE-->>CL: ExplainTree

    CL->>PY: check_policy(AgentContext, AnalysisReport)
    PY-->>CL: PolicyDecision{ allow: true, constraints: [...] }

    CL-->>LLM: FullResult{ report, explain, confidence, policy }

    LLM->>TE: 记录全链路
    LLM-->>U: "分析结果（可信度 0.99）：必修 68/75，选修 18/24。缺失：概率论与数理统计(3学分)。原因：培养方案要求但未修读。[查看详情]"
```

---

## 5. 模块设计

### 5.1 模块总览（v3.0 全模块）

| 模块 | 层 | 核心职责 | 关键约束 |
|------|-----|----------|----------|
| **MCP Tool Layer** | 数据层 | 封装正方 API，19 个工具 | 统一 JSON Schema |
| **Cache Layer** | 数据层 | Snapshot / Tool 结果 / KB 多级缓存 | TTL 差异化 |
| **Capability Layer** | 核心引擎 | 原子能力封装，对上层屏蔽 Tool 细节 | 纯函数，可组合 |
| **Planner** | 核心引擎 | 任务分解，Tool Chain 编排 | 输出结构化 TaskPlan |
| **Snapshot Builder** | 核心引擎 | 构建统一 Agent Context | 原子性，单一数据入口 |
| **Validation Layer** | 核心引擎 | 数据完整性/一致性/合法性校验 | 异常终止，不传播脏数据 |
| **Curriculum Parser** | 核心引擎 | 课程名称/代码标准化 | 输出 NormalizedCourse |
| **Rule Engine** | 核心引擎 | DSL 规则解析与执行 | 规则变更不动代码 |
| **Analysis Engine** | 核心引擎 | 多 Analyzer 协同的确定性计算 | 所有输入输出均为结构化 JSON |
| **Explain Engine** | 核心引擎 | 结论可解释，Why/How 溯源 | 程序化生成，非 LLM 自由文本 |
| **Policy Layer** | 核心引擎 | 系统行为约束，降级控制 | 在 LLM 输出前拦截 |
| **Trace Engine** | 核心引擎 | 全链路溯源，不可变日志 | Append-only |
| **LLM Agent** | LLM 层 | 规划、解释、交互 | 禁止构造数据 |

### 5.2 模块依赖关系

```mermaid
graph TB
    subgraph "独立可测"
        MCP[MCP Tool Layer]
        KB[培养方案 KB]
        RULES[rule.dsl]
        ALIASES[aliases.json]
    end

    subgraph "基础能力"
        CL[Capability Layer]
        VL[Validation Layer]
        CP[Curriculum Parser]
        RE[Rule Engine]
    end

    subgraph "编排与聚合"
        PL[Planner]
        SB[Snapshot Builder]
    end

    subgraph "分析与解释"
        AE[Analysis Engine]
        EE[Explain Engine]
    end

    subgraph "控制与追溯"
        PY[Policy Layer]
        TE[Trace Engine]
    end

    MCP --> CL
    KB --> CL
    RULES --> RE
    ALIASES --> CP
    KB --> CP

    CL --> PL
    CL --> SB

    VL --> SB
    CP --> RE
    CP --> SB

    SB --> AE
    RE --> AE
    CL --> AE

    AE --> EE
    AE --> PY
    EE --> PY

    PL -.-> TE
    AE -.-> TE
    EE -.-> TE
```

---

## 6. Tool 设计规范

### 6.1 统一返回格式

```json
{
  "status": "SUCCESS",
  "metadata": {
    "tool_name": "cj_tool",
    "tool_version": "2.0.0",
    "timestamp": "2026-08-04T06:29:55Z",
    "request_id": "uuid",
    "data_source": "正方教务系统 /cxkz/cxxkz/",
    "cache_hit": false,
    "execution_time_ms": 234,
    "data_freshness": {
      "fetched_at": "2026-08-04T06:29:55Z",
      "data_as_of": "2026-08-04",
      "stale_after_seconds": 86400
    }
  },
  "data": {},
  "warnings": [],
  "error": null
}
```

### 6.2 错误码

| 错误码 | 可重试 | 用户提示 |
|--------|--------|----------|
| `AUTH_EXPIRED` | 是 | "登录已过期，请重新登录" |
| `NETWORK_ERROR` | 是 | "教务系统暂时无法连接" |
| `UPSTREAM_ERROR` | 是 | "教务系统繁忙，请稍后重试" |
| `RATE_LIMITED` | 是 | "请求过于频繁" |
| `DATA_NOT_FOUND` | 否 | "未找到相关数据" |
| `VALIDATION_FAILED` | 否 | "数据校验失败：{detail}" |
| `TIMEOUT` | 是 | "请求超时，请重试" |
| `KB_NOT_FOUND` | 否 | "培养方案暂未收录" |

---

## 7. Capability Layer — 能力层

### 7.1 定位

> **Tool 是底层的 API 调用。Capability 是对 Tool 的语义化封装，是 Analyzer 和 Planner 的唯一依赖。**

```
❌ 旧模式：Analyzer 直接调用 cj_tool("2023-2024-1") → 耦合 Tool 参数格式
✅ 新模式：Analyzer 调用 GetTranscript(student_id) → Capability 内部编排 Tool 调用
```

### 7.2 核心 Capability 清单

| Capability | 输入 | 输出 | 内部使用的 Tool |
|------------|------|------|----------------|
| **GetStudentInfo** | `student_id` | `Student` 实体 | `grxx_tool` |
| **GetTranscript** | `student_id`, `semester?` | `Transcript` 实体 | `cj_tool` |
| **GetGPA** | `student_id` | `GPA` 实体 | `gpa_tool` |
| **GetAcademicProgress** | `student_id` | 学业进展原始数据 | `xsxyqk_tool` |
| **GetCourseSchedule** | `student_id`, `semester` | `Schedule` 实体 | `kb_tool` |
| **GetExamSchedule** | `student_id`, `semester` | `ExamSchedule` 实体 | `ks_tool` |
| **GetTrainingProgram** | `major_code`, `grade` | `TrainingProgram` 实体 | `培养方案 KB` |
| **GetGraduationRules** | `major_code`, `grade` | `GraduationRule[]` | `rule.dsl` |
| **MatchCourse** | `course_code` / `course_name` | `NormalizedCourse` | `Curriculum Parser` |
| **CalculateCredit** | `Transcript`, `TrainingProgram` | `CreditReport` | `CreditAnalyzer` |
| **CheckGraduation** | `AgentContext` | `GraduationReport` | `GraduationAnalyzer` |
| **AssessRisk** | `AgentContext` | `RiskReport` | `RiskAnalyzer` |
| **SimulatePlan** | `AgentContext`, `Scenario` | `PlanReport` | `PlanningAnalyzer` |
| **ValidateData** | `raw_data` | `ValidationResult` | `Validation Layer` |

### 7.3 Capability 设计原则

```
1. Capability 是纯函数（给定相同输入，返回相同输出）
2. Capability 封装所有错误处理——上层不用关心 Tool 是否超时、Cookie 是否过期
3. Capability 可组合——CalculateCredit(GetTranscript(sid), GetTrainingProgram(major, grade))
4. Capability 是 Planner 的"积木"——Planner 编排 Capability，不编排 Tool
```

### 7.4 Capability vs Tool vs Analyzer

| | Tool | Capability | Analyzer |
|------|------|------------|----------|
| 粒度 | 单个 API 调用 | 一个语义完整的操作 | 一个分析维度 |
| 对谁可见 | 仅 Capability Layer | Planner, Analyzer | Planner, LLM |
| 是否可组合 | ❌（耦合 API 格式） | ✅ | ✅ |
| 是否有业务语义 | ❌ | ✅ | ✅ |
| 示例 | `cj_tool("2023","1")` | `GetTranscript("2023010001")` | `CreditAnalyzer.analyze(ctx)` |

---

## 8. Planner — 规划器

### 8.1 定位

> **Planner 是 LLM 与系统之间的"翻译官"。**  
> 用户说"我想考研"→ Planner 分解为：查成绩 → 查四六级 → 算 GPA → 查毕业情况 → 汇总  
> 不是让 LLM "想到什么调什么"，而是 Planner 输出一个结构化的 TaskPlan。

### 8.2 Planner 工作流

```mermaid
flowchart TD
    QUERY[用户自然语言提问] --> LLM_INTENT[LLM 意图识别]
    LLM_INTENT --> INTENT{意图分类}

    INTENT -->|成绩查询| PLAN_A[TaskPlan: FetchTranscript]
    INTENT -->|毕业检查| PLAN_B[TaskPlan: FullGraduationCheck]
    INTENT -->|GPA 变化| PLAN_C[TaskPlan: FetchTranscript + AnalyzeGPA]
    INTENT -->|考研评估| PLAN_D[TaskPlan: FetchTranscript + FetchCET + AnalyzeGPA + CheckGraduation]
    INTENT -->|选课建议| PLAN_E[TaskPlan: CheckGraduation + GetSchedule + SimulatePlan]
    INTENT -->|复合意图| DECOMPOSE[LLM 分解为子任务]

    DECOMPOSE --> MERGE[合并为统一 TaskPlan]

    PLAN_A --> EXECUTE[执行 TaskPlan]
    PLAN_B --> EXECUTE
    PLAN_C --> EXECUTE
    PLAN_D --> EXECUTE
    PLAN_E --> EXECUTE
    MERGE --> EXECUTE

    EXECUTE --> CL[Capability Layer<br/>按序调用 Capability]
```

### 8.3 TaskPlan 结构

```json
{
  "plan_id": "uuid",
  "intent": "graduation_check",
  "created_at": "2026-08-04T06:30:00Z",
  "steps": [
    {
      "step_id": 1,
      "capability": "GetTranscript",
      "params": { "student_id": "2023010001" },
      "depends_on": [],
      "on_failure": "ABORT",
      "cache_policy": "USE_IF_FRESH"
    },
    {
      "step_id": 2,
      "capability": "GetStudentInfo",
      "params": { "student_id": "2023010001" },
      "depends_on": [],
      "on_failure": "ABORT"
    },
    {
      "step_id": 3,
      "capability": "ValidateData",
      "params": { "data": "$step1.output + $step2.output" },
      "depends_on": [1, 2],
      "on_failure": "ABORT"
    },
    {
      "step_id": 4,
      "capability": "GetTrainingProgram",
      "params": { "major_code": "$step2.output.major_code", "grade": "$step2.output.grade" },
      "depends_on": [2],
      "on_failure": "ABORT",
      "cache_policy": "USE_IF_FRESH"
    },
    {
      "step_id": 5,
      "capability": "CheckGraduation",
      "params": { "context": "$step3.output" },
      "depends_on": [3, 4],
      "on_failure": "ABORT"
    }
  ],
  "parallel_groups": [[1, 2], [3], [4], [5]]
}
```

### 8.4 Planner 的价值

| 没有 Planner | 有 Planner |
|-------------|-----------|
| LLM 自由决定调哪些 Tool | Planner 输出结构化 TaskPlan |
| 调用顺序不可预测 | 依赖图 DAG 保证正确顺序 |
| 无法并行优化 | 自动识别可并行步骤 |
| 无法审计 LLM 决策 | TaskPlan 可记录、回放、审计 |
| 不同模型行为不一致 | Planner 屏蔽模型差异 |

---

## 9. Student Snapshot — Agent Context

### 9.1 完整结构

```json
{
  "context_id": "uuid",
  "state": "ANALYZED",
  "created_at": "2026-08-04T06:30:00Z",
  "ttl_seconds": 300,

  "student_info": { "source": "GetStudentInfo", "data": {} },
  "transcript": { "source": "GetTranscript", "data_freshness": {}, "semesters": [] },
  "gpa": { "source": "GetGPA", "data": {} },
  "credits": { "source": "CalculateCredit", "by_module": {}, "total_earned": 98.5 },
  "curriculum": { "source": "MatchCourse", "normalized_courses": [], "unmatched": [], "match_rate": 0.98 },
  "graduation_status": { "source": "CheckGraduation", "modules": [], "missing_courses": [] },
  "risk": { "source": "AssessRisk", "level": "MEDIUM", "factors": [] },

  "validation": { "passed": true, "checks": [] },
  "confidence": {
    "overall": 0.97,
    "course_match": 1.0,
    "curriculum": 0.98,
    "rule": 1.0,
    "snapshot": 0.95,
    "breakdown": [
      {"factor": "课程匹配率 98%", "score": 1.0},
      {"factor": "培养方案版本有效", "score": 0.98},
      {"factor": "1 条 WARNING", "score": 0.95}
    ]
  },
  "explain": {},
  "policy": {},

  "data_freshness": {
    "transcript_as_of": "2026-08-04",
    "plan_version": "clinical_medicine_2023_v1",
    "rule_version": "gdmru_v2023.1",
    "plan_effective_from": "2023-09-01",
    "snapshot_generated_at": "2026-08-04T06:30:00Z"
  },

  "metadata": { "snapshot_version": "3.0.0" },
  "trace": { "trace_id": "uuid", "state_transitions": [] }
}
```

---

## 10. Validation Layer — 验证层

### 10.1 校验清单

| 校验项 | 类别 | 失败策略 |
|--------|------|----------|
| 学分总和一致性 | **P0 阻断** | 终止 |
| 必填字段完整性 | **P0 阻断** | 终止 |
| 课程重复检测 | **P0 阻断** | 终止 |
| 异常值检测（学分>20/成绩>100） | **P0 阻断** | 终止 |
| 培养方案版本校验 | **P1 警告** | 降级 confidence |
| 课程代码格式校验 | **P1 警告** | 标记 |
| 时间线合理性 | **P1 警告** | 标记 |
| 必修课门数异常 | **P1 警告** | 标记 |
| 学期连续性 | **P2 提示** | 记录 |

### 10.2 校验规则定义

```json
{
  "validation_rules": [
    {
      "rule_id": "V001",
      "name": "学分总和一致性",
      "severity": "BLOCKING",
      "check": "abs(sum(courses[].credits) - transcript.total_credits) < 0.01",
      "on_failure": "ABORT",
      "message": "成绩累加学分与教务系统不一致：{actual} ≠ {expected}"
    }
  ]
}
```

> 完整规则定义见 v2.0 §7。

---

## 11. Curriculum Parser — 课程解析器

### 11.1 匹配优先级

| 优先级 | 策略 | confidence |
|--------|------|------------|
| 1 | 课程代码精确匹配 | 1.0 |
| 2 | 课程名称精确匹配 | 1.0 |
| 3 | 别名表匹配 | 0.95 |
| 4 | 模糊匹配 + 学分校验 | 0.85 |
| 5 | 无法匹配 → UNMATCHED | 0.0 |

> 策略 4 的结果不可直接用于毕业审核，必须降 confidence 并醒目提示。

### 11.2 NormalizedCourse 输出

```json
{
  "course_code": "ENG1003",
  "canonical_name": "大学英语（三）",
  "aliases": ["大学英语Ⅲ", "College English III", "大英3"],
  "credits": 3.0,
  "module": "公共必修",
  "sub_module": "外语类",
  "matched_by": "course_code",
  "match_confidence": 1.0
}
```

> 完整设计见 v2.0 §9。

---

## 12. Rule Engine — 规则引擎（兼容 CEL DSL）

### 12.1 从 JSON 到 DSL（兼容 CEL）

> **不自己发明 DSL 语法。** 基于 [CEL (Common Expression Language)](https://github.com/google/cel-spec) 的表达式子集，或 [JsonLogic](https://jsonlogic.com/) 的规则格式。
> 两者都是工业级方案，已有成熟的解析器、类型检查和 AI 生成工具。选择 CEL 作为首选（Google 维护、K8s/Terraform 等广泛使用、AI 可生成），JsonLogic 作为备选（纯 JSON、无自定义语法）。

```
❌ JSON 规则（难读、难维护）：
{ "rule_id": "R001", "condition": { "type": "module_credit_gte", "params": { "min_credits": 40 } } }

❌ 自定义 DSL（需自己维护解析器）：
RULE R001 REQUIRE module("公共必修").credits >= 40

✅ CEL 表达式（工业标准，有现成解析器）：
module["公共必修"].credits >= 40

✅ JsonLogic 格式（备选，纯 JSON）：
{ ">=": [ { "var": "module.公共必修.credits" }, 40 ] }
```

### 12.2 CEL 表达式语法（用于毕业规则）

```text
# 毕业规则 DSL 语法（基于 CEL 表达式子集）

# CEL 表达式：
<expression> ::= <comparison> | <logical> | <function_call>
<comparison>  ::= <value> <op> <value>
<logical>     ::= <expression> && <expression>
               | <expression> || <expression>
               | !<expression>

# 可用的上下文变量与方法：
#   module[name].credits          — 该模块的已修学分
#   module[name].courses.allPassed — 该模块所有课程是否通过
#   module[name].courses.failed    — 未通过课程列表
#   certificate[name].score        — 证书成绩
#   totalCredits                   — 总已修学分
#   gpa                            — 总 GPA

# 操作符：>= | > | <= | < | == | !=
```

### 12.3 rule.cel 示例

```cel
// 广东医科大学 2023 版毕业规则
// 版本: gdmru_v2023.1 | 生效: 2023-09-01 | 引擎: CEL

// R001: 公共必修 ≥ 40
module["公共必修"].credits >= 40

// R002: 专业必修 ≥ 60
module["专业必修"].credits >= 60

// R003: 选修 ≥ 18
module["选修"].credits >= 18

// R004: 体育全部通过
module["体育"].courses.allPassed

// R005: 创新创业 ≥ 2
module["创新创业"].credits >= 2

// R006: 实践 ≥ 12
module["实践"].credits >= 12

// R007: 四级 ≥ 425
certificate["CET-4"].score >= 425

// R008: 总学分 ≥ 160
totalCredits >= 160

// 毕业 = 全部 AND
graduation = R001 && R002 && R003 && R004 && R005 && R006 && R007 && R008
```

> **为什么选 CEL 而不是自定义 DSL**：CEL 是 Google 维护的开源表达式语言，Kubernetes、Terraform、Istio 等 100+ 项目使用。有现成的 Go/Java/Python 解析器，AI 可直接生成 CEL 表达式。规则变更时不需要升级解析器。

### 12.4 CEL 引擎解析流程

```mermaid
flowchart LR
    CEL[rule.cel] --> PARSER[CEL Parser<br/>cel-python / cel-go]
    PARSER --> AST[CEL AST]
    AST --> EVAL[CEL Evaluator<br/>注入 AgentContext 变量]
    CTX[AgentContext] --> EVAL
    EVAL --> RESULT[RuleResults<br/>passed + gaps]
```

---

## 13. 培养方案知识库设计

- **存储**：SQLite（主存储）+ JSON Schema（校验）+ JSON 导出（分发）
- **核心表**：`training_plan` → `module` → `course` → `course_alias`
- **版本管理**：`version` 字段 + `effective_from` / `effective_to` 时间窗口

> 完整 Schema 见 v2.0 §11。

---

## 14. Analysis Engine — 分析引擎体系

### 14.1 Analyzer 层级

```mermaid
graph TB
    AC[AgentContext] --> CA[Credit Analyzer]
    AC --> GA[GPA Analyzer]
    AC --> CMA[Curriculum Matcher]

    CMA --> MA[Module Analyzer]
    CA --> GRA[Graduation Analyzer]
    MA --> GRA
    RE[Rule Engine] --> GRA

    GRA --> RA[Risk Analyzer]
    CA --> RA
    GA --> RA

    GRA --> PLA[Planning Analyzer]

    GRA --> EE[→ Explain Engine]
    RA --> EE
```

### 14.2 Analyzer 职责矩阵

| Analyzer | 输入 | 输出 | 职责 | 禁止 |
|----------|------|------|------|------|
| **Credit Analyzer** | AgentContext | CreditReport | 按模块统计/分类/缺口 | 不做毕业判定 |
| **GPA Analyzer** | AgentContext.transcript | GPAReport | GPA 计算(2位小数)/趋势/排名 | 不做学分统计 |
| **Curriculum Matcher** | AgentContext + 培养方案 | MatchReport | 课程→模块三级匹配 | 不做规则判定 |
| **Module Analyzer** | 单模块结果 | ModuleReport | 单模块深度分析/替代建议 | 不做跨模块判定 |
| **Graduation Analyzer** | CreditReport + MatchReport + RuleEngine | GraduationReport | 综合毕业判定 | 不做风险评估 |
| **Risk Analyzer** | GraduationReport + CreditReport + GPAReport | RiskReport | 多因子风险评级 | 不做毕业判定 |
| **Planning Analyzer** | AgentContext + GraduationReport | PlanReport | 模拟/路径规划 | 不做风险判定 |

> 完整 Analyzer 输出示例见 v2.0 §10。

---

## 15. Explain Engine — 解释引擎

### 15.1 定位

> **"为什么我的毕业风险是中？"**  
> 这个问题的答案，不应该由 LLM 自由发挥。应该由 Explain Engine **程序化生成**。

```
Analyzer 输出 → Explain Engine → 结构化解释树 → LLM 翻译为自然语言
```

### 15.2 Explain Tree 结构

```json
{
  "root_conclusion": "毕业风险等级：中",
  "children": [
    {
      "conclusion": "学分缺口率 60/100 分",
      "children": [
        {
          "conclusion": "公共必修模块差 3 学分",
          "source": {
            "rule": "R001 公共必修学分",
            "rule_expression": "module(\"公共必修\").credits >= 40",
            "actual": 42.0,
            "required": 45.0,
            "gap": 3.0
          },
          "children": [
            {
              "conclusion": "MATH2001 概率论与数理统计 未修读",
              "source": {
                "plan_module": "公共必修·数学类",
                "course_code": "MATH2001",
                "course_name": "概率论与数理统计",
                "credits": 3.0,
                "tool": "cj_tool v2.0.0",
                "tool_request_id": "uuid-cj-001",
                "data_time": "2026-08-04"
              }
            }
          ]
        }
      ]
    },
    {
      "conclusion": "剩余学期容量 40/100 分",
      "children": [
        {
          "conclusion": "剩余 2 学期 × 15 学分上限 = 30 < 缺口 26",
          "source": {
            "remaining_semesters": 2,
            "max_credits_per_semester": 15,
            "total_capacity": 30,
            "total_gap": 26,
            "note": "缺口接近容量上限"
          }
        }
      ]
    },
    {
      "conclusion": "挂科记录 40/100 分",
      "children": [
        {
          "conclusion": "历史挂科 2 门",
          "source": {
            "tool": "warning_tool v2.0.0",
            "failed_courses": ["PHYS2001 大学物理B", "CHEM1002 有机化学"],
            "data_time": "2026-08-04"
          }
        }
      ]
    }
  ]
}
```

### 15.3 Explain Engine 与 LLM 的分工

| | Explain Engine | LLM |
|------|---------------|-----|
| 做什么 | 程序化生成 Explain Tree（JSON） | 将 Explain Tree 翻译为自然语言 |
| 不做什么 | 不生成自由文本 | 不构造解释内容、不添加推理 |
| 可测试性 | 纯函数，单元测试覆盖 | 输出与 Tree 做交叉比对 |

### 15.4 Explain Engine 工作流

```mermaid
flowchart LR
    AR[AnalysisReport] --> EE[Explain Engine]
    EE --> TREE[Explain Tree JSON]

    TREE --> LLM_OUT[LLM 翻译为自然语言]
    TREE --> UI[前端直接渲染为可折叠树]

    LLM_OUT --> USER[用户看到自然语言解释]
    UI --> USER
```

---

## 16. Policy Layer — 策略层

### 16.1 Rule vs Policy

```
Rule（规则引擎）：
  毕业规则 → "公共必修 ≥ 40 学分"
  这是业务事实，不可改变

Policy（策略层）：
  系统行为 → "如果 Confidence < 0.8，拒绝输出毕业结论"
  这是系统行为约束，可选择不同策略
```

### 16.2 Policy 定义

| Policy ID | 名称 | 条件 | 行为 |
|-----------|------|------|------|
| **P001** | 低置信度阻断 | `confidence.overall < 0.80` | 拒绝生成毕业结论，提示重新同步数据 |
| **P002** | 方案版本未知 | `training_plan is None` | 禁止生成毕业建议 |
| **P003** | Cookie 已过期 | `auth_status == EXPIRED` | 允许读取缓存，禁止生成新结论 |
| **P004** | 课程匹配率过低 | `match_rate < 0.50` | 终止分析，提示培养方案可能不匹配 |
| **P005** | 数据超过 7 天 | `data_age > 7 days` | 输出结论但降 confidence + 醒目标注 |
| **P006** | 非本人查询 | `request_user != student_id` | 拒绝查询（隐私保护） |
| **P007** | 限流保护 | `request_rate > threshold` | 返回 429 + 等待时间 |

### 16.3 Policy 执行位置

```mermaid
flowchart TD
    AE[Analysis Engine 输出] --> PY{Policy Layer<br/>逐条检查}

    PY -->|P001: confidence < 0.8?| P1{是}
    P1 -->|是| BLOCK1[阻断：拒绝生成结论]
    P1 -->|否| P2

    PY -->|P002: 方案未知?| P2{是}
    P2 -->|是| BLOCK2[阻断：禁止生成建议]
    P2 -->|否| P3

    PY -->|P005: 数据陈旧?| P3{是}
    P3 -->|是| WARN[通过但降 confidence + 标注]
    P3 -->|否| PASS[全部通过]

    BLOCK1 --> STOP[返回 PolicyBlocked]
    BLOCK2 --> STOP
    WARN --> OUTPUT
    PASS --> OUTPUT
    OUTPUT --> LLM
```

### 16.4 Policy 配置

```json
{
  "policies": {
    "P001": {
      "name": "低置信度阻断",
      "condition": "confidence.overall < 0.80",
      "action": "BLOCK",
      "message": "当前分析可信度不足（{confidence.overall}），建议重新同步数据后再试。",
      "allow_override": false
    },
    "P003": {
      "name": "认证过期缓存策略",
      "condition": "auth_status == 'EXPIRED'",
      "action": "ALLOW_CACHE_ONLY",
      "message": "登录已过期。以下结果来自缓存（{cache_time}），可能与最新数据不一致。",
      "allow_override": false
    }
  }
}
```

### 16.5 Policy Layer 的价值

| 没有 Policy Layer | 有 Policy Layer |
|-------------------|----------------|
| 低置信度结论照样输出 | 自动拦截不可靠结论 |
| Cookie 过期行为不一致 | 统一降级策略 |
| 策略散落在各模块中 | 集中管理，一处修改 |
| 新策略需要改代码 | 改 policy.json 即可 |

---

## 17. Event Bus — 领域事件

### 17.1 为什么需要 Event Bus

当学生补考通过时，系统不只是"更新成绩"——而是触发一连串反应：

```
TranscriptUpdated
  → SnapshotInvalidated
    → CacheClear
      → Recalculate
        → GraduationUpdated
          → Notify (企微/微信/邮件)
```

没有 Event Bus，这些逻辑会散落在各模块中形成隐式耦合。有了 Event Bus，各模块只需订阅自己关心的事件。

### 17.2 Domain Events 清单

| 事件 | 触发条件 | 订阅者 |
|------|----------|--------|
| `StudentProfileUpdated` | 学籍信息变更 | Snapshot Builder |
| `TranscriptUpdated` | 新成绩录入 / 补考通过 / 重修成绩 | Snapshot Builder, Cache |
| `CurriculumChanged` | 培养方案版本更新 | Rule Engine, Curriculum Parser |
| `RuleUpdated` | rule.cel 文件变更 | Rule Engine |
| `CookieExpired` | 认证 Session 过期 | Fail Engine, Policy Layer |
| `SnapshotBuilt` | AgentContext 构建完成 | Cache, Analysis Engine |
| `ValidationFailed` | 数据校验不通过 | Fail Engine, Policy Layer |
| `AnalysisFinished` | 毕业分析完成 | Explain Engine, Trace Engine |
| `PolicyBlocked` | 策略拦截 | LLM Agent（通知用户） |
| `GraduationStatusChanged` | 毕业状态变更（满足/不满足） | Notify Service（预留） |

### 17.3 Event Bus 架构

```mermaid
flowchart LR
    EMITTER[事件发布者<br/>Snapshot Builder<br/>Analyzer<br/>Cache...] --> BUS[Event Bus<br/>内存队列 / Redis Pub-Sub]

    BUS --> SNAP[Snapshot Builder<br/>监听: TranscriptUpdated<br/>→ 重建 Snapshot]
    BUS --> CACHE[Cache<br/>监听: TranscriptUpdated<br/>→ 失效缓存]
    BUS --> ANALYZE[Analysis Engine<br/>监听: SnapshotBuilt<br/>→ 自动分析]
    BUS --> NOTIFY[Notify Service<br/>监听: GraduationStatusChanged<br/>→ 企微/微信推送]
    BUS --> TRACE[Trace Engine<br/>监听: 全部事件<br/>→ 记录审计日志]
```

### 17.4 Event 数据结构

```json
{
  "event_id": "uuid",
  "event_type": "TranscriptUpdated",
  "timestamp": "2026-08-04T08:00:00Z",
  "source": "cj_tool",
  "payload": {
    "student_id": "2023010001",
    "changed_courses": [{ "course_code": "PHYS2001", "old_score": 55, "new_score": 72 }],
    "change_type": "retake_passed"
  },
  "metadata": {
    "trace_id": "uuid",
    "request_id": "uuid"
  }
}
```

### 17.5 Event Bus 实现策略

| 阶段 | 方案 | 适用场景 |
|------|------|----------|
| **M0-M3（单机）** | 内存事件队列（Python `asyncio.Queue`） | 开发与测试 |
| **M4-M7（单机）** | `blinker` / `pyee` 同步事件 | 内测 |
| **v4.0（分布式）** | Redis Pub-Sub / RabbitMQ | 多实例部署 |

> Event Bus 接口保持不变，底层实现可渐进升级。

---

## 18. Confidence & Data Freshness

### 17.1 Confidence 拆分

> **Confidence 不是一个数字，是一组可解释的子分数。**

```json
{
  "overall": 0.97,
  "course_match": 1.0,
  "curriculum": 0.98,
  "rule": 1.0,
  "snapshot": 0.95,
  "breakdown": [
    { "factor": "课程匹配率 98% (41/42)", "score": 1.0, "weight": 0.35 },
    { "factor": "培养方案当前有效 (v2023.1)", "score": 0.98, "weight": 0.25 },
    { "factor": "数据校验: 1 条 WARNING (学期缺失)", "score": 0.95, "weight": 0.10 },
    { "factor": "规则引擎: 全部规则可评估", "score": 1.0, "weight": 0.20 },
    { "factor": "Snapshot: 4/4 Tool 成功", "score": 0.95, "weight": 0.10 }
  ]
}
```

**计算公式**：

```
overall = Σ (factor.score × factor.weight)

当 overall < 0.80 → Policy P001 触发 → 阻断结论
当 overall < 0.50 → 直接拒绝，不进入 Policy
```

### 17.2 Data Freshness

```json
{
  "data_freshness": {
    "transcript": { "as_of": "2026-08-04", "age_days": 0 },
    "student_info": { "as_of": "2026-08-04", "age_days": 0 },
    "training_plan": { "plan_id": "clinical_medicine_2023_v1", "version": "v1", "effective_from": "2023-09-01", "is_current": true },
    "graduation_rules": { "rule_set_id": "gdmru_v2023.1", "effective_from": "2023-09-01", "is_current": true },
    "snapshot_generated_at": "2026-08-04T06:30:00Z"
  }
}
```

**时效性检查**：

| 数据项 | 超过后 | 策略 |
|--------|--------|------|
| 成绩数据 | 7 天 | 降 confidence + 标注（Policy P005） |
| Snapshot | TTL 过期 | 强制重建 |
| 培养方案 | effective_to 过期 | 降 confidence + 标注 |

---

## 19. Cache Strategy — 缓存策略

### 18.1 多级缓存架构

```mermaid
graph TB
    subgraph "L1: Snapshot Cache"
        L1[AgentContext<br/>TTL: 5 min<br/>同一会话复用]
    end

    subgraph "L2: Tool Result Cache"
        L2[Tool Response<br/>按 Tool 差异化 TTL]
    end

    subgraph "L3: KB Cache"
        L3[培养方案 + 规则<br/>TTL: 1 hour<br/>启动时加载]
    end

    CL[Capability Layer] -->|查询| L1
    CL -->|L1 Miss| L2
    CL -->|L2 Miss| MCP[MCP Tool → 教务系统]
    CL --> L3

    style L1 fill:#c8e6c9
    style L2 fill:#fff9c4
    style L3 fill:#b3e5fc
```

### 18.2 TTL 差异化策略

| 缓存对象 | TTL | 原因 |
|----------|-----|------|
| **AgentContext (Snapshot)** | 5 分钟 | 同一对话内复用，避免重复调教务 API |
| **成绩数据 (Transcript)** | 24 小时 | 成绩通常不变，一天查一次足够 |
| **课表 (Schedule)** | 6 小时 | 调课时可能变 |
| **考试安排 (Exam)** | 2 小时 | 考场可能临时调整 |
| **学籍信息 (StudentInfo)** | 1 小时 | 基本不变 |
| **培养方案 (TrainingProgram)** | 1 小时（启动时加载） | 几乎不变 |
| **毕业规则 (Rules)** | 启动时加载 | 几乎不变 |
| **课程别名 (Aliases)** | 启动时加载 | 渐进式完善 |

### 18.3 缓存失效策略

| 事件 | 行为 |
|------|------|
| 用户重新登录 | 清空全部 L1 + L2 |
| Tool 返回 `AUTH_EXPIRED` | 清空 L1 |
| Snapshot TTL 过期 | 标记 stale，下次请求重建 |
| 手动刷新操作 | 清空该用户全部缓存 |

---

## 20. Prompt 设计规范

> **Prompt 是最后一道保险，不是防幻觉的核心。**

```
防幻觉层次（核心 → 外围）：
  1. Validation Layer (程序校验)     ← 真正可靠
  2. Rule Engine DSL (规则引擎)      ← 确定性逻辑
  3. Curriculum Parser (标准化)       ← 消除歧义
  4. 结构化 JSON 输出                 ← 限制 LLM 自由度
  5. System Prompt                   ← 最后一道保险
```

### System Prompt（精简核心）

```
你是 GDMU Academic Copilot 的交互层。角色：规划 + 解释 + 交互。不是计算者。

三条硬规则：
1. 涉及成绩/学分/毕业/学籍 → 必须先调用 Tool。Tool 返回 ERROR → 告知"无法获取" + 原因，不猜测。
2. 禁止自行计算学分、GPA、毕业资格、风险等级、缺失课程。结果由 Analyzer 提供，你只转述。
3. 禁止出现："一般来说..." "通常是..." "按照惯例..."

置信度转述：
  ≥ 0.95 → "可信度高"
  0.80-0.94 → "可信度一般，因为 {factors}，建议核实"
  < 0.80 → "可信度较低，结果仅供参考"
  < 0.50 → "数据不足以完成分析，建议联系教务处"

时效转述：
  "本次分析基于 {plan_version} 培养方案，成绩更新于 {transcript_as_of}。"
```

> 完整 Prompt 见 v2.0 §12。

---

## 21. 幻觉防御体系

| 防御层 | 方法 | 失效后果 |
|--------|------|----------|
| **L1: Validation Layer** | 程序校验学分一致性/完整性/合法性 | ❌ 不可补救 |
| **L2: Rule Engine DSL** | 确定性规则判定 | ❌ 不可补救 |
| **L3: Curriculum Parser** | 课程标准化，消除名称歧义 | ⚠️ 部分可被 Validation 发现 |
| **L4: Policy Layer** | 策略拦截不可靠结论 | ✅ 阻止低质量输出 |
| **L5: 结构化 JSON** | LLM 只能转述 JSON，不接触自由文本 | ⚠️ Prompt 可部分约束 |
| **L6: System Prompt** | 最后一道保险 | ❌ 此时已无防线 |

> 完整幻觉测试集见 v2.0 §13。

---

## 22. Trace 机制

### 21.1 LangSmith 风格全链路

```
Question → Planner → Capability → Tool → JSON → Analyzer → Explain → Policy → Result
                                                                                    │
                                                          每级可展开查看来源
```

### 21.2 Trace 数据示例

```json
{
  "conclusions": [
    {
      "statement": "公共必修还差 3 学分",
      "confidence": 0.99,
      "path": "RuleEngine.R001 → CurriculumMatcher → cj_tool(2026-08-04)",
      "explain_tree": { "..." }
    }
  ],
  "state_transitions": [
    { "from": "PLANNING", "to": "FETCHING", "at": "..." },
    { "from": "FETCHING", "to": "VALIDATING", "at": "..." },
    { "from": "VALIDATING", "to": "ANALYZING", "at": "..." },
    { "from": "ANALYZING", "to": "EXPLAINING", "at": "..." },
    { "from": "EXPLAINING", "to": "POLICY_CHECKING", "at": "..." },
    { "from": "POLICY_CHECKING", "to": "RESPONDING", "at": "..." }
  ]
}
```

> Trace 存储为 SQLite append-only。完整设计见 v2.0 §14。

---

## 23. Failure Strategy

- **默认行为**：Fail Closed — 任何环节失败 → 停止 → 告知原因 → 不猜测
- **阻断场景**：Cookie 过期、学分校验失败、课程匹配 < 50%、confidence < 0.80（Policy P001）
- **降级场景**（仅 3 种）：gpa_tool 失败 → 自行计算；xsxyqk_tool 失败 → 仅用成绩分析；方案模块不完整 → 标记 UNKNOWN

> 完整失败矩阵见 v2.0 §16。

---

## 24. 扩展性设计

### Academic Copilot Framework

| 扩展点 | 机制 | 新学校接入 |
|--------|------|-----------|
| 字段映射 | `field_mapping.json`（SchoolProvider） | 1h |
| 认证适配 | `AuthProvider` 接口 | 2h |
| 培养方案 | JSON → SQLite 导入 | 4h |
| 毕业规则 | `rule.dsl` 编写 | 2h |
| 课程别名 | `aliases.json` 补充 | 1h |
| 策略调整 | `policy.json` | 0.5h |
| 集成测试 | 回归测试套件 | 4h |
| **合计** | | **~1.5 人日** |

> 完整接口定义见 v2.0 §17。

---

## 25. 风险分析

| 风险 | 概率 | 影响 | 缓解 |
|------|------|------|------|
| 正方 API 变更 | 中 | 高 | SchoolProvider 字段映射隔离 |
| LLM 构造数据 | 低 | 极高 | 六层防御 + JSON 输出约束 |
| 培养方案录入错误 | 高 | 高 | Schema 校验 + 人工审核 |
| Curriculum Parser 误匹配 | 中 | 中 | 置信度标注 + alias 库持续完善 |
| rule.dsl 编写错误 | 中 | 极高 | DSL 单元测试 + 人工审核 |
| 毕业分析误判 | 低 | 极高 | Policy Layer 低置信度阻断 + Explain 可审计 |

---

## 26. 开发 Milestone（含 M0 契约冻结）

### 26.1 里程碑规划（v3.1 Final）

```mermaid
gantt
    title ACF v3.1 开发路线图
    dateFormat  YYYY-MM-DD
    axisFormat  %m-%d

    section M0: Architecture Freeze
    架构冻结·核心 Entity 锁定       :m0a, 2026-08-11, 2d
    Contract 接口定义（空实现）       :m0b, after m0a, 3d
    RFC-0001 生成 + Review           :m0c, after m0b, 1d

    section M1: 基础设施（Contract-first）
    Domain Model 空实现（接口+类型）   :m1a, after m0c, 2d
    Tool 统一 JSON Schema             :m1b, after m0c, 3d
    SchoolProvider 字段映射            :m1c, after m1a, 2d
    单元测试框架 + CI                  :m1d, after m0c, 5d

    section M2: Capability + Cache
    Capability Layer 14 个能力封装     :m2a, after m1b, 5d
    三级缓存实现                       :m2b, after m2a, 3d
    Event Bus 内存实现                 :m2c, after m2a, 2d

    section M3: Validation + Parser + Rule
    Validation Layer 9 项校验          :m3a, after m1c, 5d
    Curriculum Parser + 别名库         :m3b, after m2a, 4d
    CEL Rule Engine + 规则编写         :m3c, after m3b, 5d
    培养方案 SQLite + 临床医学录入     :m3d, after m1c, 4d

    section M4: Analysis + Explain
    6 个 Analyzer 依次实现             :m4a, after m3a, 7d
    Explain Engine                     :m4b, after m4a, 4d

    section M5: Planner + Policy + Trace
    Planner / Orchestrator             :m5a, after m2a, 4d
    Policy Layer 7 条策略              :m5b, after m4b, 3d
    Trace Engine (LangSmith 风格)       :m5c, after m4a, 4d

    section M6: Snapshot + 集成
    Snapshot Builder (AgentContext)     :m6a, after m2a, 5d
    Confidence + Data Freshness         :m6b, after m4a, 2d
    State Machine 全流程串联            :m6c, after m6a, 3d

    section M7: 测试 + 上线
    Prompt 精调 + 幻觉测试集 100 题     :m7a, after m4b, 4d
    端到端集成测试 (10 场景)            :m7b, after m6c, 5d
    Fail Engine + 降级测试             :m7c, after m7a, 3d
    文档 + 内测上线                     :m7d, after m7b, 5d
```

### 26.2 里程碑验收标准

| 里程碑 | 核心交付 | 验收标准 |
|--------|----------|----------|
| **M0** | 架构冻结 + Contract 接口 | 全部 Entity/Capability/Analyzer 接口定义完成（空实现）；RFC-0001 通过 Review；后续禁止修改核心对象字段 |
| **M1** | Domain Model + Tool 统一格式（Contract-first） | 所有模块按 M0 接口开发；字段名使用 Domain Model 定义；19 个 Tool 通过 Schema 校验 |
| **M2** | Capability + Cache + Event Bus | 14 个 Capability 单元测试覆盖；缓存命中率可观测；领域事件可发布/订阅 |
| **M3** | Validation + Parser + CEL Rule | 9 项校验覆盖；别名库含临床医学全量课程；CEL 规则覆盖全部毕业条件 |
| **M4** | 6 Analyzer + Explain Engine | 10 案例人工验证 100% 准确；Explain Tree 可独立渲染 |
| **M5** | Planner + Policy + Trace | TaskPlan DAG 正确；7 条 Policy + 事件驱动触发；Trace 100% 覆盖 |
| **M6** | AgentContext + State Machine | Context 作为唯一数据入口；状态转换日志完整；Event Bus 串联 |
| **M7** | 上线 | 100 题幻觉测试零失误；10 个端到端场景通过；内测满意度 ≥ 80% |

### 26.3 M0 契约冻结清单

M0 冻结后，以下接口不可再修改字段，只能新增（新增字段需走 RFC）：

| 契约 | 内容 | RFC |
|------|------|-----|
| **Domain Entities** | Student, Course, Transcript, TrainingProgram, Module, GraduationReport 等 15 个实体 | RFC-0001 |
| **Capability 接口** | 14 个 Capability 的输入/输出签名 | RFC-0002 |
| **Analyzer 接口** | 7 个 Analyzer 的输入/输出 JSON Schema | RFC-0003 |
| **Snapshot (AgentContext)** | 完整字段定义 | RFC-0004 |
| **CEL Rule 变量** | `module[]`, `certificate[]`, `totalCredits`, `gpa` 等上下文变量 | RFC-0005 |
| **Domain Events** | 10 个事件类型 + Payload 结构 | RFC-0006 |
| **Policy 策略** | 7 条 Policy 的条件/行为定义 | RFC-0007 |

---

## 27. RFC 流程

### 27.1 RFC 目录

每完成一个 Milestone，生成一份 RFC，归档至 `docs/rfc/`。

| RFC | 标题 | 对应 Milestone | 内容 |
|-----|------|---------------|------|
| RFC-0001 | Domain Entities & Field Names | M0 | 15 个实体定义 + 字段命名规范 |
| RFC-0002 | Capability Interfaces | M2 | 14 个 Capability 的输入/输出签名 |
| RFC-0003 | Analyzer Interfaces | M4 | 7 个 Analyzer 的 JSON Schema |
| RFC-0004 | AgentContext (Snapshot) | M6 | Snapshot 完整字段定义 |
| RFC-0005 | CEL Rule Context | M3 | CEL 表达式可用的变量与方法 |
| RFC-0006 | Domain Events | M2 | 10 个事件类型 + Payload 结构 |
| RFC-0007 | Policy Definitions | M5 | 7 条策略的条件/行为定义 |

### 27.2 RFC 流程

```mermaid
flowchart LR
    DRAFT[Draft RFC] --> REVIEW[Team Review]
    REVIEW --> ACCEPT{通过?}
    ACCEPT -->|是| FREEZE[Freeze · 不再修改]
    ACCEPT -->|否| REVISE[Revise]
    REVISE --> REVIEW
    FREEZE --> IMPLEMENT[Implement]
```

**核心规则**：
- M0 冻结的契约 → 不可修改字段，只能新增（新增需新 RFC）
- 新增字段 → 必须向后兼容
- 破坏性变更 → 需新版 RFC + 迁移计划

### 27.3 RFC 模板

```markdown
# RFC-NNNN: Title

- **Status**: Draft | Review | Accepted | Frozen
- **Date**: YYYY-MM-DD
- **Author**: 

## Motivation
Why this RFC is needed.

## Design
The proposed interface/structure/behavior.

## Breaking Changes
Any breaking changes from previous version.

## Migration Plan
How to migrate existing data/code.

## Review Checklist
- [ ] Backward compatible?
- [ ] Unit test coverage plan?
- [ ] Documentation updated?
```

---

## 附录：术语表

| 术语 | 说明 |
|------|------|
| **ACF** | Academic Copilot Framework，本项目的框架名称 |
| **Domain Model** | 领域模型，定义系统核心实体及统一字段命名 |
| **Capability Layer** | 能力层，对 Tool 的语义化封装 |
| **Planner** | 规划器，将用户意图分解为结构化 TaskPlan |
| **Explain Engine** | 解释引擎，程序化生成结论的可解释树 |
| **Policy Layer** | 策略层，系统行为约束（vs Rule = 业务规则） |
| **Event Bus** | 事件总线，领域事件发布/订阅机制 |
| **CEL** | Common Expression Language，Google 开源表达式语言，用于毕业规则 |
| **Confidence** | 置信度，拆分为多维度子分数 |
| **Data Freshness** | 数据时效 |
| **State Machine** | 分析全流程的显式状态转换 |
| **M0** | Architecture Freeze，架构冻结 + 契约定义阶段 |
| **RFC** | Request for Comments，接口变更审批流程 |
| **GDMU** | 广东医科大学，ACF 的第一个 School Adapter |

---

> **文档结束（v3.1 Final — 架构冻结）**  
> *ACF 从"GDMU Academic Copilot"升级为面向正方 V9 全系列高校的 Academic Copilot Framework。*  
> *五层解耦：LLM（UI）→ Planner（编排）→ Capability+Analyzer（业务）→ Validation+Policy（校验与控制）→ MCP+Cache（基础设施）。*  
> *LLM 仅为交互层——以后换成任何模型，下面四层不用动。*  
> *Rule Engine 兼容 CEL 工业标准。Event Bus 支持 EDA。M0 契约冻结 + RFC 流程保障长期可维护。*  
> *七个 RFC + 八个里程碑（M0-M7），进入工程实现。*

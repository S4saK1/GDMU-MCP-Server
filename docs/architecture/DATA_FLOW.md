# 数据流分析

> 只描述当前源码中真实存在的数据流；关键数据结构给出实际字段。

## 1. 总览

```mermaid
flowchart LR
    subgraph A["登录/会话"]
        L[browser_login.py<br/>Playwright CAS+MFA] --> C["jw_session.json<br/>cookies[]"]
        C --> S[SessionProxy / ensure_session<br/>requests.Session]
        S --> V[session_alive 校验<br/>GET index_initMenu.html]
    end

    subgraph B["查询流（MCP）"]
        S --> T[tool.execute<br/>POST 正方接口]
        T --> R["result {ok, data, error}"]
        R --> J["JSON TextContent"]
    end

    subgraph C2["分析流（gdmu_agent 内部）"]
        T --> AN[analytics/*]
        AN --> PL[training_programs/*.json]
        T --> R2[rules/risk.py 评分]
    end

    subgraph D["决策流（ADE）"]
        P[StudentProfile / TranscriptSnapshot] --> CB[CopilotContextBuilder]
        CB --> RD[run_decision]
        CB --> RA[run_audit]
        CB --> PB[ProgressBuilder]
        CB --> RK[RiskAnalyzer]
        RD --> KB[SQLite 知识库]
        RD --> MT[MatcherService]
        MT --> ON[OntologyRepository]
        RA --> SN[AuditSnapshot]
        SN --> CP[AcademicCopilot 回答]
    end

    T -.->|"未接线（当前无转换器）"| P
```

## 2. 登录

**真实链路**：`browser_login.py` → Playwright 打开 `{AUTH_BASE}/authserver/login?service={CAS_SERVICE}` → 人工完成 CAS+MFA → 等待跳转到 `jw.gdmu.edu.cn/xtgl/**` → `context.cookies()` 导出全部 cookie → 写入 `jw_session.json`。

`jw_session.json` 结构（由 `server.py:SessionProxy.get()` 读取）：

```json
[
  {"name": "JSESSIONID", "value": "...", "domain": "jw.gdmu.edu.cn", "path": "/", "secure": false}
]
```

校验流程：cookie → `requests.Session` → `GET {jw_base}/xtgl/index_initMenu.html`；若重定向 URL 含 `authserver` 与 `login`，判定会话过期（`server.py`、`src/gdmu_agent/session.py:session_alive`）。

`login_tool`（MCP 内）走 `onboarding.run_onboarding()` 交互式登录，不属于静默登录。

## 3. Session

两个平行的 Session 概念：

1. **教务 HTTP 会话（真实存在）**：`requests.Session` + cookie，全局单例，由 `SessionProxy`（MCP 侧）或 `ensure_session()`（gdmu_agent 侧）懒加载。字段：`headers.User-Agent`、`cookies`、`proxies`（可选 aTrust）。
2. **ADE 学生会话（契约层）**：`StudentSession`（`packages/ade/application/session.py`），只含哈希：

```python
@dataclass(frozen=True)
class StudentSession:
    student_hash: str      # SHA-256(student_id)
    snapshot_hash: str     # AuditSnapshot.snapshot_id
    created_from: str      # "api" | "rest" | ...
    context_hash: str      # CopilotContext.context_hash
    session_id: str = ""   # session_hash[:16]
    session_hash: str = ""
```

`answer_session()` 校验 `session.student_hash == profile.student_id_hash` 且 `context.context_hash == session.context_hash`，否则抛错。**无持久化，无 TTL 实现**（契约注释提到 TTL 但代码无字段）。

## 4. 学生信息

- 来源：`grxx_tool` → 遗留脚本 `gdmu_self.get_grxx` 或 `POST https://jw.gdmu.edu.cn/xsxxxggl/xsgrxxwh_cxXsgrxx.html`；`xsxyqk_tool` → Playwright 渲染 `xsxyqk/xsxyqk_cxXsxyqkIndex.html`。
- 字段（学校侧）：`xh`（学号）、`xm`（姓名）、`zymc`（专业名称）、`zydm`（专业代码）、`jgmc`（学院）、`nj`（年级）、`bjmc`（班级）、`cc`（层次）、`xz`（学制）、`xszt`（学籍状态）——见 `packages/adapters/school_provider.py:GDMUProvider.FIELD_MAPPINGS`（**该映射当前未被任何工具使用**）。
- ADE 侧：`StudentProfile`（`packages/ade/student/profile.py`）只保留 `student_id_hash`（SHA-256）、`major`、`grade`、`completed_courses`、`credits_earned`、`current_status`。**从教务原始字段到 `StudentProfile` 的转换器不存在**。

## 5. 成绩

- 来源：`cj_tool` → `gdmu_self.get_cj` 或 `POST https://jw.gdmu.edu.cn/cjcx/cjcx_cxXsgrcj.html?doType=query`（表单：`xnm`、`xqm`、`kcbj`）。
- 条目字段（工具侧使用）：`kcmc`（课程名）、`xf`（学分）、`cj`（成绩）、`jd`（绩点）、`kcxzmc`（课程性质）、`xq`（学期）、`kslx`（考试类型）、`sfcj`（是否重修）等。
- 自动探测：`_AUTO_SEMESTERS = [(2026,3),(2025,12),(2025,3),(2024,12),(2024,3),(2023,12),(2023,3)]`，找到首个非空学期。
- ADE 侧输入模型（`packages/ade/student/models.py:CourseRecord`）：

```python
@dataclass(frozen=True)
class CourseRecord:
    course_name: str
    course_code: str = ""
    credits: float = 0.0
    grade: float | None = None       # 0-100
    grade_level: str | None = None
    semester: str = ""               # "2023-1"
    course_type: str = ""            # 必修/选修/实践
    is_passed: bool = True
    source: str = ""                 # 溯源
```

## 6. 课程

- 课表：`kb_tool` → `gdmu_self.get_kb` 或 `POST https://jw.gdmu.edu.cn/kbcx/xskbcx_cxXsgrkb.html`；`conflict_tool` 在 `analytics/conflict.py` 中按“同周/同星期/同节次”检测重叠。
- 空闲教室：`cdjy_tool` → `POST https://jw.gdmu.edu.cn/cdjy/cdjy_cxKxcdlb.html`，参数 `xqh_id/jxl_id/xqj/jcd/zc`。
- ADE 本体：`CanonicalName`（`code`、`module`、`group`、`credits`）、`CourseAlias`、`EquivalentCourse`、`Dependency`、`AlternativeCourse`（`packages/ade/knowledge/ontology/models.py`）；数据来自 `nursing_seed.json` 等 seed 文件。

## 7. 培养方案

两条完全独立的通道：

1. **gdmu_agent 通道（真实）**：`rules/curriculum.py` 读取 `training_programs/{grade}/{major}.json`（当前工作区 `gdmu_reverse/training_programs/` 有 88 个 JSON）。结构含 `total_required_credits`、`modules[]`（`name/required_credits/type/categories`）。数据源优先级：培养方案文件 > 教务 `xsxyqk` > `overrides.json`。
2. **ADE 通道（真实，独立）**：`packages/ade/data/plans/gdmru/护理学_2023_v1.json` 等 5 个专业 plan JSON（`ir_version/school/college/major/grade/total_credits/edu_level/edu_length/degree/module_groups/special_requirements/warnings/meta`），编译进 `data/ade.sqlite`。`ProgramContext`（`knowledge/repository.py`）聚合 6 张投影表：`program_identity/training_program/artifact/quality_report/promotion_event` + `_migrations`。

两通道的数据格式、课程命名、模块定义**互不兼容、互不引用**。

## 8. 学分

- gdmu_agent：`analytics/warning.py` 从 `xsxyqk` 的 `total_credits/earned_credits/required_credits` 计算缺口；`analytics/simulator.py` 以 `MAX_SEM_CREDITS=25` 推算毕业延迟。
- ADE：`TranscriptSnapshot.total_credits_earned`（`__post_init__` 自动累加 passed 课程）；`ProgressBuilder` 用 `program.total_credits - profile.credits_earned` 计算 `remaining`；`CreditEvaluator` 用 `match_result.total_credits` 或 `transcript.total_credits_earned`。

## 9. GPA

- gdmu_agent：`gpa_tool` → 全部学期成绩（`jd`×`xf` 加权）→ 学期趋势。模拟器内另有百分制→绩点映射表 `SCORE_TO_JD`。
- ADE：`TranscriptSnapshot.gpa` 可选字段；**ADE 决策流程不使用 GPA**（风险规则集中无 GPA 规则，`packages/ade/risk/rules.py`）。

## 10. Graduation Audit（毕业判定）

ADE 端到端（`decision/pipeline.py` → `audit/pipeline.py`）：

1. `KnowledgeRepository.get_program(program_id)` 取方案。
2. `RuleCompiler.compile_from_json(rules_json)` 或默认单规则 `totalCredits >= N`。
3. `MatcherService.resolve(transcript, program)` → `ProgramMatchResult`。
4. `RuleEngine.evaluate(DecisionContext)` → `DecisionResult`（`status: PASS|FAIL`，规则结果 + 证据）。
5. `SnapshotBuilder.build(...)` → `AuditSnapshot`（`snapshot_id`、`coverage`、`evidence_chain`、`risk_level`、`status`）。

`AuditSnapshot` 判定逻辑：`coverage.status == "COMPLETE"` → `PASS`，否则 `FAIL`；`completion_rate = total_actual/total_required`。

关键输出结构（`audit/models.py`）：

```python
CoverageItem: {name, required, actual, status: MET|MISSING|PARTIAL|EXCEEDED, gap}
CoverageReport: {total_required, total_actual, completion_rate, status, missing_count, items}
EvidenceLink: {level: RULE|REQUIREMENT|COURSE|SOURCE, rule_id, requirement, course, source_type, source_hash, value, children}
```

gdmu_agent 侧另有独立“毕业审核体检”（`graduation_analyzer_tool` + `rules/risk.py`），输出 `PlanSummary`（模块判定）与风险评分（`compute_risk`：缺口×权重 + 挂科惩罚 − 剩余学期缓冲，`level: high≥60/medium≥30/low`，`stars`）。**两套判定结果没有互相校验。**

## 11. Context（ADE）

`CopilotContext`（`copilot/context.py`）：

```python
@dataclass(frozen=True)
class CopilotContext:
    student_hash: str
    profile: StudentProfile
    program: object            # ProgramContext
    transcript: object         # TranscriptSnapshot
    progress: object           # AcademicProgress
    risk: object               # RiskAssessment
    snapshot: object           # AuditSnapshot
    plans: tuple = ()          # RecoveryPlan
    context_id / context_hash: str
```

`context_hash` = SHA-256(profile.digest + transcript.snapshot_hash + progress.digest + risk.digest + snapshot_id + plan_hashes)。同一学生同一快照 → 同一哈希，**纯内存，不持久化**。

## 12. Workflow（当前不存在持久化工作流）

`gdmu_agent/orchestrator.py` 是单轮“输入→路由→工具→渲染”，无状态机、无多步编排、无持久化。`infra/scheduler.py` 是定时任务调度器（每 60s 轮询，JSON 持久化任务配置），只用于 `auto_grab_tool` 抢课触发。详见 `WORKFLOW_ARCHITECTURE.md`。

## 13. MCP Tool 数据流

```mermaid
sequenceDiagram
    participant C as LLM 客户端
    participant S as gdmu_mcp/server.py
    participant T as gdmu_agent Tool
    participant W as 正方教务
    C->>S: tools/call {name, arguments}
    alt name == login_tool
        S->>T: execute(session=None)
    else 其他工具
        S->>S: SessionProxy.get() 校验 cookie
        S->>T: execute(session, **arguments)
        T->>W: POST/GET 教务接口（或 Playwright）
        W-->>T: JSON
        T-->>S: {ok, data, error}
    end
    S-->>C: TextContent(JSON)
```

## 14. Adapter 数据流（现状）

`GDMUProvider.map_fields()`（`packages/adapters/school_provider.py`）定义了“教务原始字段 → ACF 标准字段”的映射函数，但**当前没有任何调用方**：gdmu_agent 工具直接用原始字段名（`xh/kcmc/xf/cj`），ADE 用自己的一套 `CourseRecord` 字段。Adapter 层是“孤立实现”，详见 `ADAPTER_ARCHITECTURE.md`。

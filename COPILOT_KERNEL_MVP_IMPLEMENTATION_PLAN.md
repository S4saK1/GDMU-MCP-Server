# COPILOT_KERNEL_MVP_IMPLEMENTATION_PLAN — GDMU Academic Copilot Kernel v0.1

> 状态：实施计划（v1）
> 目标：让第一个 Academic Copilot 在**当前代码**上真正跑起来 —— 输入「我还能不能按时毕业？」，输出带证据的毕业分析。
> 范围：仓库根（gdmu_mcp MCP 桥）+ `academic-copilot-framework/packages/ade`（决策引擎）+ 外部包 `gdmu_agent`（只调用、不改）。
> 依据：本文所有「现状」行均可从源码核验，引文为 `path:line`。

---

## 核心用户故事与输出映射

**输入**（MCP 工具调用）：`academic.get_status(student_hash="…")`（或带自然语言的 `answer`）

**输出**（`{ok, data}`，六要素全部来自现有 ADE 引擎，Kernel 不新增任何判定逻辑）：

| 用户故事输出 | 由哪个现有 handler 产生 | 通过哪个工具暴露 | 输出字段 |
|---|---|---|---|
| 当前毕业状态 | `_handle_graduation_status`（[copilot/service.py](academic-copilot-framework/packages/ade/copilot/service.py:33)） | `academic.get_status` | `data.decision.status`（PASS/FAIL）+ `summary` |
| 已完成学分 | `_handle_progress_summary` | `academic.get_status`（facts） | `data.facts`（已修/总要求/剩余/完成比例） |
| 缺失课程/要求 | `_handle_missing_requirements` | `academic.get_status`（facts） | `data.facts` + `data.decision.missing_*` |
| 风险等级 | `_handle_risk_explanation` | `academic.check_risk` | `data.decision.risk_level / risk_score` |
| 建议行动 | `_handle_recovery` | `academic.plan_recovery` | `data.plans[0].actions` |
| 证据来源 | 所有 handler 自带 | 所有工具 | `data.evidence[]` + `data.sources[]` + `data.hash` |

六要素 = 3 个 MCP 工具输出之和；每个工具都返回证据链（`evidence`）与内容哈希（`hash`）。

---

## 1. Current Implementation Map

### 1.1 数据入口（gdmu_agent —— 已注册的 19 个工具）

注册点：[server.py:125](server.py:125) `build_registry()`；工具导入见 [server.py:133](server.py:133)–153。

| 数据 | 工具类 | 文件（外部包 gdmu_agent） | 函数入口 | 输出形态 | MVP 用途 |
|---|---|---|---|---|---|
| 成绩 | `CjTool` | `tools/cj_tool.py`（import 于 [server.py:137](server.py:137)） | `execute(session, xnm, xqm) -> dict` | `{ok, data:{items:[{kcmc, xf, cj, jd, kcxzmc, xq, kslx, sfcj}]}, error}` | ✅ 主数据源（多学期循环抓取） |
| 学籍 | `GrxxTool` | `tools/grxx_tool.py`（[server.py:146](server.py:146)） | `execute(session) -> dict` | `{ok, data:{xh, xm, zymc, zydm, jgmc, nj, bjmc, cc, xz, xszt, …34 字段}}` | ✅ 身份/专业/年级 |
| 学业完成 | `XsxyqkTool` | `tools/xsxyqk_tool.py`（[server.py:153](server.py:153)） | `execute(session) -> dict` | 学分/GPA/毕业资格（Playwright，1h 缓存） | ⛔ MVP 不用（Playwright 重、cj+grxx 已够） |
| 培养方案 | —（不在工具层） | ADE 侧 `packages/ade/data/plans/{gdmru,clinical,med_image,med_test,stomatology}/` | 经 `compiler.cli knowledge build` 编译进 `data/ade.sqlite` | `ProgramContext`（[knowledge/repository.py:47](academic-copilot-framework/packages/ade/knowledge/repository.py:47)） | ✅ 唯一方案来源（口径收敛原则） |

**关键事实**：
- `CjTool` 缺省只自动探测**首个非空学期**（`_AUTO_SEMESTERS`），单次调用拿不到全部成绩 → Bridge 必须按 `(xnm, xqm)` 循环调用。
- 培养方案在 gdmu_agent 侧另有一套 `training_programs/*.json`（88 个，外部目录）——**MVP 不采用**：两套方案格式不兼容（见 [DATA_FLOW.md §7](docs/architecture/DATA_FLOW.md)），以 ADE 知识库为唯一权威，避免双口径。

### 1.2 ADE 入口

**毕业分析调用链**（全部现有，Kernel 只接线不重写）：

```
run_decision(transcript, program_id, repo, rules_json, matcher)   [decision/pipeline.py]
  → RuleCompiler.compile_from_json / 默认 totalCredits 规则
  → MatcherService.resolve(transcript, program)                   [matcher/]
  → RuleEngine.evaluate(DecisionContext) → DecisionResult
run_audit(decision, program_id, student_id)                       [audit/pipeline.py]
  → SnapshotBuilder.build → AuditSnapshot（coverage 五项 + evidence_chain + status）
ProgressBuilder.build(profile, program, match, snapshot)          [student/progress.py]
RiskAnalyzer.analyze(profile, program, progress, match, snapshot) [risk/analyzer.py]
```

**AcademicCopilot 调用链**：

```
AcademicCopilotApplication(knowledge_repo, matcher, rules_json_path)   [application/academic_service.py:22]
  ├─ context_for(profile) → CopilotContextBuilder.build_from_profile   [copilot/context.py:93]
  │     _resolve_program → KnowledgeRepository.find_by_major(school, major, grade)  [knowledge/repository.py]
  │     TranscriptSnapshot + StudentProfile（student/models.py, student/profile.py）
  └─ answer(query, context) → AcademicCopilot.answer → 6 个 intent handler  [copilot/service.py:33]
        → CopilotResponse{type, summary, facts, evidence, actions, decision, hash}
```

**Context 构建流程**（[copilot/context.py:93](academic-copilot-framework/packages/ade/copilot/context.py:93)）：`find_by_major 命中 → TranscriptSnapshot → run_decision → run_audit → match → progress → risk`，输出 frozen `CopilotContext`（`context_hash` 内容寻址）。

**已证明可行的接线**（Kernel 直接照抄）：[test_mcp_adapter.py](academic-copilot-framework/packages/ade/tests/test_mcp_adapter.py) —— `build_projection(plans_dir, db) + KnowledgeRepository + OntologyRepository.from_compiled_json(plan, seed) + OntologyMatcherService + AcademicCopilotApplication + MCPToolset`。

### 1.3 MCP 入口

**当前 server.py 结构**（[server.py](server.py)）：

| 符号 | 行 | 职责 |
|---|---|---|
| `Config` | [server.py:28](server.py:28) | 域名/cookie 路径环境变量 |
| `_capture_stdout` | [server.py:38](server.py:38) | 保护 MCP stdio（工具内 print 会被捕获） |
| `SessionProxy` | [server.py:53](server.py:53) | cookie 加载 + `index_initMenu` 存活探测 + 懒加载 |
| `ToolRegistry` | [server.py:125](server.py:125) 前 | name→tool 注册表 |
| `build_registry` | [server.py:125](server.py:125) | 装配 19 个 gdmu_agent 工具 |
| `create_server` | [server.py:178](server.py:178) | `list_tools` / `call_tool`（返回 JSON TextContent） |
| `main` | server.py 末尾 | stdio_server 启动 |

**新增 academic tool 最佳位置：不修改 server.py，新增 `kernel_server.py`**。

理由：
1. 验收要求「原有 server.py 不受影响」——字节不变即最强保证，已有 MCP 客户端零破坏；
2. `build_registry` / `SessionProxy` / `_capture_stdout` 是模块级函数/类，**直接 import 复用**，零复制；
3. 新入口自己创建 `mcp.Server`，注册表 = 19 数据工具 + `academic.*` 决策工具，两族工具同进程共存。

---

## 2. MVP 数据流

```mermaid
flowchart TD
    A["正方教务 jw.gdmu.edu.cn<br/>cjcx_cxXsgrcj.html / xsgrxxwh_cxXsgrxx.html"] --> B["gdmu_agent 工具层<br/>CjTool（按学期循环）/ GrxxTool<br/>requests + jw_session.json cookie"]
    B --> C["Data Bridge — academic_copilot/bridge.py（新增）<br/>多学期合并 → GDMUProvider.map_fields 字段映射 → 校验 → 去重"]
    C --> D["ADE 标准模型（不改）<br/>StudentProfile / TranscriptSnapshot<br/>student/profile.py + student/models.py"]
    D --> E["CopilotContext（不改）<br/>CopilotContextBuilder.build_from_profile<br/>run_decision → run_audit → matcher → progress → risk"]
    E --> F["AcademicCopilot（不改）<br/>answer(query, context) → CopilotResponse<br/>facts / evidence / actions / decision / hash"]
    F --> G["MCP Response（kernel_server.py）<br/>{ok, data:{summary, facts, evidence, actions, decision, hash}}"]
```

全程**只新增 Bridge 与两个入口/壳文件**；从 `D` 往下全部是现有 ADE 代码原样调用。

---

## 3. 最小文件变更

### 3.1 新增文件（10 个，上限内）

| # | 路径 | 作用 | 核心类/函数 |
|---|---|---|---|
| 1 | `academic_copilot/__init__.py` | 包标记 | `__version__ = "0.1.0"` |
| 2 | `academic_copilot/paths.py` | sys.path 接线（复制 [examples/_bootstrap.py](academic-copilot-framework/examples/_bootstrap.py) 逻辑：`validation/`、`packages/`、`packages/ade` 置顶） | `install()` |
| 3 | `academic_copilot/bridge.py` | 数据桥：包 gdmu_agent 工具、多学期抓取、raw→ADE 模型转换、校验 | `CjDataSource` / `GrxxDataSource` / `fetch_transcript(session, grade_year)` / `build_student_profile(courses, grxx)` / `_convert_items` / `MAJOR_ALIASES` |
| 4 | `academic_copilot/state.py` | 学生状态缓存（SQLite 单表） | `StateRepository(db_path)`：`get(student_hash)` / `upsert(...)` / `delete` |
| 5 | `academic_copilot/kernel.py` | 组合根 + 业务入口（照抄 test_mcp_adapter 装配） | `CopilotKernel.build(...)` / `get_status` / `check_risk` / `plan_recovery` / `close()`；`MAJOR_RULES` 配置表 |
| 6 | `academic_copilot/mcp.py` | academic 工具处理器（student_hash 输入 schema） | `AcademicToolHandler(kernel)` / `get_status` / `check_risk` / `plan_recovery` / `tool_specs()` |
| 7 | `kernel_server.py`（仓库根） | 统一 MCP 入口：import 复用 `gdmu_mcp.server` 的 Config/SessionProxy/_capture_stdout/build_registry | `create_kernel_server(kernel)` / `main()` |
| 8 | `academic_copilot/tests/__init__.py` | 测试包 | — |
| 9 | `academic_copilot/tests/test_bridge.py` | 桥转换单测（stub 工具返回 fixture JSON） | `test_convert_items_*` / `test_is_passed_*` / `test_multi_semester_loop` |
| 10 | `academic_copilot/tests/test_kernel.py` | 端到端：临时知识库 + mock 工具数据 → 六要素断言 | `test_get_status_e2e` / `test_check_risk` / `test_plan_recovery` / `test_deterministic_hash` |

### 3.2 修改文件（1 个）

| 文件 | 修改内容 |
|---|---|
| `pyproject.toml` | `[tool.pytest.ini_options] testpaths` 追加 `"academic_copilot/tests"`（否则 `pytest` 不发现 kernel 测试；CI 同步生效）。可选：ruff/mypy 覆盖目录追加 `academic_copilot` |

### 3.3 删除文件

**0 个。** MVP 无任何删除；`packages/capability`（mock 层）与 `server.py` 原样保留，仅在本计划文档标注「Kernel 不依赖」。

### 3.4 关键实现决策（每一条都不违背「不重写」约束）

1. **`MCPToolset` 字节级不动**（[tools.py:26](academic-copilot-framework/packages/ade/adapters/mcp/tools.py:26)）。Kernel 内部构造 `AcademicCopilotApplication` 后实例化 `MCPToolset`，`get_status/check_risk/plan_recovery` 直接委托它——**零新增回答逻辑**。
2. **rules 按专业接线**：`MAJOR_RULES = {"护理学": "validation/cases/nursing/nursing_2023_rules_real.json", …5 个已编译专业}`（文件已验证存在）。Kernel 按学生专业**懒构建** application（单学生单专业部署，dict 缓存），规则不匹配则回退引擎默认 `totalCredits >= N`（[decision/pipeline.py](academic-copilot-framework/packages/ade/decision/pipeline.py) 行为已确认）。
3. **多学期抓取**：由 grxx 的 `nj`（年级）推起始学年，`(xnm, xqm)` 枚举 `(grade_year..今年) × (3, 12)`，逐学期调 `CjTool`，跳过空结果（对齐 `_AUTO_SEMESTERS` 的编码约定：3=第一学期、12=第二学期）。
4. **成绩判定**：`cj` 可解析为数字 → `grade=float, is_passed = grade>=60`；非数字（"优秀/合格/…"）→ `grade_level`，`is_passed = level in {优秀,良好,中等,及格,合格}`；`jd`（绩点）**丢弃**——ADE 决策不消费 GPA（[DATA_FLOW.md §9](docs/architecture/DATA_FLOW.md)）。
5. **去重**：同 `(course_name, semester)` 保留最高分（重修/补考条目合并）。
6. **专业别名**：`MAJOR_ALIASES` 把正方 `zymc` 归一化到知识库 `major_name`（默认恒等）；`find_by_major` 未命中时报错并列出 `repo.list_ready_programs()` 可用专业——运维可直接诊断。
7. **State 单表缓存**：`student_state(student_hash PK, profile_json, context_hash, snapshot_id, updated_at)`。作用：LLM 多轮会话间不重复抓取正方（慢且无礼）；`refresh=true` 强制重抓。不做 TTL/历史/事件（见 §6）。
8. **输入 schema 迁移**：academic 工具输入 `student_hash`（对象无法跨 MCP，见 [schemas.py](academic-copilot-framework/packages/ade/adapters/mcp/schemas.py)）；输出仍为 CopilotResponse 结构。

---

## 4. 实施顺序

> 每个 Commit 独立可验证；Commit 1–3 不依赖真实 cookie（stub/mock 数据），Commit 4 才需要本地登录。

### Commit 1 —— Kernel 骨架 + 数据桥

- **目标**：`academic_copilot/` 可导入；raw 教务 JSON → ADE `CourseRecord[]/StudentProfile` 转换正确且有测试。
- **新增文件**：`__init__.py`、`paths.py`、`bridge.py`、`tests/__init__.py`、`tests/test_bridge.py`
- **修改文件**：无
- **验证**：
  - `pytest academic_copilot/tests/test_bridge.py`
  - 断言样例：输入 `[{kcmc:"高等数学A", xf:4, cj:85, xq:"2024-2025-1"}, {kcmc:"大学物理B", xf:3, cj:55, …}]` → 输出 2 条 `CourseRecord`，`is_passed=True/False`、`grade=85.0/55.0`；`semester` 已解析。

### Commit 2 —— State + 组合根 + 端到端测试

- **目标**：真实 ADE 引擎上跑通 `bridge → get_status`（mock 工具数据 + 临时知识库），六要素全部产出。
- **新增文件**：`state.py`、`kernel.py`、`tests/test_kernel.py`
- **修改文件**：无
- **验证**：
  - `pytest academic_copilot/tests/test_kernel.py`
  - 测试用 `build_projection(plans_dir, tmp_db)` 建临时知识库（照抄 [test_mcp_adapter.py](academic-copilot-framework/packages/ade/tests/test_mcp_adapter.py) 的 env fixture），stub `CjTool/GrxxTool` 返回验证用例数据（可复用 [validation/benchmarks/product_v1/cases](academic-copilot-framework/validation/benchmarks/product_v1) 的 case JSON）；
  - 断言：`status in {PASS, FAIL}`、`facts` 非空、`evidence` 非空、`hash` 存在；**同输入两次调用结果完全一致**（确定性）。

### Commit 3 —— MCP 层 + 统一入口

- **目标**：同一 MCP 进程内 19 数据工具 + 3 academic 工具并存；`server.py` 字节不变。
- **新增文件**：`mcp.py`、`kernel_server.py`
- **修改文件**：`pyproject.toml`（testpaths 追加）
- **验证**：
  - 用 `mcp` SDK in-process client 调 `tools/list`（断言 ≥22 个工具）与 `academic.get_status`（stub 数据）；
  - `python server.py` 照常启动（git diff 确认为 0）；
  - `pytest`（仓库根 37 个旧测试）全绿。

### Commit 4 —— 真实数据联调（需本地 cookie，可不进 CI）

- **目标**：`python browser_login.py` 后，`python kernel_server.py`，LLM 客户端问「我还能不能按时毕业」拿到六要素。
- **修改文件**：无预期改动；若 bridge 字段映射与真实响应不符（如 `cj` 出现未预见格式），只修 `bridge.py`。
- **验证**：
  - `academic.get_status` 输出真实数据驱动判定，与 `graduation_analyzer` 工具结果人工对账（口径差异记录到文档，不阻塞）；
  - 把真实 `cj/grxx` 响应样例落成 fixture，补进 `test_bridge.py` 防回归。

---

## 5. MVP 验收标准

### 5.1 功能验收

```
输入学生身份（已登录，jw_session.json 存在）
   ↓
academic.get_status(student_hash="…")
   ↓（内部）
  1. Bridge：按学期循环抓取真实成绩 + 学籍
  2. 校验：学分合计一致 / 课程非空（V001–V007 思路）
  3. find_by_major 命中培养方案（未命中 → 明确报错列出可用专业）
  4. CopilotContextBuilder 全流程（decision → audit → progress → risk）
  5. MCPToolset.get_status → CopilotResponse
   ↓
输出六要素
  1. 当前毕业状态      → data.decision.status（PASS/FAIL）
  2. 已完成学分        → data.facts
  3. 缺失课程/要求     → data.facts + decision.missing_*
  4. 风险等级          → data.decision.risk_level（check_risk）
  5. 建议行动          → data.plans[0].actions（plan_recovery）
  6. 证据来源          → data.evidence[] + data.sources[] + data.hash
```

**判定标准**：六要素齐全；`status` 与 ADE 引擎结果一致（无 Kernel 侧二次判定）；同输入重复调用输出哈希一致。

### 5.2 技术验收

| 项 | 标准 | 命令 |
|---|---|---|
| Kernel 测试 | 全绿 | `pytest academic_copilot/tests` |
| 仓库根旧测试 | 全绿（server.py 未改） | `pytest tests` |
| ADE 测试 | 全绿（ADE 未改） | `cd academic-copilot-framework/packages/ade && pytest tests` |
| ACF 测试 | 全绿（ACF 未改） | `pytest academic-copilot-framework/tests` |
| 原有入口 | `python server.py` / `python -m gdmu_mcp` 照常 | 启动冒烟 + `git diff server.py gdmu_mcp/` 为空 |
| 静态检查 | ruff 通过 | `ruff check academic_copilot kernel_server.py` |

**验收硬约束**：`git diff` 中不允许出现 `server.py`、`gdmu_mcp/`、`academic-copilot-framework/` 的任何改动（`pyproject.toml` 除外）。

### 5.3 前置条件（文档化，非代码改动）

1. `data/ade.sqlite` 已构建：`cd academic-copilot-framework/packages/ade && python -m compiler.cli knowledge build --verify`
2. `jw_session.json` 已存在：`python browser_login.py`（仅 Commit 4 需要）

---

## 6. 未来扩展点（本 MVP 明确不做）

| 能力 | 为什么不做（MVP 视角） | 何时做 |
|---|---|---|
| Workflow Engine | 用户故事是**单次问答**，一次 MCP 调用内部已完成「抓取→转换→判定」；没有多步编排、重试、恢复的需求 | 出现「定时刷新→审核→通知」类多步骤场景时（Step 2 提案已有设计） |
| Notification | 故事是「问-答」不是「主动触达」；现有 `Scheduler`/`notify` 原样保留，无改动需求 | 需要风险变化主动提醒时 |
| Multi-University Adapter | 唯一数据源是 GDMU 正方；`GDMUProvider.map_fields` 已被 Bridge 作为首跳使用（第一次有调用方），多校只是数据化扩展 | 出现第二所学校时（`UniversityRegistry` 提案已有设计） |
| LLM Router / NLU | 现有 `detect_intent`（[copilot/intent.py:34](academic-copilot-framework/packages/ade/copilot/intent.py:34)）确定性覆盖 6 意图、可测试、可复现；LLM 路由引入不确定性与成本 | 需要开放域意图识别时 |
| REST API | 当前唯一消费面是 MCP stdio；FastAPI 需要鉴权/多用户设计，属于产品化而非「能跑」 | Step 3 提案（复用 `api/contracts.py` 的 `ApiRequest/ApiResponse`） |
| 快照历史/回放 | 单表 state 缓存只解决「会话间不重抓」；历史/`ReplayEngine.diff` 不是六要素的一部分 | 需要「为什么今年能毕业」对比时 |
| `what_if` / `explain_decision` 工具 | 同一分发器可加，但六要素已由 3 个工具覆盖，多暴露即多验收面 | 下一次迭代顺手加（MCPToolset 已实现，纯加 handler） |
| `xsxyqk_tool` 数据源 | Playwright 渲染重、`cj+grxx` 已能构造完整 `StudentProfile` | 需要教务侧总学分口径时 |
| State TTL / 事件驱动失效 | 单用户单 cookie，`refresh` 参数已够用 | 多用户/主动触达时 |

**核心原则**：MVP 只解决「让第一个 Copilot 真正运行」——六要素、确定性、证据链、零回归。以上每一项都有现成的提案/代码基础（见 [COPILOT_KERNEL_PROPOSAL.md](COPILOT_KERNEL_PROPOSAL.md)），加回来时不需要推翻任何 MVP 代码。

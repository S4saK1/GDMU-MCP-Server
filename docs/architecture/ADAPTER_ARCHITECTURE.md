# GDMU Adapter 架构分析

## 1. 现状：存在两套“适配”代码，但都不是真正接线的 Adapter

### 1.1 `packages/adapters/school_provider.py`（ACF 内，抽象已定义，未接线）

已实现：

- `SchoolProvider`（ABC）：`get_config()` / `map_fields(raw) -> dict` / `parse_semester(raw) -> dict` / `compute_gpa(courses) -> float`。
- `SchoolConfig`：`school_code`、`school_name`、`field_mappings`、`gpa_formula`、`score_scale`、`semester_format`、`api_endpoints`、`auth_method`。
- `GDMUProvider`：字段映射（`xh→student_id`、`xm→student_name`、`zymc→major`、`kcmc→course_name`、`xf→credits`、`cj→score`、`jd→grade_point`、`xq→semester` 等 26 条）；端点清单（成绩/学籍/课表/考试/学业进度/选课/教室/重修/考级/奖惩 10 类）；`parse_semester` 支持 `"2023-2024-1"` 与 `"20231"`；`compute_gpa` 加权平均。

未实现/未接线：

- 没有任何运行时调用 `GDMUProvider`；`gdmu_agent` 工具层与它零依赖。
- `tool_schema.py` 的 `ToolResponse` 包装契约同样没有调用方（`gdmu_mcp/server.py` 返回的是裸 `{"ok":...}`）。

### 1.2 `gdmu_agent` 工具层（真实的数据获取代码，硬编码适配）

真实访问教务的代码把“学校差异”直接写在工具内部：

- 域名字面量：`jw.gdmu.edu.cn`、`authserver.gdmu.edu.cn`。
- 接口路径：`cjcx/cjcx_cxXsgrcj.html`、`kbcx/xskbcx_cxXsgrkb.html`、`xsxxxggl/xsgrxxwh_cxXsgrxx.html`、`kwgl/kscx_cxXsksxxIndex.html`、`xsxyqk/xsxyqk_cxXsxyqkIndex.html`、`cdjy/cdjy_cxKxcdlb.html`、`cxbm/cxbm_cxXscxbmIndex.html`、`kjgl/kjbm_cxXskjbm.html`、`xsjcgl/*`、`xsxk/zzxkyzb_cxZzxkYzbDisplay.html`。
- 参数约定：`xnm`/`xqm`（3=第一学期、12=第二学期）、`gnmkdm`。
- 响应字段：`kcmc/xf/cj/jd/kcxzmc` 等直接消费。
- 遗留脚本：部分工具优先 `from gdmu_self import get_cj/get_kb/get_ksxx/get_grxx`，`gdmu_self` 是历史逆向脚本（位于 `03_脚本工具/01_登录与会话`），其内部同样硬编码 GDMU。

## 2. 学校无关 vs 绑定广东医科大学

| 代码 | 学校无关 | 绑定 GDMU |
|---|---|---|
| `SchoolProvider`/`SchoolConfig` 抽象 | 是 | 否 |
| `GDMUProvider.FIELD_MAPPINGS/API_ENDPOINTS/parse_semester/compute_gpa` | 否 | 是（但数据化，易复制） |
| `gdmu_agent/session.py`（cookie 加载、存活校验、aTrust） | 部分 | 是（校验 URL、aTrust 目标） |
| `gdmu_agent/tools/*` 的 HTTP 逻辑 | 否 | 是（路径、字段、DOM） |
| `gdmu_agent/normalize.py` 学期映射 | 否 | 是（3/12 编码） |
| `gdmu_agent/rules/curriculum.py` 方案文件加载 | 否 | 是（路径与 JSON 格式） |
| ADE 全部引擎（decision/audit/matcher/risk/simulation/planner） | 是 | 否 |
| ADE 知识编译与 SQLite | 是 | 否（当前样例数据为 GDMU 专业） |

## 3. 如果增加深圳大学，需要复制什么？

基于当前源码，要新增一所学校（例如深圳大学）需要：

1. 新增 `SZUProvider(SchoolProvider)`：字段映射、GPA 公式、学期格式、端点清单、认证方式（`school_provider.py` 模式）。
2. **重写/复制工具层 HTTP 逻辑**：`tools/*` 中每一处硬编码路径、参数、响应字段解析都要按深圳大学的正方/非正方接口调整——这是当前最大成本，因为适配逻辑没有从工具中抽离。
3. 新增会话层适配：cookie 域名、登录跳转判断、会话存活探测 URL（当前 `index_initMenu.html` 是正方专有）。
4. 新增培养方案解析器适配：`rules/curriculum.py` 的 JSON 格式、ADE 编译器的 `schema_detector/section_detector` 针对新学校 PDF 版式重新验证。
5. 复制 `training_programs/` 数据目录与 `packages/ade/data/plans/` 数据。
6. 新增学期/年级归一化规则（`normalize.py` 的 `_XQM_MAP`）。

## 4. 当前是否存在 Adapter Interface？

- **存在但断裂**：`SchoolProvider`（`packages/adapters/school_provider.py`）是完整抽象，但无调用方；`gdmu_agent` 的真实访问代码没有实现任何接口。
- ADE 侧有 `KnowledgeRepositoryProtocol` 与 `MatcherService` Protocol，属领域接口，不是学校适配接口。

结论：**接口存在，但没有“适配器架构”**——因为唯一真实的学校访问实现（gdmu_agent 工具）没有挂到该接口上，接口成了文档性代码。

## 5. 是否能真正实现 University Adapter？

技术上可行，当前代码已提供可复用的素材：

- `GDMUProvider` 的映射表可以成为“字段适配”的模板。
- `ToolProtocol` 统一了工具契约，为“按学校实现同一工具接口”提供了基础。
- ADE 决策引擎本身就是学校无关的，接入任何学校的标准化 `StudentProfile/Transcript` 即可运行。

需要补的关键件：

1. 把 `gdmu_agent/tools/*` 中的 HTTP/解析逻辑重构为“接口 + GDMU 实现”（`ZhengFangProvider`），工具只依赖接口。
2. 定义 `StudentProfile/Transcript` 的标准构造器（从 `map_fields` 输出 → `CourseRecord`）。
3. 会话/认证适配接口（登录、cookie 存储、存活探测、失效刷新）。
4. 学校配置注册表（school_code → provider/端点/认证方式），并让 `server.py` 按配置装配，而非硬编码 GDMU 默认值。

## 6. 应该如何拆分 Core / Adapter？

推荐分层（基于现有资产，而非重写）：

```mermaid
flowchart TB
    CORE["Academic Core（学校无关）"] -->|"标准模型"| API[Academic Service API]
    API --> APP[AcademicCopilotApplication]
    APP --> ENG[ADE 引擎: decision/audit/matcher/risk/sim/planner]
    APP --> REPO[KnowledgeRepository + Ontology]

    ADAPTER["University Adapter 层"] -->|"实现标准模型"| API
    GDMU[GDMUProvider + ZhengFangTransport + 工具实现] --> ADAPTER
    SZU[SZUProvider + 新学校 Transport] --> ADAPTER
    AUTH[认证适配: Cookie/SSO/OAuth] --> ADAPTER

    MCP[MCP 层] -->|"只依赖 Adapter 接口 + Core API"| API
```

拆分的具体动作（按优先级）：

1. **P0：定义数据契约**——`StudentProfile`、`Transcript/CourseRecord`、`Semester` 标准模型，以及 `map_fields()` 的标准输出（ACF `packages/domain` 已有雏形，ADE `student/models.py` 可作标准）。
2. **P0：抽传输层**——把“URL + 参数 + cookie + 解析”从 19 个工具里抽成 `ZhengFangTransport`（一个类，收编全部接口调用），工具改为调用 transport。
3. **P1：会话适配**——`SessionProvider` 接口（`load/validate/refresh/expire`），GDMU 实现基于 cookie + `index_initMenu` 探测。
4. **P1：装配层**——`server.py` 通过 school config 装配（`SCHOOL_PROVIDER = os.getenv("GDMU_SCHOOL", "gdmru")`），移除默认硬编码域名。
5. **P2：学校无关的写操作抽象**——选课/抢课这类强副作用操作定义为受控接口（`CourseActionService`），各学校实现自己的闸门。

一句话结论：**当前 Adapter 架构 = “接口已画好，实现在别处，两者没接上”**；向 University Adapter 演进的关键不是重写 ADE，而是把 `gdmu_agent` 的硬编码访问层抽成可插拔实现，并让 ADE 的 `capability` 层真正消费 Adapter 输出。

# STUDENT_DATA_SOURCE — Student Data Source Layer

> Commit 31：把「学生数据从哪里来」从「Academic Copilot 如何理解学生」中
> **彻底解耦**——建立独立的只读 **Student Data Source Layer**，
> 让 Web UI / Kernel / Profile / Context / Planning / Explanation /
> Dashboard 全部经统一的数据源契约获取学生数据，而不是各自直接读取
> fixture 文件。
>
> 定位：**Structured Academic Copilot Framework 的核心扩展点之一**。
> 本 Commit 不引入 GDMU 登录 / CAS / Cookie / 真实教务爬虫 / Agent /
> LLM / RAG / Vector Database / 自动选课 / 成绩修改——全部是结构化、
> 确定性、只读的数据契约与装配。

---

## 1. Problem

Commit 24–30 之后，Academic Copilot 已经具备完整的学生学业能力链：

```
Knowledge Dataset → Registry → Release → Gate → Kernel → Academic Context
→ Planning → Explanation → Dashboard → Web Application
```

但存在一个架构缺口：**Web UI / Kernel 仍然直接依赖 fixture student 数据**。

- `StudentProfileService` 把「加载 fixture 文件」（数据源关注点）与
  「构建学业视图」（画像关注点）混在同一个类里；
- `webui/view.py` 三处直接 `StudentProfileService()` 做 fixture 查找，
  web 层与 `data/students/` 目录之间没有任何抽象；
- `context/builder.py` 的 `build_for_student` 内嵌 fixture stem 查找语义；
- `list_students()` 甚至把文件系统路径（`file` 字段）暴露在 API 里。

结果：**换一个学生数据来源（真实教务 / 导入成绩单 / 其他高校）必须改动
画像层、上下文层、Web 层**——「数据从哪里来」和「如何理解学生」被
硬编码耦合在一起。

## 2. Current Architecture（解耦前 / 解耦后）

解耦前：

```
data/students/*.json
   ├──→ StudentProfileService（service.py：目录扫描 + stem 解析）──→ Context / Kernel
   ├──→ webui/view.py（三处直接 new StudentProfileService()）
   └──→ context/builder.py（内嵌 fixture 查找 + 鸭子投影）
```

解耦后（Commit 31）：

```
Fixture (data/students/*.json)
   │
   ▼
StudentDataSource（Protocol）         ← 唯一 fixture 入口（FixtureStudentDataSource）
   │
   ▼
StudentDataSnapshot（frozen / PII-free / deterministic）
   │
   ├──→ ProfileBuilder → StudentAcademicProfile
   ├──→ AcademicContextBuilder → AcademicCopilotContext
   ├──→ StudentProfileService（只保留视图构建，加载委托 Source）
   └──→ Kernel.get_student_snapshot / WebUI（StudentDataSource lookup）
```

**同一个 student_hash：连续调用结果完全一致**（确定性契约）。

## 3. StudentDataSnapshot

`academic_copilot/student_source/model.py`

Source Layer 的唯一输出模型——**一个学生的结构化只读学业数据快照**。
字段契约与 ADE `StudentProfile`（`student_id_hash / major / grade /
completed_courses / credits_earned / current_status`）对齐：

| 字段 | 说明 |
| --- | --- |
| `student_hash` | 确定性脱敏哈希（16–64 hex），**绝不允许明文学号** |
| `major` / `major_code` | 专业名 / 专业代码（如 英语 / 050201） |
| `grade` | 入学年级（如 2023） |
| `academic_year` | 学年度（如 2025；知识数据集年份口径） |
| `completed_courses` | 已修课程（`SourceCourseRecord` 元组，CourseRecord 兼容结构） |
| `credits_earned` | 已获学分（PASSED 课程学分之和；缺省由课程推导） |
| `current_status` | 学籍状态（ACTIVE / GRADUATED / AT_RISK / BLOCKED） |

`SourceCourseRecord`（course_id / course_name / credits / grade / semester /
status）同时兼容 ADE `CourseRecord` 与 fixture `CompletedCourse` 两种口径：
`is_passed` / `passed` 由 `status` 派生，满足 CourseRecordAdapter /
AcademicProgressAnalyzer / AcademicAnalyzer 三个鸭子契约，
**消费方零改动**。

硬性保证：

- **immutable**：frozen dataclass，无任何写入方法；
- **deterministic**：`to_dict` / `digest()` 时间无关、可复现；
- **无 PII**：不含 password / cookie / 明文学号 / 身份证 / 手机号 /
  姓名 / 认证信息；
- **零业务计算**：不计算 GPA / 风险 / 毕业判定 / 规划。

## 4. StudentDataSource Protocol

`academic_copilot/student_source/source.py`

```python
class StudentDataSource(Protocol):
    def get_snapshot(self, student_hash: str) -> StudentDataSnapshot: ...
    def list_students(self) -> list[dict]: ...   # {student_hash, major, major_code, name(仅 fixture 演示 label)}
```

错误契约（`errors.py`，统一继承 `StudentSourceError(ValueError)`，
**不吞异常**，携带稳定 `code` 由上层映射）：

| code | 异常 | 语义（HTTP） |
| --- | --- | --- |
| `STUDENT_NOT_FOUND` | `StudentNotFoundError` | 学生不存在（404） |
| `INVALID_STUDENT_HASH` | `InvalidStudentHashError` | 标识非法（400） |
| `SOURCE_UNAVAILABLE` | `SourceUnavailableError` | 数据源损坏/不可用（500） |

接口硬性边界（所有 adapter 通用）：read-only；不创建/修改数据库；
不访问网络；不触碰 Registry / Release / Audit / Gate / state；
deterministic；PII-free。

## 5. Fixture Source

`academic_copilot/student_source/fixture.py` —— `FixtureStudentDataSource`

- 从 `StudentProfileService` **移植** stem 解析逻辑（stem 候选 +
  student_id 匹配），保证 Commit 25 既有查找语义逐字节不变；
- **唯一 fixture 数据入口**：Kernel / ProfileBuilder / WebUI / CLI
  不再各自读取 `data/students/`；
- 坏 JSON / 非对象 / 内部哈希非法 / 课程状态非法 → `SourceUnavailableError`
  （fail-fast，不静默补全）；
- `list_students()` **不暴露文件路径**（修复 service 的 `file` 泄露）；
- 确定性：同 student_hash 连续调用 → 同 snapshot / digest。

## 6. Kernel Boundary

`academic_copilot/kernel.py`

新增薄边界 `get_student_snapshot(student_hash) -> dict`：

```
Kernel
  ↓ StudentDataSource（缺省 FixtureStudentDataSource）
  ↓
StudentDataSnapshot
```

- `get_academic_context / get_academic_plan / get_academic_explanation /
  get_academic_dashboard / get_student_academic_view` 全部经
  `self._student_source` 获取学生数据，**输出契约不变**；
- `get_student_profile` 采用 **Source-first + 显式回退链**：fixture 学生
  经快照直进 ProfileBuilder（新能力）；EAMS 学生（Source 未收录 →
  `StudentNotFoundError`）回退既有 state 缓存 / bridge 路径，
  **64-hex 哈希契约与既有测试逐字节不变**——这是 Source Chaining，
  不是吞异常；
- `_load_profile_package` 专业键改为 major_code 优先、major 兜底；
- Kernel 自身仍**零判定逻辑**：GPA / 风险 / 毕业判定 / 规划全部委托
  既有层，不重新实现。

## 7. WebUI Integration

`academic_copilot/webui/view.py` + `server.py`

- `list_student_fixtures` / `_resolve_student_major` / `_student_hash_for`
  从 `StudentProfileService()` fixture 查找改为 **StudentDataSource lookup**；
- 错误映射：`StudentNotFoundError` → 404 STUDENT_NOT_FOUND；
  `InvalidStudentHashError` → 400 INVALID_REQUEST；
  `SourceUnavailableError` → 500 INTERNAL_ERROR；
- `/api/students`、`/api/dashboard` 及 Commit 30 全部 student 参数端点
  行为**完全不变**（当前仍只启用 `FixtureStudentDataSource`）——
  这是 **architecture refactor，不是功能改版**。

## 8. Future GDMU Adapter

本 Commit **禁止实现**真实 GDMU adapter；文档明确未来扩展点：

```
StudentDataSource
├── FixtureStudentDataSource     ← Commit 31（data/students/*.json）
├── ImportedTranscriptSource     ← Commit 32（data/imports/students/*.json，导入成绩单）
├── GDMUStudentDataSource        ← Future（真实教务，只读查询）
└── OtherUniversitySource        ← Future（其他高校）
```

未来 adapter 只负责：

```
External Source（正方 JSON / 导入文件 / 其他系统）
    ↓
StudentDataSnapshot
```

之后**全部复用**既有层：Profile → Context → Planning → Explanation →
Dashboard（`bridge._convert_items` 一类的原始数据转换逻辑即未来 adapter
的天然实现素材）。这使 Source Layer 成为高校 Academic Copilot Framework
**核心扩展点之一**。

## 9. Security Boundary

Source Layer 的硬性安全边界：

- **零写入**：不创建/修改任何 sqlite / registry / release / audit / gate /
  state；测试以 `data/*.sqlite` 字节级不变断言；
- **零网络**：不访问教务系统 / 不发请求（fixture 源纯本地 JSON 解析）；
- **零凭据**：快照不包含 password / cookie / token / session / 认证信息；
- **零 PII**：仅 `student_hash`（确定性脱敏哈希）标识学生；
  `list_students()` 的 `name` 仅为 fixture 演示占位 label，
  真实 adapter 必须留空；
- **零 ADE import**：Source 层不 import ADE / student_profile / 任何仓库
  （鸭子契约 + 子进程 sys.modules 断言）。

## 10. Determinism

- 同一 `student_hash` → 同一 `StudentDataSnapshot`（同 `digest`）；
- 同一 snapshot → ProfileBuilder / ContextBuilder / Dashboard：
  `profile_hash / context_hash / plan_hash / explanation_hash /
  dashboard_hash` 全部可复现（快照无时间字段，各层哈希本就时间无关）；
- 架构大测试：同一 `StudentDataSnapshot` 分别经 ProfileBuilder →
  ContextBuilder → Dashboard，两次独立构建最终结果完全一致。

## 11. Extension Model

接入一个新的学生数据源 = 实现一个 `StudentDataSource` adapter
（`get_snapshot` + `list_students` + 按 code 契约抛错），然后注入：

- Kernel：`CopilotKernel(..., student_source=MySource())`；
- WebUI：`create_server(kernel=...)`（kernel 自带 source，经
  `kernel.student_source` 同一边界消费）；
- 上层（Profile / Context / Planning / Explanation / Dashboard / WebUI）
  **零改动**。

Commit 32 已用 `ImportedTranscriptDataSource` 验证该扩展模型：
两个来源对同一学生产生**语义等价快照**，下游全链路哈希完全一致
（详见 docs/IMPORTED_TRANSCRIPT_SOURCE.md §7）。

---

## Source Layer ≠ Intelligence Layer

**Source Layer 只负责：「获取一个学生的结构化只读学业数据快照」。**

Source Layer **不负责**：

- GPA 计算
- Risk 判定
- Graduation Decision
- Planning
- Explanation
- LLM / Agent / RAG / Vector DB
- 选课 / 成绩修改 / 教务写操作
- GDMU 登录 / CAS / Cookie 管理

**Student Data Source ≠ Student Profile**：Source 只提供原始/标准化学生
数据；ProfileBuilder / Intelligence 继续负责业务语义。

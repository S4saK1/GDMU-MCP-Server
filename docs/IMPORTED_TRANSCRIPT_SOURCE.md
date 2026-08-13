# IMPORTED_TRANSCRIPT_SOURCE — Imported Transcript Data Source Layer

> Commit 32：第二个具体 `StudentDataSource` adapter——**导入成绩单数据源**。
>
> 本 Commit 的目标是**验证 Commit 31 的 Source 抽象是真正 source-agnostic 的**：
> 只要一个数据源能产生 `StudentDataSnapshot`，下游 Profile / Context /
> Planning / Explanation / Dashboard / WebUI 全部复用，零改动。
>
> 本 Commit **不实现** GDMU 登录 / CAS / Cookie / HTTP 抓取 / EAMS 访问 /
> 选课 / 成绩修改——导入源是本地、确定性、只读的纯数据 adapter。

---

## 1. Motivation

Commit 31 建立了 `StudentDataSource` 抽象，但只有一个具体实现
（`FixtureStudentDataSource`）——"抽象真的与具体来源解耦了吗"尚未被证明。

Commit 32 添加第二个、来源完全不同的 adapter（本地导入 JSON 成绩单），
并用**端到端哈希等价测试**证明：

> 下游 Academic Copilot 层完全不关心学生数据来自哪里。

```
FixtureStudentDataSource
ImportedTranscriptDataSource
GDMUStudentDataSource (Future)
OtherUniversitySource (Future)
        │
        ▼
StudentDataSnapshot
        │
        ▼
ProfileBuilder → AcademicCopilotContext → AcademicPlan
        → AcademicExplanation → AcademicDashboard → WebUI
```

## 2. Import Schema

版本化本地导入格式（`schema_version: 1`，`docs/IMPORTED_TRANSCRIPT_SOURCE.md`），
字段名与 `StudentDataSnapshot` / `SourceCourseRecord` 契约**完全一致**：

```json
{
  "schema_version": 1,
  "student_hash": "64-hex-sha256",
  "major": "英语",
  "major_code": "050201",
  "grade": "2023",
  "academic_year": "2025",
  "credits_earned": 87.5,
  "current_status": "ACTIVE",
  "completed_courses": [
    {
      "course_id": "C001",
      "course_name": "综合英语I",
      "credits": 4.0,
      "grade": 86,
      "semester": "2024-2025-1",
      "status": "PASSED"
    }
  ]
}
```

布局：`import_root/<student_hash>.json`（默认 `academic_copilot/data/imports/students/`）。
必填字段：`student_hash` / `major` / `completed_courses`；其余字段可选
（`major_code`/`grade`/`academic_year` 缺省 `""`，`credits_earned` 缺省由
PASSED 课程推导，`current_status` 缺省 `ACTIVE`）。

**安全契约**：不含明文学号 / 姓名 / 密码 / cookie / 手机号 / 身份证 /
任何认证材料；`student_hash` 是唯一的学生标识（确定性脱敏哈希）。

## 3. Validation Rules

`ImportedTranscriptDataSource` 在产生 snapshot 前**严格校验，不静默修复**：

| 拒绝条件 | 错误 |
| --- | --- |
| 坏 JSON / 非对象 JSON | `SOURCE_UNAVAILABLE` |
| 不支持的 `schema_version`（非 `1`、非 int、bool） | `SOURCE_UNAVAILABLE` |
| 非法 student_hash（非 16–64 hex） | `SOURCE_UNAVAILABLE`（内容）/ `INVALID_STUDENT_HASH`（请求键） |
| **文件名与内容 student_hash 不一致** | `SOURCE_UNAVAILABLE` |
| 缺少必填字段（student_hash / major / completed_courses） | `SOURCE_UNAVAILABLE` |
| 未知顶层/课程字段（含 PII / 凭据 / 拼写错误） | `SOURCE_UNAVAILABLE` |
| 非法学分（非数字 / 负 / NaN / Infinity / bool） | `SOURCE_UNAVAILABLE` |
| 非法成绩（非数字 / 超出 0–100 / NaN / Infinity） | `SOURCE_UNAVAILABLE` |
| 非法课程状态（非 PASSED/FAILED/IN_PROGRESS/UNKNOWN） | `SOURCE_UNAVAILABLE` |
| 重复非空 course_id | `SOURCE_UNAVAILABLE` |
| 课程缺 course_name / credits / 非对象 | `SOURCE_UNAVAILABLE` |

所有失败映射到既有 `StudentSourceError` 体系，向上传播，不吞异常。

## 4. StudentDataSource Implementation

`academic_copilot/student_source/imported.py`：

```python
class ImportedTranscriptDataSource:
    def __init__(self, import_root: str | Path | None = None): ...
    def get_snapshot(self, student_hash: str) -> StudentDataSnapshot: ...
    def list_students(self) -> list[dict]: ...   # {student_hash, major, major_code, name: ""}
```

- 满足 `StudentDataSource` Protocol（`get_snapshot` + `list_students`）；
- 不需要数据库 / SQLite / 网络；
- 标识仅接受 16–64 hex 哈希（hex 形态天然拒绝路径穿越输入）；
- hex 大小写归一化为小写（跨平台查找/比对确定性一致）；
- `list_students()` 确定性排序（文件名序），损坏/不一致文件跳过，
  **不含文件路径**，`name` 恒为空串（导入格式无姓名）。

## 5. Security Model

- **零网络**：不 import requests / urllib.request / socket / http 客户端
  （子进程 sys.modules + 源码 import 行扫描双重断言）；
- **零写入**：不创建/修改 sqlite / registry / release / audit / gate / state
  （测试以字节级哈希断言）；
- **零凭据 / 零 PII**：未知顶层键（name / student_id / password / cookie /
  token / 手机号 / 身份证等）一律拒绝；
- **零 ADE import**：不 import ADE / student_profile / kernel / MCP / web 框架；
- 路径穿越：只有 hex 哈希能成为文件名（`../`、`/`、`\` 均无法通过 hex 校验）。

## 6. Deterministic Behavior

- 同输入（同一导入文件）→ 同 `snapshot.digest()`（无时间戳 / 无随机 /
  无文件系统元数据 / 无绝对路径 / 无 PII）；
- 课程顺序保持文件顺序（确定性）；
- 重复独立构建 → `digest / profile_hash / context_hash / plan_hash /
  explanation_hash / dashboard_hash` 全部一致（测试断言）。

## 7. Source Equivalence

`data/imports/students/*.json` 由 `scripts/generate_imported_transcripts.py`
从 fixture 学生档案确定性生成（`student_id → student_hash`、
`courses → completed_courses`、补 `schema_version/credits_earned/current_status`）。

因此两个来源对同一学生产生**语义等价**的快照：

| 哈希 | fixture 来源 | imported 来源 |
| --- | --- | --- |
| `snapshot.digest()` | 相等 | 相等 |
| `profile_hash` | 相等 | 相等 |
| `context_hash` | 相等 | 相等 |
| `plan_hash` | 相等 | 相等 |
| `explanation_hash` | 相等 | 相等 |
| `dashboard_hash` | 相等 | 相等 |

架构大测试（`test_imported_student_source.py` J 区）：完整链路逐哈希相等——
证明下游层不关心学生数据来源。

## 8. Architecture

```
Source Adapter（Fixture / Imported / Future GDMU / Future Other）
        │
        ▼
StudentDataSnapshot
        │
        ▼
Academic Copilot Intelligence（Profile / Context / Planning / Explanation / Dashboard）
```

- Kernel 复用 Commit 31 的 `student_source` 注入机制（**不创建第二套**），
  缺省仍为 `FixtureStudentDataSource`，既有调用方零改动；
- `kernel.student_source` 公开访问器：WebUI 经 Kernel → StudentDataSource
  同一边界消费任意注入源（`/api/dashboard`、`/api/profile`、`/api/courses`、
  `/api/graduation`；`/api/students` 保持 fixture demo 清单语义，
  server.py 零改动）；
- Intelligence 层（ProfileBuilder / ContextBuilder / Planner / Explanation /
  Dashboard）**完全不知道学生数据的原始来源**。

---

## ImportedTranscriptDataSource 不做的事

`ImportedTranscriptDataSource` **不执行**：

- GPA 计算
- 毕业审核 / 毕业判定
- 风险分析
- 规划 / 选课建议
- 课程推荐
- 认证 / 登录
- 网络访问

它只做：**读取 + 严格校验 + 确定性归一化 → StudentDataSnapshot**。

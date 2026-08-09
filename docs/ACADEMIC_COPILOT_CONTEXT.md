# ACADEMIC_COPILOT_CONTEXT — Academic Copilot Context Layer

> Commit 25（Academic Copilot Context Layer）：在 Student Academic Profile
> （Commit 24）、Academic View / Knowledge Dataset（Commit 23/24）、
> Academic Intelligence（Commit 23）之上，建设 **Academic Copilot 的核心
> Context Layer**——把三层只读资产组合为**稳定、只读、确定性**的
> `AcademicCopilotContext`。
>
> 定位：**Structured Academic Intelligence System**。本 Commit 不引入
> Agent / LLM / RAG / Vector Database / 自动决策——全部是结构化、
> 确定性、只读的数据装配与规则计算。
>
> 本项目当前定位仍是 **Academic Copilot**，不是 AI Agent。

---

## 1. Architecture

```
 Student Transcript（fixture 或 ADE CourseRecord，只读）
   │
   ▼
 Knowledge Dataset（MajorKnowledgePackage：major / courses / graduation）
   │
   ├─► Student Academic Profile（StudentAcademicProfile：credits / gpa /
   │         gpa_level / graduation_progress / risk_level / profile_hash）
   │
   ├─► Academic Knowledge（AcademicProfile 只读视图：专业 / 模块 / 毕业要求 /
   │         数据集校验，Commit 24 Academic View 投影）
   │
   └─► Academic Intelligence（AcademicInsight：risks / recommendations /
             insight_hash，Commit 23 规则引擎）
   │
   ▼
 AcademicCopilotContext{student, knowledge, intelligence, created_at,
                        context_hash}
```

完整调用链（`kernel.get_academic_context(student)`）：

```
 CopilotKernel.get_academic_context(student, major="", version="")   ← 只读组合根
   │  AcademicContextBuilder.build_for_student（context 层）
   │    StudentProfileService.load_student     （fixture，只读）
   │    _DuckProfile（student_id → student_id_hash；status → is_passed）
   │    DatasetLoader.load_major_any           （知识包，版本缺省 2025）
   ▼
 AcademicContextBuilder.build(profile, package)
   │  ProfileBuilder.build_with_insight        （Commit 24：画像 + 洞察）
   │  AcademicViewService.get_major_profile    （Commit 24：知识视图）
   ▼
 AcademicCopilotContext（frozen；context_hash 时间无关、可复现）
```

模块（`academic_copilot/context/`，**不 import ADE、不 import 任何仓库**）：

| 文件 | 内容 |
|---|---|
| `model.py` | `AcademicCopilotContext`（不可变，三层组合契约）+ `compute_context_hash`（SHA256 四元组，时间无关） |
| `builder.py` | `AcademicContextBuilder`——`build`（成绩单鸭子 + 知识包）/ `build_for_student`（fixture 链） |

## 2. AcademicCopilotContext（字段契约）

`AcademicCopilotContext`（frozen dataclass，**immutable**）：

| 字段 | 段 | 说明 |
|---|---|---|
| `student_hash` | — | 学生标识——**确定性脱敏哈希**（16-64 hex），拒绝明文学号 |
| `student` | Student Profile | `StudentAcademicProfile`（Commit 24：credits / gpa / gpa_level / graduation_progress / risk_level / profile_hash） |
| `knowledge` | Academic Knowledge | `AcademicProfile` 只读视图 dict（Commit 24 投影：major / major_code / college / degree / duration / version / academic_year / total_credit / course_count / modules / graduation_requirements / source_type / source_note / validation_ok） |
| `intelligence` | Academic Intelligence | `AcademicInsight`（Commit 23：gpa / credit_progress / graduation_status / risks / recommendations / risk_level / insight_hash） |
| `created_at` | — | 生成时间（UTC ISO；**不参与 context_hash**） |
| `context_hash` | — | 确定性哈希——SHA256(student_hash, profile_hash, knowledge, insight_hash)，时间无关 |

### 保证

- **immutable**：frozen dataclass，无任何写入方法；
- **deterministic hash**：`context_hash` 覆盖全部三个稳定源——student /
  knowledge / intelligence 任一变化 → context_hash 变化；同输入任意时刻
  重建 → 同哈希；
- **时间无关**：`created_at` 不参与哈希（与 profile_hash / insight_hash /
  provenance_hash 同风格）；`to_dict()` 无额外时间戳；
- **不保存敏感信息**：student 段为 `StudentAcademicProfile`（student_id_hash
  脱敏哈希），knowledge 段为数据集投影（无学生数据）；
- **不参与毕业判定**：intelligence 段 `graduation_status.status` 沿用画像层
  UNKNOWN 声明（毕业判定只回声 ADE，本层不独立判定）。

## 3. Deterministic Hash

```
context_hash = SHA256(
    student_hash,          # 脱敏学生标识（回声）
    profile_hash,          # StudentAcademicProfile 既有确定性哈希（复用，不重算）
    knowledge,             # AcademicProfile 只读视图 dict（sort_keys 序列化）
    insight_hash,          # AcademicInsight 既有确定性哈希（复用，不重算）
)   # → 64 hex；不含任何时间
```

- **复用既有哈希**：profile_hash / insight_hash 已覆盖各自段的稳定业务
  字段，context 层不重算画像/风险字段（"复用，不重写"原则）；
- knowledge 段为 `AcademicProfile.to_dict()` 输出——数据集投影，本身无
  时间戳、确定性（同输入同输出）。

## 4. Builder（构建流程）

`AcademicContextBuilder`：

```
build(profile, package)
  ├─ ProfileBuilder.build_with_insight   → {profile: StudentAcademicProfile,
  │                                         insight: AcademicInsight}（复用 Commit 24）
  └─ AcademicViewService.get_major_profile(package.major, package.version)
                                         → AcademicProfile 只读视图 dict（复用 Commit 24）
  → AcademicCopilotContext

build_for_student(student, major="", version="")
  ├─ StudentProfileService.load_student   → fixture StudentProfile（只读）
  ├─ 鸭子转换（student_id → student_id_hash；status → is_passed）——fixture
  │   CompletedCourse 无 is_passed 字段，显式投影避免 getattr 兜底 True 误判
  ├─ DatasetLoader.load_major_any         → 知识包（major 缺省用档案 major_code；
  │                                         version 缺省 2025，与 StudentProfileService 同口径）
  └─ build(duck_profile, package)
```

- 学生不存在 → `StudentNotFoundError`；专业/版本未收录 → `DatasetLoadError`
  （fail-fast，不静默补全、不臆造数据）；
- 只读：零写入、零状态流转、无 LLM / 无 RAG / 无向量数据库；不 import ADE
  （鸭子类型输入）。

## 5. Graduation / Risk 边界

- 毕业判定仍是 **ADE 的唯一职责**；context 层 `graduation_status.status`
  沿用画像层 UNKNOWN 声明（无 ADE 回声时），不独立判定毕业；
- 风险与建议完全来自 Commit 23 `AcademicAnalyzer`（确定性规则表），context
  层只装配三段、不回填任何新规则。

## 6. Kernel / MCP 暴露

| 层 | 接口 |
|---|---|
| Kernel | `CopilotKernel.get_academic_context(student, major="", version="")` → `{student, knowledge, intelligence, created_at, context_hash}`（**只读**：fixture + 知识数据集，不写 state / registry / release / audit / gate / evaluation；不 import ADE、不调用 answer 链路） |
| MCP | `academic.get_academic_context`（inputSchema：student 必填 + major/version 可选）——**查询接口，非 Agent** |

`student = StudentAcademicProfile.to_dict()`；`knowledge = AcademicProfile`
只读视图 dict；`intelligence = AcademicInsight.to_dict()`（Commit 23 完整输出）。

## 7. Tests

`academic_copilot/tests/test_academic_context.py`（66 个，≥60）覆盖：

| 区 | 数量 | 内容 |
|---|---|---|
| A. Model | 16 | frozen / hex 校验（16 & 64 位 / 拒绝明文学号）/ 类型校验 / context_hash 64hex / 确定性 / **时间无关**（created_at 不参与）/ 四敏感性（student_hash·profile·knowledge·insight）/ to_dict 契约 / JSON 往返 / 自动哈希 |
| B. Builder | 14 | 三源装配（student 段类型 / knowledge 段键 / intelligence 段类型）/ student_hash 回声 / 确定性 / 鸭子输入 ADE-free / 不修改输入 / risk 回填 / 知识包 major 透传 / 空成绩单 / fixture demo |
| C. Fixture Path | 10 | 鸭子课程 is_passed（PASSED / FAILED / IN_PROGRESS）/ student_id → student_id_hash / 版本缺省 2025 / major 缺省与覆盖 / 学生不存在 / 专业未收录 / 版本未收录 / complete fixture / 跨调用确定性 / 无 PII |
| D. Kernel | 8 | 四键契约 / hash 存在 / 确定性 / 轻量构造（无 ADE app/state 依赖）/ StudentNotFoundError / DatasetLoadError / knowledge major_code / intelligence risk |
| E. MCP | 12 | spec 注册 / student 必填 / 无 student_hash（fixture 口径）/ 非 Agent 参数 / handler / dispatch / major·version 透传 / 缺参 / STUDENT_NOT_FOUND / MAJOR_NOT_FOUND / kernel_server 注册 / 无重复 |
| F. No Mutation | 6 | 无 ADE import / 无 sqlite import / 无网络 import / 无 LLM import / 无写语句 / frozen 不可变 |

## 8. Quality Gate

| 项 | 命令 | 结果 |
|---|---|---|
| pytest | `python -m pytest academic_copilot/tests` | 868 passed（基线 802 + 新增 66） |
| pytest（根） | `python -m pytest tests` | 213 passed（工具数计数断言 23→24 同步） |
| compileall | `python -m compileall -q academic_copilot` | 通过 |
| ruff | `ruff check academic_copilot/context academic_copilot/kernel.py academic_copilot/mcp.py` | 零告警 |
| Zero Change | `git diff` | `server.py` / `gdmu_mcp/` / `packages/ade/` 零改动 |

## 9. 禁止事项

本 Commit 明确不引入：**Agent**（查询接口，非 Agent）、**LLM**（纯结构化
规则）、**RAG / Vector Database**（无检索、无向量）、**自动选课**、
**自动修改学生数据**、**自动发布知识**（不触碰 registry / release /
audit 写路径）、**自动毕业审核**（毕业判定只回声 ADE）。

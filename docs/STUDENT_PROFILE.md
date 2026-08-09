# STUDENT_PROFILE — Student Academic Profile Layer

> Commit 24：在 Commit 23 Academic Intelligence Layer 之上，建设
> **Student Academic Profile Layer**——让 Academic Copilot 理解
> 「某一个学生目前的真实学业状态」。
>
> 定位：**Structured Academic Intelligence System**。本 Commit 不引入
> Agent / LLM / RAG / Vector Database / 自动决策——全部是结构化、
> 确定性、只读的数据装配与规则计算。

---

## 1. Architecture

```
 Student Transcript（ADE CourseRecord / StudentProfile，只读）
   │
   ▼
 Knowledge Dataset（MajorKnowledgePackage：major/courses/graduation）
   │
   ▼
 Academic Profile（StudentAcademicProfile：credits / gpa / gpa_level /
   │               graduation_progress / risk_level / profile_hash）
   │
   ▼
 Academic Intelligence（Commit 23 AcademicAnalyzer → KnowledgeContext）
   │
   ▼
 Academic Insight（AcademicInsight：risks / recommendations / insight_hash）
   │
   ▼
 Academic Copilot（Kernel.get_student_profile / MCP academic.get_student_profile）
```

完整调用链（`kernel.get_student_profile(student_hash)`）：

```
 CopilotKernel.get_student_profile(student_hash)      ← 只读组合根
   │  _resolve_profile()            （state 缓存 / bridge 抓取，只读）
   │  _load_profile_package()       （DatasetLoader 知识包，版本兜底 2025）
   ▼
 ProfileBuilder.build_with_insight(profile, package)   ← 画像层
   │  CourseRecordAdapter           （CourseRecord → ProfileCourse 投影 +
   │                                 credits_completed + gpa）
   │  StudentAcademicProfile        （不可变，确定性 profile_hash）
   │  AcademicAnalyzer              （Commit 23 规则引擎，复用不重写）
   ▼
 {student, major, progress, gpa, risk, insight}
```

模块（`academic_copilot/student_profile/`）：

| 文件 | 内容 |
|---|---|
| `model.py` | `ProfileCourse`（成绩单课程投影）+ `StudentAcademicProfile`（不可变画像，确定性 profile_hash） |
| `adapter.py` | `CourseRecordAdapter`——ADE CourseRecord → ProfileCourse / credits_completed / gpa（**复用** Commit 23 `compute_gpa`，不重写规则） |
| `validator.py` | `ProfileValidator`——数据质量校验 + **PII 检查**（只读） |
| `builder.py` | `ProfileBuilder`——Transcript + Knowledge Dataset → Academic Profile → AcademicInsight |
| `matcher.py` / `service.py` / `formatter.py` | Commit 25 既有读模型（fixture 视图），**保持不变** |

## 2. Student Academic Profile（字段契约）

`StudentAcademicProfile`（frozen dataclass，**immutable**）：

| 字段 | 说明 |
|---|---|
| `student_id_hash` | 学生标识——**确定性脱敏哈希**（16-64 hex），拒绝明文学号 |
| `major` / `major_code` | 专业名 / 专业代码（如 英语 / 050201，知识数据集口径） |
| `grade` | 入学年级（如 2023） |
| `academic_year` | 学年度（知识数据集年份，如 2025） |
| `completed_courses` | 已修课程（`ProfileCourse`：course_name / course_id / credits / grade / semester / is_passed） |
| `credits_completed` | 已获学分（PASSED 课程学分之和；缺省由课程推导） |
| `credits_required` | 毕业要求学分（知识包 total_credits） |
| `gpa` | 学分加权 GPA（4.0 标尺；无数值成绩 → None，不伪造） |
| `gpa_level` | GPA 分类（excellent / good / normal / risk / unknown，Commit 23 规则） |
| `graduation_progress` | 毕业进度（0-1，clamp；= credits_completed / credits_required） |
| `risk_level` | 学业风险（LOW / MEDIUM / HIGH，由 AcademicInsight 回填） |
| `created_at` | 生成时间（UTC ISO；**不参与 profile_hash**） |
| `profile_hash` | 确定性哈希——SHA256(稳定业务字段)，**时间无关** |

### 保证

- **immutable**：frozen dataclass，无任何写入方法；
- **deterministic hash**：`profile_hash` 只覆盖稳定业务字段（student_id_hash /
  major / major_code / grade / academic_year / completed_courses /
  credits_completed / credits_required / gpa / gpa_level /
  graduation_progress / risk_level），同输入任意时刻重建 → 同哈希；
- **不保存敏感信息**：无 name / 明文学号 / 身份证 / 电话字段（validator
  `ProfileValidator` 对 PII 键做硬检查）。

## 3. Adapter（ADE CourseRecord → AcademicProfile）

`CourseRecordAdapter`（鸭子类型输入——接受 ADE `CourseRecord` 或任何具备
course_name / course_code / credits / grade / semester / is_passed 的只读
对象，**不 import ADE**）：

| 方法 | 输出 | 口径 |
|---|---|---|
| `from_course_record(course)` | `ProfileCourse` | course_name / course_code→course_id / credits / grade / semester / is_passed 映射 |
| `convert(courses)` | `tuple[ProfileCourse]` | 保持输入顺序（确定性） |
| `credits_completed(courses)` | float | PASSED 学分之和（round 2） |
| `gpa(courses)` | float\|None | **复用** `intelligence.compute_gpa`（4.0 标尺分段表） |
| `build(courses, …)` | `StudentAcademicProfile` | 完整转换（含 classify_gpa） |

**禁止修改 ADE**：只读输入，零写入、零 import 副作用。

## 4. Profile Builder（构建流程）

`ProfileBuilder`：

```
 Transcript（ADE StudentProfile）            Student Transcript
   │  adapter.build（投影 + 聚合）                  │
   ▼                                              ▼
 Academic Profile（StudentAcademicProfile）   Knowledge Dataset
   │  analyze：KnowledgeContext 从知识包装配        │
   ▼                                              ▼
 AcademicInsight（Commit 23 AcademicAnalyzer）  Academic Profile
                                                 │
                                                 ▼
                                            Academic Intelligence
```

- `build(profile, package)`：`credits_required = package.total_credits`；
  major / major_code / academic_year 取知识包元数据；
- `build_context(courses, package)` → `KnowledgeContext`：
  - `total_required_credits = package.total_credits`；
  - `mandatory_required / completed`：MANDATORY 模块要求学分 / 已完成学分
    （复用 `AcademicProgressAnalyzer` 模块匹配，不重写）；
  - `core_courses`：MANDATORY 模块课程清单（normalize_name 规范化名）；
  - `graduation_status = "UNKNOWN"`——本层不接触 ADE，**不伪造毕业判定**；
- `analyze(academic_profile, package)` → `AcademicInsight`；
- `build_with_insight(profile, package)` → `{profile, insight}`，risk_level 回填。

## 5. Graduation / Risk 边界

- 毕业判定仍是 **ADE 的唯一职责**；画像层的
  `graduation_status.status = "UNKNOWN"` 如实声明（无 ADE 回声时），
  不独立判定毕业；
- 风险与建议完全来自 Commit 23 `AcademicAnalyzer`（确定性规则表：
  MANDATORY_CREDITS / CORE_COURSE_MISSING / GPA_BELOW_THRESHOLD /
  GPA_DROP），画像层只装配上下文、不回填任何新规则。

## 6. Kernel / MCP 暴露

| 层 | 接口 |
|---|---|
| Kernel | `CopilotKernel.get_student_profile(student_hash, refresh=False, session=None)` → `{student, major, progress, gpa, risk, insight}`（**只读**：不写 state / registry / release / audit / gate；不参与毕业判定） |
| Kernel（视图） | `CopilotKernel.get_student_academic_view(student, major, version)`——Commit 25 fixture 视图（原 `get_student_profile` 改名，行为不变） |
| MCP | `academic.get_student_profile`（inputSchema：student_hash 必填 + refresh 可选）——**查询接口，非 Agent** |

`progress = {completed_credits, required_credits, completion_rate}`；
`student = StudentAcademicProfile.to_dict()`；`insight` 为 Commit 23 完整输出。

## 7. Tests

`academic_copilot/tests/test_student_profile.py`（68 个，≥60）覆盖：

| 区 | 数量 | 内容 |
|---|---|---|
| A. Model | 10 | frozen / hex 校验（16 & 64 位）/ hash 确定性 / 64hex / **hash 不含 created_at** / gpa 敏感性 / to_dict 契约 / JSON 往返 / 学分推导 / 进度 clamp |
| B. Adapter | 10 | 字段映射 / None 成绩 / 学期字符串 / PASSED 学分 / 排除不及格 / GPA 复用一致 / 无数值 None / build 全字段 / credits_required 透传 / 确定性 |
| C. GPA | 10 | 分段表各档（90/85/80/76/62/55…）/ 学分加权 / 无成绩排除 / 全无成绩 None / gpa_level 四档 / unknown |
| D. Profile Builder | 11 | credits 装配 / 知识包总学分 / gpa_level / 进度比例 / insight 9 键 / MANDATORY 装配 / 核心课程 / risk 回填 / 确定性 / 不修改输入 |
| E. Kernel | 10 | 六键契约 / insight 完整 / progress 一致 / gpa·risk 一致 / 确定性 / **只读**（audit·registry·release·state 不变）/ 无 PII / UNKNOWN 回声 / 未知专业 DatasetLoadError / 版本兜底 |
| F. MCP | 10 | spec（student_hash 必填）/ handler / dispatch / 缺参 / refresh 透传 / MAJOR_NOT_FOUND / 非 Agent / 双工具共存 / 不泄露敏感参数 |
| G. Validator | 7 | 合法画像 ok / 对象契约 / 拒绝明文学号 / **拒绝 PII 键** / 负学分 / gpa 越界 / 课程字段定位 |

既有 `tests/test_student_profile.py`（Commit 25 fixture 视图，60 个）随
`get_student_academic_view` 改名同步更新并保持全绿。

## 8. Quality Gate

| 项 | 命令 | 结果 |
|---|---|---|
| pytest | `python -m pytest` | 1015 passed（基线 947 + 新增 68） |
| compileall | `python -m compileall -q academic_copilot` | 通过 |
| ruff | `ruff check <新增/修改的非测试文件>` | 零告警（历史口径 docs/ACADEMIC_KNOWLEDGE_DATASET.md） |
| Zero Change | `git diff` | `server.py` / `gdmu_mcp/` / `packages/ade/` 零改动 |

## 9. 禁止事项

本 Commit 明确不引入：**Agent**（查询接口，非 Agent）、**LLM**（纯结构化规则）、
**自动选课**、**自动修改成绩**、**自动毕业审核**（毕业判定只回声 ADE）。

# GDMU_STUDENT_DATA_SOURCE — GDMU/EAMS Student Data Source Adapter

> Commit 34：第三个具体 `StudentDataSource` adapter——**GDMU/EAMS 离线数据源**。
>
> 目标：证明 `GDMU 数据格式 → GDMUStudentDataSource → StudentDataSnapshot
> → Registry → Academic Core → Profile/Context/Planning/Explanation/Dashboard
> → WebUI` 完整链路成立，而且 **Academic Core 不需要知道 GDMU 数据来自哪里**。
>
> 本 Commit 的 adapter 是 **OFFLINE / READ-ONLY / FIXTURE-BASED**——
> **不是 LIVE EAMS CONNECTOR**。严禁真实 GDMU 登录 / CAS / Cookie /
> 网络请求 / 教务写操作 / 实时抓取。

---

## 1. GDMU Adapter 的职责

`GDMUStudentDataSource`（`academic_copilot/student_source/gdmu.py`）只做一件事：

```
GDMU raw data（EAMS 原始字段词汇）
        ↓
StudentDataSnapshot（标准 Source Contract）
```

- **读取**：本地 `data/gdmu/students/<student_hash>.json`；
- **严格校验**：坏 JSON / 非对象 / 缺字段 / 未知字段（含 PII / 凭据）/
  非法哈希 / 文件名与内容不一致 / 非法学分 / 非法成绩 / 重复课程 ID
  → 全部映射到既有 `StudentSourceError` 体系，不吞异常；
- **确定性归一化**：hex 标识小写化、类型归一化、保持文件课程顺序；
- **零业务计算**：不计算 GPA / 风险 / 毕业判定 / 规划 / 推荐；
- **零副作用**：不 import ADE / student_profile / kernel / MCP / web 框架 /
  requests / urllib / socket / sqlite；零写入、零网络、零 CAS、零 Cookie。

## 2. Raw GDMU Schema

布局：`gdmu_root/<student_hash>.json`（默认
`academic_copilot/data/gdmu/students/`）。

Raw fixture **保持真实 GDMU/EAMS 原始字段词汇**，**不提前转成
StudentDataSnapshot 口径**（那只是换名字的 ImportedTranscript）：

```json
{
  "schema_version": 1,
  "student_hash": "0b15863394cc9d1a",
  "academic_year": "2025",
  "profile": {
    "zymc": "英语",
    "zydm": "050201",
    "nj": "2022",
    "xszt": "在读"
  },
  "transcript": {
    "items": [
      {
        "kcmc": "综合英语（Ⅰ）",
        "kcdm": "ENG016",
        "xf": "3.5",
        "cj": "76",
        "xq": "2024-2025-1",
        "kcxzmc": "必修",
        "ksxz": "正常考试",
        "sfzx": "否"
      }
    ]
  }
}
```

- `transcript.items` 镜像真实正方/EAMS 成绩响应 envelope
  （`cj_real.json` 的 `kcmc/kch/kcxzmc/ksxz/sfzx/xf/cj/xnm/xqm` 与
  `cj_2024_2.json` 的 `kcmc/kcdm/xf/cj/xq/kcxzmc/kslx` 两种真实形态）；
- `profile` 使用真实学籍字段（`zymc/zydm/nj/xszt`）；
- **不含任何 PII / 凭据字段**（`xh` 学号 / `xm` 姓名 / `sfzhm` 证件 /
  `sjh` 手机 / password / cookie …）——身份由 `student_hash` 唯一标识。

## 3. Field Mapping

集中定义在 `gdmu.py` 顶部的白名单与映射表（非散落 if/else）：

| GDMU raw 字段 | StudentDataSnapshot 字段 | 规则 |
| --- | --- | --- |
| `student_hash` | `student_hash` | hex 16–64，小写归一化，**必须 == 文件名** |
| `academic_year` | `academic_year` | 信封字段（EAMS 按学年查询上下文），字符串 |
| `profile.zymc` | `major` | 必填 strip（不做学校别名表） |
| `profile.zydm` | `major_code` | 可选字符串 |
| `profile.nj` | `grade` | 可选字符串 |
| `profile.xszt` | `current_status` | 见 §4 状态映射 |
| `items[].kcmc` | `completed_courses[].course_name` | 必填 |
| `items[].kcdm`（首选）/`kch`（兜底） | `completed_courses[].course_id` | 必填其一，重复 → 拒绝 |
| `items[].xf` | `completed_courses[].credits` | 数字或数字字符串，有限且 ≥0 |
| `items[].cj` | `completed_courses[].grade` + 状态派生 | 见 §4 |
| `items[].xq` | `completed_courses[].semester` | 类型校验后**原样透传**（不归一化格式） |
| `items[].kcxzmc` / `ksxz` / `sfzx` | （无目标字段） | 类型校验后**确定性丢弃**（见下） |
| （无 `credits_earned`） | `credits_earned` | 由 PASSED 学分求和推导（快照 `__post_init__` 同口径） |

**校验后确定性丢弃的元数据字段**（快照 `SourceCourseRecord` 无对应语义）：

- `kcxzmc`（必修 / 选修 / 实践）——`SourceCourseRecord` 无 `course_type` 字段；
- `ksxz`（正常考试 / 补考 / 重修）——快照无补考 / 重修语义，通过与否只由 `cj` 决定；
- `sfzx`（是否重修）——同上。

这三个字段类型校验通过后丢弃，**不发明任何快照语义**；类型非法 → 拒绝。

## 4. Course Status Mapping

成绩 → 快照状态（确定性 source-level normalization，不发明智能）：

| `cj` 取值 | `grade` | `status` |
| --- | --- | --- |
| 数字 ≥60 | float | PASSED |
| 数字 <60 | float | FAILED |
| 通过等级（优秀/良好/中等/及格/合格） | None | PASSED |
| 非通过等级（不及格） | None | FAILED |
| 占位符（`--` / `—` / `缺考` / `/`）/ 缺失 / null | None | **FAILED** |
| 越界 / NaN / bool / 未知文本 | — | `SOURCE_UNAVAILABLE`（拒绝） |

> 成绩单口径只有「通过 / 未通过」——缺考 / 未录入归一化为 FAILED
> （与 `SourceCourseRecord.from_course_record` 注释一致）。
> `IN_PROGRESS` / `UNKNOWN` 在成绩单口径无法表达；等价性测试因此使用
> 全 PASSED 的 complete 学生（见 §9）。

学籍状态映射（`profile.xszt`）：

| `xszt` | `current_status` |
| --- | --- |
| 在读 / 在校 / 在籍 | ACTIVE |
| 毕业 / 已毕业 | GRADUATED |
| 退学 / 开除学籍 | BLOCKED |
| （缺省） | ACTIVE |
| 休学等无对应语义 | **`SOURCE_UNAVAILABLE`**（拒绝臆造，不映射 AT_RISK） |

## 5. Security Boundary

- **零网络 / 零 CAS / 零 Cookie / 零登录**：不 import `requests` /
  `urllib.request` / `socket` / `http.client`（子进程 `sys.modules` +
  源码 import 行扫描双重断言）；
- **零 PII / 零凭据**：未知顶层 / profile / 课程字段默认拒绝
  （`xh` / `xm` / `sfzhm` / `sjh` / `phone` / `id_card` / `password` /
  `cookie` / `token` / `session` / `auth` / `jw_session` 等）；
- **student_hash 强约束**：16–64 hex，小写归一化，**文件名 == 内容哈希**
  （防 A 文件伪装 B 学生）；hex 形态天然拒绝路径穿越（`../`、`/`、`\`
  均无法通过校验）；
- **零写入**：不创建 / 修改 sqlite / registry / release / audit / gate / state。

## 6. Why no CAS / Login

Academic Core（Profile / Context / Planning / Explanation / Dashboard）只
消费 `StudentDataSnapshot`——它**不需要也不应该知道**数据是通过 CAS 登录
抓来的、还是离线导出的。把 CAS / Cookie / 登录逻辑放进 adapter 会把
「数据获取」和「数据消费」两个正交关注点耦合在一起，破坏 Source 抽象边界。

因此 Commit 34 的 adapter 只消费**已经脱敏、已经哈希的离线 raw 数据**，
认证 / 抓取全部留给未来独立的数据获取层（见 §10）。

## 7. Registry Integration

`create_default_registry()`（`factory.py`）注册三个数据源：

```python
{
    "fixture":  FixtureStudentDataSource(),   # 默认（不变）
    "gdmu":     GDMUStudentDataSource(),      # Commit 34
    "imported": ImportedTranscriptDataSource(),
}
```

- **默认 source 仍是 `fixture`**——新增 gdmu 不改变任何缺省行为；
- Kernel 复用 Commit 33 的 `get_student_source("gdmu")`，**不新增第二套
  source mechanism**，也不新增 `get_gdmu_student()` 这类高校专用 API。

## 8. Full Pipeline

```
data/gdmu/students/<hash>.json（EAMS 原始字段词汇）
        ↓ GDMUStudentDataSource（读取 + 严格校验 + 确定性归一化）
StudentDataSnapshot
        ↓ StudentSourceRegistry（register "gdmu"）
Kernel.get_student_source("gdmu")
        ↓ get_academic_context/plan/explanation/dashboard(..., source="gdmu")
Academic Core（Profile → Context → Planning → Explanation → Dashboard）
        ↓ build_dashboard_view_model(..., source="gdmu")
WebUI（source_name == "gdmu"；dashboard_hash 不变）
```

`server.py` / `gdmu_mcp/` / `packages/ade/` **零修改**。

## 9. Equivalence Proof

`data/gdmu/students/*.json` 由 `scripts/generate_gdmu_fixtures.py` 从
fixture 学生档案确定性转换为 EAMS 原始词汇（`course_id→kcdm`、
`course_name→kcmc`、`credits→xf`、`grade→cj`、`major→zymc`、
`major_code→zydm`、`grade→nj`、`student_id→student_hash`）。

对全 PASSED 的 complete 学生（`0b15863394cc9d1a`），fixture 与 gdmu 两个
来源产生**语义等价**的快照，全链路哈希逐项相等：

| 哈希 | fixture | gdmu |
| --- | --- | --- |
| `snapshot.digest()` | 相等 | 相等 |
| `profile_hash` | 相等 | 相等 |
| `context_hash` | 相等 | 相等 |
| `plan_hash` | 相等 | 相等 |
| `explanation_hash` | 相等 | 相等 |
| `dashboard_hash` | 相等 | 相等 |

这证明：**StudentDataSource 是真正的 abstraction boundary**——下游
Academic Core 完全不关心学生数据来自 fixture、导入成绩单，还是 GDMU
教务系统。

> 已知差异：demo 学生（`e3b8bdfe1d68a13a`）含 `IN_PROGRESS` 毕业论文，
> 在成绩单口径归一化为 FAILED，故其 gdmu 快照与 fixture 快照 digest 不同
> （文档明示，非缺陷）。

## 10. Future Live EAMS Adapter 如何接入

Commit 34 的 adapter **不是** LIVE EAMS CONNECTOR。未来真实接入学校教务系统时，
**必须新增一个独立的数据获取层**，而不是把网络 / CAS 逻辑塞进 `gdmu.py`：

```
Live GDMU Acquisition（新模块，独立层）
        ↓ 抓取 + 脱敏 + 哈希（CAS / Cookie / 网络都在这里）
GDMU Raw Data（schema v1，EAMS 原始词汇，PII 已剥离）
        ↓
GDMUStudentDataSource（本 Commit，零改动复用）
        ↓
StudentDataSnapshot
```

该 Acquisition 层负责：

- CAS 登录 / Cookie / Session 管理 / HTTP 抓取 / 实时数据；
- 学号 → `student_hash` 哈希、姓名 / 证件 / 手机等 PII 剥离；
- 学期 / 重修 / 补考去重合并（可复用既有 `bridge.dedupe_courses` 语义）；
- 输出符合本 schema 的 raw 数据交给 adapter。

adapter 对残留 PII 严格拒绝，作为纵深防御的最后一道关卡。

---

## GDMUStudentDataSource 不做的事

`GDMUStudentDataSource` **不执行**：

- CAS 登录 / 自动登录 / Cookie 获取 / 抓取教务系统
- 自动抢课 / 自动选课 / 修改成绩 / 毕业审核
- GPA 计算 / 风险分析 / 规划 / 课程推荐
- LLM / Agent / RAG / Vector DB
- 网络请求 / 数据库写入

它只做：**读取 + 严格校验 + 确定性归一化 → StudentDataSnapshot**。

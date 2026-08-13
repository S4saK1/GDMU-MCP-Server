# GDMU_ACQUISITION — GDMU Read-Only Acquisition Boundary

> Commit 35：建立「真实 GDMU 数据进入 Academic Copilot 之前的最后一道
> 安全、确定性、可测试的数据边界」。
>
> 核心原则：**Acquisition ≠ Source ≠ Intelligence**。
>
> 本 Commit **不实现** CAS 登录 / Cookie 获取 / HTTP 抓取 / 教务写操作；
> 只建立 `Acquisition → Raw Data → StudentDataSource` 之间的明确边界。

---

## 1. Architecture

```
                    ┌──────────────────────────────────────────┐
 External Source   │  ACQUISITION 层（academic_copilot/acquisition/）│
 (EAMS / CAS / HTTP)│  · StudentDataAcquisition.acquire()         │
                    │  · 获取 raw（当前离线文件 / 未来抓取）        │
                    │  · sanitize：credential/PII 默认 REJECT      │
                    │  · schema_version 严格校验（不猜版本）        │
                    │  · provenance（source/schema_version/captured_at）│
                    └──────────────────┬───────────────────────┘
                                       ▼  RawStudentDataSnapshot（safe payload）
                    ┌──────────────────┴───────────────────────┐
                    │  SOURCE 层（student_source/gdmu.py）        │
                    │  · from_payload()：EAMS 词汇 → 快照字段      │
                    │  · 白名单纵深防御（第二道防线）               │
                    └──────────────────┬───────────────────────┘
                                       ▼  StudentDataSnapshot
                    ┌──────────────────┴───────────────────────┐
                    │  INTELLIGENCE 层（Academic Core）           │
                    │  · GPA / risk / graduation / planning      │
                    └──────────────────────────────────────────┘
```

**单向依赖红线**：

- `acquisition/` 不 import `student_source`（靠 payload 普通 dict 协作）；
- `student_source/gdmu.py` 不 import `acquisition`；
- `acquisition/` 不 import ADE / student_profile / context / planning /
  explanation / dashboard / kernel / mcp / webui；
- Academic Core 绝不反向依赖 Acquisition。

## 2. Acquisition Contract

`RawStudentDataSnapshot`（`acquisition/model.py`）——「数据获取结果」，
**不是** Academic Intelligence：

```python
@dataclass(frozen=True)
class RawStudentDataSnapshot:
    source: str                  # "gdmu"（provenance）
    schema_version: int          # 1（provenance）
    student_hash: str            # 确定性脱敏哈希
    payload: dict                # sanitized raw（EAMS 词汇）
    captured_at: str | None      # 采集时间戳（provenance，offline 恒 None）
```

`StudentDataAcquisition` Protocol（`acquisition/source.py`）：

```python
class StudentDataAcquisition(Protocol):
    def acquire(self, student_hash: str) -> RawStudentDataSnapshot: ...
```

只暴露 `acquire()`；**不设计** `login()` / `get_password()` / `get_cookie()` /
`submit()`——Acquisition 的职责是「外部源 → 原始数据」，不是「外部源 →
学术决策」。

## 3. Sanitization Boundary

`sanitize_gdmu_payload()`（`acquisition/sanitizer.py`）是**拒绝型** sanitizer：

```
Raw External Data → Sanitizer（credential/PII 默认 REJECT）→ Safe Raw Data
```

- **credential**（password/cookie/token/session/auth/authorization/cas_ticket/
  jw_session/secret/api_key）→ REJECT；
- **PII**（xh 学号/xm 姓名/sfzhm 证件/sjh 手机/student_id/name/ksh 考生号/
  zkzh 准考证号/csrq 出生/email/address 等）→ REJECT；
- **不静默删除后继续**——fail-fast 才能暴露数据泄漏；静默删除会掩盖问题；
- 通过 → 原样返回（不转换；学号哈希、姓名删除是 Live Acquisition 的职责）；
- 明确允许的展示字段由 source 层白名单（`gdmu.py` `_ALLOWED_*_KEYS`）再校验
  ——黑名单（按语义）+ 白名单（按 schema）两层互补，**纵深防御**。

## 4. Raw Schema Versioning

`schema_version: 1`（`SCHEMA_VERSION`）。`OfflineGDMUAcquisition` 严格校验：

| 输入 | 结果 |
| --- | --- |
| `1`（int） | 通过 |
| `2`（unsupported） | `ACQUISITION_UNAVAILABLE` |
| `True`（bool） | `ACQUISITION_UNAVAILABLE` |
| `1.0`（float） | `ACQUISITION_UNAVAILABLE` |
| 缺失（None） | `ACQUISITION_UNAVAILABLE` |
| `"1"`（malformed） | `ACQUISITION_UNAVAILABLE` |

未来 `schema_version: 2` 可独立升级；source 层不猜版本。

## 5. Determinism & Provenance Isolation

- `RawStudentDataSnapshot.digest()` **只 hash `payload`**，不含
  `source` / `schema_version` / `captured_at`；
- `captured_at`（离线恒 `None`）**不进任何 Academic hash**——
  `StudentDataSnapshot.digest()` / `profile_hash` / `context_hash` /
  `plan_hash` / `explanation_hash` / `dashboard_hash` 全部与之无关；
- provenance（`source` / `schema_version`）不污染 `StudentDataSnapshot.digest()`
  与 `dashboard_hash`——source 层只消费 `payload`，provenance 字段根本
  不在 `StudentDataSnapshot` 上。

## 6. Offline Acquisition

`OfflineGDMUAcquisition`（`acquisition/offline.py`）读
`data/gdmu/students/<student_hash>.json`（Commit 34 的 raw fixture），模拟
未来 Live Acquisition 但零网络：

```
OfflineGDMUAcquisition
    ↓ acquire()（读文件 + schema 校验 + sanitize + provenance）
RawStudentDataSnapshot
    ↓ GDMUStudentDataSource.from_payload()（source normalization）
StudentDataSnapshot
```

`GDMUStudentDataSource.from_payload(payload, student_hash)` 只依赖普通
dict（不 import acquisition），白名单校验作为第二道防线。

## 7. Registry

**不新增第二套 source registry**。`StudentSourceRegistry` 只注册
`GDMUStudentDataSource`（不变）。Acquisition 不进入 StudentSourceRegistry：

```
Acquisition（无 registry，或未来按需）
    ↓ Raw Data
StudentSourceRegistry（既有，Commit 33）
    ↓ Snapshot
```

当前建立 Acquisition Registry 没有必要，避免过度工程化。

## 8. Future Live GDMU Boundary

未来真实接入学校教务系统时，**必须新增独立模块 `LiveGDMUAcquisition`**，
而不是修改 `GDMUStudentDataSource`：

```
CAS 登录
    ↓
HTTP 抓取（Cookie / Session 都在这里）
    ↓
EAMS 原始数据
    ↓ 剥离 PII（学号→student_hash 哈希、姓名/证件/手机删除）
Raw GDMU Data（schema v1）
    ↓ Sanitizer（最后一道防线，残留敏感字段 → REJECT）
GDMUStudentDataSource
    ↓
StudentDataSnapshot
```

**Commit 35 不实现 CAS**。Live Acquisition 负责：CAS / Cookie / HTTP /
学号哈希 / PII 剥离 / 学期去重合并（可复用 `bridge.dedupe_courses` 语义）；
产出 schema v1 的 raw 数据交给既有 adapter（零改动复用）。

## 9. WebUI

本 Commit **不改变 WebUI 行为**：`server.py` 零修改，`frontend/` 零修改，
`source=gdmu` 保持当前行为。WebUI 未来可显示 `DATA SOURCE: GDMU`
（provenance），但绝不显示真实账号 / 学号 / Cookie / CAS / 内部路径。

---

## Acquisition 层不做的事

- CAS 登录 / 自动登录 / Cookie 获取 / HTTP 抓取 / 教务实时访问
- 自动选课 / 抢课 / 修改成绩 / 修改课程 / 毕业审核
- GPA 计算 / 风险分析 / 规划 / 课程推荐
- LLM / Agent / RAG / Vector DB
- 数据库写入 / 网络请求

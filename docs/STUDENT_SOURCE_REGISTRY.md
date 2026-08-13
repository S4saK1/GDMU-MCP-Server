# STUDENT_SOURCE_REGISTRY — Student Source Registry Layer

> Commit 33：在 Commit 31/32 的 `StudentDataSource` 抽象之上，引入
> **Source Registry**——统一管理多个学生数据源实现，按名称调度。
>
> 定位：**纯架构层 Commit**——零新业务能力。不接入 GDMU 登录 / CAS /
> Cookie；不修改成绩 / 不自动选课；不引入 Agent / LLM / RAG；
> 不改变 Dashboard 业务输出；不修改 ADE。

---

## 1. Architecture

```
Source Adapter（fixture / imported / Future gdmu / Future other）
        ↓
StudentSourceRegistry（register / get / default / set_default / list_sources）
        ↓
Kernel.get_student_source(name=None) → StudentDataSource
        ↓
StudentDataSnapshot
        ↓
Academic Core（Profile / Context / Planning / Explanation / Dashboard / WebUI）
```

- **Source Adapter**：实现 `StudentDataSource` 契约的只读数据源
  （Commit 31 `FixtureStudentDataSource`、Commit 32 `ImportedTranscriptDataSource`）；
- **Registry**：名称 → 数据源实现的纯映射（无学生数据、无快照、无缓存、
  无业务逻辑）；
- **Kernel**：`get_student_source(name=None)` 按名调度，**不感知具体
  source 类型**（不 import 任何具体实现）；
- **Academic Core**：消费 `StudentDataSnapshot`，完全不知道数据来源。

## 2. StudentSourceRegistry

`academic_copilot/student_source/registry.py`

```python
class StudentSourceRegistry:
    def register(self, name: str, source: StudentDataSource) -> None
    def get(self, name: str) -> StudentDataSource        # 未知 → SourceRegistryError
    def default(self) -> StudentDataSource               # 空 registry → SourceRegistryError
    def default_name(self) -> str                        # WebUI source_name 回声
    def set_default(self, name: str) -> None             # 显式设置默认
    def list_sources(self) -> list[str]                  # 确定性排序
```

规则：

- 名称归一化：strip + lowercase（注册 / 获取 / 设置默认同口径）；
- **重复注册 → `SourceRegistryError`**（fail-fast）；
- 首个注册自动成为默认，可 `set_default` 显式覆盖；
- source 必须满足鸭子契约（`get_snapshot` + `list_students`）；
- **不保存学生数据 / snapshot**；**不做缓存**（get 返回同一对象）；
- **无写入 / 无网络 / 无数据库**；不 import ADE / student_profile / kernel。

## 3. Default Factory

`academic_copilot/student_source/factory.py`

```python
create_default_registry() -> StudentSourceRegistry
# 注册：fixture（默认）+ imported
```

缺省行为契约：`default_name() == "fixture"`，与 Commit 31 之前的单源行为
完全一致。

## 4. Kernel Integration

`academic_copilot/kernel.py`

- `CopilotKernel(student_source_registry=...)` / `build(..., student_source_registry=...)`：
  注入自定义注册表；缺省 `create_default_registry()`；
- **旧 `student_source` 参数（Commit 31/32）完全兼容**：包装为单源注册表
  （名 `default`），既有调用逐字节不变；两参数同时给出 → `ValueError`；
- `get_student_source(name=None)`：None / 空串 → 默认 source；指定 →
  注册表查找（未知 → `SourceRegistryError` 不吞异常）；
- fixture 族 API 增加可选 `source: str | None = None` 参数
  （`get_student_snapshot` / `get_student_academic_view` /
  `get_academic_context` / `get_academic_plan` / `get_academic_explanation` /
  `get_academic_dashboard` / `get_student_profile`）；
- Kernel 不再直接 import 任何具体 source 类型（工厂装配具体实现）。

## 5. WebUI Source Selector（内部能力）

`academic_copilot/webui/view.py`

- `build_dashboard_view_model(kernel, student, version="", source="")`：
  `source="fixture"` / `source="imported"` 按名调度；缺省 → 默认（fixture）；
- Dashboard View Model 响应新增 **`source_name`**（字段 20，回声实际
  使用的数据源名称）；**`dashboard_hash` 不参与、不允许改变**——
  fixture 与 imported 对同一学生的 `dashboard_hash` 完全一致
  （Commit 32 快照等价性保证）；
- 未知 `source` → `DashboardAPIError(INVALID_REQUEST, 400)`；
- `build_profile_view_model` / `build_courses_view_model` /
  `build_course_view_model` / `build_graduation_view_model` 同样支持
  `source` 参数（其响应契约不变）；
- **HTTP `?source=` 接线点**：`server.py` 为受保护文件（零改动），
  当前为视图层内部能力；开放接线只需在 `_handle_*` 解析
  `source = self._first(query, "source")` 并透传。

## 6. Security

- 注册表零写入：测试断言 `data/*.sqlite` 字节级不变；
- 注册表不保存学生数据 / snapshot（内存零残留断言）；
- 无网络、无 sqlite、无 ADE import（源码 import 行扫描 +
  子进程 `sys.modules` 双重断言）；
- `registry.py` / `factory.py` 只 import `student_source` 包内部模块。

## 7. Future GDMU Adapter

接入真实教务数据源（Future）**只需一行注册**：

```python
registry = create_default_registry()
registry.register("gdmu", GDMUStudentDataSource())   # ← 唯一接入点
kernel = CopilotKernel(student_source_registry=registry)
```

之后 `?source=gdmu`（或 `set_default("gdmu")`）即可全链路使用；
Profile / Context / Planning / Explanation / Dashboard 全部复用，零改动。

```
Source Adapter
        ↓
Registry
        ↓
Snapshot
        ↓
Academic Core
```

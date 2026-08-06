# Repository Boundary Audit（最后一次）

- **Date**: 2026-08-06
- **Scope**: `packages/ade/` + `validation/`
- **Rule**: 除 `knowledge/`、`rule/` 外，所有目录禁止直接访问数据（SQLite / JSON / 文件）。
  数据流必须 `Repository -> Domain Object`。

---

## 1. 扫描结果

### sqlite3

| 位置 | 判定 |
|------|------|
| `knowledge/sqlite.py`（connect / migrate / get_connection） | 允许（L0） |
| `knowledge/writer.py`（类型标注） | 允许（L0） |
| decision / audit / matcher / validation / planner | 无 |

### json.load（业务数据读取）

| 位置 | 判定 |
|------|------|
| `knowledge/loader.py` | 允许（L0） |
| `knowledge/ontology/repository.py`（工厂方法） | 允许（L0） |
| `rule/compiler.py` | 允许（L0） |
| `matcher/cli.py`（case 输入 / real metrics 读取） | IO 边界（L2，CLI 入口） |
| `validation/golden/dataset.py`（case 加载器） | IO 边界（L2，加载器） |
| `validation/cli.py`（rule golden 输入） | IO 边界（L2，CLI 入口） |
| `validation/adapter/*`（transcript / compiled JSON fallback） | IO 边界（L2，适配器工厂） |
| `validation/apply_*.py`（审核工具） | IO 边界（L2，人工工作流工具） |

### open(（文件读取 / 产物写入）

| 位置 | 判定 |
|------|------|
| `knowledge/builder.py`、`knowledge/hash.py`、`knowledge/sqlite.py` | 允许（L0） |
| `validation/benchmark/__init__.py`（写 manifest/metrics/report） | IO 边界（L2，产物输出） |
| `validation/reporter/reporter.py`（写报告） | IO 边界（L2） |
| `validation/adapter/transcript_adapter.py`（读写 transcript） | IO 边界（L2） |
| `validation/golden/review.py`、`validation/apply_*.py` | IO 边界（L2，审核工作流） |
| decision / audit / matcher 领域逻辑 | 无 |

### planner/

目录不存在（`packages/ade/` 下无 planner 包），无违规项。

---

## 2. 判定

- **L1 领域层零违规**：decision/、audit/、matcher/ 的业务逻辑（matcher.py /
  benchmark.py 计算 / evaluator / engine / snapshot / replay）不直接访问任何
  数据源，全部消费 Repository 产出的 Domain Object。
- **L2 IO 边界**：CLI 入口（`*cli.py`）、数据集加载器（`golden/dataset.py`）、
  适配器工厂（`validation/adapter/`）与产物写入属于必要 IO，不视为违规。
- **matcher/ 唯一访问点**是 `matcher/cli.py` 的输入解析（case 文件、real
  metrics），领域计算零访问。

## 3. 边界规则（冻结）

1. 新增领域代码（decision/audit/matcher/planner）禁止 import `sqlite3`、
   `json.load`、`open()` 读取业务数据。
2. 数据一律经 `KnowledgeRepository` / `RuleRepository` /
   `OntologyRepository`（均为 knowledge/ 或 rule/ 的 Repository）。
3. IO 只允许出现在 `*cli.py` 入口与显式加载器/适配器；领域函数保持纯函数。
4. 违反即架构违规（同 ADR-0015 / ADR-0026）。

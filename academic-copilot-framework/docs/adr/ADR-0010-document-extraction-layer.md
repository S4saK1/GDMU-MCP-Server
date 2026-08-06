# ADR-0010: Document Extraction Layer

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Background**: 护理学 2023 PDF 结构分析（24 页、18 列表格跨 5 页、无课程代码列）

---

## Context

第一个真实 PDF 输入已验证：Parser 不能直接耦合 PDF 库。护理学 PDF 的 18 列表格、三层合并 Header、跨页、无课程代码列——这些不是 Parser 应该关心的问题。Parser 的职责是"从结构化数据构建 AST"，不是"从 PDF 字节流提取结构化数据"。

更重要的是，不同学校可能使用不同 PDF 结构——但与 ADE 逻辑无关。Extractor 变化不应导致 Parser 重构。

## Decision

**在 PDF/Word 与 Parser 之间增加一层 Document Extraction Layer**：

```text
PDF / Word / 网页
       ↓
   Extractor          ← 新增层：PDF 库 → 结构化 Raw Document
       ↓
 Raw Document Model   ← 中间表示：与 PDF 引擎无关
       ↓
   Parser             ← 不变：Raw Document → AST
       ↓
  Normalizer          ← 不变：AST → IR
```

### Raw Document Model

```python
@dataclass
class RawPage:
    page_number: int
    text: str                               # 页面纯文本
    raw_lines: list[str]                    # 逐行文本
    tables: list[RawTable]                  # 该页所有表格
    page_type: str = "unknown"              # "meta" | "credit_structure" | "course_table" | "requirement" | "special" | "skip"

@dataclass
class RawTable:
    rows: list[list[str]]                   # 二维字符串数组
    header_rows: int = 1                    # 表头行数
    page: int = 0                           # 所在页码
    bbox: Optional[list[float]] = None      # 坐标（用于人工复核界面高亮）

@dataclass
class RawDocument:
    source_file: str
    pages: list[RawPage]
    metadata: dict                          # {total_pages, format, text_selectable, ...}
    extraction_engine: str                  # "pdfplumber" | "PyMuPDF" | "docling"
    warnings: list[str]
```

### Extractor 接口

```python
def extract(input_path: str | Path) -> RawDocument:
    """PDF/Word → RawDocument。所有 PDF 引擎差异锁在这里。"""
```

### Table Schema Detector

Parser 不硬编码列索引。通过 Table Schema Detector 推断列映射：

```python
@dataclass
class TableSchema:
    column_map: dict[str, int]    # {"seq": 0, "category": 1, "module": 2, "nature": 3, "name": 4, "credit": 6, ...}
    confidence: float
    matched_by: str               # "header_keyword" | "position_heuristic" | "manual_config"

def detect_schema(table: RawTable) -> TableSchema:
    """
    输入：表格的 header 行
    输出：列名 → 列索引的映射

    策略：
      1. 关键词匹配（"序号" → seq, "学分" → credit, "课程名称" → name, ...）
      2. 位置启发（"课程性质" 列通常在课程名称前 1-2 列）
      3. 手动配置（fallback，用于学校特定的列顺序）
    """
```

### 为什么这一层必须独立

| 没有 Extraction Layer | 有 Extraction Layer |
|----------------------|---------------------|
| Parser 耦合 pdfplumber | Parser 只依赖 RawDocument |
| 换 PyMuPDF/Docling → 重写 Parser | 换 PDF 库 → 只改 Extractor |
| 模糊匹配混在 PDF 解析中 | 模糊匹配在 Parser 层，独立可测 |
| 无法直接查看 Raw 提取结果 | `ade inspect` → 逐页展示 RawPage |

## Consequences

**正面**：
- Extractor 和 Parser 独立开发、独立测试、独立演进
- RawDocument 可序列化为 JSON → 黄金 Fixture → 回归测试
- `ade inspect` 直接展示 Raw 提取结果 → Parser 调试效率飞跃
- 列映射不硬编码 → 新学校 PDF 可能只需调整 `detect_schema()`

**负面**：
- 增加一层抽象——但护理学 PDF 已证明这层代价必要
- Table Schema Detector 的关键词匹配需要针对不同学校的 header 术语做适配

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| Parser 直接读 PDF | 护理学 18 列表格 + 跨页 + 合并 Header → Parser 代码会爆炸 |
| 列索引硬编码 | 不同学校列顺序不同 → 每学校 fork 代码 |
| 用 LangChain/Pydantic 自动解析 | 不受控的黑盒——无法保证确定性（违反 ADR-0005） |

## References

- [ADR-0006: Compiler MVP Design](../adr/ADR-0006-compiler-mvp.md)
- [护理学 PDF Parser 分析](../../packages/ade/docs/parser-analysis.md)

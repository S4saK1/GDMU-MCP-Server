# ADR-0009: Compiler Implementation Contract

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None
- **Dependencies**: ADR-0006 (Compiler MVP), ADR-0007 (SQLite Schema)

---

## Context

从架构设计进入工程实现，需要一份具体的实现契约——定义 Compiler 各模块的接口、数据类型、CLI 规范和错误码。这份 ADR 是 Phase A 的实现依据。所有代码必须遵守此契约。

## Decision

### 1. Parser 接口

```python
# packages/compiler/parser.py

def parse_to_ast(text: str, tables: list[list[list[str]]]) -> DocumentNode:
    """
    将 PDF/Word 提取的文本 + 表格解析为 AST 根节点。

    Args:
        text:   OCR 层输出的纯文本（PDF 中所有页面的文本拼接）
        tables: OCR 层输出的表格列表。每个 table 是二维字符串数组。

    Returns:
        DocumentNode（AST 根节点）。根节点的 children 包含按出现顺序排列的所有子节点。

    Raises:
        ParseError: 文本格式无法识别（如完全解析失败的 PDF）
    """
```

### 2. AST 节点类型定义

```python
# packages/compiler/ast_nodes.py

from dataclasses import dataclass, field
from typing import Optional
from enum import Enum

class CodeStatus(str, Enum):
    MISSING    = "missing"     # PDF 中无课程代码
    GENERATED  = "generated"   # 自动生成，待确认
    CONFIRMED  = "confirmed"   # 人工确认
    MAPPED     = "mapped"      # 从别名库反查
    DEPRECATED = "deprecated"  # 旧代码已废弃

class NodeType(str, Enum):
    DOCUMENT           = "document"
    META_SECTION       = "meta_section"
    MODULE_GROUP       = "module_group"
    MODULE_SECTION     = "module_section"
    COURSE_ENTRY       = "course_entry"
    SPECIAL_REQUIREMENT = "special_requirement"
    UNKNOWN            = "unknown"

@dataclass
class SourceLocation:
    page: int
    line_start: int
    line_end: int
    bbox: Optional[list[float]] = None  # [x0, y0, x1, y1]

@dataclass
class ASTNode:
    node_type: NodeType
    raw_text: str
    parser_confidence: float
    source_location: Optional[SourceLocation] = None

@dataclass
class DocumentNode(ASTNode):
    node_type: NodeType = NodeType.DOCUMENT
    school_name: Optional[str] = None
    college_name: Optional[str] = None
    major_name: Optional[str] = None
    grade: Optional[str] = None
    meta: dict = field(default_factory=dict)
    children: list[ASTNode] = field(default_factory=list)

@dataclass
class MetaSectionNode(ASTNode):
    node_type: NodeType = NodeType.META_SECTION
    total_credits: Optional[float] = None
    edu_length: Optional[int] = None
    degree: Optional[str] = None

@dataclass
class ModuleGroupNode(ASTNode):
    node_type: NodeType = NodeType.MODULE_GROUP
    group_name: str = ""
    children: list[ASTNode] = field(default_factory=list)

@dataclass
class ModuleSectionNode(ASTNode):
    node_type: NodeType = NodeType.MODULE_SECTION
    module_name: str = ""
    module_type: str = "unknown"    # "required" | "elective" | "practice" | "innovation" | "unknown"
    min_credits: Optional[float] = None
    children: list[ASTNode] = field(default_factory=list)

@dataclass
class CourseEntryNode(ASTNode):
    node_type: NodeType = NodeType.COURSE_ENTRY
    course_name: str = ""
    course_code: Optional[str] = None
    code_status: CodeStatus = CodeStatus.MISSING
    credits: Optional[float] = None
    exam_type: str = "unknown"
    recommended_semester: Optional[int] = None

@dataclass
class SpecialRequirementNode(ASTNode):
    node_type: NodeType = NodeType.SPECIAL_REQUIREMENT
    req_name: str = ""
    req_detail: str = ""
```

### 3. IR Schema

```python
# packages/compiler/ir.py

from typing import TypedDict, Optional, NotRequired

class IRCourse(TypedDict):
    code: Optional[str]
    code_status: str           # "missing" | "generated" | "confirmed" | "mapped" | "deprecated"
    name: str
    credits: float
    type: str                  # "required" | "elective"
    exam_type: str
    semester: Optional[int]
    raw_name: str
    ast_confidence: float

class IRModule(TypedDict):
    name: str
    type: str                  # "required" | "elective" | "practice" | "innovation"
    min_credits: float
    max_credits: Optional[float]
    courses: list[IRCourse]

class IRModuleGroup(TypedDict):
    group_name: str
    modules: list[IRModule]

class IRDocument(TypedDict):
    ir_version: str            # "1.0.0" — fixed
    school: dict               # {"name": str, "code": str}
    college: dict              # {"name": str}
    major: dict                # {"name": str, "code": Optional[str]}
    grade: str
    total_credits: float
    edu_level: str
    edu_length: int
    degree: Optional[str]
    module_groups: list[IRModuleGroup]
    special_requirements: list[dict]
    warnings: list[str]
    meta: dict                 # {"source_file", "compiled_at", "pipeline_version", "parser_confidence"}
```

**IR 不可变性契约**：
- IR 一经 `normalizer.py` 生成，后续模块（`validator.py`, `compiler.py`）只能读取，不能修改
- IR 的任何修改都会导致 `ValidationError("IR has been mutated")`

### 4. Normalizer 接口

```python
# packages/compiler/normalizer.py

def ast_to_ir(ast_root: DocumentNode) -> IRDocument:
    """
    将 AST 转换为 IR。

    执行：
      1. 模块类型推断（"专业核心课程" → type="required"）
      2. 课程名称标准化（"高等数学（A）" → "高等数学A"）
      3. 课程代码从别名库反查
      4. 学分格式标准化（"4 学分" → 4.0）

    Args:
        ast_root: Parser 输出的 AST 根节点

    Returns:
        IRDocument — 不可变的中间表示

    Raises:
        NormalizeError: 标准化失败
    """
```

### 5. Validator 接口

```python
# packages/compiler/validator.py

from dataclasses import dataclass

@dataclass
class ValidationError:
    code: str                  # "V_S01", "V_S02", ...
    severity: str              # "BLOCKING" | "WARNING"
    message: str
    detail: Optional[str] = None

@dataclass
class ValidationResult:
    passed: bool               # True if no BLOCKING errors
    errors: list[ValidationError]
    warnings: list[ValidationError]

def validate_ir(ir: IRDocument, config_path: Optional[str] = None) -> ValidationResult:
    """
    校验 IR 的结构和内容。

    校验规则（详见 ADR-0006 §决策 6）：
      V-S01: JSON Schema 结构校验
      V-S02: 学分总和一致性
      V-S03: 必修课学分合理性
      V-S04: 选修课容量充足性
      V-S05: 课程代码完整性
      V-S06: 重复课程代码检测

    Args:
        ir:          待校验的 IR
        config_path: 校验配置文件路径（validator.yaml），使用默认值如果为空

    Returns:
        ValidationResult — passed=True 方可进入 Compiler
    """
```

### 6. Compiler 接口

```python
# packages/compiler/compiler.py

from dataclasses import dataclass

@dataclass
class CompileResult:
    status: str                # "OK" | "BLOCKED"
    plan_id: Optional[str]     # "nursing_2023_v1"
    json_path: Optional[str]   # "data/plans/gdmru/nursing_2023_v1.json"
    errors: list[dict]
    warnings: list[dict]

def compile_ir_to_json(ir: IRDocument, output_dir: str) -> CompileResult:
    """
    将校验通过的 IR 编译为 training_program.json 并写入 SQLite。

    执行：
      1. 生成 plan_id（{major}_{grade}_{version} 规则）
      2. 构建完整 training_program.json（符合 ADE Schema）
      3. 写入 data/plans/{school}/{plan_id}.json
      4. 同步写入 SQLite（调用 knowledge/sync.py）

    Args:
        ir:         校验通过的 IR
        output_dir: JSON 输出目录（通常为 data/plans/）

    Returns:
        CompileResult
    """
```

### 7. Pipeline 入口 + CLI

```python
# packages/compiler/pipeline.py

def compile_pipeline(input_path: str, output_dir: str = "data/plans/",
                     validator_config: Optional[str] = None) -> CompileResult:
    """
    Compiler 全流程编排：OCR → Parser → Normalizer → Validator → Compiler → SQLite

    这是整个 Pipeline 的唯一公开入口。

    Args:
        input_path:         PDF/Word 文件路径
        output_dir:         JSON 输出目录
        validator_config:   validator.yaml 路径

    Returns:
        CompileResult

    Guarantees:
        - 相同 input_path + 相同 config → 相同输出（除 compiled_at 时间戳）
        - 确定性：不依赖随机数、网络请求、系统时间
    """
```

```python
# packages/compiler/cli.py — 命令行入口

"""
Usage:
    python -m compiler compile nursing_2023.pdf
    python -m compiler compile nursing_2023.pdf --output data/plans/
    python -m compiler compile nursing_2023.pdf --config validator_gdmru.yaml
    python -m compiler validate existing_plan.json    # 仅校验已有 JSON

Exit codes:
    0: Compile OK — JSON + SQLite 就位
    1: Blocked by Validator — 查看 errors
    2: Parse Error — PDF 无法解析
    3: File not found — 输入文件不存在
"""
```

### 8. 错误码定义

```python
# packages/compiler/errors.py

class CompilerErrorCode:
    # Parser errors (E01xx)
    E0101_PARSE_FAILED          = "E0101"  # 文本格式无法识别
    E0102_UNSUPPORTED_FORMAT    = "E0102"  # 不支持的文件格式
    E0103_FILE_NOT_FOUND        = "E0103"  # 输入文件不存在

    # Normalizer errors (E02xx)
    E0201_UNKNOWN_MODULE_TYPE   = "E0201"  # 模块类型无法推断
    E0202_AMBIGUOUS_COURSE_NAME = "E0202"  # 课程名称有歧义

    # Validator errors (V03xx) — BLOCKING
    V0301_CREDIT_MISMATCH       = "V0301"  # 学分总和不一致（> block 阈值）
    V0302_CODE_MISSING_RATE     = "V0302"  # 课程代码缺失率过高
    V0303_MODULE_COUNT_TOO_LOW  = "V0303"  # 模块数过少

    # Validator warnings (V03xx) — WARNING
    V0351_CREDIT_GAP_WARN       = "V0351"  # 学分差异（warn 阈值）
    V0352_CODE_MISSING_WARN     = "V0352"  # 课程代码缺失（warn 阈值）
    V0353_DUPLICATE_CODE        = "V0353"  # 重复课程代码

    # Compiler errors (E04xx)
    E0401_IR_IMMUTABLE_VIOLATION = "E0401" # IR 被修改（违反不可变性）
    E0402_SQLITE_WRITE_FAILED   = "E0402"  # SQLite 写入失败
    E0403_JSON_WRITE_FAILED     = "E0403"  # JSON 写入失败
```

### 9. Validator 配置文件规范

```yaml
# validator.yaml — 默认配置
validator_version: "1.0.0"

credit_gap:
  block: 5.0     # 偏差 > 5% → BLOCKING
  warn: 2.0      # 偏差 > 2% → WARNING

code_missing_rate:
  block: 50      # 缺失率 > 50% → BLOCKING
  warn: 20       # 缺失率 > 20% → WARNING

module_count:
  min: 2         # 最少模块数

ast_confidence:
  review_threshold: 0.70  # 低于此值的 AST 节点标记为"需人工确认"
```

## Consequences

**正面**：
- 所有接口有明确的类型签名（TypedDict、dataclass）——编译期可检查
- 错误码体系覆盖 Parser → Compiler 全流程
- CLI 规范清晰——可被 CI/Makefile 直接调用
- Pipeline 确定性保证（same input → same output）与 ADR-0005 核心契约一致

**负面**：
- TypedDict 在 Python 中运行时不强制类型——需要配合 mypy 做静态检查
- 错误码需要随着实现推进不断补充（当前只定义 MVP 阶段的最小集合）

## References

- ADR-0006: Compiler MVP Design
- ADR-0007: SQLite Schema
- [ADE 架构设计 v3.0 §2: Curriculum Compiler](../../../../docs/training-program-kb-architecture.md)
- [Phase A 实施计划](../../../../docs/phase-a-implementation.md)

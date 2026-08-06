"""
Error Codes — ADE Compiler

All compiler errors are categorized by layer and severity.
See ADR-0009 §8 for full specification.
"""


class CompilerError(Exception):
    """Base compiler error."""
    def __init__(self, code: str, message: str, detail: str = ""):
        self.code = code
        self.message = message
        self.detail = detail
        super().__init__(f"[{code}] {message}" + (f" — {detail}" if detail else ""))


# ============================================================
# Parser errors (E01xx)
# ============================================================
class ParseError(CompilerError):
    """文本格式无法识别，PDF 完全解析失败。"""

class UnsupportedFormatError(CompilerError):
    """不支持的文件格式（非 PDF/Word）。"""

class FileNotFoundError(CompilerError):
    """输入文件不存在。"""


# ============================================================
# Normalizer errors (E02xx)
# ============================================================
class NormalizeError(CompilerError):
    """标准化失败。"""


# ============================================================
# Validator errors (V03xx — BLOCKING)
# ============================================================
class ValidationError(CompilerError):
    """校验失败。"""
    def __init__(self, code: str, message: str, severity: str = "BLOCKING", detail: str = ""):
        self.severity = severity
        super().__init__(code, message, detail)


# ============================================================
# Compiler errors (E04xx)
# ============================================================
class IRImmutableViolation(CompilerError):
    """IR 被修改——违反不可变性契约。"""

class SQLiteWriteError(CompilerError):
    """SQLite 写入失败。"""

class JSONWriteError(CompilerError):
    """JSON 写入失败。"""


# ============================================================
# Error code constants (for structured logging)
# ============================================================
class ErrorCode:
    # Parser
    E0101_PARSE_FAILED           = "E0101"
    E0102_UNSUPPORTED_FORMAT     = "E0102"
    E0103_FILE_NOT_FOUND         = "E0103"

    # Normalizer
    E0201_UNKNOWN_MODULE_TYPE    = "E0201"
    E0202_AMBIGUOUS_COURSE_NAME  = "E0202"

    # Validator — BLOCKING
    V0301_CREDIT_MISMATCH        = "V0301"
    V0302_CODE_MISSING_RATE      = "V0302"
    V0303_MODULE_COUNT_TOO_LOW   = "V0303"

    # Validator — WARNING
    V0351_CREDIT_GAP_WARN        = "V0351"
    V0352_CODE_MISSING_WARN      = "V0352"
    V0353_DUPLICATE_CODE         = "V0353"

    # Compiler
    E0401_IR_IMMUTABLE_VIOLATION = "E0401"
    E0402_SQLITE_WRITE_FAILED    = "E0402"
    E0403_JSON_WRITE_FAILED      = "E0403"

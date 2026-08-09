"""Knowledge Gate 异常（Commit 16 Step 2）。

- KnowledgeGateError：闸门未通过时的统一异常语义（供集成方选择
  raise 而非返回值判读；CLI / kernel / MCP 默认使用 GateResult 返回值，
  编译闸门等集成方可传 raise_on_fail=True）。

异常携带完整 GateResult，便于调用方透传检查明细。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # 避免循环导入（result 类型仅用于注解）
    from academic_copilot.knowledge_gate.model import GateResult


class KnowledgeGateError(Exception):
    """知识闸门未通过（必需检查项未全部 passed）。"""

    def __init__(self, message: str, result: GateResult | None = None):
        super().__init__(message)
        self.result = result

    def to_dict(self) -> dict:
        """统一错误契约：{code, detail, result}（result 为 GateResult 字典）。"""
        return {
            "code": "KNOWLEDGE_GATE_FAILED",
            "detail": str(self),
            "result": self.result.to_dict() if self.result is not None else None,
        }

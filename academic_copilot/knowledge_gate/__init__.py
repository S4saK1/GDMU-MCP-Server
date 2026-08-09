"""Knowledge Gate — 知识编译闸门（Commit 16 / 17）。

- model.py       GateCheck / GateResult（确定性输出 + gate_hash）
- checker.py     KnowledgeGateChecker.validate_knowledge_release()
                 五项检查：release 存在 / RELEASED / 必需资产齐全 /
                 资产 APPROVED / 哈希一致
- enforcer.py    KnowledgeGateEnforcer.enforce()（Commit 17）
                 Runtime 强制边界：fail-fast，未通过 → KnowledgeGateError
- exceptions.py  KnowledgeGateError（raise_on_fail 语义，携带 GateResult）

定位：知识进入 ADE / Copilot 前的统一验证层（查询）+ 强制边界（enforce）。
只读 registry + release 两层状态；**不修改任何数据、不自动发布、
不参与任何毕业判定、不触碰 ADE**。
"""

__version__ = "1.1.0"

from academic_copilot.knowledge_gate.checker import KnowledgeGateChecker
from academic_copilot.knowledge_gate.enforcer import KnowledgeGateEnforcer
from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError
from academic_copilot.knowledge_gate.model import (
    GateCheck,
    GateResult,
    compute_gate_hash,
    result_from_dict,
)

__all__ = [
    "GateCheck",
    "GateResult",
    "KnowledgeGateChecker",
    "KnowledgeGateEnforcer",
    "KnowledgeGateError",
    "compute_gate_hash",
    "result_from_dict",
]

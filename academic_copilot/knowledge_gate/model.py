"""Knowledge Gate 数据模型（Commit 16 Step 3）。

统一验证层的输入/输出契约：

- GateCheck   一次闸门检查请求（major / version / release_id）；
- GateResult  检查结果——五项检查逐项打分 + 确定性 gate_hash。

确定性输出要求：
- to_dict() 不含任何时间戳（同输入 → 同输出，可作回归基线）；
- checks 按固定检查顺序输出（release_exists → release_released →
  required_artifacts → artifact_approved → artifact_hash_match）；
- gate_hash = SHA256({major, version, release_id, checks})，同输入同哈希。

只建模与序列化；检查逻辑在 checker.py，异常语义在 exceptions.py。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field

__all__ = ["GateCheck", "GateResult", "compute_gate_hash"]

# 闸门检查顺序（确定性输出依据）
_CHECK_ORDER = (
    "release_exists",
    "release_released",
    "required_artifacts",
    "artifact_approved",
    "artifact_hash_match",
)


def compute_gate_hash(
    major: str, version: str, release_id: str, checks: Iterable[dict]
) -> str:
    """检查结果确定性哈希：时间无关，sort_keys 保证字段序无关。"""
    seed = {
        "major": major,
        "version": version,
        "release_id": release_id,
        "checks": list(checks),
    }
    return hashlib.sha256(
        json.dumps(seed, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


@dataclass(frozen=True)
class GateCheck:
    """一次闸门检查请求。

    Attributes:
        major: 专业名（如 英语(050201)）。
        version: 方案版本（如 2023）。
        release_id: 指定发布标识；**空字符串 = 该 major:version 的当前生效发布**
            （latest，status=RELEASED）。
    """

    major: str = ""
    version: str = ""
    release_id: str = ""

    def to_dict(self) -> dict:
        return {
            "major": self.major,
            "version": self.version,
            "release_id": self.release_id,
        }


@dataclass(frozen=True)
class GateResult:
    """一次闸门检查结果（确定性输出）。

    Attributes:
        major / version: 检查输入（回声，确定输出的一部分）。
        release_id: 实际检查的发布标识（输入为空时 = latest 的 release_id）。
        release_status: 该发布的生命周期状态（RELEASED / SUPERSEDED /
            ROLLED_BACK；发布不存在时为空字符串）。
        ok: 全部检查通过（五项全 passed）。
        checks: 逐项检查 ({name, passed, detail})，固定顺序。
        gate_hash: 结果确定性哈希（时间无关，同输入同输出）。
    """

    major: str = ""
    version: str = ""
    release_id: str = ""
    release_status: str = ""
    ok: bool = False
    checks: tuple = field(default_factory=tuple)
    gate_hash: str = ""

    def __post_init__(self):
        def _sort_key(check: dict) -> tuple:
            name = str(check.get("name", ""))
            # 已知检查按固定顺序；未知名（测试/扩展）排在已知顺序之后，按名排序
            return (
                _CHECK_ORDER.index(name) if name in _CHECK_ORDER else len(_CHECK_ORDER),
                name,
            )

        object.__setattr__(
            self,
            "checks",
            tuple(sorted((dict(c) for c in self.checks), key=_sort_key)),
        )
        object.__setattr__(
            self, "ok", bool(self.checks) and all(c.get("passed") for c in self.checks)
        )
        if not self.gate_hash:
            object.__setattr__(
                self,
                "gate_hash",
                compute_gate_hash(
                    self.major, self.version, self.release_id, self.checks
                ),
            )

    def to_dict(self) -> dict:
        """确定性输出：不含时间戳；checks 固定顺序；含 gate_hash。"""
        return {
            "major": self.major,
            "version": self.version,
            "release_id": self.release_id,
            "release_status": self.release_status,
            "ok": self.ok,
            "checks": list(self.checks),
            "gate_hash": self.gate_hash,
        }

    @property
    def failed_checks(self) -> list[str]:
        """未通过的检查名列表（固定顺序）。"""
        return [c["name"] for c in self.checks if not c.get("passed")]


def result_from_dict(data: dict) -> GateResult:
    """反序列化（读取路径 / 测试往返）。"""
    return GateResult(
        major=data.get("major", ""),
        version=data.get("version", ""),
        release_id=data.get("release_id", ""),
        release_status=data.get("release_status", ""),
        ok=data.get("ok", False),
        checks=tuple(data.get("checks", ())),
        gate_hash=data.get("gate_hash", ""),
    )

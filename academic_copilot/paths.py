"""ADE 路径初始化。

Kernel 依赖 academic-copilot-framework 的扁平包布局（packages/ade 内模块以
``from student.models import ...`` 方式互相导入，见 examples/_bootstrap.py），
因此必须把这些目录加入 ``sys.path`` 后才能 import ADE。

本模块复制 _bootstrap.py 的接线顺序：
  validation/ → ACF 根 → packages/ → packages/ade（最后插入、置于最前，
  保证 packages/ade 内的扁平模块优先于 packages/* 子包解析）。
"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ACF_ROOT = _REPO_ROOT / "academic-copilot-framework"

_ADE_PATHS = (
    _ACF_ROOT / "validation",
    _ACF_ROOT,
    _ACF_ROOT / "packages",
    _ACF_ROOT / "packages" / "ade",
)


def install() -> None:
    """把 ADE 依赖路径加入 sys.path。

    幂等：已存在的路径不重复添加；重复调用安全。
    """
    for path in _ADE_PATHS:
        entry = str(path)
        if entry not in sys.path:
            sys.path.insert(0, entry)

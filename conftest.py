"""仓库根测试接线：优先使用工作区内 vendor 的外部包 gdmu_agent。

gdmu_agent 是外部依赖（gdmu_reverse/src），本地复制到 .workbuddy/vendor/
供测试使用；CI / 无 vendor 环境自动跳过（相关测试保持原 importorskip 行为）。
"""

import sys
from pathlib import Path

_VENDOR = Path(__file__).resolve().parent / ".workbuddy" / "vendor"
if _VENDOR.is_dir():
    sys.path.insert(0, str(_VENDOR))

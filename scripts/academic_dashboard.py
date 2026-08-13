"""Academic Dashboard CLI — MVP Demo（Commit 28 Step 7）。

用法：
    python scripts/academic_dashboard.py <student_hash>

输出 Markdown Dashboard（学生视角综合学业状态展示）。

- 复用 CopilotKernel.get_academic_dashboard（fixture 路径，零网络）；
- 复用 dashboard.formatter.format_dashboard_markdown（纯函数，不重复实现）；
- 引导模式照抄 scripts/academic_copilot.py：项目根入 sys.path →
  paths.install() → import kernel。

只读：不写任何仓库、不自动决策 / 选课 / 改成绩。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.paths import install

install()

from academic_copilot.dashboard.formatter import (
    format_dashboard_markdown,
)
from academic_copilot.kernel import CopilotKernel


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Academic Copilot Dashboard（Markdown 输出）"
    )
    parser.add_argument(
        "student_hash", help="学生标识（fixture student_id 哈希或 stem）"
    )
    parser.add_argument(
        "--version",
        default="",
        help="知识数据集版本（缺省 2025）",
    )
    args = parser.parse_args()

    kernel = CopilotKernel(
        application=None, state_repo=None, cj_source=None, grxx_source=None
    )
    dashboard = kernel.get_academic_dashboard(
        args.student_hash, version=args.version
    )
    sys.stdout.write(format_dashboard_markdown(dashboard))
    return 0


if __name__ == "__main__":
    sys.exit(main())

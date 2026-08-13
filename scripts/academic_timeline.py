"""Academic Timeline CLI — Commit 39。

用法：
    python scripts/academic_timeline.py timeline STUDENT_HASH [--json]
    python scripts/academic_timeline.py recent STUDENT_HASH [--limit 10] [--json]
    （--db PATH 可指定快照历史库；缺省 data/academic_snapshots.sqlite）

- timeline：完整 Timeline（Markdown，按月份分组，新→旧）；
- recent：最近 N 条事件（Markdown）；
- --json：输出 AcademicTimeline.to_dict()（确定性结构）。

只读：Timeline 是 Derived Read Model——不修改 snapshot history、不
refresh、不 acquisition、不写任何治理库；**绝不输出 AI 推荐 / 趋势 /
GPA/Risk 推导**（只有 7 种数据层事件 + 确定性 timeline_hash）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.paths import install

install()

from academic_copilot.kernel import CopilotKernel
from academic_copilot.timeline.formatter import format_timeline_markdown


def _kernel(db: str = "") -> CopilotKernel:
    """只装配 timeline 所需的最小 kernel（懒装配，不写默认库）。"""
    return CopilotKernel(
        application=None,
        state_repo=None,
        cj_source=None,
        grxx_source=None,
        snapshot_db=db or None,
    )


def _emit(data: dict, as_json: bool) -> None:
    if as_json:
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(format_timeline_markdown(data))


def _cmd_timeline(args) -> int:
    kernel = _kernel(args.db)
    _emit(kernel.get_academic_timeline(args.student_hash), args.json)
    return 0


def _cmd_recent(args) -> int:
    kernel = _kernel(args.db)
    _emit(
        kernel.get_recent_academic_events(
            args.student_hash, limit=args.limit
        ),
        args.json,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Academic Timeline（Commit 39）"
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--db", default=argparse.SUPPRESS,
        help="快照历史库路径（缺省 data/academic_snapshots.sqlite）",
    )
    common.add_argument(
        "--json", action="store_true", default=argparse.SUPPRESS,
        help="JSON 输出（缺省 Markdown）",
    )
    parser.add_argument(
        "--db", default="", help="快照历史库路径（缺省 data/academic_snapshots.sqlite）"
    )
    parser.add_argument("--json", action="store_true", help="JSON 输出")
    sub = parser.add_subparsers(dest="command", required=True)

    p_timeline = sub.add_parser(
        "timeline", parents=[common], help="完整学业时间线（Markdown/JSON）"
    )
    p_timeline.add_argument("student_hash")
    p_timeline.set_defaults(func=_cmd_timeline)

    p_recent = sub.add_parser(
        "recent", parents=[common], help="最近 N 条时间线事件"
    )
    p_recent.add_argument("student_hash")
    p_recent.add_argument("--limit", type=int, default=10)
    p_recent.set_defaults(func=_cmd_recent)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())

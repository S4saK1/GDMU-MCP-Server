"""Academic Query CLI Demo（Commit 24 Step 8）——展示层 Markdown 输出。

用法：
    python scripts/academic_query.py profile   MAJOR [--version 2025]
    python scripts/academic_query.py courses   MAJOR [--version 2025] [--module 模块]
    python scripts/academic_query.py graduation MAJOR [--version 2025]

MAJOR 支持专业名 / 专业代码 / 名称(代码)（如 英语(050201) / 101003 / 医学影像技术）。
输出 Markdown，验证 MVP 展示效果（只读查询；无 Agent / 无 LLM）。

本脚本只读 data/knowledge 数据集 + 只读发布状态；零写入、零状态流转。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.academic_view import (
    AcademicViewService,
    format_courses_markdown,
    format_graduation_markdown,
    format_profile_markdown,
)
from academic_copilot.knowledge_dataset import DatasetLoadError

DEFAULT_VERSION = "2025"


def cmd_profile(args: argparse.Namespace) -> int:
    service = AcademicViewService()
    profile = service.get_major_profile(args.major, args.version)
    print(format_profile_markdown(profile))
    return 0


def cmd_courses(args: argparse.Namespace) -> int:
    service = AcademicViewService()
    courses = service.get_courses(args.major, args.version, module=args.module or "")
    if args.module:
        print(f"# 课程列表 — {args.major}（模块：{args.module}）\n")
    else:
        print(f"# 课程列表 — {args.major}（共 {len(courses)} 门）\n")
    print(format_courses_markdown(courses))
    return 0


def cmd_graduation(args: argparse.Namespace) -> int:
    service = AcademicViewService()
    summary = service.get_graduation_summary(args.major, args.version)
    print(format_graduation_markdown(summary))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Academic Query CLI（Commit 24 Step 8）— Markdown 展示"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("profile", "专业概览（总学分 / 模块摘要 / 课程数 / 毕业要求）"),
        ("courses", "课程列表（可选 --module 过滤）"),
        ("graduation", "毕业要求摘要"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("major", help="专业名 / 代码 / 名称(代码)")
        p.add_argument("--version", default=DEFAULT_VERSION, help="版本（缺省 2025）")
        p.add_argument("--module", default="", help="模块标识或显示名（courses 用）")
    args = parser.parse_args(argv)

    try:
        return {
            "profile": cmd_profile,
            "courses": cmd_courses,
            "graduation": cmd_graduation,
        }[args.command](args)
    except DatasetLoadError as exc:
        sys.exit(f"❌ {exc}")


if __name__ == "__main__":
    raise SystemExit(main())

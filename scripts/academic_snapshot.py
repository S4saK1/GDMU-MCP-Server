"""Academic Snapshot History CLI — Commit 38。

用法：
    python scripts/academic_snapshot.py history STUDENT_HASH
    python scripts/academic_snapshot.py latest STUDENT_HASH
    python scripts/academic_snapshot.py diff STUDENT_HASH [BEFORE_DIGEST] [AFTER_DIGEST]
    python scripts/academic_snapshot.py refresh STUDENT_HASH [--source NAME]

- history：该学生全部不可变快照（capture order ASC，含 digest / session /
  captured_at / derived hashes）；
- latest：最近一次快照；
- diff：两次快照差异（缺省 → 最近两次；after_digest 缺省 → 最新；
  before_digest 缺省 → 前一条）——只输出数据层差异
  （added / removed / changed courses + 学分 / 状态 / 专业变化），
  **不计算 GPA / Risk / Graduation / Planning**；
- refresh：**显式**刷新——Source → 新快照 → 与 latest 比较 → 变化才写入
  历史（unchanged / captured）；绝不在任何其他命令中隐式 refresh。

只读（refresh 之外）：不写任何治理仓库；refresh 只写
data/academic_snapshots.sqlite（专用快照历史库）。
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


def _kernel(db: str = "") -> CopilotKernel:
    """只装配 snapshot history 所需的最小 kernel（懒装配，不写默认库）。

    db：快照历史库路径（缺省 data/academic_snapshots.sqlite）。
    """
    return CopilotKernel(
        application=None,
        state_repo=None,
        cj_source=None,
        grxx_source=None,
        snapshot_db=db or None,
    )


def _print_json(value) -> None:
    sys.stdout.write(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def _cmd_history(args) -> int:
    kernel = _kernel(args.db)
    view = kernel.get_snapshot_history(args.student_hash)
    if not view["snapshots"]:
        sys.stdout.write(f"无历史快照: {args.student_hash}\n")
        return 0
    _print_json(view)
    return 0


def _cmd_latest(args) -> int:
    kernel = _kernel(args.db)
    latest = kernel.get_latest_snapshot(args.student_hash)
    if latest is None:
        sys.stdout.write(f"无历史快照: {args.student_hash}\n")
        return 0
    _print_json(latest)
    return 0


def _cmd_diff(args) -> int:
    kernel = _kernel(args.db)
    diff = kernel.get_snapshot_diff(
        args.student_hash,
        before_digest=args.before_digest or "",
        after_digest=args.after_digest or "",
    )
    lines = [
        f"学生: {diff['student_hash']}",
        (
            f"快照: {diff['before_digest'][:16]} → {diff['after_digest'][:16]}"
            f"（{diff['snapshot_changed'] and 'changed' or 'unchanged'}）"
        ),
        (
            f"学分: {diff['credits_before']} → {diff['credits_after']}"
            f"（delta {diff['credit_delta']:+g}）"
        ),
        f"学籍: {diff['status_before'] or '-'} → {diff['status_after'] or '-'}",
        f"专业: {diff['major_before'] or '-'} → {diff['major_after'] or '-'}",
        f"新增课程: {len(diff['added_courses'])}",
        f"移除课程: {len(diff['removed_courses'])}",
        f"变化课程: {len(diff['changed_courses'])}",
        f"diff_hash: {diff['diff_hash']}",
    ]
    for course in diff["added_courses"]:
        lines.append(f"  + {course.get('course_name') or course.get('course_id')}")
    for course in diff["removed_courses"]:
        lines.append(f"  - {course.get('course_name') or course.get('course_id')}")
    for item in diff["changed_courses"]:
        name = (
            item["after"].get("course_name")
            or item["after"].get("course_id")
            or item["course_key"]
        )
        lines.append(f"  ~ {name}: {', '.join(item['changes'])}")
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


def _cmd_refresh(args) -> int:
    kernel = _kernel(args.db)
    result = kernel.refresh_student_snapshot(
        args.student_hash, source=args.source
    )
    lines = [
        f"学生: {result['student_hash']}",
        f"source: {result['source_name']}",
        f"状态: {result['status']}（{'快照未变' if result['status'] == 'unchanged' else '已捕获新快照'}）",
        f"snapshot_digest: {result['snapshot_digest']}",
        f"session_id: {result['session_id']}",
        f"previous_digest: {result['previous_digest'] or '-'}",
        f"captured_at: {result['captured_at'] or '-'}",
        f"seq: {result['seq'] or '-'}",
        f"历史条数: {result['history_count']}",
    ]
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Academic Snapshot History（Commit 38）"
    )
    # 公共参数：--db 在子命令前或后都可用（parent parser 共享；
    # default=SUPPRESS 防止 subparser 默认值覆盖 main parser 已解析的值）
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--db", default=argparse.SUPPRESS,
        help="快照历史库路径（缺省 data/academic_snapshots.sqlite）",
    )
    parser.add_argument(
        "--db", default="", help="快照历史库路径（缺省 data/academic_snapshots.sqlite）"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_history = sub.add_parser(
        "history", parents=[common], help="不可变快照历史（capture order）"
    )
    p_history.add_argument("student_hash")
    p_history.set_defaults(func=_cmd_history)

    p_latest = sub.add_parser("latest", parents=[common], help="最近一次快照")
    p_latest.add_argument("student_hash")
    p_latest.set_defaults(func=_cmd_latest)

    p_diff = sub.add_parser(
        "diff", parents=[common], help="两次快照的数据层差异（只读）"
    )
    p_diff.add_argument("student_hash")
    p_diff.add_argument("before_digest", nargs="?", default="")
    p_diff.add_argument("after_digest", nargs="?", default="")
    p_diff.set_defaults(func=_cmd_diff)

    p_refresh = sub.add_parser(
        "refresh", parents=[common],
        help="显式刷新：Source → 新快照 → 变化才写入历史",
    )
    p_refresh.add_argument("student_hash")
    p_refresh.add_argument("--source", default="", help="数据源名称（缺省默认）")
    p_refresh.set_defaults(func=_cmd_refresh)

    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())

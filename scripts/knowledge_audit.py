"""Knowledge Audit CLI（Commit 18 Step 10）。

用法：
    python scripts/knowledge_audit.py list    [--type T] [--major M] [--version V] [--release-id R] [--limit N] [--db PATH] [--json]
    python scripts/knowledge_audit.py history MAJOR [VERSION] [--type T] [--db PATH] [--json]
    python scripts/knowledge_audit.py stats   [--db PATH] [--json]

list     审计事件列表（可选按 type / major / version / release_id 过滤；
         日志顺序 = 事件发生顺序）
history  指定 major（可选 version）的审计历史（GATE_CHECK /
         COMPILE_GATE / ACCURACY_EVALUATION / RELEASE_PUBLISH /
         ARTIFACT_STATUS / RELEASE_SUPERSEDE / RELEASE_ROLLBACK 事件回放）
stats    审计统计（total_events / by_type / by_success / by_major）

退出码：
    0   成功
    2   参数/运行时错误

本脚本只读 knowledge_audit.sqlite（不可变日志）；不修改任何数据、
不调用教务、不参与毕业判定、不触碰 ADE。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.paths import install

install()

from academic_copilot.knowledge_audit.service import KnowledgeAuditService

_REPO = Path(__file__).resolve().parents[1]
_DEFAULT_AUDIT_DB = _REPO / "academic_copilot" / "data" / "knowledge_audit.sqlite"

_TYPE_HELP = "事件类型（GATE_CHECK / KNOWLEDGE_LOAD / ACCURACY_EVALUATION / RELEASE_PUBLISH / COMPILE_GATE / ARTIFACT_STATUS / RELEASE_SUPERSEDE / RELEASE_ROLLBACK）"


def _service(audit_db: str) -> KnowledgeAuditService:
    from academic_copilot.knowledge_audit.repository import AuditRepository

    return KnowledgeAuditService(AuditRepository(audit_db))


def _parse_type(value: str):
    """--type 字符串 → AuditEventType（非法值抛 SystemExit）。"""
    from academic_copilot.knowledge_audit.model import AuditEventType

    try:
        return AuditEventType(value)
    except ValueError:
        sys.exit(f"❌ 未知事件类型: {value}（可选: {[t.value for t in AuditEventType]}）")


def cmd_list(args: argparse.Namespace) -> int:
    svc = _service(args.db)
    events = svc.get_history(
        major=args.major,
        version=args.version,
        release_id=args.release_id,
        event_type=_parse_type(args.type) if args.type else None,
    )
    if args.limit > 0:
        events = events[-args.limit:]
    if args.json:
        print(
            json.dumps(
                {"events": [e.to_dict() for e in events]},
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    print(f"audit_events: {len(events)} 条（日志顺序）")
    for event in events:
        mark = "✅" if event.success else "❌"
        print(
            f"  {mark} [{event.event_type.value}] "
            f"{event.major}:{event.version} "
            f"release={event.release_id or '(无)'} "
            f"event_id={event.event_id} at={event.created_at[:19]}"
        )
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    svc = _service(args.db)
    events = svc.get_history(
        major=args.major,
        version=args.version,
        event_type=_parse_type(args.type) if args.type else None,
    )
    if args.json:
        print(
            json.dumps(
                {"major": args.major, "events": [e.to_dict() for e in events]},
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    print(f"major: {args.major}  共 {len(events)} 条审计事件（发生顺序）")
    for event in events:
        mark = "✅" if event.success else "❌"
        extra = ""
        if event.event_type.value == "ACCURACY_EVALUATION":
            details = event.details
            extra = (
                f" accuracy={details.get('accuracy')} "
                f"cases={details.get('total_cases')}"
            )
        elif event.event_type.value == "GATE_CHECK":
            extra = (
                f" gate_hash={event.gate_hash[:12]}… "
                f"failed={event.details.get('failed_checks')}"
            )
        print(
            f"  {mark} [{event.event_type.value}] "
            f"release={event.release_id or '(无)'}{extra} "
            f"at={event.created_at[:19]}"
        )
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    svc = _service(args.db)
    stats = svc.stats()
    if args.json:
        print(
            json.dumps(stats, ensure_ascii=False, indent=2, sort_keys=True)
        )
        return 0
    print(f"total_events: {stats['total_events']}")
    print(f"by_type:      {stats['by_type']}")
    print(f"by_success:   {stats['by_success']}")
    print(f"by_major:     {stats['by_major']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Knowledge Audit CLI（Commit 18 Step 10）",
        prog="knowledge_audit",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="审计事件列表（可选过滤）")
    p_list.add_argument("--type", default="", help=_TYPE_HELP)
    p_list.add_argument("--major", default="", help="按专业过滤")
    p_list.add_argument("--version", default="", help="按版本过滤")
    p_list.add_argument("--release-id", default="", help="按发布过滤")
    p_list.add_argument("--limit", type=int, default=0, help="只显示最近 N 条")
    p_list.add_argument("--db", default=str(_DEFAULT_AUDIT_DB), help="审计库")
    p_list.add_argument("--json", action="store_true")

    p_history = sub.add_parser("history", help="指定 major 的审计历史")
    p_history.add_argument("major", help="专业名（如 英语(050201)）")
    p_history.add_argument("version", nargs="?", default="", help="方案版本（如 2023）")
    p_history.add_argument("--type", default="", help=_TYPE_HELP)
    p_history.add_argument("--db", default=str(_DEFAULT_AUDIT_DB), help="审计库")
    p_history.add_argument("--json", action="store_true")

    p_stats = sub.add_parser("stats", help="审计统计")
    p_stats.add_argument("--db", default=str(_DEFAULT_AUDIT_DB), help="审计库")
    p_stats.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    return {
        "list": cmd_list,
        "history": cmd_history,
        "stats": cmd_stats,
    }[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

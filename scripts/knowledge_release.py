"""Knowledge Release CLI（Commit 14 Step 5 / Commit 15 Step 5）。

用法：
    python scripts/knowledge_release.py list     [--major X] [--version V] [--db PATH] [--json]
    python scripts/knowledge_release.py history  MAJOR [--db PATH] [--json]
    python scripts/knowledge_release.py publish  MAJOR VERSION --by RELEASER [--registry-db PATH] [--db PATH] [--json]
    python scripts/knowledge_release.py rollback RELEASE_ID [--db PATH] [--json]

list     查看发布记录（可选按 major/version 过滤；含最新生效发布）
history  查看版本历史（major / version / status / release_time；Commit 15 Step 5）
publish  发布：先校验（PLAN/SEMANTIC/SEED/COVERAGE 必须 APPROVED），校验失败
         退出非 0（**禁止自动发布**，发布人 --by 必填）；同 major 旧 RELEASED
         自动 SUPERSEDED（单一生效版本）
rollback 回滚一条发布（RELEASED → ROLLED_BACK，保留审计轨迹；不触发 supersede）

Commit 18：publish 成功自动记录 RELEASE_PUBLISH 审计事件（--audit-db 指定审计库）。

本脚本只读写发布/注册表/审计 SQLite；不修改任何产物内容、不调用教务、不参与毕业判定。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.paths import install

install()

from academic_copilot.knowledge_registry.release import ReleaseStatus
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.release_service import (
    KnowledgeReleaseService,
)
from academic_copilot.knowledge_registry.repository import (
    KnowledgeRegistryRepository,
)

_REPO = Path(__file__).resolve().parents[1]
_DEFAULT_RELEASE_DB = _REPO / "academic_copilot" / "data" / "knowledge_release.sqlite"
_DEFAULT_REGISTRY_DB = _REPO / "academic_copilot" / "data" / "knowledge_registry.sqlite"
_DEFAULT_AUDIT_DB = _REPO / "academic_copilot" / "data" / "knowledge_audit.sqlite"


def _service(registry_db: str, release_db: str) -> KnowledgeReleaseService:
    return KnowledgeReleaseService(
        registry_repository=KnowledgeRegistryRepository(registry_db),
        release_repository=KnowledgeReleaseRepository(release_db),
    )


def cmd_list(args: argparse.Namespace) -> int:
    svc = _service(args.registry_db, args.db)
    releases = svc.list(major=args.major, version=args.version)
    latest = svc.latest(major=args.major or None, version=args.version or None)
    if args.json:
        print(
            json.dumps(
                {
                    "stats": svc.stats(),
                    "releases": [r.to_dict() for r in releases],
                    "latest": latest.to_dict() if latest else None,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    stats = svc.stats()
    print(f"total_releases: {stats['total_releases']}  by_status: {stats['by_status']}")
    for release in releases:
        mark = "🟢" if release.status.value == "RELEASED" else "🔴"
        print(
            f"  {mark} {release.release_id[:12]}… "
            f"{release.major}:{release.version} "
            f"status={release.status.value} by={release.released_by} "
            f"at={release.released_at[:19]} artifacts={len(release.artifact_ids)}"
        )
    if latest:
        print(f"当前生效（latest）: {latest.release_id[:12]}… {latest.major}:{latest.version}")
    return 0


def cmd_publish(args: argparse.Namespace) -> int:
    # Commit 18：发布成功自动记录 RELEASE_PUBLISH 审计事件（观察者，失败不影响发布）
    from academic_copilot.knowledge_audit.repository import AuditRepository
    from academic_copilot.knowledge_audit.service import KnowledgeAuditService

    svc = KnowledgeReleaseService(
        registry_repository=KnowledgeRegistryRepository(args.registry_db),
        release_repository=KnowledgeReleaseRepository(args.db),
        audit_service=KnowledgeAuditService(AuditRepository(args.audit_db)),
    )
    try:
        release = svc.publish_release(args.major, args.version, args.by)
    except ValueError as e:
        sys.exit(f"❌ {e}")
    if args.json:
        print(
            json.dumps(
                {"release": release.to_dict(), "ok": True},
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    print(
        f"✅ 已发布: {release.release_id[:12]}… "
        f"{release.major}:{release.version} by={release.released_by}"
    )
    print(f"   artifacts={len(release.artifact_ids)}  "
          f"types={sorted(release.artifact_hashes)}")
    print(f"   release_hash={release.release_hash[:16]}…")
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    """版本历史：major / version / status / release_time（Commit 15 Step 5）。"""
    svc = _service(args.registry_db, args.db)
    releases = svc.list(major=args.major, version=args.version)
    latest = svc.latest(major=args.major, version=args.version)
    if args.json:
        print(
            json.dumps(
                {
                    "major": args.major,
                    "releases": [
                        {
                            "major": r.major,
                            "version": r.version,
                            "status": r.status.value,
                            "release_time": r.released_at,
                            "release_id": r.release_id,
                            "released_by": r.released_by,
                        }
                        for r in releases
                    ],
                    "latest": latest.to_dict() if latest else None,
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    print(f"major: {args.major}  共 {len(releases)} 条发布（最新在前）")
    for release in releases:
        mark = (
            "🟢"
            if release.status == ReleaseStatus.RELEASED
            else "🟡"
            if release.status == ReleaseStatus.SUPERSEDED
            else "🔴"
        )
        print(
            f"  {mark} version={release.version}  status={release.status.value}  "
            f"release_time={release.released_at}  by={release.released_by}"
        )
    if latest:
        print(
            f"当前生效（latest）: version={latest.version} "
            f"status={latest.status.value}"
        )
    return 0


def _resolve_release_id(svc: KnowledgeReleaseService, release_id: str) -> str:
    """release_id 前缀解析：支持 list 展示的截断 id（唯一前缀）。

    list 输出 `xxxx…` 截断标识；精确 id 直接返回，否则按前缀唯一匹配，
    零/多条匹配报错退出。
    """
    for release in svc.list():
        if release.release_id == release_id:
            return release.release_id
    matches = [r.release_id for r in svc.list() if r.release_id.startswith(release_id)]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        sys.exit(f"❌ 发布不存在: {release_id}")
    sys.exit(f"❌ 发布标识不唯一: {release_id} 匹配 {len(matches)} 条（请使用完整 id）")


def cmd_rollback(args: argparse.Namespace) -> int:
    svc = _service(args.registry_db, args.db)
    release_id = _resolve_release_id(svc, args.release_id)
    release = svc.rollback_release(release_id)
    if release is None:
        sys.exit(f"❌ 发布不存在: {release_id}")
    if args.json:
        print(
            json.dumps(
                {"release": release.to_dict(), "ok": True},
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    print(f"✅ 已回滚: {release.release_id[:12]}… → {release.status.value}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Knowledge Release CLI（Commit 14 Step 5）")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="查看发布记录（含最新生效发布）")
    p_list.add_argument("--major", default="", help="按专业过滤")
    p_list.add_argument("--version", default="", help="按版本过滤（需 --major）")
    p_list.add_argument("--registry-db", default=str(_DEFAULT_REGISTRY_DB))
    p_list.add_argument("--db", default=str(_DEFAULT_RELEASE_DB), help="发布库")
    p_list.add_argument("--json", action="store_true")

    p_history = sub.add_parser("history", help="版本历史（major/version/status/release_time）")
    p_history.add_argument("major", help="专业名（如 英语(050201)）")
    p_history.add_argument("--version", default="", help="按版本过滤")
    p_history.add_argument("--registry-db", default=str(_DEFAULT_REGISTRY_DB))
    p_history.add_argument("--db", default=str(_DEFAULT_RELEASE_DB), help="发布库")
    p_history.add_argument("--json", action="store_true")

    p_publish = sub.add_parser("publish", help="发布（必需资产必须 APPROVED）")
    p_publish.add_argument("major", help="专业名（如 英语(050201)）")
    p_publish.add_argument("version", help="方案版本（如 2023）")
    p_publish.add_argument("--by", required=True, help="发布人（禁止自动发布，必填）")
    p_publish.add_argument("--registry-db", default=str(_DEFAULT_REGISTRY_DB),
                           help="注册表库（审批状态来源）")
    p_publish.add_argument("--db", default=str(_DEFAULT_RELEASE_DB), help="发布库")
    p_publish.add_argument("--audit-db",
                           default=str(_DEFAULT_AUDIT_DB),
                           help="审计库（Commit 18：发布成功记录 RELEASE_PUBLISH）")
    p_publish.add_argument("--json", action="store_true")

    p_rollback = sub.add_parser("rollback", help="回滚一条发布")
    p_rollback.add_argument("release_id", help="发布标识（list 查看）")
    p_rollback.add_argument("--registry-db", default=str(_DEFAULT_REGISTRY_DB))
    p_rollback.add_argument("--db", default=str(_DEFAULT_RELEASE_DB), help="发布库")
    p_rollback.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    return {
        "list": cmd_list,
        "history": cmd_history,
        "publish": cmd_publish,
        "rollback": cmd_rollback,
    }[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

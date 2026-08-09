"""Knowledge Provenance CLI（Commit 22 Step 7）。

用法：
    python scripts/knowledge_provenance.py get MAJOR VERSION [--release-id R] [--json]
    python scripts/knowledge_provenance.py get 英语(050201) 2023 --json

get    聚合 major:version 的 Knowledge Provenance Graph（只读）：
        {major, version, release_id, release, artifacts, gate, compile,
         load, accuracy, provenance_hash}

        - release_id 缺省 → 该 major:version 的当前生效发布（latest）；
        - provenance_hash = SHA256(release_id, artifact_ids, gate_hash,
          projection_hash, accuracy_summary)，时间无关（确定性）；
        - 发布不存在 → 空图（release=None，各阶段 None/[]，哈希仍确定性）。

退出码：
    0   成功
    2   参数/运行时错误

本脚本**只读** audit / registry / release 三个 sqlite——不写审计事件、
不登记资产、不发布/回滚、不触发任何状态流转、不参与毕业判定、不触碰 ADE。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.paths import install

install()

from academic_copilot.knowledge_audit.provenance import (
    KnowledgeProvenanceService,
)

_REPO = Path(__file__).resolve().parents[1]
_DATA = _REPO / "academic_copilot" / "data"
_DEFAULT_AUDIT_DB = _DATA / "knowledge_audit.sqlite"
_DEFAULT_REGISTRY_DB = _DATA / "knowledge_registry.sqlite"
_DEFAULT_RELEASE_DB = _DATA / "knowledge_release.sqlite"


def _service(audit_db: str, registry_db: str, release_db: str) -> KnowledgeProvenanceService:
    from academic_copilot.knowledge_audit.repository import AuditRepository
    from academic_copilot.knowledge_registry.release_repository import (
        KnowledgeReleaseRepository,
    )
    from academic_copilot.knowledge_registry.repository import (
        KnowledgeRegistryRepository,
    )

    return KnowledgeProvenanceService(
        audit_repository=AuditRepository(audit_db),
        registry_repository=KnowledgeRegistryRepository(registry_db),
        release_repository=KnowledgeReleaseRepository(release_db),
    )


def _stage_mark(event: dict | None, success_key: str = "success") -> str:
    if event is None:
        return "（无记录）"
    mark = "✅" if event.get(success_key) else "❌"
    return f"{mark} {event.get('gate_hash', '')[:12]}…"

def cmd_get(args: argparse.Namespace) -> int:
    svc = _service(args.audit_db, args.registry_db, args.release_db)
    graph = svc.get_provenance(args.major, args.version, args.release_id).to_dict()
    if args.json:
        print(
            json.dumps(graph, ensure_ascii=False, indent=2, sort_keys=True)
        )
        return 0
    release = graph["release"]
    print(f"provenance: {graph['major']}:{graph['version']}  release_id={graph['release_id'] or '（无）'}")
    if release is None:
        print("  release:   （无发布记录）")
    else:
        print(
            f"  release:   status={release['status']} released_by={release['released_by']} "
            f"released_at={release['released_at'][:19]}"
        )
    artifacts = graph["artifacts"]
    types = [a["artifact_type"] for a in artifacts]
    print(f"  artifacts: {len(artifacts)}（{', '.join(types) if types else '无'}）")
    for a in artifacts:
        print(
            f"    - {a['artifact_type']} {a['artifact_id']} "
            f"status={a['status']} hash={a['source_hash'][:12]}…"
        )
    gate, compile_event, load, accuracy = (
        graph["gate"], graph["compile"], graph["load"], graph["accuracy"]
    )
    print(f"  gate:      {_stage_mark(gate)}（最近 GATE_CHECK）")
    print(f"  compile:   {_stage_mark(compile_event)}（最近 COMPILE_GATE）")
    if load is None:
        print("  load:      （无记录）")
    else:
        details = load["details"]
        print(
            f"  load:      ✅ projection_hash={details.get('projection_hash', '')[:16]}… "
            f"artifact_db={details.get('artifact_db', '')}"
        )
    if accuracy is None:
        print("  accuracy:  （无记录）")
    else:
        details = accuracy["details"]
        print(
            f"  accuracy:  accuracy={details.get('accuracy')} "
            f"cases={details.get('total_cases')} "
            f"(match={details.get('match_count')} different={details.get('different_count')})"
        )
    print(f"  provenance_hash: {graph['provenance_hash']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Knowledge Provenance CLI（Commit 22 Step 7）",
        prog="knowledge_provenance",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_get = sub.add_parser("get", help="知识溯源图（只读聚合）")
    p_get.add_argument("major", help="专业名（如 英语(050201)）")
    p_get.add_argument("version", help="方案版本（如 2023）")
    p_get.add_argument("--release-id", default="", help="指定发布标识（缺省 = latest）")
    p_get.add_argument("--audit-db", default=str(_DEFAULT_AUDIT_DB), help="审计库")
    p_get.add_argument("--registry-db", default=str(_DEFAULT_REGISTRY_DB), help="注册表库")
    p_get.add_argument("--release-db", default=str(_DEFAULT_RELEASE_DB), help="发布库")
    p_get.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    return cmd_get(args)


if __name__ == "__main__":
    raise SystemExit(main())

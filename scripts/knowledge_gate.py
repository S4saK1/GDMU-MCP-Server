"""Knowledge Gate CLI（Commit 16 Step 7 / Commit 17 Step 6）。

用法：
    python scripts/knowledge_gate.py check   MAJOR VERSION [--release-id X] [--registry-db PATH] [--release-db PATH] [--json]
    python scripts/knowledge_gate.py enforce MAJOR VERSION [--release-id X] [--registry-db PATH] [--release-db PATH] [--json]

check   知识编译闸门：校验该 major:version 的当前生效发布（或指定 release_id）
        是否可消费（五项检查：release 存在 / RELEASED / 必需资产齐全 /
        资产 APPROVED / 哈希一致）。
enforce 强制知识闸门（Commit 17）：Runtime 强制边界，fail-fast——
        未通过 → Knowledge Gate FAILED + 逐项 [x]/[✓] 清单，退出 1；
        通过 → Knowledge Gate PASSED，退出 0。

退出码（闸门语义）：
    0   闸门通过（全部检查 passed）
    1   闸门未通过（存在未通过的检查）
    2   参数/运行时错误

本脚本只读 registry + release 两层 SQLite；不修改任何数据、不调用教务、
不参与毕业判定、不触碰 ADE。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.paths import install

install()

from academic_copilot.knowledge_gate.checker import KnowledgeGateChecker
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.repository import (
    KnowledgeRegistryRepository,
)

_REPO = Path(__file__).resolve().parents[1]
_DEFAULT_RELEASE_DB = _REPO / "academic_copilot" / "data" / "knowledge_release.sqlite"
_DEFAULT_REGISTRY_DB = _REPO / "academic_copilot" / "data" / "knowledge_registry.sqlite"


def _checker(registry_db: str, release_db: str) -> KnowledgeGateChecker:
    return KnowledgeGateChecker(
        registry_repository=KnowledgeRegistryRepository(registry_db),
        release_repository=KnowledgeReleaseRepository(release_db),
    )


def cmd_check(args: argparse.Namespace) -> int:
    result = _checker(args.registry_db, args.release_db).validate_knowledge_release(
        args.major, args.version, release_id=args.release_id
    )
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    else:
        mark = "✅ 通过" if result.ok else "❌ 未通过"
        print(f"[knowledge-gate] {args.major}:{args.version} {mark}")
        print(
            f"  release={result.release_id or '(无)'}  "
            f"status={result.release_status or '(无)'}"
        )
        for check in result.checks:
            item_mark = "✅" if check["passed"] else "❌"
            print(f"  {item_mark} {check['name']}: {check['detail']}")
        print(f"  gate_hash={result.gate_hash}")
    return 0 if result.ok else 1


def cmd_enforce(args: argparse.Namespace) -> int:
    """强制闸门（Commit 17 Step 6）：fail-fast，未通过 → exit 1。"""
    from academic_copilot.knowledge_gate.enforcer import KnowledgeGateEnforcer
    from academic_copilot.knowledge_gate.exceptions import KnowledgeGateError

    enforcer = KnowledgeGateEnforcer(
        registry_repository=KnowledgeRegistryRepository(args.registry_db),
        release_repository=KnowledgeReleaseRepository(args.release_db),
    )
    try:
        result = enforcer.enforce(
            args.major, args.version, release_id=args.release_id
        )
    except KnowledgeGateError as exc:
        failed_result = exc.result
        print("Knowledge Gate FAILED")
        if failed_result is not None:
            for check in failed_result.checks:
                mark = "x" if not check["passed"] else "✓"
                print(f"[{mark}] {check['name']}")
            if args.json:
                print(
                    json.dumps(
                        failed_result.to_dict(), ensure_ascii=False, indent=2, sort_keys=True
                    )
                )
        else:
            print(str(exc))
        return 1

    print("Knowledge Gate PASSED")
    for check in result.checks:
        print(f"[✓] {check['name']}")
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Knowledge Gate CLI（Commit 16 Step 7 / Commit 17 Step 6）",
        prog="knowledge_gate",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("check", "知识编译闸门（五项检查，只读）"),
        ("enforce", "强制知识闸门（fail-fast，未通过 exit 1）"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("major", help="专业名（如 英语(050201)）")
        p.add_argument("version", help="方案版本（如 2023）")
        p.add_argument("--release-id", default="", help="指定发布（缺省用 latest RELEASED）")
        p.add_argument("--registry-db", default=str(_DEFAULT_REGISTRY_DB), help="注册表库")
        p.add_argument("--release-db", default=str(_DEFAULT_RELEASE_DB), help="发布库")
        p.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    return {
        "check": cmd_check,
        "enforce": cmd_enforce,
    }[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

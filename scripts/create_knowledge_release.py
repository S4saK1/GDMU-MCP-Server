"""Academic Knowledge Dataset Release CLI（Commit 23 Step 6）。

用法：
    python scripts/create_knowledge_release.py --major 050201 --version 2025 \
        --by 教务管理员 [--root DIR] [--registry-db PATH] [--release-db PATH] \
        [--audit-db PATH] [--plans-dir DIR] [--db PATH] [--json]

流程（全部**复用**既有组件，零重复逻辑）：

    dataset → registry → artifact validation → release creation → gate check → compile
      │           │              │                     │                │           │
   DatasetLoader  register_package  release_service.     release_service.  KnowledgeGate  compile_knowledge
   DatasetValidator (幂等, DRAFT)     validate_release     publish_release   Enforcer      （Compile Gate
                                                                           （fail-fast）  → build_projection）

- **不自动审批**：必需资产（PLAN/SEMANTIC/SEED/COVERAGE）必须已 APPROVED
  才能发布；未审批 → 打印待审批 artifact_id + 指引后退出 1（审批是人工步骤，
  由 registry service update_status 完成，本脚本绝不代审）；
- **不自动发布**：--by（发布人）必填；
- 审计：GATE_CHECK / COMPILE_GATE / RELEASE_PUBLISH 由既有 observer 落账；
- 只组合既有治理层；不修改 registry / release / gate / compile 任何逻辑。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.paths import install

install()

from academic_copilot.knowledge_audit.repository import AuditRepository
from academic_copilot.knowledge_audit.service import (
    KnowledgeAuditService,
)
from academic_copilot.knowledge_dataset import (
    DatasetLoader,
    DatasetValidator,
    build_artifact_payloads,
    register_missing_package,
)
from academic_copilot.knowledge_gate.enforcer import KnowledgeGateEnforcer
from academic_copilot.knowledge_pipeline.compile import compile_knowledge
from academic_copilot.knowledge_pipeline.generator import write_plan
from academic_copilot.knowledge_registry.model import ArtifactType
from academic_copilot.knowledge_registry.release_repository import (
    KnowledgeReleaseRepository,
)
from academic_copilot.knowledge_registry.release_service import (
    KnowledgeReleaseService,
)
from academic_copilot.knowledge_registry.repository import (
    KnowledgeRegistryRepository,
)
from academic_copilot.knowledge_registry.service import (
    KnowledgeRegistryService,
)

_REPO = Path(__file__).resolve().parents[1]
_DEFAULT_REGISTRY_DB = _REPO / "academic_copilot" / "data" / "knowledge_registry.sqlite"
_DEFAULT_RELEASE_DB = _REPO / "academic_copilot" / "data" / "knowledge_release.sqlite"
_DEFAULT_AUDIT_DB = _REPO / "academic_copilot" / "data" / "knowledge_audit.sqlite"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Academic Knowledge Dataset Release（Commit 23 Step 6）"
    )
    parser.add_argument("--major", required=True, help="专业代码（如 050201）")
    parser.add_argument("--version", required=True, help="培养方案版本（如 2025）")
    parser.add_argument("--by", required=True, help="发布人（禁止自动发布，必填）")
    parser.add_argument("--root", default=None, help="数据集根目录（缺省 data/knowledge）")
    parser.add_argument("--registry-db", default=str(_DEFAULT_REGISTRY_DB))
    parser.add_argument("--release-db", default=str(_DEFAULT_RELEASE_DB))
    parser.add_argument("--audit-db", default=str(_DEFAULT_AUDIT_DB))
    parser.add_argument("--plans-dir", default=None,
                        help="compile 输入 plan 目录（缺省 <数据集目录>/compiled/plans）")
    parser.add_argument("--db", default=None,
                        help="ADE 知识库输出 sqlite（缺省 <数据集目录>/compiled/ade.sqlite）")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    loader = DatasetLoader(args.root)
    try:
        package = loader.load_major(args.major, args.version)
    except ValueError as exc:
        sys.exit(f"❌ {exc}")

    # 1) 数据集校验（失败即退出）
    report = DatasetValidator().validate(package)
    if not report.ok:
        if args.json:
            print(json.dumps({"ok": False, "report": report.to_dict()},
                             ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print(f"❌ 数据集校验失败: {args.major}@{args.version}")
            for error in report.errors:
                print(f"   ✗ {error}")
        return 1
    if not args.json:
        print(f"✅ 数据集校验通过: {package.major}@{package.version}")

    registry_repo = KnowledgeRegistryRepository(args.registry_db)
    release_repo = KnowledgeReleaseRepository(args.release_db)
    audit_service = KnowledgeAuditService(AuditRepository(args.audit_db))
    registry_service = KnowledgeRegistryService(registry_repo, audit_service=audit_service)
    release_service = KnowledgeReleaseService(
        registry_repository=registry_repo,
        release_repository=release_repo,
        audit_service=audit_service,
    )

    # 2) registry：登记（幂等，DRAFT；审批人工完成，本脚本不代审）
    plans_dir = Path(args.plans_dir) if args.plans_dir else (
        Path(package.root) / "compiled" / "plans" if package.root else Path("compiled/plans")
    )
    plans_dir.mkdir(parents=True, exist_ok=True)
    plan_path = plans_dir / f"{package.major_code}_plan.json"
    payloads = build_artifact_payloads(package)
    write_plan(payloads[ArtifactType.PLAN], plan_path)
    path_map = {
        ArtifactType.PLAN: str(plan_path),
        ArtifactType.SEMANTIC: str(plan_path),
        ArtifactType.SEED: "",
        ArtifactType.COVERAGE: "",
    }
    register_missing_package(registry_service, registry_repo, package, path_map=path_map)
    if not args.json:
        print("✅ 已核对/登记 artifact（缺失补登 DRAFT；已登记保留原状态含 APPROVED）")

    # 3) artifact validation（发布校验：必需资产必须 APPROVED）
    validation = release_service.validate_release(package.major, package.version)
    if not validation["valid"]:
        pending_ids = sorted(
            a.artifact_id
            for a in registry_repo.list_by_major(package.major, package.version)
            if a.status.value != "APPROVED"
        )
        if args.json:
            print(json.dumps(
                {"ok": False, "reason": "artifacts_not_approved",
                 "missing": validation["missing"],
                 "not_approved": validation["not_approved"],
                 "pending_artifact_ids": pending_ids},
                ensure_ascii=False, indent=2, sort_keys=True))
        else:
            print("❌ 发布被拒绝：必需资产未全部 APPROVED（人工审批后重试）")
            if validation["missing"]:
                print(f"   缺失: {validation['missing']}")
            if validation["not_approved"]:
                print(f"   未审批: {validation['not_approved']}")
            print("   待审批 artifact_id（registry service update_status 置 APPROVED）:")
            for aid in pending_ids:
                print(f"     {aid}")
            print("   指引: 审批完成后重新运行本命令（登记幂等，不会重复）")
        return 1

    # 4) release creation（发布人必填；同 major 旧 RELEASED 自动 SUPERSEDED）
    try:
        release = release_service.publish_release(package.major, package.version, args.by)
    except ValueError as exc:
        sys.exit(f"❌ {exc}")
    if not args.json:
        print(
            f"✅ 已发布: {release.release_id}  "
            f"{release.major}:{release.version} by={release.released_by}"
        )

    # 5) gate check（Knowledge Gate：五项检查，fail-fast）
    enforcer = KnowledgeGateEnforcer(
        registry_repository=registry_repo,
        release_repository=release_repo,
        audit_service=audit_service,
    )
    gate = enforcer.enforce(package.major, package.version)
    if not gate.ok:
        sys.exit("❌ Knowledge Gate 未通过（发布后竟未就绪，异常态）")
    if not args.json:
        print(
            f"✅ Knowledge Gate PASSED（release={gate.release_id}, "
            f"gate_hash={gate.gate_hash[:16]}…）"
        )

    # 6) compile（Compile Gate → build_projection → ade.sqlite）
    db_path = args.db or (
        str(Path(package.root) / "compiled" / "ade.sqlite") if package.root
        else str(Path("compiled/ade.sqlite"))
    )
    compiled = compile_knowledge(
        plans_dir=str(plans_dir),
        db_path=db_path,
        major=package.major,
        version=package.version,
        registry_repository=registry_repo,
        release_repository=release_repo,
        audit_repository=AuditRepository(args.audit_db),
    )

    if args.json:
        print(json.dumps(
            {"ok": True,
             "major": package.major,
             "version": package.version,
             "release": release.to_dict(),
             "gate": gate.to_dict(),
             "compiled": compiled["compiled"],
             "db_path": db_path,
             "plans_dir": str(plans_dir)},
            ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    print(
        f"✅ Compile 完成: {db_path} "
        f"（programs={compiled['compiled'].get('programs')}, "
        f"hash={compiled['compiled'].get('hash', '')[:16]}…）"
    )
    print()
    print("Release successful")
    print(f"  release_id: {release.release_id}")
    print(f"  release_hash: {release.release_hash}")
    print(f"  gate_hash: {gate.gate_hash}")
    print(f"  artifacts: {sorted(release.artifact_hashes)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

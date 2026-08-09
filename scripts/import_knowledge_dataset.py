"""Academic Knowledge Dataset Import CLI（Commit 23 Step 5）。

用法：
    python scripts/import_knowledge_dataset.py --major 050201 --version 2025 \
        [--root DIR] [--registry-db PATH] [--out-dir DIR] [--json]

流程：数据集 → 校验（DatasetValidator）→ 构造 PLAN/SEMANTIC/SEED/COVERAGE
载荷 → 登记进 Knowledge Registry（DRAFT，幂等）→ 写 plan/seed 产物 → manifest。

- **不自动审批、不自动发布**：登记后状态为 DRAFT，发布需先人工审批
  （release 流程见 scripts/create_knowledge_release.py）；
- **确定性**：artifact_id / source_hash 不含时间戳，重复导入同结果；
- 只登记与审计；不修改 registry 逻辑、不调用教务、不参与毕业判定。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.paths import install

install()

from academic_copilot.knowledge_dataset import (
    DatasetLoader,
    DatasetValidator,
    build_artifact_payloads,
    register_package,
)
from academic_copilot.knowledge_pipeline.generator import write_plan
from academic_copilot.knowledge_registry.model import ArtifactType
from academic_copilot.knowledge_registry.repository import (
    KnowledgeRegistryRepository,
)
from academic_copilot.knowledge_registry.service import (
    KnowledgeRegistryService,
)

_REPO = Path(__file__).resolve().parents[1]
_DEFAULT_REGISTRY_DB = _REPO / "academic_copilot" / "data" / "knowledge_registry.sqlite"


def _json_dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Academic Knowledge Dataset Import（Commit 23 Step 5）"
    )
    parser.add_argument("--major", required=True, help="专业代码（如 050201）")
    parser.add_argument("--version", required=True, help="培养方案版本（如 2025）")
    parser.add_argument("--root", default=None, help="数据集根目录（缺省 data/knowledge）")
    parser.add_argument("--registry-db", default=str(_DEFAULT_REGISTRY_DB),
                        help="注册表 SQLite（缺省 data/knowledge_registry.sqlite）")
    parser.add_argument("--out-dir", default=None,
                        help="plan/seed 产物输出目录（缺省 <数据集目录>/compiled）")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    loader = DatasetLoader(args.root)
    try:
        package = loader.load_major(args.major, args.version)
    except ValueError as exc:
        sys.exit(f"❌ {exc}")

    # 1) 校验（失败即退出，不登记）
    report = DatasetValidator().validate(package)
    if not report.ok:
        if args.json:
            print(_json_dump({"ok": False, "report": report.to_dict()}))
        else:
            print(f"❌ 数据集校验失败: {args.major}@{args.version}")
            for error in report.errors:
                print(f"   ✗ {error}")
        return 1
    if not args.json:
        print(f"✅ 数据集校验通过: {package.major}@{package.version}")

    # 2) 构造载荷 + 登记（幂等，DRAFT）
    registry = KnowledgeRegistryService(KnowledgeRegistryRepository(args.registry_db))
    out_dir = Path(args.out_dir) if args.out_dir else (
        Path(package.root) / "compiled" if package.root else Path("compiled")
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    plan_path = out_dir / f"{package.major_code}_plan.json"
    seed_path = out_dir / f"{package.major_code}_seed.json"
    payloads = build_artifact_payloads(package)
    write_plan(payloads[ArtifactType.PLAN], plan_path)
    seed_path.write_text(
        json.dumps(payloads[ArtifactType.SEED], ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    path_map = {
        ArtifactType.PLAN: str(plan_path),
        ArtifactType.SEMANTIC: str(plan_path),
        ArtifactType.SEED: str(seed_path),
        ArtifactType.COVERAGE: "",
    }
    artifacts = register_package(registry, package, path_map=path_map)
    manifest = registry.create_manifest(
        major=package.major,
        version=package.version,
        pipeline_version="1.0.0",
    )

    if args.json:
        print(
            _json_dump(
                {
                    "ok": True,
                    "major": package.major,
                    "major_code": package.major_code,
                    "version": package.version,
                    "artifacts": {
                        t.value: a for t, a in artifacts.items()
                    },
                    "artifact_hashes": {
                        t.value: _hash(payloads[t]) for t in payloads
                    },
                    "manifest_hash": manifest["manifest_hash"],
                    "out_dir": str(out_dir),
                }
            )
        )
        return 0

    # 3) 报告（格式对齐 Commit 23 规格）
    print()
    print("Import successful")
    print()
    print(f"Major:   {package.major_code} {package.name}（{package.major}）")
    print(f"Version: {package.version}")
    print()
    print("Artifacts:")
    for atype in (ArtifactType.PLAN, ArtifactType.SEMANTIC, ArtifactType.SEED, ArtifactType.COVERAGE):
        print(f"  {atype.value:<10} {artifacts[atype]['artifact_id']}")
    print()
    print(f"Hash: {manifest['manifest_hash']}")
    print(f"  plan_hash:   {artifacts[ArtifactType.PLAN]['source_hash']}")
    print(f"  semantic:    {artifacts[ArtifactType.SEMANTIC]['source_hash'][:16]}…")
    print(f"  seed:        {artifacts[ArtifactType.SEED]['source_hash'][:16]}…")
    print(f"  coverage:    {artifacts[ArtifactType.COVERAGE]['source_hash'][:16]}…")
    print("  状态: DRAFT（发布前需人工审批）")
    print(f"  产物: {plan_path} / {seed_path}")
    return 0


def _hash(payload: dict) -> str:
    from academic_copilot.knowledge_registry.model import compute_source_hash

    return compute_source_hash(payload)


if __name__ == "__main__":
    raise SystemExit(main())

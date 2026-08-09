"""Multi-Major Knowledge Pipeline CLI（Commit 12 Step 3 / 12.1 适配 / 13 Step 3+5）。

用法：
    python scripts/knowledge_pipeline.py build   SOURCE [--out-dir DIR] [--transcript PATH] [--seed-out PATH] [--use-approved-seed PATH] [--json]
    python scripts/knowledge_pipeline.py audit   SOURCE [--transcript PATH] [--seed PATH] [--json]
    python scripts/knowledge_pipeline.py preview SOURCE [--transcript PATH] [--json]

build   输入培养方案 → 输出 ADE plan JSON + ontology seed + coverage 报告（写文件）
        + 产物登记进 knowledge registry + knowledge_manifest.json（Commit 13）；
        --use-approved-seed PATH：合并人工批准的 approved_seed.json
        （generated_seed + approved_seed = final_seed，人工批准优先）。
audit   只生成 coverage 审计（读已有 plan/seed，不重建）
preview 只显示产物内容，不写任何文件

本脚本只生成/读取数据文件；**不调用教务、不运行 ADE 判定、不修改任何判定**。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# 归一化与 ADE 决策层同口径（全角/半角/罗马数字）：覆盖审计必须对齐真实匹配
from academic_copilot.paths import install  # noqa: E402

install()

from academic_copilot.curriculum.model import CurriculumModel, ModuleType  # noqa: E402
from academic_copilot.knowledge_pipeline.coverage import (  # noqa: E402
    build_coverage_report,
)
from academic_copilot.knowledge_pipeline.generator import (  # noqa: E402
    generate_ade_plan,
)
from academic_copilot.knowledge_pipeline.parser import (  # noqa: E402
    parse_training_program,
)
from academic_copilot.knowledge_pipeline.seed_generator import generate_seed  # noqa: E402


def _load_transcript_items(path: str | None) -> list[dict] | None:
    """离线成绩单 JSON → items（兼容 cj 导出 {"data":{"items":[...]}} 等结构）。"""
    if not path:
        return None
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        payload = data.get("data") if isinstance(data.get("data"), dict) else data
        for key in ("items", "transcript"):
            value = payload.get(key)
            if isinstance(value, dict) and "courses" in value:
                return list(value["courses"])
            if isinstance(value, list):
                return list(value)
    return list(data) if isinstance(data, list) else None


def _fmt_rate(rate: float | None) -> str:
    return "N/A" if rate is None else f"{rate:.2%}"


def _course_names(curriculum: CurriculumModel) -> list[str]:
    """全部课程名（模块序去重）。"""
    seen: dict[str, None] = {}
    for module in curriculum.modules:
        for name in module.courses:
            seen.setdefault(name, None)
    return list(seen)


def _load_approved_seed(path: str | Path) -> dict:
    """approved_seed.json（knowledge_review.py 产出）→ dict；不存在返回空骨架。"""
    p = Path(path)
    if not p.exists():
        return {"approved": [], "rejected": []}
    return json.loads(p.read_text(encoding="utf-8"))


def merge_seed_with_approved(
    generated: dict, approved_seed: dict
) -> dict:
    """generated_seed + approved_seed = final_seed（Commit 13 Step 5）。

    合并规则（确定性，approved 优先）：
    - final aliases = 人工批准的 approved 列表（覆盖同 alias 的生成别名）；
    - 未批准的生成 aliases（低风险归一化等价）保留；
    - rejected 不进入 final_seed（人工明确拒绝的候选不消费）。
    """
    approved_items = [
        {k: v for k, v in a.items() if k != "reviewed_at"}
        for a in approved_seed.get("approved", [])
        if a.get("alias") and a.get("canonical_course")
    ]
    rejected_aliases = {
        str(a.get("alias", "")) for a in approved_seed.get("rejected", [])
    }
    approved_by_alias = {str(a["alias"]): a for a in approved_items}

    merged: list[dict] = []
    seen: set[str] = set()
    # approved 优先（确定性排序：alias）
    for alias in sorted(approved_by_alias):
        merged.append(approved_by_alias[alias])
        seen.add(alias)
    # 生成 aliases 补漏（跳过已批准/已拒绝）
    for alias in sorted(a.get("alias", "") for a in generated.get("aliases", [])):
        if alias in seen or alias in rejected_aliases:
            continue
        match = next(a for a in generated["aliases"] if a.get("alias") == alias)
        merged.append(
            {
                "alias": alias,
                "canonical_course": match.get("canonical_course", ""),
                "confidence": match.get("confidence"),
                "source": match.get("source"),
                "reason": match.get("reason", ""),
            }
        )
        seen.add(alias)

    return {
        "schema_version": "1.0",
        "major": approved_seed.get("major") or generated.get("major", ""),
        "grade": approved_seed.get("grade") or generated.get("grade", ""),
        "description": (
            "final_seed: generated_seed + approved_seed "
            "(human-approved aliases win; Commit 13 Step 5)"
        ),
        "aliases": merged,
        "candidates": list(generated.get("candidates", [])),
    }


def _print_curriculum(curriculum: CurriculumModel) -> None:
    print(
        f"major: {curriculum.major}  grade: {curriculum.grade}  "
        f"total_credits: {curriculum.total_credits}"
    )
    print(f"模块数: {len(curriculum.modules)}  课程数: {len(_course_names(curriculum))}")
    for module in curriculum.modules:
        print(
            f"  [{module.module_type.value:<10}] {module.name} "
            f"(credits={module.required_credits}, courses={len(module.courses)})"
        )
        if module.module_type == ModuleType.UNKNOWN:
            print(f"    ⚠ UNKNOWN 模块，请人工确认 type")


def cmd_build(args: argparse.Namespace) -> int:
    curriculum = parse_training_program(args.source)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    major_slug = curriculum.major.split("(")[0] if "(" in curriculum.major else curriculum.major
    plan_path = out_dir / f"{major_slug}_{curriculum.grade}_v1.json"
    seed_path = (
        Path(args.seed_out)
        if args.seed_out
        else out_dir / f"{major_slug}_{curriculum.grade}_seed.json"
    )

    plan, artifacts = generate_ade_plan(
        curriculum, output_path=plan_path, source_file=str(Path(args.source).resolve())
    )
    transcript_items = _load_transcript_items(args.transcript)
    seed = generate_seed(curriculum, transcript_items=transcript_items)
    if seed.aliases or seed.candidates:
        seed_path.parent.mkdir(parents=True, exist_ok=True)
        # 写盘 seed 同时携带 candidates（Commit 13 Step 4：review 输入）。
        # generate_seed 的写盘 API 保持 12.2 契约不变（仅 aliases）。
        seed_on_disk = {
            "schema_version": "1.0",
            "major": curriculum.major,
            "grade": curriculum.grade,
            "description": "auto-generated by knowledge_pipeline (review required)",
            "aliases": [a.to_dict() for a in seed.aliases],
            "candidates": [c.to_dict() for c in seed.candidates],
        }
        seed_path.write_text(
            json.dumps(seed_on_disk, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    coverage = build_coverage_report(curriculum, transcript_items=transcript_items)

    # Commit 13 Step 5：--use-approved-seed → generated_seed + approved_seed = final_seed
    if args.use_approved_seed:
        approved = _load_approved_seed(args.use_approved_seed)
        final_seed = merge_seed_with_approved(seed.to_dict(), approved)
        final_seed_path = seed_path.with_name(
            seed_path.stem.replace("_seed", "_final_seed") + ".json"
        )
        final_seed_path.parent.mkdir(parents=True, exist_ok=True)
        final_seed_path.write_text(
            json.dumps(final_seed, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(
            f"✅ final_seed: {final_seed_path}（aliases={len(final_seed['aliases'])}，"
            f"含人工批准 {len(approved.get('approved', []))} 条）"
        )

    # Commit 13 Step 3：产物登记 + knowledge_manifest.json
    from academic_copilot.knowledge_registry.model import ArtifactType  # noqa: E402
    from academic_copilot.knowledge_registry.service import (  # noqa: E402
        KnowledgeRegistryService,
    )

    manifest_path = out_dir / f"{major_slug}_{curriculum.grade}_manifest.json"
    registry = KnowledgeRegistryService()
    registry.register_artifact(
        major=curriculum.major,
        version=curriculum.grade,
        artifact_type=ArtifactType.PLAN,
        payload=plan,
        path=str(plan_path),
    )
    registry.register_artifact(
        major=curriculum.major,
        version=curriculum.grade,
        artifact_type=ArtifactType.SEMANTIC,
        payload=plan["metadata"],
        path=str(plan_path),
    )
    if seed.aliases:
        registry.register_artifact(
            major=curriculum.major,
            version=curriculum.grade,
            artifact_type=ArtifactType.SEED,
            payload=seed.to_dict(),
            path=str(seed_path),
        )
    registry.register_artifact(
        major=curriculum.major,
        version=curriculum.grade,
        artifact_type=ArtifactType.COVERAGE,
        payload=coverage.to_dict(),
        path="",
    )
    manifest = registry.create_manifest(
        major=curriculum.major,
        version=curriculum.grade,
        pipeline_version="1.0.0",
        output_path=manifest_path,
    )

    if args.json:
        print(
            json.dumps(
                {
                    "parsed": curriculum.to_dict(),
                    "plan": plan,
                    "artifact_hash": artifacts.artifact_hash,
                    "seed": seed.to_dict(),
                    "coverage": coverage.to_dict(),
                    "manifest": manifest,
                    "warnings": list(artifacts.warnings),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0

    print(
        f"✅ ADE plan: {plan_path}（{len(plan['module_groups'])} 模块组，"
        f"{len(_course_names(curriculum))} 课程）"
    )
    print(
        f"   metadata.semantic_version={plan['metadata']['semantic_version']}，"
        f"modules={len(plan['metadata']['modules'])}"
    )
    if seed.aliases:
        print(
            f"✅ seed: {seed_path}（aliases={len(seed.aliases)}，"
            f"candidates={len(seed.candidates)}）"
        )
    else:
        print(f"⚠ seed 未写入（aliases=0；{len(seed.candidates)} 个候选需人工确认后并入）")
    print(
        f"✅ coverage: {_fmt_rate(coverage.coverage_rate)}"
        f"（{coverage.matched_courses}/{coverage.transcript_courses}）"
    )
    print(
        f"✅ manifest: {manifest_path}（artifacts={len(manifest['artifacts'])}，"
        f"hash={manifest['manifest_hash'][:16]}…）"
    )
    print(f"artifact_hash: {artifacts.artifact_hash[:16]}…")
    for warning in artifacts.warnings:
        print(f"  ⚠ {warning}")
    for candidate in seed.candidates:
        print(
            f"  ⚠ 候选(待确认): {candidate.alias} → {candidate.canonical_course} "
            f"(conf={candidate.confidence})"
        )
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    curriculum = parse_training_program(args.source)
    seed_aliases = None
    if args.seed:
        seed_data = json.loads(Path(args.seed).read_text(encoding="utf-8"))
        seed_aliases = seed_data.get("aliases", [])
    coverage = build_coverage_report(
        curriculum,
        transcript_items=_load_transcript_items(args.transcript),
        seed_aliases=seed_aliases,
    )
    if args.json:
        print(
            json.dumps(coverage.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)
        )
        return 0
    print(f"major: {coverage.major}  grade: {coverage.grade}")
    print(f"方案课程: {coverage.program_courses}")
    print(f"成绩单课程: {coverage.transcript_courses}")
    print(f"已匹配: {coverage.matched_courses}")
    print(f"覆盖率: {_fmt_rate(coverage.coverage_rate)}")
    for item in coverage.unmatched_courses:
        print(f"  ✗ {item['name']}（{item['reason']}）")
    return 0


def cmd_preview(args: argparse.Namespace) -> int:
    curriculum = parse_training_program(args.source)
    plan, artifacts = generate_ade_plan(curriculum, source_file=str(Path(args.source).resolve()))
    seed = generate_seed(curriculum, transcript_items=_load_transcript_items(args.transcript))
    if args.json:
        print(
            json.dumps(
                {
                    "parsed": curriculum.to_dict(),
                    "plan": plan,
                    "artifact_hash": artifacts.artifact_hash,
                    "seed": seed.to_dict(),
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    _print_curriculum(curriculum)
    print(f"artifact_hash: {artifacts.artifact_hash[:16]}…（未写盘，preview）")
    print(f"seed aliases: {len(seed.aliases)}  candidates: {len(seed.candidates)}")
    for candidate in seed.candidates:
        print(
            f"  ⚠ 候选(待确认): {candidate.alias} → {candidate.canonical_course} "
            f"(conf={candidate.confidence})"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Multi-Major Knowledge Pipeline CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    for name, help_text in (
        ("build", "输入培养方案 → ADE plan + seed + coverage（写文件）"),
        ("audit", "只生成 coverage 审计"),
        ("preview", "只显示产物，不写文件"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("source", help="培养方案 JSON 路径")
        p.add_argument("--out-dir", default=".", help="build 产物目录（缺省当前目录）")
        p.add_argument("--transcript", default=None, help="离线成绩单 JSON")
        p.add_argument("--seed", default=None, help="已有 seed JSON（audit 用）")
        p.add_argument("--seed-out", default=None, help="seed 输出路径（build 用）")
        p.add_argument("--use-approved-seed", default=None,
                       help="approved_seed.json 路径（build 用；合并生成 final_seed）")
        p.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    return {
        "build": cmd_build,
        "audit": cmd_audit,
        "preview": cmd_preview,
    }[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

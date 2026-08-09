"""知识建议 CLI（Commit 9 Step 4）。

用法：
    python scripts/knowledge_gap.py --major 英语 --grade 2023            # 真实会话
    python scripts/knowledge_gap.py --major 英语 --transcript PATH [--grxx PATH]  # 离线 fixture

输出：Knowledge Gap Report —— coverage / missing（课程/学分/类别/建议/置信度）。
只做「发现 + 建议」，绝不自动修改培养方案（gap 状态为 CANDIDATE，等待人工确认）。
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

for _host in ("jw.gdmu.edu.cn", "authserver.gdmu.edu.cn", "gdmu.edu.cn"):
    _np = os.environ.get("NO_PROXY", "")
    if _host not in _np:
        os.environ["NO_PROXY"] = (_np + "," + _host).strip(",")

from academic_copilot.bridge import (  # noqa: E402
    CjDataSource,
    GrxxDataSource,
    build_student_profile,
    fetch_transcript,
)
from academic_copilot.curriculum.attribution import (  # noqa: E402
    build_attribution_report,
)
from academic_copilot.curriculum.gap_analyzer import build_gap_report  # noqa: E402

_REPO = Path(__file__).resolve().parents[1]
_FIXTURES = _REPO / "academic_copilot" / "tests" / "fixtures" / "real"
_ADE_PLANS = _REPO / "academic-copilot-framework" / "packages" / "ade" / "data" / "plans"


def _find_ade_plan(major: str) -> Path | None:
    """data/plans/*/ 下按 major.name 匹配 plan JSON（支持带专业代码变体）。"""
    for plan_file in sorted(_ADE_PLANS.glob("*/*.json")):
        try:
            plan = json.loads(plan_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        plan_major = str(plan.get("major", {}).get("name", "")).strip()
        if plan_major == major or plan_major.startswith(major + "("):
            return plan_file
    return None


def _load_transcript(args) -> tuple[list[dict], dict]:
    """真实会话或离线文件加载成绩与学籍。"""
    if args.transcript:
        items = json.loads(Path(args.transcript).read_text(encoding="utf-8"))["data"]["items"]
        grxx_path = Path(args.grxx) if args.grxx else _FIXTURES / "grxx_real.json"
        grxx = json.loads(grxx_path.read_text(encoding="utf-8"))
        return items, grxx
    from server import Config, SessionProxy
    from gdmu_agent.config import Config as AgentConfig
    from gdmu_agent.tools.cj_tool import CjTool
    from gdmu_agent.tools.grxx_tool import GrxxTool

    session = SessionProxy(Config()).get()
    agent_cfg = AgentConfig(cookie_path="jw_session.json")
    grxx = GrxxDataSource(tool=GrxxTool(config=agent_cfg)).fetch(session)
    items = fetch_transcript(
        session, grxx["nj"], source=CjDataSource(tool=CjTool(config=agent_cfg))
    )
    return items, grxx


def _load_aliases(major: str) -> dict:
    """按 seed 内容匹配 major（文件名可能是英文目录名，如 english_seed.json）。"""
    seed_dir = (
        _REPO / "academic-copilot-framework" / "packages" / "ade"
        / "knowledge" / "ontology" / "data"
    )
    seed_path = None
    for candidate in sorted(seed_dir.glob("*_seed.json")):
        try:
            data = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        seed_major = str(data.get("major", "")).strip()
        if seed_major == major or seed_major.startswith(major + "("):
            seed_path = candidate
            break
    if seed_path is None:
        return {}
    seed_data = json.loads(seed_path.read_text(encoding="utf-8"))
    return {
        str(a.get("alias", "")): str(a.get("canonical_course", ""))
        for a in seed_data.get("aliases", [])
        if a.get("alias") and a.get("canonical_course")
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="培养方案知识缺口分析")
    parser.add_argument("--major", default="英语")
    parser.add_argument("--grade", default="2023")
    parser.add_argument("--transcript", default=None, help="离线 cj JSON（data.items）")
    parser.add_argument("--grxx", default=None, help="离线 grxx JSON")
    parser.add_argument("--seed", default=None, help="本体 seed（提供 L3 别名）")
    args = parser.parse_args(argv)

    from academic_copilot.curriculum.model import CurriculumModel

    plan_path = _find_ade_plan(args.major)
    if plan_path is None:
        print(f"ERROR: 未找到 {args.major} 的 ADE plan（data/plans/ 下按 major.name 匹配）")
        return 1
    plan_json = json.loads(plan_path.read_text(encoding="utf-8"))
    semantic_modules = plan_json.get("metadata", {}).get("modules", []) or []
    if not semantic_modules:
        print(f"ERROR: {args.major} plan 无语义 metadata（metadata.modules）")
        return 1
    curriculum = CurriculumModel.from_semantic_dicts(
        args.major, args.grade, plan_json.get("total_credits", 0.0), semantic_modules
    )

    items, grxx = _load_transcript(args)
    profile = build_student_profile(items, grxx)

    aliases = _load_aliases(args.major)
    if args.seed and Path(args.seed).exists():
        seed_data = json.loads(Path(args.seed).read_text(encoding="utf-8"))
        aliases.update(
            {
                str(a.get("alias", "")): str(a.get("canonical_course", ""))
                for a in seed_data.get("aliases", [])
                if a.get("alias") and a.get("canonical_course")
            }
        )

    attribution = build_attribution_report(profile, curriculum, aliases=aliases)
    program_id = f"{plan_json.get('major', {}).get('name', args.major)}:{args.grade}"
    report = build_gap_report(attribution, program_id=program_id)

    total_credits = sum(c.credits for c in profile.completed_courses)
    unmatched_credits = sum(a.credits for a in attribution.unmatched_courses)
    matched_credits = total_credits - unmatched_credits

    print("Knowledge Gap Report")
    print()
    print("coverage:")
    print(f"  课程覆盖率: {report.coverage_rate * 100:.1f}%")
    print(
        f"  学分覆盖率: {matched_credits / total_credits * 100:.1f}%"
        f"（{matched_credits:.1f}/{total_credits:.1f}）"
        if total_credits
        else "  学分覆盖率: 0.0%（无课程）"
    )
    print()
    print(f"missing: {len(report.gaps)}")
    for i, gap in enumerate(report.gaps, 1):
        print()
        print(f"{i}. {gap.course_name}")
        print(f"{gap.credits} credits")
        print()
        print("category:")
        print(gap.category_guess)
        print()
        print("suggestion:")
        print("ADD_TO_PLAN" if gap.category_guess != "UNKNOWN" else "REVIEW_MANUALLY")
        print()
        print("confidence:")
        print(gap.confidence)
    print()
    print(f"status: 全部 CANDIDATE（等待人工确认，未自动修改培养方案）")
    print(f"report_hash: {report.report_hash[:16]}…")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

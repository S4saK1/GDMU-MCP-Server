"""课程覆盖率审计 CLI（Commit 8 Step 4）。

用法：
    python scripts/curriculum_coverage.py --major 英语 --grade 2023            # 真实会话
    python scripts/curriculum_coverage.py --major 英语 --transcript PATH [--grxx PATH]  # 离线（已保存的脱敏 cj/grxx JSON）

输出：方案课程 / 学生课程 / 已归属 / 未归属 + 未归属课程清单（课程名/学分/原因）。
只做归属审计，不改变任何毕业判定。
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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="课程覆盖率审计")
    parser.add_argument("--major", default="英语")
    parser.add_argument("--grade", default="2023")
    parser.add_argument("--transcript", default=None, help="离线 cj JSON（data.items）")
    parser.add_argument("--grxx", default=None, help="离线 grxx JSON")
    parser.add_argument("--seed", default=None, help="本体 seed（提供 L3 别名）")
    args = parser.parse_args(argv)

    # 方案语义模块：与 kernel 一致，取自 ADE plan metadata（clean 课程名）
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
    plan_courses = sum(len(m.get("courses", [])) for m in semantic_modules)

    items, grxx = _load_transcript(args)
    profile = build_student_profile(items, grxx)

    aliases = {}
    seed_path = Path(args.seed) if args.seed else (
        _REPO / "academic-copilot-framework" / "packages" / "ade"
        / "knowledge" / "ontology" / "data" / f"{args.major}_seed.json"
    )
    if seed_path.exists():
        seed_data = json.loads(seed_path.read_text(encoding="utf-8"))
        aliases = {
            str(a.get("alias", "")): str(a.get("canonical_course", ""))
            for a in seed_data.get("aliases", [])
            if a.get("alias") and a.get("canonical_course")
        }

    report = build_attribution_report(profile, curriculum, aliases=aliases)

    print("课程覆盖率:")
    print(f"  方案课程: {plan_courses}")
    print(f"  学生课程: {report.total_courses}")
    print(f"  已归属:   {report.attributed_courses}")
    print(f"  未归属:   {len(report.unmatched_courses)}")
    print()
    print("未归属课程:")
    for a in report.unmatched_courses:
        print(f"  - {a.course_name} | {a.credits} 学分 | {a.reason}")
    print()
    print("模块汇总:")
    for key, summary in report.module_summary.items():
        if summary.required or summary.completed:
            print(
                f"  {key:10s} required={summary.required:6.1f} "
                f"completed={summary.completed:6.1f} courses={len(summary.courses)}"
            )
    print(f"\nreport_hash: {report.report_hash[:16]}…")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""毕业要求审计 CLI（Commit 7.1.1 Step 4）。

用法：
    python scripts/graduation_audit.py --major 英语 [--grade 2023]
    python scripts/graduation_audit.py --major 英语 --json   # 机器可读

只做培养方案结构审计（分类统计），不改变任何毕业判定。
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "academic-copilot-framework"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "academic-copilot-framework" / "packages" / "ade"))

from academic_copilot.graduation.parser import (  # noqa: E402
    parse_program_requirement,
    parse_training_program_requirement,
)

_ADE_PLANS = (
    Path(__file__).resolve().parents[1]
    / "academic-copilot-framework" / "packages" / "ade" / "data" / "plans"
)


def _find_ade_plan(major: str) -> Path | None:
    """在 data/plans/*/ 下按 major.name 匹配 plan JSON。

    支持带专业代码的变体：--major 英语 可匹配 major.name="英语(050201)"。
    """
    for plan_file in sorted(_ADE_PLANS.glob("*/*.json")):
        try:
            plan = json.loads(plan_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        plan_major = str(plan.get("major", {}).get("name", "")).strip()
        if plan_major == major or plan_major.startswith(major + "("):
            return plan_file
    return None


def _load_source(major: str, grade: str) -> dict | None:
    try:
        from gdmu_agent.rules.curriculum import load_plan_file
    except ImportError:
        return None
    return load_plan_file(grade=grade, major=major)


def _risk_level(ade_req, source_req) -> tuple[str, str]:
    """判定风险（审计元信息，非毕业判定）。

    HIGH：源方案存在方向课程，但 ADE plan 已扁平化丢失该信息（当前 totalCredits
          模型无法区分方向/证书课程）。
    LOW：两口径一致。
    """
    if ade_req.track_courses or not source_req.track_courses:
        return "LOW", "ADE plan 与源方案口径一致，未发现方向课程分类丢失"
    return (
        "HIGH",
        "当前 totalCredits 模型无法区分方向课程：源方案存在 "
        f"{len(source_req.track_courses)} 门方向课程，ADE plan 已扁平化丢失类别信息",
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="毕业要求结构审计")
    parser.add_argument("--major", default="英语", help="专业名（默认 英语）")
    parser.add_argument("--grade", default="2023", help="年级（默认 2023）")
    parser.add_argument("--plan", default=None, help="ADE plan JSON 路径（缺省自动查找）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)

    plan_path = Path(args.plan) if args.plan else _find_ade_plan(args.major)
    if plan_path is None or not plan_path.exists():
        print(f"ERROR: 未找到 {args.major} 的 ADE plan JSON（data/plans/ 下按 major.name 匹配）")
        return 1

    plan_json = json.loads(plan_path.read_text(encoding="utf-8"))
    ade_req = parse_program_requirement(plan_json)

    source_json = _load_source(args.major, args.grade)
    if source_json is not None:
        source_req = parse_training_program_requirement(source_json)
        risk, reason = _risk_level(ade_req, source_req)
    else:
        source_req = None
        risk, reason = "UNKNOWN", "源方案 training_programs 未找到，无法交叉校验"

    if args.json:
        print(
            json.dumps(
                {
                    "major": args.major,
                    "grade": args.grade,
                    "ade_plan": str(plan_path),
                    "ade": ade_req.to_dict(),
                    "source": source_req.to_dict() if source_req else None,
                    "risk": {"level": risk, "reason": reason},
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    print(f"培养方案总学分: {ade_req.required_credits}")
    print(f"必修学分: {ade_req.mandatory_credits}")
    print(f"选修学分: {ade_req.optional_credits}")
    print(f"必修课程: {len(ade_req.mandatory_courses)} 门")
    print(f"选修课程: {len(ade_req.optional_courses)} 门")
    if source_req is not None:
        print(f"方向课程: {len(source_req.track_courses)} 门（源方案）")
        print(f"证书课程: {len(source_req.certificate_courses)} 门（源方案）")
        print(f"未知分类: {len(source_req.unknown_courses)} 门（源方案）")
        print(f"方向课程示例: {source_req.track_courses[:3]}")
    else:
        print("方向课程: UNKNOWN（源方案不可用）")
        print("证书课程: UNKNOWN（源方案不可用）")
    print(f"当前判定风险: {risk}")
    print(f"原因: {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

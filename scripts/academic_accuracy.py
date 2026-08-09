"""Golden Dataset 准确率 CLI（Commit 11 Step 7）。

用法：
    python scripts/academic_accuracy.py import [--rec-db PATH] [--db PATH] [--json]
    python scripts/academic_accuracy.py stats  [--db PATH] [--json]
    python scripts/academic_accuracy.py export [--db PATH] [--output PATH]

import  从对账仓库（reconciliation.sqlite）导入黄金样本（幂等覆盖）
stats   查看准确率统计（agreement_rate + 差异分布）
export  导出确定性 JSON 报告（同输入同输出，可作回归基线）

本脚本只读写 SQLite 仓库；**不调用教务、不运行 ADE、不修改任何判定**。
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.evaluation.repository import EvaluationRepository  # noqa: E402
from academic_copilot.evaluation.service import AccuracyService  # noqa: E402
from academic_copilot.evaluation.importer import import_from_reconciliation  # noqa: E402
from academic_copilot.reconciliation.repository import (  # noqa: E402
    ReconciliationRepository,
)

_REPO = Path(__file__).resolve().parents[1]
_DEFAULT_REC_DB = _REPO / "academic_copilot" / "data" / "reconciliation.sqlite"
_DEFAULT_GOLDEN_DB = _REPO / "academic_copilot" / "data" / "golden_cases.sqlite"


def _fmt_rate(rate: float | None) -> str:
    return "N/A" if rate is None else f"{rate:.2%}"


def cmd_import(args: argparse.Namespace) -> int:
    rec_repo = ReconciliationRepository(args.rec_db)
    golden_repo = EvaluationRepository(args.db)
    records = rec_repo.all()
    cases = import_from_reconciliation(records, golden_repo)
    if args.json:
        print(
            json.dumps(
                {
                    "imported": len(cases),
                    "match": sum(1 for c in cases if c.comparison_status.value == "MATCH"),
                    "different": sum(1 for c in cases if c.comparison_status.value == "DIFFERENT"),
                    "pending": sum(1 for c in cases if c.comparison_status.value == "PENDING"),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 0
    print(f"从对账仓库导入 {len(cases)} 条黄金样本（重复导入幂等覆盖）")
    print(f"  MATCH     {sum(1 for c in cases if c.comparison_status.value == 'MATCH')}")
    print(f"  DIFFERENT {sum(1 for c in cases if c.comparison_status.value == 'DIFFERENT')}")
    print(f"  PENDING   {sum(1 for c in cases if c.comparison_status.value == 'PENDING')}")
    print(f"golden 库: {args.db}")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    report = AccuracyService(EvaluationRepository(args.db)).evaluate()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    print(f"total_cases:  {report['total_cases']}")
    print(f"match_count:  {report['match_count']}")
    print(f"different:    {report['different_count']}")
    print(f"pending:      {report['pending_count']}")
    print(
        f"agreement:    {_fmt_rate(report['agreement_rate'])}"
        "（MATCH / (MATCH+DIFFERENT)，PENDING 不计）"
    )
    if report["difference_distribution"]:
        print("差异分布（DIFFERENT 样本根因）:")
        for dtype, count in report["difference_distribution"].items():
            print(f"  {dtype:<18} {count}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    """确定性 JSON 报告：报告 + 全量样本（sort_keys + indent 固定 → 同输入同输出）。"""
    repo = EvaluationRepository(args.db)
    report = AccuracyService(repo).evaluate()
    payload = {
        "report": report,
        "cases": [case.to_dict() for case in repo.list()],
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"报告已导出: {args.output}")
    else:
        sys.stdout.write(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Golden Dataset 准确率 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_import = sub.add_parser("import", help="从对账仓库导入黄金样本")
    p_import.add_argument("--rec-db", default=str(_DEFAULT_REC_DB), help="对账记录库")
    p_import.add_argument("--db", default=str(_DEFAULT_GOLDEN_DB), help="golden 库")
    p_import.add_argument("--json", action="store_true")

    p_stats = sub.add_parser("stats", help="查看准确率统计")
    p_stats.add_argument("--db", default=str(_DEFAULT_GOLDEN_DB))
    p_stats.add_argument("--json", action="store_true")

    p_export = sub.add_parser("export", help="导出确定性 JSON 报告")
    p_export.add_argument("--db", default=str(_DEFAULT_GOLDEN_DB))
    p_export.add_argument("--output", default="", help="输出文件（缺省写 stdout）")

    args = parser.parse_args(argv)
    return {
        "import": cmd_import,
        "stats": cmd_stats,
        "export": cmd_export,
    }[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

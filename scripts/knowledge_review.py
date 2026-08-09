"""Alias Review CLI（Commit 13 Step 4）：人工审核 ontology seed 候选。

用法：
    python scripts/knowledge_review.py list    SEED_JSON
    python scripts/knowledge_review.py approve SEED_JSON ALIAS [--reason TEXT]
    python scripts/knowledge_review.py reject  SEED_JSON ALIAS [--reason TEXT]

SEED_JSON：pipeline 生成的 seed 文件（含 aliases 与 candidates）。

- list：列出全部候选（candidates）与已批准（approved），标出待审核项；
- approve：把一条 candidate 写入 approved_seed.json（人工确认，**绝不自动**）；
- reject：把一条 candidate 记入 rejected（从候选池移除，写入 approved_seed 的 rejected 列表）。

输出 approved_seed.json：
    {
      "major", "grade",
      "approved": [{"alias", "canonical_course", "confidence", "source", "reason", "reviewed_at"}],
      "rejected": [{"alias", "canonical_course", "reason", "reviewed_at"}]
    }

只读 seed 候选 + 写人工审核结论；**不修改 seed 本身、不自动批准、不参与毕业判定**。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from academic_copilot.paths import install  # noqa: E402

install()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_seed(path: Path) -> dict:
    if not path.exists():
        sys.exit(f"❌ seed 文件不存在: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _approved_path(seed_path: Path) -> Path:
    return seed_path.with_name(
        seed_path.stem.replace("_seed", "_approved_seed") + ".json"
    )


def _load_approved(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"approved": [], "rejected": []}


def _candidate_index(seed: dict) -> dict[str, dict]:
    """candidates 索引（alias → 候选条目）。"""
    return {
        str(c.get("alias", "")): c
        for c in seed.get("candidates", [])
        if c.get("alias")
    }


def cmd_list(args: argparse.Namespace) -> int:
    seed = _load_seed(Path(args.seed))
    candidates = seed.get("candidates", [])
    approved = _load_approved(_approved_path(Path(args.seed)))
    approved_aliases = {str(a.get("alias", "")) for a in approved.get("approved", [])}
    rejected_aliases = {str(a.get("alias", "")) for a in approved.get("rejected", [])}

    print(f"major: {seed.get('major', '?')}  grade: {seed.get('grade', '?')}")
    print(f"aliases(已自动写入): {len(seed.get('aliases', []))}")
    print(f"candidates(待审核): {len(candidates)}")
    print(f"已批准: {len(approved_aliases)}  已拒绝: {len(rejected_aliases)}")
    for c in candidates:
        alias = str(c.get("alias", ""))
        mark = "✅已批准" if alias in approved_aliases else "❌已拒绝" if alias in rejected_aliases else "⏳待审核"
        print(
            f"  [{mark}] {alias} → {c.get('canonical_course', '')} "
            f"(conf={c.get('confidence', '')}, src={c.get('source', '')})"
        )
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    seed_path = Path(args.seed)
    seed = _load_seed(seed_path)
    candidates = _candidate_index(seed)
    if args.alias not in candidates:
        sys.exit(f"❌ 候选不存在（只能批准 candidates，不能批准未生成的别名）: {args.alias}")

    out_path = _approved_path(seed_path)
    approved = _load_approved(out_path)
    existing = {str(a.get("alias", "")) for a in approved.get("approved", [])}
    if args.alias in existing:
        print(f"ℹ 已批准过: {args.alias}")
        return 0

    candidate = candidates[args.alias]
    approved.setdefault("approved", []).append(
        {
            "alias": candidate["alias"],
            "canonical_course": candidate["canonical_course"],
            "confidence": candidate.get("confidence"),
            "source": candidate.get("source"),
            "reason": args.reason or candidate.get("reason", ""),
            "reviewed_at": _now(),
        }
    )
    # 从 rejected 移除（同一 alias 重新批准）
    approved["rejected"] = [
        r for r in approved.get("rejected", []) if r.get("alias") != args.alias
    ]
    approved.setdefault("major", seed.get("major", ""))
    approved.setdefault("grade", seed.get("grade", ""))
    out_path.write_text(
        json.dumps(approved, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"✅ 已批准: {args.alias} → {candidate['canonical_course']}")
    print(f"   approved_seed: {out_path}")
    return 0


def cmd_reject(args: argparse.Namespace) -> int:
    seed_path = Path(args.seed)
    seed = _load_seed(seed_path)
    candidates = _candidate_index(seed)
    if args.alias not in candidates:
        sys.exit(f"❌ 候选不存在: {args.alias}")

    out_path = _approved_path(seed_path)
    approved = _load_approved(out_path)
    rejected_aliases = {str(r.get("alias", "")) for r in approved.get("rejected", [])}
    if args.alias in rejected_aliases:
        print(f"ℹ 已拒绝过: {args.alias}")
        return 0

    candidate = candidates[args.alias]
    approved.setdefault("rejected", []).append(
        {
            "alias": candidate["alias"],
            "canonical_course": candidate["canonical_course"],
            "reason": args.reason or "rejected by review",
            "reviewed_at": _now(),
        }
    )
    # 从 approved 移除（同一 alias 改判）
    approved["approved"] = [
        a for a in approved.get("approved", []) if a.get("alias") != args.alias
    ]
    approved.setdefault("major", seed.get("major", ""))
    approved.setdefault("grade", seed.get("grade", ""))
    out_path.write_text(
        json.dumps(approved, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"❌ 已拒绝: {args.alias}")
    print(f"   approved_seed: {out_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Alias Review CLI（Commit 13 Step 4）")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="列出候选与审核状态")
    p_list.add_argument("seed", help="pipeline 生成的 seed JSON")

    p_approve = sub.add_parser("approve", help="人工批准一条候选 → approved_seed.json")
    p_approve.add_argument("seed", help="pipeline 生成的 seed JSON")
    p_approve.add_argument("alias", help="要批准的候选 alias")
    p_approve.add_argument("--reason", default=None, help="批准理由（缺省用候选 reason）")

    p_reject = sub.add_parser("reject", help="拒绝一条候选")
    p_reject.add_argument("seed", help="pipeline 生成的 seed JSON")
    p_reject.add_argument("alias", help="要拒绝的候选 alias")
    p_reject.add_argument("--reason", default=None, help="拒绝理由")

    args = parser.parse_args(argv)
    return {
        "list": cmd_list,
        "approve": cmd_approve,
        "reject": cmd_reject,
    }[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

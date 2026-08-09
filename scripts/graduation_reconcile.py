"""毕业审核对账 CLI（Commit 10 Step 6）。

用法：
    python scripts/graduation_reconcile.py create [--output PATH] [--student-hash X] [--force]
    python scripts/graduation_reconcile.py compare --record PATH [--student-hash X] [--db PATH] [--fixture] [--json]
    python scripts/graduation_reconcile.py show --student-hash X [--db PATH] [--json]

create  生成人工录入空模板（默认 docs/templates/graduation_audit_template.json）
compare 读取人工录入 → 跑 Copilot → 对账并持久化记录
show    查看已存对账记录

对账 = 记录 + 比较 + 展示；**绝不修改任何毕业判定**（ADE / get_status 零影响）。
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# 绕过系统代理直连教务（同 kernel_server.py）
for _host in ("jw.gdmu.edu.cn", "authserver.gdmu.edu.cn", "gdmu.edu.cn"):
    _np = os.environ.get("NO_PROXY", "")
    if _host not in _np:
        os.environ["NO_PROXY"] = (_np + "," + _host).strip(",")

from academic_copilot.paths import install

install()

from student.profile import hash_student_id

from academic_copilot.kernel import CopilotKernel
from academic_copilot.reconciliation.repository import (
    ReconciliationRepository,
)
from academic_copilot.reconciliation.service import load_official_record

_REPO = Path(__file__).resolve().parents[1]
_DEFAULT_TEMPLATE = _REPO / "docs" / "templates" / "graduation_audit_template.json"
_FIXTURES = _REPO / "academic_copilot" / "tests" / "fixtures" / "real"
_FIXTURE_PLANS = _REPO / "academic_copilot" / "tests" / "fixtures" / "program"
_FIXTURE_STUDENT_ID = "2023010001"  # fixture 学生（英语 2023，51 门真实成绩）

# 人工录入模板（与 docs/templates/graduation_audit_template.json 一致；不含 PII）
_TEMPLATE = {
    "student_hash": "",
    "official_source": "教务毕业审核",
    "official_status": "",
    "missing_items": [],
    "checked_by": "",
    "checked_at": "",
}


def cmd_create(args) -> int:
    output = Path(args.output)
    if output.exists() and not args.force:
        print(f"ERROR: {output} 已存在（用 --force 覆盖）")
        return 1
    output.parent.mkdir(parents=True, exist_ok=True)
    template = dict(_TEMPLATE)
    if args.student_hash:
        template["student_hash"] = args.student_hash
    output.write_text(
        json.dumps(template, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"模板已生成: {output}")
    print("填写 official_status（PASS/FAIL）与 missing_items 后运行 compare --record <path>")
    return 0


def _fixture_tools():
    """fixture 模式 stub（CI/演示，零网络）：真实 51 门成绩 + 学籍。"""
    cj_items = json.loads(
        (_FIXTURES / "cj_real.json").read_text(encoding="utf-8")
    )["data"]["items"]
    grxx = json.loads((_FIXTURES / "grxx_real.json").read_text(encoding="utf-8"))

    class FixtureCjTool:
        def execute(self, session=None, **kwargs):
            return {"ok": True, "data": {"items": list(cj_items)}}

    class FixtureGrxxTool:
        def execute(self, session=None, **kwargs):
            return {"ok": True, "data": grxx}

    return FixtureCjTool(), FixtureGrxxTool()


def _build_kernel(args) -> tuple[CopilotKernel, object]:
    """装配 kernel：fixture（临时 kb/state/reconciliation 库）或真实教务。"""
    if args.fixture:
        tmp = Path(tempfile.mkdtemp(prefix="reconcile_"))
        cj_tool, grxx_tool = _fixture_tools()
        kernel = CopilotKernel.build(
            plans_dir=_FIXTURE_PLANS,
            knowledge_db=tmp / "kb.sqlite",
            ontology_seed=None,
            rules_json_path=None,
            state_db=tmp / "state.sqlite",
            reconciliation_db=args.db or (tmp / "reconcile.sqlite"),
            cj_tool=cj_tool,
            grxx_tool=grxx_tool,
            # fixture 演示/CI 路径无发布治理上下文；真实模式默认开启知识闸门（fail-fast）
            enforce_knowledge_gate=False,
        )
        return kernel, None

    # 真实模式：默认开启知识闸门（fail-fast，未通过闸门的知识不进 Kernel/ADE）
    kernel = CopilotKernel.build(reconciliation_db=args.db)
    from server import Config, SessionProxy  # 复用根 server.py（真实 cookie）

    session = SessionProxy(Config()).get()
    return kernel, session


def cmd_compare(args) -> int:
    official = load_official_record(args.record)
    student_hash = args.student_hash or official["student_hash"]
    if not student_hash:
        print("ERROR: 未指定 student_hash（--student-hash 或模板内填写）")
        return 1

    kernel, session = _build_kernel(args)

    # student_hash 缺省（真实模式）：从学籍 grxx 解析（同 academic_copilot.py）
    if not args.student_hash and not official["student_hash"]:
        if args.fixture:
            student_hash = hash_student_id(_FIXTURE_STUDENT_ID)
        else:
            from gdmu_agent.config import Config as AgentConfig
            from gdmu_agent.tools.grxx_tool import GrxxTool

            grxx_tool = GrxxTool(config=AgentConfig(cookie_path="jw_session.json"))
            from academic_copilot.bridge import GrxxDataSource

            grxx = GrxxDataSource(tool=grxx_tool).fetch(session)
            student_hash = hash_student_id(str(grxx["xh"]))

    result = kernel.get_audit_reconciliation(
        student_hash, official_record=official, session=session
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    comp = result["comparison"]
    print(f"学生: {student_hash[:16]}…")
    print(f"Copilot: {result['copilot']['status'] or '(无判定)'}"
          f"（缺 {result['copilot']['missing_credits']} 学分）")
    print(f"教务: {result['official']['status'] or '(未录入)'}")
    print(f"对账结论: {comp['comparison_status']}")
    print(f"status_match: {comp['status_match']}")
    print(f"confidence: {comp['confidence']}")
    if comp["differences"]:
        for diff in comp["differences"]:
            print(f"差异[{diff['field']}]: copilot={diff['copilot']} official={diff['official']}")
    print(f"record_hash: {comp['record_hash'][:16]}…")
    return 0


def cmd_show(args) -> int:
    repo = ReconciliationRepository(args.db)
    record = repo.get(args.student_hash)
    if record is None:
        print(f"ERROR: 未找到 {args.student_hash} 的对账记录（先运行 compare）")
        return 1
    if args.json:
        print(json.dumps(record.to_dict(), ensure_ascii=False, indent=2))
        return 0
    print(f"学生: {record.student_hash[:16]}…（{record.major} {record.grade}）")
    print(f"Copilot: {record.copilot_status}（缺 {record.copilot_missing_credits} 学分）")
    print(f"教务: {record.official_status or '(未录入)'}")
    print(f"对账: {record.comparison_status.value}")
    print(f"record_hash: {record.record_hash[:16]}…")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="毕业审核对账 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_create = sub.add_parser("create", help="生成人工录入空模板")
    p_create.add_argument("--output", default=str(_DEFAULT_TEMPLATE))
    p_create.add_argument("--student-hash", default="")
    p_create.add_argument("--force", action="store_true")

    p_compare = sub.add_parser("compare", help="执行对账（人工录入 → Copilot → 比较）")
    p_compare.add_argument("--record", required=True, help="已填写的人工录入 JSON")
    p_compare.add_argument("--student-hash", default="")
    p_compare.add_argument("--db", default=None, help="对账记录库路径（缺省默认库）")
    p_compare.add_argument("--fixture", action="store_true", help="fixture 模式（零网络）")
    p_compare.add_argument("--json", action="store_true")

    p_show = sub.add_parser("show", help="查看已存对账记录")
    p_show.add_argument("--student-hash", required=True)
    p_show.add_argument("--db", default=None)
    p_show.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    return {
        "create": cmd_create,
        "compare": cmd_compare,
        "show": cmd_show,
    }[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())

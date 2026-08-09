"""Academic Copilot CLI — 真人可读的验收命令（Commit 7.5）。

用法（复用 CopilotKernel，不复制 MCP 逻辑）：
    python scripts/academic_copilot.py status   [--plans-dir X --seed Y] [--fixture]
    python scripts/academic_copilot.py risk
    python scripts/academic_copilot.py explain
    python scripts/academic_copilot.py profile

输出 human-readable（如 毕业状态/完成度/风险/缺口）。
"""

import argparse
import json
import os
import sys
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


def _fixture_tools():
    """fixture 模式 stub 工具（CI/演示，零网络）。"""
    fixtures = (
        Path(__file__).resolve().parents[1]
        / "academic_copilot" / "tests" / "fixtures" / "real"
    )
    files = {
        (2023, 3): "cj_2023_1.json",
        (2023, 12): "cj_2023_2.json",
        (2024, 3): "cj_2024_1.json",
        (2024, 12): "cj_2024_2.json",
    }

    class FixtureCjTool:
        def __init__(self):
            self._items = {}
            for (xnm, xqm), fname in files.items():
                data = json.loads((fixtures / fname).read_text(encoding="utf-8"))
                self._items[(xnm, xqm)] = data["data"]["items"]

        def execute(self, session=None, **kwargs):
            key = (kwargs.get("xnm"), kwargs.get("xqm"))
            return {"ok": True, "data": {"items": list(self._items.get(key, []))}}

    class FixtureGrxxTool:
        def execute(self, session=None, **kwargs):
            data = json.loads((fixtures / "grxx.json").read_text(encoding="utf-8"))
            return {"ok": True, "data": data}

    return FixtureCjTool(), FixtureGrxxTool()


def _build(args) -> tuple[CopilotKernel, str, object]:
    """装配 kernel + 解析 student_hash（真实 grxx 或 fixture）。"""
    if args.fixture:
        cj_tool, grxx_tool = _fixture_tools()
        session = None
    else:
        from server import Config, SessionProxy  # 复用根 server.py（真实 cookie）

        cj_tool = grxx_tool = None
        session = SessionProxy(Config()).get()

    kernel = CopilotKernel.build(
        cj_tool=cj_tool,
        grxx_tool=grxx_tool,
        plans_dir=args.plans_dir,
        ontology_seed=args.seed,
        # fixture 演示/CI 路径无发布治理上下文；真实模式默认开启知识闸门（fail-fast）
        enforce_knowledge_gate=not args.fixture,
    )

    if args.student_hash:
        student_hash = args.student_hash
    else:
        from academic_copilot.bridge import GrxxDataSource

        # fixture 模式已有注入的 grxx_tool，无需（也不应）依赖 gdmu_agent
        if grxx_tool is None:
            from gdmu_agent.config import Config as AgentConfig
            from gdmu_agent.tools.grxx_tool import GrxxTool

            grxx_tool = GrxxTool(config=AgentConfig(cookie_path="jw_session.json"))
        grxx = GrxxDataSource(tool=grxx_tool).fetch(session)
        student_hash = hash_student_id(str(grxx["xh"]))
    return kernel, student_hash, session


def cmd_status(kernel, student_hash, session) -> int:
    data = kernel.get_profile(student_hash, refresh=False, session=session)
    snap = data["snapshot"]
    gap = snap["credits_required"] - snap["credits_completed"]
    print("毕业状态:")
    print("❌ 当前无法按时毕业" if snap["decision_status"] == "FAIL" else "✅ 当前可以按时毕业")
    print(f"完成度: {snap['completion_rate']}%")
    print(f"风险: {snap['risk_level']}")
    print(f"缺口: {gap:.1f} 学分")
    return 0


def cmd_risk(kernel, student_hash, session) -> int:
    result = kernel.check_risk(student_hash, refresh=False, session=session)
    print(f"风险等级: {result['risk_level']}（评分 {result['risk_score']}）")
    print("证据:")
    for e in result.get("evidence", [])[:5]:
        print(f"  - {e.get('detail', e)}")
    return 0


def cmd_explain(kernel, student_hash, session) -> int:
    result = kernel.explain_decision(student_hash, refresh=False, session=session)
    print(f"毕业状态: {result['status']}")
    print("原因:")
    for r in result["reasons"]:
        print(f"  - [{r['type']}] {r['description']}")
    if not result["reasons"]:
        print("  （无缺失项）")
    print("建议行动:")
    for a in result["suggested_actions"][:5]:
        print(f"  - {a}")
    return 0


def cmd_profile(kernel, student_hash, session) -> int:
    data = kernel.get_profile(student_hash, refresh=False, session=session)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Academic Copilot CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "risk", "explain", "profile"):
        p = sub.add_parser(name)
        p.add_argument("student_hash", nargs="?", default="")
        p.add_argument("--fixture", action="store_true")
        p.add_argument("--plans-dir", default=None)
        p.add_argument("--seed", default=None)

    args = parser.parse_args(argv)
    kernel, student_hash, session = _build(args)
    return {
        "status": cmd_status,
        "risk": cmd_risk,
        "explain": cmd_explain,
        "profile": cmd_profile,
    }[args.command](kernel, student_hash, session)


if __name__ == "__main__":
    raise SystemExit(main())

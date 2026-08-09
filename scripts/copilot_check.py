"""Copilot Kernel 冒烟检查 CLI — 真实学生数据 → 毕业分析。

用法：
    python scripts/copilot_check.py                # 真实会话（需 jw_session.json）
    python scripts/copilot_check.py --fixture      # fixture 演示/CI 模式（无教务网络）

输出：
    Student:  <student_hash 前缀>
    Major:    <专业> <年级>
    Courses:  <已修课程数>
    Credits:  <已修学分>
    Decision: PASS / FAIL
    Risk:     <等级> <评分>

说明：真实模式下 CLI 会自行抓取一次画像用于展示，kernel.get_status(refresh=True)
内部再抓取一次做决策——冒烟工具可接受的双抓取；决策结果以 ADE 为准。
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# 绕过系统代理直连教务（见 kernel_server.py 同款说明）
for _host in ("jw.gdmu.edu.cn", "authserver.gdmu.edu.cn", "gdmu.edu.cn"):
    _no_proxy = os.environ.get("NO_PROXY", "")
    if _host not in _no_proxy:
        os.environ["NO_PROXY"] = (_no_proxy + "," + _host).strip(",")

from academic_copilot.paths import install

install()

from student.profile import hash_student_id

from academic_copilot.bridge import (
    CjDataSource,
    GrxxDataSource,
    build_student_profile,
    fetch_transcript,
)
from academic_copilot.kernel import CopilotKernel


def _fixture_tools():
    """fixture 模式：从 tests/fixtures/real 构造 stub 工具（CI/演示，零网络）。"""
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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Copilot Kernel 冒烟检查")
    parser.add_argument(
        "student_hash",
        nargs="?",
        default="",
        help="学号哈希（缺省从学籍信息自动计算）",
    )
    parser.add_argument(
        "--fixture", action="store_true", help="使用 fixture 数据（演示/CI 模式）"
    )
    parser.add_argument(
        "--plans-dir",
        default=None,
        help="培养方案 plan JSON 目录（默认 ADE gdmru；多专业按需指定）",
    )
    parser.add_argument(
        "--seed",
        default=None,
        help="课程本体 seed JSON（默认 nursing_seed）",
    )
    args = parser.parse_args(argv)

    if args.fixture:
        cj_tool, grxx_tool = _fixture_tools()
        session = None
    else:
        from server import Config, SessionProxy  # 复用根 server.py（真实 cookie）

        cj_tool = grxx_tool = None  # kernel 懒加载真实 gdmu_agent 工具
        session = SessionProxy(Config()).get()

    kernel = CopilotKernel.build(
        cj_tool=cj_tool,
        grxx_tool=grxx_tool,
        plans_dir=args.plans_dir,
        ontology_seed=args.seed,
        # fixture 演示/CI 路径无发布治理上下文；真实模式默认开启知识闸门（fail-fast）
        enforce_knowledge_gate=not args.fixture,
    )

    grxx = GrxxDataSource(tool=grxx_tool).fetch(session)
    student_hash = args.student_hash.strip() or hash_student_id(str(grxx["xh"]))

    # 展示画像（Courses/Credits/Major 来自数据桥转换结果）
    courses = fetch_transcript(session, grxx["nj"], source=CjDataSource(tool=cj_tool))
    profile = build_student_profile(courses, grxx)

    # 决策与风险（全部委托 ADE）
    response = kernel.get_status(student_hash, refresh=True, session=session)
    risk = kernel.check_risk(student_hash, refresh=False, session=session)

    print(f"Student:  {student_hash[:16]}…")
    print(f"Major:    {profile.major} {profile.grade}")
    print(f"Courses:  {len(profile.completed_courses)}")
    print(f"Credits:  {profile.credits_earned}")
    print(f"Decision: {response.decision.get('status')}")
    print(f"Risk:     {risk['risk_level']} {risk['risk_score']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

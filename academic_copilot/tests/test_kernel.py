"""测试：CopilotKernel 组合根（Commit 2）。

数据来源：真实护理学验证案例 nursing_case_002（golden：FAIL —— 差 10 学分、缺毕业实习与方向课）。
mock 方式：FakeCjTool / FakeGrxxTool stub 注入；ADE 知识库用 build_projection 生成到临时目录。

验证：get_status 六要素链、确定性哈希（含 state 缓存命中路径）、check_risk、plan_recovery。
"""

import json
from pathlib import Path

import pytest

from academic_copilot.kernel import CopilotKernel  # 触发 paths.install()

from student.profile import hash_student_id  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]
_ADE = _REPO / "academic-copilot-framework" / "packages" / "ade"
_ACF = _REPO / "academic-copilot-framework"

_PLANS_DIR = _ADE / "data" / "plans" / "gdmru"
_SEED_PATH = _ADE / "knowledge" / "ontology" / "data" / "nursing_seed.json"
_RULES_PATH = _ACF / "validation" / "benchmarks" / "product_v1" / "rules.json"
_CASE_PATH = _ACF / "validation" / "benchmarks" / "product_v1" / "cases" / "case_01.json"

STUDENT_ID = "S2023001"
STUDENT_HASH = hash_student_id(STUDENT_ID)


class FakeCjTool:
    """CjTool stub：每次调用返回全部成绩条目（去重由 bridge 保证）。"""

    def __init__(self, items):
        self._items = items
        self.calls = []

    def execute(self, session=None, **kwargs):
        self.calls.append((kwargs.get("xnm"), kwargs.get("xqm")))
        return {"ok": True, "data": {"items": list(self._items)}}


class FakeGrxxTool:
    """GrxxTool stub：返回固定学籍信息。"""

    def __init__(self, data):
        self._data = data

    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": self._data}


def _case_cj_items() -> list[dict]:
    """把 product case_01 成绩单转成正方 cj 原始格式（golden：FAIL，80 学分必修课）。"""
    data = json.loads(_CASE_PATH.read_text(encoding="utf-8"))
    items = []
    for course in data["transcript"]["courses"]:
        grade = course.get("grade")
        if grade is None:
            continue  # 未出成绩：正方成绩查询中不存在该条目
        items.append(
            {
                "kcmc": course["course_name"],
                "xf": course["credits"],
                "cj": grade,
                "xq": "2023-2024-1",
                "kcxzmc": course.get("course_type", "必修"),
            }
        )
    return items


@pytest.fixture(scope="module")
def kernel(tmp_path_factory):
    kb_db = str(tmp_path_factory.mktemp("kb") / "kb.sqlite")
    state_db = str(tmp_path_factory.mktemp("state") / "state.sqlite")
    grxx = {"xh": STUDENT_ID, "xm": "张三", "zymc": "护理学", "nj": "2023"}
    return CopilotKernel.build(
        plans_dir=_PLANS_DIR,
        knowledge_db=kb_db,
        ontology_seed=_SEED_PATH,
        rules_json_path=str(_RULES_PATH),
        state_db=state_db,
        cj_tool=FakeCjTool(_case_cj_items()),
        grxx_tool=FakeGrxxTool(grxx),
        enforce_knowledge_gate=False,
    )


def test_get_status_e2e(kernel):
    response = kernel.get_status(STUDENT_HASH)
    # golden：product case_01 预期 FAIL
    assert response.decision.get("status") == "FAIL"
    assert response.facts
    assert response.evidence
    assert response.response_hash


def test_deterministic_hash(kernel):
    first = kernel.get_status(STUDENT_HASH)
    second = kernel.get_status(STUDENT_HASH)  # 第二次命中 state 缓存（profile 反序列化路径）
    assert first.response_hash == second.response_hash


def test_check_risk(kernel):
    result = kernel.check_risk(STUDENT_HASH)
    assert "risk_level" in result
    assert "risk_score" in result
    assert result["risk_level"] is not None


def test_plan_recovery(kernel):
    actions = kernel.plan_recovery(STUDENT_HASH)
    assert actions  # FAIL 案例应产出补救行动

"""测试：explain_decision 毕业解释（Commit 7.4）。

约束：只重新组织 ADE 输出（decision/facts/evidence/actions），不做分析。
- FAIL case：reasons 非空 + suggested_actions 存在
- PASS case：reasons 为空
"""

import json
from pathlib import Path

import pytest

from academic_copilot.kernel import CopilotKernel

from student.profile import hash_student_id  # noqa: E402

from academic_copilot.tests.test_real_fixture import (  # noqa: E402
    _ADE,
    _PLANS_DIR,
    _RULES_PATH,
    _SEED_PATH,
)

_FAIL_HASH = hash_student_id("S2023001")
_PASS_HASH = hash_student_id("E2023001")

_ACF = _ADE.parents[1]


class _CjTool:
    """成绩 stub：固定 items。"""

    def __init__(self, items):
        self._items = items

    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {"items": list(self._items)}}


class _GrxxTool:
    """学籍 stub：固定 dict。"""

    def __init__(self, data):
        self._data = data

    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": self._data}


def _case_01_items():
    """product case_01 成绩（FAIL：80 学分必修课）。"""
    data = json.loads(
        (_ACF / "validation" / "benchmarks" / "product_v1" / "cases" / "case_01.json")
        .read_text(encoding="utf-8")
    )
    return [
        {
            "kcmc": c["course_name"],
            "xf": c["credits"],
            "cj": c["grade"],
            "xq": "2023-2024-1",
            "kcxzmc": "必修",
        }
        for c in data["transcript"]["courses"]
        if c.get("grade") is not None
    ]


def _english_pass_items():
    """英语方案全课程通过 → 学分总和 ≥ 124 → PASS。"""
    plan = json.loads(
        (Path(__file__).resolve().parent / "fixtures" / "program" / "english_2023.json")
        .read_text(encoding="utf-8")
    )
    items = []
    total = 0.0
    for group in plan["module_groups"]:
        for course in group["modules"][0]["courses"]:
            items.append(
                {
                    "kcmc": course["name"],
                    "xf": course["credits"],
                    "cj": 85,
                    "xq": "2024-2025-1",
                    "kcxzmc": "必修",
                }
            )
            total += course["credits"]
    return items, total


@pytest.fixture(scope="module")
def fail_kernel(tmp_path_factory):
    kb = str(tmp_path_factory.mktemp("kb") / "kb.sqlite")
    state = str(tmp_path_factory.mktemp("state") / "state.sqlite")
    return CopilotKernel.build(
        plans_dir=_PLANS_DIR,
        knowledge_db=kb,
        ontology_seed=_SEED_PATH,
        rules_json_path=str(_RULES_PATH),
        state_db=state,
        cj_tool=_CjTool(_case_01_items()),
        grxx_tool=_GrxxTool({"xh": "S2023001", "zymc": "护理学", "nj": "2023"}),
        enforce_knowledge_gate=False,
    )


@pytest.fixture(scope="module")
def pass_kernel(tmp_path_factory):
    items, total = _english_pass_items()
    assert total >= 124.0, f"英语方案学分和不足: {total}"
    kb = str(tmp_path_factory.mktemp("kb") / "kb.sqlite")
    state = str(tmp_path_factory.mktemp("state") / "state.sqlite")
    fixtures_program = Path(__file__).resolve().parent / "fixtures" / "program"
    return CopilotKernel.build(
        plans_dir=fixtures_program,
        knowledge_db=kb,
        ontology_seed=None,
        rules_json_path=None,
        state_db=state,
        cj_tool=_CjTool(items),
        grxx_tool=_GrxxTool({"xh": "E2023001", "zymc": "英语(050201)", "nj": "2023"}),
        enforce_knowledge_gate=False,
    )


def test_explain_fail_has_reasons(fail_kernel):
    result = fail_kernel.explain_decision(_FAIL_HASH)
    assert result["status"] == "FAIL"
    assert result["reasons"]  # 非空
    assert result["missing_items"]
    for reason in result["reasons"]:
        assert reason["type"]
        assert reason["description"]
    # 只重组 ADE 输出：type 只能是既有标签
    assert all(r["type"] == "missing_requirement" for r in result["reasons"])


def test_explain_fail_suggested_actions(fail_kernel):
    result = fail_kernel.explain_decision(_FAIL_HASH)
    assert "suggested_actions" in result
    assert isinstance(result["suggested_actions"], list)


def test_explain_pass_reasons_empty(pass_kernel):
    status = pass_kernel.get_status(_PASS_HASH).decision.get("status")
    assert status == "PASS", f"英语通过成绩单未判定为 PASS: {status}"
    result = pass_kernel.explain_decision(_PASS_HASH)
    assert result["status"] == "PASS"
    assert result["reasons"] == []  # PASS 无缺失原因
    assert result["missing_items"] == []

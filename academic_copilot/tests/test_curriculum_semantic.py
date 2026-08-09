"""测试：Curriculum Semantic Layer（Commit 7.2）。

覆盖：parser 分类（mandatory/optional/track/practice/unknown/不丢课程）、
MCP get_curriculum 输出、explain module_reasons 输出。
"""

import json
from pathlib import Path

import pytest

from academic_copilot.curriculum.model import ModuleType
from academic_copilot.curriculum.parser import parse_curriculum
from academic_copilot.kernel import CopilotKernel
from academic_copilot.mcp import AcademicToolHandler

from student.profile import hash_student_id  # noqa: E402

_FIXTURE_PLAN = Path(__file__).resolve().parent / "fixtures" / "program" / "english_2023.json"


def _english_source():
    try:
        from gdmu_agent.rules.curriculum import load_plan_file
    except ImportError:
        pytest.skip("gdmu_agent 不可用")
    return load_plan_file(grade="2023", major="英语")


def _by_type(curriculum) -> dict:
    by_type = {}
    for m in curriculum.modules:
        by_type.setdefault(m.module_type, []).append(m)
    return by_type


# ── parser 分类 ──────────────────────────────────────────


def test_parser_mandatory():
    req = parse_curriculum(_english_source())
    mandatory = _by_type(req)[ModuleType.MANDATORY]
    assert mandatory
    names = {m.name for m in mandatory}
    assert "公共基础课程" in names
    assert "专业核心课程" in names


def test_parser_optional():
    req = parse_curriculum(_english_source())
    optional = _by_type(req)[ModuleType.OPTIONAL]
    assert optional
    names = {m.name for m in optional}
    # 专业选修课类别含实践课程 → 可能带类型消歧后缀（如 专业选修课（OPTIONAL））
    assert any(n.startswith("专业选修课") for n in names)
    assert "指定选修课" in names


def test_parser_track():
    req = parse_curriculum(_english_source())
    track = _by_type(req)[ModuleType.TRACK]
    assert track
    assert any(m.name == "专业方向选修课" for m in track)
    # 方向课程来自 category「专业方向选修课」结构识别，非课程名硬编码
    courses = {c for m in track for c in m.courses}
    assert len(courses) >= 30


def test_parser_practice():
    req = parse_curriculum(_english_source())
    practice = _by_type(req)[ModuleType.PRACTICE]
    assert practice
    # 实践课程来自「实践内容」前缀结构标记
    courses = {c for m in practice for c in m.courses}
    assert any("毕业实习" in c or "毕业论文" in c for c in courses)


def test_parser_unknown():
    synthetic = {
        "major": "测试专业",
        "grade": "2023",
        "total_required_credits": 10.0,
        "modules": [
            {
                "module_name": "特殊课程组",
                "required_credits": 10.0,
                "courses": [{"course_name": "某特殊课程", "credits": 3.0, "category": "自定义"}],
            }
        ],
    }
    req = parse_curriculum(synthetic)
    unknown = _by_type(req)[ModuleType.UNKNOWN]
    assert unknown
    assert unknown[0].name == "自定义"


def test_parser_no_course_dropped():
    """除小计/占位行外，源方案全部唯一课程名进入语义层（parser 去重是特性）。"""
    source = _english_source()
    unique = set()
    for m in source["modules"]:
        for c in m.get("courses", []):
            name = str(c.get("course_name", "")).strip()
            if name and not name.startswith("小计"):
                unique.add(name)
    req = parse_curriculum(source)
    parsed = {c for m in req.modules for c in m.courses}
    assert parsed == unique  # 不丢课程、不凭空造课


# ── MCP 输出 ─────────────────────────────────────────────


class _CjTool:
    def __init__(self, items):
        self._items = items

    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {"items": list(self._items)}}


class _GrxxTool:
    def execute(self, session=None, **kwargs):
        return {"ok": True, "data": {"xh": "E2023001", "zymc": "英语(050201)", "nj": "2023"}}


def _mandatory_only_items():
    """仅修必修课模块课程（真实学分和 77 < 124 → FAIL；语义缺口可定位）。"""
    plan = json.loads(_FIXTURE_PLAN.read_text(encoding="utf-8"))
    mandatory_meta = next(
        m for m in plan["metadata"]["modules"] if m["type"] == "MANDATORY"
    )
    mandatory_names = set(mandatory_meta["courses"])
    # 从 plan module_groups 取真实学分（与 ADE 判定一致）
    items = []
    for group in plan["module_groups"]:
        for course in group["modules"][0]["courses"]:
            if course["name"] in mandatory_names:
                items.append(
                    {
                        "kcmc": course["name"],
                        "xf": course["credits"],
                        "cj": 85,
                        "xq": "2024-2025-1",
                        "kcxzmc": "必修",
                    }
                )
    assert sum(i["xf"] for i in items) < 90.0  # 必修清单合计不足 → 语义缺口可定位
    return items


@pytest.fixture(scope="module")
def english_kernel(tmp_path_factory):
    kb = str(tmp_path_factory.mktemp("kb") / "kb.sqlite")
    state = str(tmp_path_factory.mktemp("state") / "state.sqlite")
    return CopilotKernel.build(
        plans_dir=_FIXTURE_PLAN.parent,
        knowledge_db=kb,
        ontology_seed=None,
        rules_json_path=None,
        state_db=state,
        cj_tool=_CjTool(_mandatory_only_items()),
        grxx_tool=_GrxxTool(),
        enforce_knowledge_gate=False,
    )


def test_mcp_get_curriculum(english_kernel):
    handler = AcademicToolHandler(english_kernel)
    result = handler.call("academic.get_curriculum", {"student_hash": hash_student_id("E2023001")})
    assert result["ok"] is True
    data = result["data"]
    assert data["major"] == "英语(050201)"
    assert data["grade"] == "2023"
    assert data["modules"]
    types = {m["type"] for m in data["modules"]}
    assert "MANDATORY" in types and "OPTIONAL" in types and "TRACK" in types
    for m in data["modules"]:
        assert set(m) == {"name", "type", "credits", "completion"}
        assert m["completion"] >= 0


def test_explain_module_reasons(english_kernel):
    """语义缺口：必修（77<90）与选修（0<34）均可定位；方向/实践无声明 → 不推测。"""
    result = english_kernel.explain_decision(hash_student_id("E2023001"))
    assert "module_reasons" in result
    by_type = {r["type"]: r for r in result["module_reasons"]}
    assert "MANDATORY" in by_type
    assert by_type["MANDATORY"]["missing_credit"] > 0
    assert "OPTIONAL" in by_type
    assert by_type["OPTIONAL"]["missing_credit"] > 0
    # 无声明学分的模块不产生缺口推测
    assert all(r["type"] not in ("TRACK", "PRACTICE", "CERTIFICATE") for r in result["module_reasons"])


def test_explain_module_reasons_unknown_when_no_metadata(tmp_path_factory):
    """无语义元数据的方案 → UNKNOWN 记录（如护理学）。"""
    from academic_copilot.tests.test_real_fixture import (
        FixtureCjTool,
        FixtureGrxxTool,
        _PLANS_DIR,
        _SEED_PATH,
    )

    kb = str(tmp_path_factory.mktemp("kb") / "kb.sqlite")
    state = str(tmp_path_factory.mktemp("state") / "state.sqlite")
    kernel = CopilotKernel.build(
        plans_dir=_PLANS_DIR,
        knowledge_db=kb,
        ontology_seed=_SEED_PATH,
        rules_json_path=None,
        state_db=state,
        cj_tool=FixtureCjTool(),
        grxx_tool=FixtureGrxxTool(),
        enforce_knowledge_gate=False,
    )
    assert kernel._semantic_modules == ()  # 护理学 plan 无 metadata
    result = kernel.explain_decision(hash_student_id("2023010001"))
    assert any(r["type"] == "UNKNOWN" for r in result["module_reasons"])

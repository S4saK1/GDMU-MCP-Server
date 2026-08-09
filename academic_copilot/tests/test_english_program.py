"""测试：英语专业知识库接入（Commit 6）。

验证：英语(050201) 2023 培养方案可编译进 ADE 知识库，find_by_major 可查询。
数据来源：academic_copilot/tests/fixtures/program/english_2023.json
（源自 training_programs/2023/英语.json 权威方案，课程名/学分，无 PII）。
"""

import json
from pathlib import Path

import pytest

from academic_copilot.kernel import CopilotKernel  # 触发 paths.install()

from knowledge.builder import build_projection  # noqa: E402
from knowledge.repository import KnowledgeRepository  # noqa: E402

_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "program" / "english_2023.json"


def test_english_fixture_exists():
    plan = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    assert plan["major"]["name"] == "英语(050201)"
    assert plan["grade"] == "2023"
    assert plan["total_credits"] == 124.0
    assert plan["module_groups"]


def test_english_program_available(tmp_path):
    """英语方案 build_projection → find_by_major 命中。"""
    db = str(tmp_path / "kb.sqlite")
    build_projection(str(_FIXTURE.parent), db_path=db)
    repo = KnowledgeRepository(db)

    program = repo.find_by_major("gdmru", "英语(050201)", "2023")
    assert program is not None
    assert program.total_credits == 124.0
    assert program.course_count > 0
    assert program.program_id  # 确定性 program_id


def test_english_program_courses_in_plan():
    """方案课程注册进本体（plan 课程 → canonical）。"""
    from knowledge.ontology.loader import _plan_canonicals

    plan = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    canonicals = _plan_canonicals(plan)
    names = {c.name for c in canonicals}
    # 权威方案中的代表性课程
    assert "综合英语（Ⅰ）" in names or "综合英语（Ⅰ）".replace("（", "(") in names
    assert "英语国家社会与文化" in names
    assert len(names) >= 50

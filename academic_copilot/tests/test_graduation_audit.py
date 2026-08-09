"""测试：毕业要求审计层（Commit 7.1.1 Step 5）。

验证：parser 不丢课程 / mandatory / optional / track / unknown / 证书空记录。
"""

import json
from pathlib import Path

import pytest

from academic_copilot.graduation.parser import (
    parse_program_requirement,
    parse_training_program_requirement,
)

_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "program" / "english_2023.json"


def _english_plan() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def _english_source():
    """training_programs 源方案（gdmu_reverse）；缺失时跳过 track 相关测试。"""
    try:
        from gdmu_agent.rules.curriculum import load_plan_file
    except ImportError:
        pytest.skip("gdmu_agent 不可用")
    return load_plan_file(grade="2023", major="英语")


# ── parser 不丢课程 ─────────────────────────────────────


def test_parser_does_not_drop_courses():
    plan = _english_plan()
    total_in_plan = sum(
        len(m.get("courses", []))
        for g in plan["module_groups"]
        for m in g.get("modules", [])
    )
    req = parse_program_requirement(plan)
    assert req.course_count == total_in_plan  # 全部课程被分类（含 unknown）
    assert req.course_count >= 50


# ── mandatory ───────────────────────────────────────────


def test_mandatory_correct():
    req = parse_program_requirement(_english_plan())
    # 必修课模块 → mandatory
    assert "综合英语（Ⅰ）" in req.mandatory_courses
    assert "中国近现代史纲要" in req.mandatory_courses
    # 声明要求 90；清单合计可能不足（数据质量如实记录）
    assert req.mandatory_credits == pytest.approx(90.0)
    assert req.mandatory_listed_credits < req.mandatory_credits


# ── optional ────────────────────────────────────────────


def test_optional_correct():
    req = parse_program_requirement(_english_plan())
    # 选修课模块 → optional
    assert req.optional_courses
    # 声明要求 34（从选修池中选择的最低值）；清单合计是可选池（≥ 要求）
    assert req.optional_credits == pytest.approx(34.0)
    assert req.optional_listed_credits >= req.optional_credits
    assert "英语词汇学" in req.optional_courses


# ── track（方向课程，来自源方案 category）──────────────


def test_track_correct():
    source = _english_source()
    req = parse_training_program_requirement(source)
    assert req.track_courses  # 专业方向选修课类别
    # 方向课程应含医学英语 / 商务英语等方向组课程（结构识别，非硬编码名单）
    track_text = " ".join(req.track_courses)
    assert "医学英语" in track_text or "商务英语" in track_text or "国际商务" in track_text


def test_track_detected_in_source_but_not_ade_plan():
    """审计核心发现：ADE plan 扁平化丢失方向分类。"""
    source_req = parse_training_program_requirement(_english_source())
    ade_req = parse_program_requirement(_english_plan())
    assert source_req.track_courses  # 源方案有方向课程
    assert not ade_req.track_courses  # ADE plan 无法区分 → 审计风险信号


# ── certificate ─────────────────────────────────────────


def test_certificate_recorded():
    """英语方案结构中无「证书」模块 → 如实记录为空，不猜测。"""
    source_req = parse_training_program_requirement(_english_source())
    assert source_req.certificate_courses == ()


# ── unknown ─────────────────────────────────────────────


def test_unknown_recorded():
    synthetic = {
        "total_credits": 10.0,
        "module_groups": [
            {
                "group_name": "自定义模块",
                "modules": [
                    {
                        "name": "特殊课程组",
                        "type": "special",
                        "courses": [{"name": "某特殊课程", "credits": 3.0}],
                    }
                ],
            }
        ],
    }
    req = parse_program_requirement(synthetic)
    assert "某特殊课程" in req.unknown_courses
    assert req.mandatory_courses == ()
    assert req.optional_courses == ()

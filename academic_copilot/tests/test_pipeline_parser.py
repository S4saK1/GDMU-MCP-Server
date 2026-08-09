"""测试：培养方案解析器 parse_training_program（Commit 12.1 Step 4）。

核心模型层 + 解析器专项验收（≥10）：
1 mandatory 解析 / 2 optional / 3 track / 4 practice / 5 certificate /
6 unknown / 7 empty json / 8 malformed json / 9 deterministic hash /
10 english fixture regression（+ 输出 CurriculumModel 类型断言 / 数据字段驱动）。

规格：parse_training_program(training_program JSON) → CurriculumModel
（复用 academic_copilot.curriculum.model.CurriculumModel，不复制枚举）。
"""

import json
from pathlib import Path

import pytest

from academic_copilot.curriculum.model import CurriculumModel, ModuleType  # noqa: E402
from academic_copilot.knowledge_pipeline.generator import (  # noqa: E402
    artifact_hash,
    build_plan_dict,
)
from academic_copilot.knowledge_pipeline.parser import (  # noqa: E402
    module_course_credits,
    parse_training_program,
)

_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_ENGLISH = _FIXTURES / "program" / "english_2023.json"


def _program(modules, **top):
    """教学大纲风格培养方案（模块列表可传 dict 或字符串 name）。"""
    base = {"major": "测试专业", "grade": "2023", "total_credits": 100.0}
    base.update(top)
    base["module_groups"] = [{"group_name": "g", "modules": modules}]
    return base


def _module(name, **fields):
    data = {"name": name, "courses": [["课程A", 2.0]]}
    data.update(fields)
    return data


# ── 1-6. 六类识别（数据字段驱动：type 优先 → category/module 关键词）──────


def test_parser_mandatory():
    """显式 type=mandatory → MANDATORY；学分入 metadata。"""
    curriculum = parse_training_program(_program([_module("必修课", type="mandatory")]))
    assert isinstance(curriculum, CurriculumModel)
    module = curriculum.modules[0]
    assert module.module_type == ModuleType.MANDATORY
    assert module_course_credits(module) == {"课程A": 2.0}


def test_parser_optional():
    """显式 type=optional → OPTIONAL（对象课程形态）。"""
    curriculum = parse_training_program(
        _program(
            [_module("任选课", type="optional", courses=[{"name": "音乐鉴赏", "credits": 1.5}])]
        )
    )
    assert curriculum.modules[0].module_type == ModuleType.OPTIONAL
    assert module_course_credits(curriculum.modules[0]) == {"音乐鉴赏": 1.5}


def test_parser_track():
    """category/module 字段含「方向」→ TRACK（无显式 type）。"""
    curriculum = parse_training_program(_program([_module("专业方向选修课")]))
    assert curriculum.modules[0].module_type == ModuleType.TRACK


def test_parser_practice():
    """模块名含「实践/实习」→ PRACTICE。"""
    curriculum = parse_training_program(
        _program([_module("实践教学", courses=[["毕业实习", 40.0]])])
    )
    assert curriculum.modules[0].module_type == ModuleType.PRACTICE


def test_parser_certificate():
    """模块名含「证书」→ CERTIFICATE。"""
    curriculum = parse_training_program(_program([_module("证书模块")]))
    assert curriculum.modules[0].module_type == ModuleType.CERTIFICATE


def test_parser_unknown():
    """无可识别信号 → UNKNOWN（保留在模型中，不静默丢弃）。"""
    curriculum = parse_training_program(_program([_module("其他综合")]))
    assert curriculum.modules[0].module_type == ModuleType.UNKNOWN


# ── 7-8. 空 / 畸形 ───────────────────────────────────────


def test_parser_empty_json():
    """有 major 但无模块 → 空 CurriculumModel（不抛异常）。"""
    curriculum = parse_training_program(_program([]))
    assert curriculum.modules == ()
    assert curriculum.major == "测试专业"
    assert curriculum.total_credits == 100.0


def test_parser_malformed_json(tmp_path):
    """畸形 JSON / 缺 major → ValueError（不静默补全）。"""
    bad = tmp_path / "bad.json"
    bad.write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError):
        parse_training_program(bad)

    no_major = tmp_path / "nomajor.json"
    no_major.write_text(json.dumps({"grade": "2023"}), encoding="utf-8")
    with pytest.raises(ValueError, match="major"):
        parse_training_program(no_major)

    not_object = tmp_path / "list.json"
    not_object.write_text("[1,2,3]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON 对象"):
        parse_training_program(not_object)


# ── 9. 确定性 ────────────────────────────────────────────


def test_deterministic_hash():
    """同输入同输出：CurriculumModel → plan dict → artifact_hash 稳定。"""
    c1 = parse_training_program(_ENGLISH)
    c2 = parse_training_program(_ENGLISH)
    assert c1 == c2  # frozen dataclass 全字段相等
    assert artifact_hash(build_plan_dict(c1)) == artifact_hash(build_plan_dict(c2))

    # 内容变化 → hash 变化
    altered = parse_training_program(_program([_module("必修课", type="mandatory")]))
    assert artifact_hash(build_plan_dict(altered)) != artifact_hash(build_plan_dict(c1))


# ── 10. english fixture regression ───────────────────────


def test_english_fixture_regression():
    """英语 IR 形态 fixture：metadata 细分 1:1 迁移，与人工产物一致。"""
    curriculum = parse_training_program(_ENGLISH)
    assert curriculum.major == "英语(050201)"
    assert curriculum.grade == "2023"
    assert curriculum.total_credits == 124.0

    types = {m.module_type for m in curriculum.modules}
    assert types == {
        ModuleType.MANDATORY,
        ModuleType.OPTIONAL,
        ModuleType.TRACK,
        ModuleType.PRACTICE,
        ModuleType.CERTIFICATE,
    }

    courses = {name for m in curriculum.modules for name in m.courses}
    assert len(courses) == 109  # 与人工产物课程数一致
    assert "综合英语（Ⅰ）" in courses
    assert "中医翻译" in courses  # 方向课

    # 模块学分合计与总学分一致
    assert sum(m.required_credits for m in curriculum.modules) == 124.0

    # 生成的 plan 保持 major/credits/courses（兼容旧 loader）
    plan = build_plan_dict(curriculum)
    assert plan["major"]["name"] == "英语(050201)"
    assert plan["total_credits"] == 124.0
    assert plan["metadata"]["semantic_version"] == "1"
    assert len(plan["metadata"]["modules"]) == 5

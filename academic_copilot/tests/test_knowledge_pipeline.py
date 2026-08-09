"""测试：Multi-Major Knowledge Pipeline（Commit 12 Step 6，12.1 API 适配 / 12.2 入口）。

覆盖（≥30）：parser 六类识别（mandatory/optional/track/practice/certificate/unknown）/
课程对解析 / malformed JSON / 缺 major / 空方案 / generator schema / metadata /
ADE loader 兼容 / 确定性 hash / seed exact alias / 全半角归一化 / ordinal 候选 /
无成绩单 warning / candidates 不自动写入 / coverage 计算 / coverage+seed /
CLI preview / CLI build / CLI audit / kernel / MCP / 英语回归 / 护理回归 /
12.2 generate_plan 正式入口（旧 schema 兼容 / metadata / 别名等价 / 确定性 /
写盘可被旧 loader 读取 / 空方案骨架 / plan+seed 链路 / seed 输出字段形状）。

公共 API 统一为 CurriculumModel（parse_training_program 返回值，学分经
module.metadata["course_credits"] 携带）。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.curriculum.model import ModuleType  # noqa: E402
from academic_copilot.knowledge_pipeline.coverage import build_coverage_report  # noqa: E402
from academic_copilot.knowledge_pipeline.model import (  # noqa: E402
    CoverageReport,
    StudentTranscript,
)
from academic_copilot.knowledge_pipeline.generator import (  # noqa: E402
    artifact_hash,
    build_plan_dict,
    collect_warnings,
    generate_ade_plan,
    generate_plan,
)
from academic_copilot.knowledge_pipeline.parser import (  # noqa: E402
    module_course_credits,
    parse_training_program,
)
from academic_copilot.knowledge_pipeline.seed_generator import generate_seed  # noqa: E402
from academic_copilot.kernel import CopilotKernel  # noqa: E402
from academic_copilot.mcp import ACADEMIC_TOOL_SPECS, AcademicToolHandler  # noqa: E402

from knowledge.ontology.repository import OntologyRepository  # noqa: E402
from student.profile import hash_student_id  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "scripts" / "knowledge_pipeline.py"
_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_ADE = _REPO / "academic-copilot-framework" / "packages" / "ade"
_ENGLISH = _FIXTURES / "program" / "english_2023.json"
_NURSING = _ADE / "data" / "plans" / "gdmru" / "护理学_2023_v1.json"
_CJ_REAL = _FIXTURES / "real" / "cj_real.json"
_ENGLISH_SEED = _ADE / "knowledge" / "ontology" / "data" / "english_seed.json"


def _course_count(curriculum) -> int:
    """全部课程名去重计数（模块序）。"""
    return len({name for m in curriculum.modules for name in m.courses})


# ── 1. parser：六类识别（无课程名硬编码）──────────────────


def _program(modules, **top):
    base = {"major": "测试专业", "grade": "2023", "total_credits": 100.0}
    base.update(top)
    base["module_groups"] = [{"group_name": "g", "modules": modules}]
    return base


def test_parser_mandatory():
    data = _program([{"name": "必修课", "type": "mandatory", "courses": [["高数", 5.0]]}])
    curriculum = parse_training_program(data)
    assert curriculum.modules[0].module_type == ModuleType.MANDATORY
    assert module_course_credits(curriculum.modules[0]) == {"高数": 5.0}  # [name, credits] 对


def test_parser_optional():
    data = _program(
        [{"name": "选修课", "type": "optional", "courses": [{"name": "音乐", "credits": 2.0}]}]
    )
    curriculum = parse_training_program(data)
    assert curriculum.modules[0].module_type == ModuleType.OPTIONAL


def test_parser_track():
    data = _program([{"name": "专业方向课", "courses": [["方向课A", 3.0]]}])
    curriculum = parse_training_program(data)
    assert curriculum.modules[0].module_type == ModuleType.TRACK  # 无 type，按模块名


def test_parser_practice():
    data = _program([{"name": "实践教学", "courses": [["毕业实习", 40.0]]}])
    curriculum = parse_training_program(data)
    assert curriculum.modules[0].module_type == ModuleType.PRACTICE


def test_parser_certificate():
    data = _program([{"name": "证书模块", "type": "certificate", "courses": []}])
    curriculum = parse_training_program(data)
    assert curriculum.modules[0].module_type == ModuleType.CERTIFICATE


def test_parser_unknown():
    data = _program([{"name": "其他模块", "courses": [["神秘课", 1.0]]}])
    curriculum = parse_training_program(data)
    assert curriculum.modules[0].module_type == ModuleType.UNKNOWN  # 保留在模型中
    assert any("UNKNOWN" in w for w in collect_warnings(curriculum))  # 生成侧提示


def test_parser_course_pair_and_object():
    data = _program(
        [
            {
                "name": "必修课",
                "type": "required",
                "courses": [["高数", 5.0], {"name": "英语", "credits": 3.0}, "纯名字课"],
            }
        ]
    )
    curriculum = parse_training_program(data)
    assert module_course_credits(curriculum.modules[0]) == {
        "高数": 5.0,
        "英语": 3.0,
        "纯名字课": 0.0,
    }


# ── 2. parser：异常与边界 ────────────────────────────────


def test_parser_malformed_json(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON"):
        parse_training_program(bad)


def test_parser_missing_major(tmp_path):
    no_major = tmp_path / "nomajor.json"
    no_major.write_text(json.dumps({"grade": "2023"}), encoding="utf-8")
    with pytest.raises(ValueError, match="major"):
        parse_training_program(no_major)


def test_parser_empty_program():
    curriculum = parse_training_program(_program([]))
    assert curriculum.modules == ()
    assert any("空方案" in w for w in collect_warnings(curriculum))
    # 空方案仍可生成合法 plan（结构兼容）
    plan = build_plan_dict(curriculum)
    assert plan["module_groups"] == []


# ── 3. generator：schema / metadata / loader 兼容 ─────────


def test_generator_schema():
    curriculum = parse_training_program(_ENGLISH)
    plan = build_plan_dict(curriculum)
    assert plan["ir_version"] == "1.0.0"
    assert plan["school"]["code"] == "gdmru"
    assert plan["major"]["name"] == "英语(050201)"
    assert plan["total_credits"] == 124.0
    course = plan["module_groups"][0]["modules"][0]["courses"][0]
    for key in (
        "code",
        "code_status",
        "name",
        "credits",
        "type",
        "exam_type",
        "semester",
        "raw_name",
        "ast_confidence",
    ):
        assert key in course  # IR 课程结构完整


def test_generator_metadata():
    curriculum = parse_training_program(_ENGLISH)
    plan = build_plan_dict(curriculum)
    assert plan["metadata"]["semantic_version"] == "1"
    types = {m["type"] for m in plan["metadata"]["modules"]}
    assert types == {t.value for t in ModuleType} - {"UNKNOWN"}
    # metadata.modules 可直接被 kernel 语义层消费（{name,type,credits,courses}）
    assert "courses" in plan["metadata"]["modules"][0]


def test_generator_loader_compat():
    """生成的 plan 可被 ADE ontology loader 消费（canonical 全量注册）。"""
    curriculum = parse_training_program(_ENGLISH)
    plan = build_plan_dict(curriculum)
    ontology = OntologyRepository.from_program_dict(plan)
    assert ontology.stats()["canonical_count"] == 109  # 与人工产物课程数一致


# ── 4. 确定性 ────────────────────────────────────────────


def test_deterministic_hash():
    c1 = parse_training_program(_ENGLISH)
    c2 = parse_training_program(_ENGLISH)
    assert artifact_hash(build_plan_dict(c1)) == artifact_hash(build_plan_dict(c2))


def test_deterministic_write(tmp_path):
    curriculum = parse_training_program(_ENGLISH)
    out1 = tmp_path / "a.json"
    out2 = tmp_path / "b.json"
    _, artifacts = generate_ade_plan(curriculum, output_path=out1)
    _, artifacts2 = generate_ade_plan(curriculum, output_path=out2)
    assert out1.read_bytes() == out2.read_bytes()  # 同输入同输出（无时间戳）
    assert artifacts.artifact_hash == artifacts2.artifact_hash
    assert artifacts.major == "英语(050201)"  # GeneratedArtifacts.major


# ── 12.2 generate_plan 正式入口 ────────────────────────


def test_generate_plan_old_schema():
    """generate_plan 输出保持旧 ADE schema：major / total_credits / module_groups 可读。"""
    curriculum = parse_training_program(_ENGLISH)
    plan, artifacts = generate_plan(curriculum)
    assert plan["major"]["name"] == "英语(050201)"  # old loader 读 major
    assert plan["total_credits"] == 124.0
    assert plan["module_groups"]  # old loader 读 module_groups 注册 canonical
    assert artifacts.major == "英语(050201)"


def test_generate_plan_metadata_exists():
    """12.2 spec：plan 增加 metadata{semantic_version:"1", modules}。"""
    curriculum = parse_training_program(_ENGLISH)
    plan, _ = generate_plan(curriculum)
    assert plan["metadata"]["semantic_version"] == "1"
    assert plan["metadata"]["modules"]
    first = plan["metadata"]["modules"][0]
    for key in ("name", "type", "credits", "courses"):
        assert key in first  # kernel 语义层消费结构


def test_generate_plan_alias_equivalence():
    """generate_plan 与 generate_ade_plan（12.1 别名）输出完全一致。"""
    c1 = parse_training_program(_ENGLISH)
    c2 = parse_training_program(_ENGLISH)
    plan1, arts1 = generate_plan(c1)
    plan2, arts2 = generate_ade_plan(c2)
    assert plan1 == plan2
    assert arts1.artifact_hash == arts2.artifact_hash


def test_generate_plan_deterministic():
    """12.2 spec：同输入 → 同输出（确定性，无时间戳）。"""
    c1 = parse_training_program(_ENGLISH)
    c2 = parse_training_program(_ENGLISH)
    assert generate_plan(c1)[1].artifact_hash == generate_plan(c2)[1].artifact_hash


def test_generate_plan_write_old_loader_reads(tmp_path):
    """写盘产物可被旧 loader（OntologyRepository.from_program_dict）读取。"""
    curriculum = parse_training_program(_ENGLISH)
    out = tmp_path / "plan.json"
    _, artifacts = generate_plan(curriculum, output_path=out)
    assert out.exists()
    ontology = OntologyRepository.from_program_dict(json.loads(out.read_text(encoding="utf-8")))
    assert ontology.stats()["canonical_count"] == 109  # 与人工产物课程数一致
    assert artifacts.artifact_hash  # 确定性哈希随产物


def test_generate_plan_empty_program_metadata():
    """空方案：module_groups=[] 但 metadata 骨架仍在（semantic_version="1"）。"""
    curriculum = parse_training_program(_program([]))
    plan, _ = generate_plan(curriculum)
    assert plan["module_groups"] == []
    assert plan["metadata"]["semantic_version"] == "1"
    assert plan["metadata"]["modules"] == []


def test_generate_plan_then_seed_alias():
    """generate_plan + generate_seed 链路：归一化等价（体育（一）↔ 体育(一)）→ alias。"""
    data = _program([{"name": "必修课", "type": "required", "courses": [["体育（一）", 1.0]]}])
    curriculum = parse_training_program(data)
    plan, _ = generate_plan(curriculum)
    seed = generate_seed(curriculum, transcript_items=[{"kcmc": "体育(一)"}])
    assert plan["metadata"]["modules"][0]["courses"] == ["体育（一）"]
    alias = seed.aliases[0]
    assert alias.alias == "体育(一)"
    assert alias.canonical_course == "体育（一）"
    assert alias.confidence == 0.9


def test_seed_output_shape():
    """12.2 spec：seed 输出 {course, alias, confidence, source}——course 即 canonical_course。"""
    data = _program([{"name": "必修课", "type": "required", "courses": [["体育（一）", 1.0]]}])
    curriculum = parse_training_program(data)
    seed = generate_seed(curriculum, transcript_items=[{"kcmc": "体育(一)"}])
    d = seed.aliases[0].to_dict()
    for key in ("alias", "canonical_course", "confidence", "source"):
        assert key in d
    assert d["canonical_course"] == "体育（一）"  # course 键 = canonical_course（ADE loader 消费）


# ── 5. seed 生成 ─────────────────────────────────────────


def test_seed_exact_alias():
    """归一化等价（全半角括号）→ aliases（confidence 0.9）。"""
    data = _program([{"name": "必修课", "type": "required", "courses": [["体育（一）", 1.0]]}])
    curriculum = parse_training_program(data)
    seed = generate_seed(curriculum, transcript_items=[{"kcmc": "体育(一)"}])
    assert seed.aliases
    alias = seed.aliases[0]
    assert alias.alias == "体育(一)"
    assert alias.canonical_course == "体育（一）"
    assert alias.confidence == 0.9
    assert alias.source == "real_transcript"


def test_alias_normalize_fullhalf():
    """体育（一）↔ 体育(一)：全角括号 → 半角归一化等价。"""
    from knowledge.ontology.normalizer import normalize_course_name

    assert normalize_course_name("体育（一）") == normalize_course_name("体育(一)")


def test_seed_ordinal_candidate():
    """序号括号变体（体育(一)→体育）→ 确定性候选（0.85），不自动写入。"""
    data = _program([{"name": "必修课", "type": "required", "courses": [["体育", 4.0]]}])
    curriculum = parse_training_program(data)
    seed = generate_seed(curriculum, transcript_items=[{"kcmc": "体育(一)"}, {"kcmc": "体育(二)"}])
    assert seed.aliases == ()  # 序号变体不进 aliases
    ordinal = [c for c in seed.candidates if c.source == "ordinal_variant"]
    assert len(ordinal) == 2
    assert ordinal[0].confidence == 0.85
    assert ordinal[0].canonical_course == "体育"


def test_seed_no_transcript_warning():
    curriculum = parse_training_program(
        _program([{"name": "必修课", "type": "required", "courses": []}])
    )
    seed = generate_seed(curriculum)
    assert seed.aliases == ()
    assert seed.candidates == ()
    assert any("成绩单" in w for w in seed.warnings)  # 不臆造别名


def test_seed_not_auto_write(tmp_path):
    """candidates 绝不写入 seed 文件（只展示待人工确认）。"""
    data = _program([{"name": "必修课", "type": "required", "courses": [["体育", 4.0]]}])
    curriculum = parse_training_program(data)
    out = tmp_path / "seed.json"
    generate_seed(curriculum, transcript_items=[{"kcmc": "体育(一)"}], output_path=out)
    assert not out.exists()  # 无 aliases（仅 candidates）→ 不产出 seed 文件


# ── 6. coverage ──────────────────────────────────────────


def test_coverage_calculation():
    data = _program(
        [{"name": "必修课", "type": "required", "courses": [["高数", 5.0], ["英语", 3.0]]}]
    )
    curriculum = parse_training_program(data)
    report = build_coverage_report(
        curriculum, transcript_items=[{"kcmc": "高数"}, {"kcmc": "物理"}, {"kcmc": "英语"}]
    )
    assert report.program_courses == 2
    assert report.transcript_courses == 3
    assert report.matched_courses == 2
    assert report.coverage_rate == round(2 / 3, 4)
    assert [u["name"] for u in report.unmatched_courses] == ["物理"]


def test_coverage_with_seed():
    """已有低风险 aliases 提升匹配（英语真实样本 38 → 42）。"""
    curriculum = parse_training_program(_ENGLISH)
    transcript = json.loads(_CJ_REAL.read_text(encoding="utf-8"))["data"]["items"]
    plain = build_coverage_report(curriculum, transcript_items=transcript)
    seed = json.loads(_ENGLISH_SEED.read_text(encoding="utf-8"))
    boosted = build_coverage_report(
        curriculum, transcript_items=transcript, seed_aliases=seed["aliases"]
    )
    assert plain.matched_courses == 38  # 与 adapter 文档「归一化命中 38 门」一致
    assert boosted.matched_courses == 42
    assert boosted.coverage_rate == round(42 / 51, 4)


# ── 12.3 coverage 复用 CourseAttribution ─────────────────


def _tiny_curriculum():
    return parse_training_program(
        _program(
            [
                {
                    "name": "必修课",
                    "type": "required",
                    "courses": [["高数", 5.0], ["体育（一）", 1.0], ["英语", 3.0]],
                }
            ]
        )
    )


def test_coverage_exact_match():
    """exact：成绩单课程名与方案完全一致 → 命中。"""
    report = build_coverage_report(
        _tiny_curriculum(), transcript=StudentTranscript(course_names=("高数",))
    )
    assert isinstance(report, CoverageReport)
    assert report.matched_courses == 1
    assert report.coverage_rate == 1.0
    assert report.unmatched_courses == ()


def test_coverage_alias_match():
    """alias：seed aliases 提升（体育(一) → 体育，序号括号非归一化等价 → L3 别名）。"""
    curriculum = parse_training_program(
        _program([{"name": "必修课", "type": "required", "courses": [["体育", 4.0]]}])
    )
    plain = build_coverage_report(
        curriculum, transcript=StudentTranscript(course_names=("体育(一)",))
    )
    boosted = build_coverage_report(
        curriculum,
        transcript=StudentTranscript(course_names=("体育(一)",)),
        seed_aliases=[{"alias": "体育(一)", "canonical_course": "体育"}],
    )
    assert plain.matched_courses == 0  # 序号括号不是归一化等价 → L4 未命中
    assert boosted.matched_courses == 1  # L3 别名命中
    assert boosted.coverage_rate == 1.0


def test_coverage_normalize_fullhalf():
    """normalize：全角括号 vs 半角括号（体育（一）↔ 体育(一)）→ 归一化等价命中。"""
    report = build_coverage_report(
        _tiny_curriculum(), transcript=StudentTranscript(course_names=("体育(一)",))
    )
    assert report.matched_courses == 1  # L2 归一化（复用 attribution.normalize_name）


def test_coverage_unmatched():
    """unmatched：方案中不存在的课程 → unmatched_courses 含原因。"""
    report = build_coverage_report(
        _tiny_curriculum(), transcript=StudentTranscript(course_names=("量子力学", "高数"))
    )
    assert report.matched_courses == 1
    assert len(report.unmatched_courses) == 1
    assert report.unmatched_courses[0]["name"] == "量子力学"
    assert report.unmatched_courses[0]["reason"] == "no_plan_match"


def test_coverage_empty_transcript():
    """empty：无成绩单 → coverage_rate=None（不除零），matched=0。"""
    report = build_coverage_report(_tiny_curriculum())
    assert report.transcript_courses == 0
    assert report.matched_courses == 0
    assert report.coverage_rate is None
    assert report.unmatched_courses == ()


def test_coverage_duplicate_transcript():
    """duplicate：成绩单重复课程只计一次命中（归一化去重）。"""
    report = build_coverage_report(
        _tiny_curriculum(),
        transcript=StudentTranscript(course_names=("高数", "高数", "高数")),
    )
    assert report.transcript_courses == 3
    assert report.matched_courses == 1  # 去重后命中 1
    assert report.coverage_rate == round(1 / 3, 4)


def test_coverage_english_regression():
    """english：真实英语方案 + 真实成绩单 → 38 命中（与 adapter 文档一致）。"""
    curriculum = parse_training_program(_ENGLISH)
    items = json.loads(_CJ_REAL.read_text(encoding="utf-8"))["data"]["items"]
    transcript = StudentTranscript.from_items(items)
    report = build_coverage_report(curriculum, transcript=transcript)
    assert report.major == "英语(050201)"
    assert report.program_courses == 109
    assert report.transcript_courses == 51
    assert report.matched_courses == 38
    assert report.coverage_rate == round(38 / 51, 4)


def test_coverage_nursing_regression():
    """nursing：真实护理方案 + 抽样成绩单 → 全命中（不破坏既有专业）。"""
    curriculum = parse_training_program(_NURSING)
    names = tuple(
        sorted({name for m in curriculum.modules for name in m.courses})[:5]
    )
    report = build_coverage_report(curriculum, transcript=StudentTranscript(course_names=names))
    assert report.major == "护理学"
    assert report.matched_courses == 5
    assert report.coverage_rate == 1.0
    assert report.unmatched_courses == ()


def test_coverage_report_hash():
    """hash：同输入 → 同 report_hash；内容变化 → 哈希变化。"""
    t = StudentTranscript(course_names=("高数", "英语"))
    c = _tiny_curriculum()
    r1 = build_coverage_report(c, transcript=t)
    r2 = build_coverage_report(c, transcript=t)
    assert r1.report_hash == r2.report_hash
    assert len(r1.report_hash) == 64  # sha256 hex
    r3 = build_coverage_report(c, transcript=StudentTranscript(course_names=("高数",)))
    assert r3.report_hash != r1.report_hash


def test_coverage_report_schema():
    """CoverageReport 字段：major / program_courses / matched_courses / coverage_rate / unmatched。"""
    report = build_coverage_report(
        _tiny_curriculum(), transcript=StudentTranscript(course_names=("高数",))
    )
    d = report.to_dict()
    for key in ("major", "program_courses", "matched_courses", "coverage_rate", "unmatched_courses"):
        assert key in d
    assert d["report_hash"] == report.report_hash  # to_dict 与对象一致


def test_coverage_student_transcript_forms():
    """StudentTranscript.from_items：兼容 cj dict / str / course 对象三种形态。"""
    t = StudentTranscript.from_items([{"kcmc": "高数"}, "英语", {"name": "体育（一）"}])
    assert t.course_names == ("高数", "英语", "体育（一）")
    report = build_coverage_report(_tiny_curriculum(), transcript=t)
    assert report.matched_courses == 3
    assert report.coverage_rate == 1.0


# ── 7. CLI ───────────────────────────────────────────────


def test_cli_preview(tmp_path):
    """preview：只显示，不写任何文件。"""
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), "preview", str(_ENGLISH)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(_REPO),
    )
    assert proc.returncode == 0, proc.stderr
    assert "英语(050201)" in proc.stdout
    assert "未写盘" in proc.stdout
    assert list(tmp_path.iterdir()) == []  # 无产物


def test_cli_build(tmp_path):
    out_dir = tmp_path / "out"
    proc = subprocess.run(
        [
            sys.executable,
            str(_SCRIPT),
            "build",
            str(_ENGLISH),
            "--out-dir",
            str(out_dir),
            "--transcript",
            str(_CJ_REAL),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(_REPO),
    )
    assert proc.returncode == 0, proc.stderr
    assert "ADE plan" in proc.stdout
    assert "coverage" in proc.stdout
    plans = list(out_dir.glob("*_v1.json"))
    assert len(plans) == 1
    plan = json.loads(plans[0].read_text(encoding="utf-8"))
    assert plan["major"]["name"] == "英语(050201)"
    assert plan["metadata"]["semantic_version"] == "1"
    # 归一化等价别名（综合英语(Ⅰ)→综合英语（Ⅰ）等）自动写入 seed；序号/模糊变体仅候选
    seeds = list(out_dir.glob("*_seed.json"))
    assert len(seeds) == 1
    seed_data = json.loads(seeds[0].read_text(encoding="utf-8"))
    assert len(seed_data["aliases"]) == 7
    assert seed_data["aliases"][0]["confidence"] == 0.9
    assert "候选(待确认)" in proc.stdout  # 序号/模糊变体仅展示待人工确认


def test_cli_audit(tmp_path):
    proc = subprocess.run(
        [
            sys.executable,
            str(_SCRIPT),
            "audit",
            str(_ENGLISH),
            "--transcript",
            str(_CJ_REAL),
            "--seed",
            str(_ENGLISH_SEED),
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=str(_REPO),
    )
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["matched_courses"] == 42
    assert report["coverage_rate"] == round(42 / 51, 4)


# ── 8. kernel / MCP（只读，不影响业务）───────────────────


class _FakeCjTool:
    def execute(self, session=None, **kwargs):
        items = json.loads(_CJ_REAL.read_text(encoding="utf-8"))["data"]["items"]
        return {"ok": True, "data": {"items": list(items)}}


class _FakeGrxxTool:
    def execute(self, session=None, **kwargs):
        return {
            "ok": True,
            "data": json.loads((_FIXTURES / "real" / "grxx_real.json").read_text(encoding="utf-8")),
        }


def test_kernel_pipeline_status(tmp_path_factory):
    kernel = CopilotKernel.build(
        plans_dir=_FIXTURES / "program",
        knowledge_db=str(tmp_path_factory.mktemp("kb") / "kb.sqlite"),
        ontology_seed=None,
        rules_json_path=None,
        state_db=str(tmp_path_factory.mktemp("state") / "state.sqlite"),
        cj_tool=_FakeCjTool(),
        grxx_tool=_FakeGrxxTool(),
        enforce_knowledge_gate=False,
    )
    status = kernel.get_pipeline_status()
    assert status["program_count"] == 1  # fixtures/program 仅英语
    prog = status["programs"][0]
    assert prog["major"] == "英语(050201)"
    assert prog["total_credits"] == 124.0
    assert prog["course_count"] == 109
    assert prog["semantic_version"] == "1"
    assert prog["metadata_coverage"] == 1.0  # (90+34)/124

    # 12.4 聚合视图：majors / versions / coverage（只读 artifact metadata）
    assert status["majors"] == ["英语(050201)"]
    assert status["versions"] == {"英语(050201)": "2023"}
    assert status["coverage"] == {"英语(050201)": 1.0}

    # 只读：get_status 链路不受影响（fixture 学生仍 FAIL）
    status_response = kernel.get_status(hash_student_id("2023010001"))
    assert status_response.decision.get("status") == "FAIL"


def test_mcp_pipeline_status():
    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_knowledge_pipeline_status"
    )
    assert "required" not in spec["inputSchema"]

    class _FakeKernel:
        def get_pipeline_status(self):
            return {
                "program_count": 1,
                "programs": [
                    {
                        "major": "英语(050201)",
                        "grade": "2023",
                        "total_credits": 124.0,
                        "course_count": 109,
                        "semantic_version": "1",
                        "metadata_coverage": 1.0,
                    }
                ],
                "majors": ["英语(050201)"],
                "versions": {"英语(050201)": "2023"},
                "coverage": {"英语(050201)": 1.0},
            }

    handler = AcademicToolHandler(_FakeKernel())
    result = handler.call("academic.get_knowledge_pipeline_status", {})
    assert result["ok"] is True
    assert result["data"]["program_count"] == 1
    assert result["data"]["programs"][0]["major"] == "英语(050201)"
    assert result["data"]["programs"][0]["metadata_coverage"] == 1.0
    # 12.4：majors / versions / coverage 透传
    assert result["data"]["majors"] == ["英语(050201)"]
    assert result["data"]["versions"] == {"英语(050201)": "2023"}
    assert result["data"]["coverage"] == {"英语(050201)": 1.0}


# ── 12.5 全量验收：英语迁移一致性 + 护理无英语逻辑 ────────

_BASELINE_ENGLISH_PLAN = _ADE / "data" / "plans" / "english" / "英语_2023_v1.json"


def _baseline_english_plan() -> dict:
    return json.loads(_BASELINE_ENGLISH_PLAN.read_text(encoding="utf-8"))


def _plan_course_set(plan: dict) -> set[str]:
    return {
        c["name"]
        for mg in plan.get("module_groups", [])
        for m in mg.get("modules", [])
        for c in m.get("courses", [])
    }


def test_12_5_english_plan_consistency():
    """英语迁移：pipeline 生成 plan 与基线英语_2023_v1.json 课程集/元数据一致。"""
    baseline = _baseline_english_plan()
    plan, _ = generate_plan(parse_training_program(_ENGLISH))
    assert _plan_course_set(plan) == _plan_course_set(baseline)  # 109 门零差异
    assert plan["major"]["code"] == baseline["major"]["code"] == "050201"
    assert plan["college"] == baseline["college"] == {"name": "外国语学院"}
    assert plan["degree"] == baseline["degree"] == "文学学士"
    assert plan["special_requirements"] == baseline.get("special_requirements") or []
    assert plan["warnings"] == baseline.get("warnings") or []
    # metadata.modules 语义一致（模块名/类型/课程清单）
    plan_mods = {m["name"]: (m["type"], tuple(m["courses"])) for m in plan["metadata"]["modules"]}
    base_mods = {m["name"]: (m["type"], tuple(m["courses"])) for m in baseline["metadata"]["modules"]}
    assert set(plan_mods) == set(base_mods)
    for name in plan_mods:
        assert set(plan_mods[name][1]) == set(base_mods[name][1])  # 课程清单一致


def test_12_5_english_seed_migration_path():
    """英语迁移：基线 english_seed 4 条人工别名全部落在 pipeline candidates（人工确认即重建）。"""
    curriculum = parse_training_program(_ENGLISH)
    items = json.loads(_CJ_REAL.read_text(encoding="utf-8"))["data"]["items"]
    seed = generate_seed(curriculum, transcript_items=items)
    baseline = json.loads(_ENGLISH_SEED.read_text(encoding="utf-8"))["aliases"]
    candidate_map = {c.alias: c.canonical_course for c in seed.candidates}
    for item in baseline:
        assert item["alias"] in candidate_map  # 基线别名可经人工确认重建
        assert candidate_map[item["alias"]] == item["canonical_course"]


def test_12_5_nursing_no_english_logic():
    """护理回归：pipeline 对护理方案无英语专用逻辑（课程集与基线一致）。"""
    baseline = json.loads(_NURSING.read_text(encoding="utf-8"))
    plan, _ = generate_plan(parse_training_program(_NURSING))
    assert _plan_course_set(plan) == _plan_course_set(baseline)  # 55 门零差异
    assert plan["major"]["name"] == "护理学"
    assert plan["college"] == {"name": "护理学院"}
    # 护理基线无 metadata（人工旧产物）——pipeline 生成是增强而非回归
    assert "metadata" not in baseline
    assert plan["metadata"]["semantic_version"] == "1"
    assert plan["metadata"]["modules"]


def test_12_5_english_coverage_consistent():
    """英语迁移：coverage 38/51 与 adapter 文档一致（pipeline 复算）。"""
    curriculum = parse_training_program(_ENGLISH)
    items = json.loads(_CJ_REAL.read_text(encoding="utf-8"))["data"]["items"]
    report = build_coverage_report(
        curriculum, transcript=StudentTranscript.from_items(items)
    )
    assert report.matched_courses == 38
    assert report.coverage_rate == round(38 / 51, 4)


# ── 9. 英语 / 护理回归（对既有专业零破坏）─────────────────


def test_english_regression():
    curriculum = parse_training_program(_ENGLISH)
    assert curriculum.major == "英语(050201)"
    assert curriculum.total_credits == 124.0
    assert _course_count(curriculum) == 109  # 与人工产物课程数一致
    types = {m.module_type for m in curriculum.modules}
    assert types == {
        ModuleType.MANDATORY,
        ModuleType.OPTIONAL,
        ModuleType.TRACK,
        ModuleType.PRACTICE,
        ModuleType.CERTIFICATE,
    }  # metadata 细分 1:1 迁移
    # 模块学分合计与总学分一致（必修 90 + 选修 34）
    assert sum(m.required_credits for m in curriculum.modules) == 124.0
    warnings = collect_warnings(curriculum)
    assert not any("UNKNOWN" in w for w in warnings)  # 全部模块已分类
    assert not any("空方案" in w for w in warnings)


def test_nursing_regression():
    curriculum = parse_training_program(_NURSING)
    assert curriculum.major == "护理学"
    assert curriculum.total_credits == 185.0
    assert _course_count(curriculum) == 55  # 与 adapter 文档记录一致
    assert len(curriculum.modules) == 17
    types = {m.module_type for m in curriculum.modules}
    assert ModuleType.MANDATORY in types
    assert ModuleType.PRACTICE in types
    warnings = collect_warnings(curriculum)
    assert not any("UNKNOWN" in w for w in warnings)  # 全部模块已分类
    assert not any("空方案" in w for w in warnings)

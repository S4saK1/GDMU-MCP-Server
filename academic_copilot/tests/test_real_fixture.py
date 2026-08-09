"""真实数据形态回归测试（Commit 4）。

fixtures/real/ 下的 JSON 按文档记录的正方教务真实字段结构构造（值已脱敏），
覆盖全部边界形态：
  cj：数字 85 / 字符串 "85" / 等级 "优秀"/"合格" / 占位符 "--"
  xf：3 / "3" / "3.0" / "--"
  xq："2023-2024-1" / "2023-20242" / "20242"
  重复课程：内科护理学 58 → 78（同课同学期，保留最高有效成绩）

验证：真实数据转换 → StudentProfile → Kernel.get_status 全链路。
"""

import json
from pathlib import Path

import pytest

from academic_copilot.bridge import (
    CjDataSource,
    GrxxDataSource,
    build_student_profile,
    dedupe_courses,
    _convert_items,
)
from academic_copilot.kernel import CopilotKernel

from student.profile import hash_student_id  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]
_ADE = _REPO / "academic-copilot-framework" / "packages" / "ade"
_ACF = _REPO / "academic-copilot-framework"

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "real"
_PLANS_DIR = _ADE / "data" / "plans" / "gdmru"
_SEED_PATH = _ADE / "knowledge" / "ontology" / "data" / "nursing_seed.json"
_RULES_PATH = _ACF / "validation" / "benchmarks" / "product_v1" / "rules.json"

_SEMESTER_FILES = {
    (2023, 3): "cj_2023_1.json",
    (2023, 12): "cj_2023_2.json",
    (2024, 3): "cj_2024_1.json",
    (2024, 12): "cj_2024_2.json",
}


def _load_json(name: str) -> dict:
    return json.loads((_FIXTURES / name).read_text(encoding="utf-8"))


def _all_raw_items() -> list[dict]:
    """合并 4 个学期 fixture 的全部原始成绩条目。"""
    items = []
    for fname in _SEMESTER_FILES.values():
        items.extend(_load_json(fname)["data"]["items"])
    return items


class FixtureCjTool:
    """CjTool stub：按 (xnm, xqm) 返回对应学期 fixture；记录调用次数。"""

    def __init__(self):
        self._items = {}
        for (xnm, xqm), fname in _SEMESTER_FILES.items():
            self._items[(xnm, xqm)] = _load_json(fname)["data"]["items"]
        self.fetch_count = 0
        self.calls = []

    def execute(self, session=None, **kwargs):
        self.fetch_count += 1
        xnm, xqm = kwargs.get("xnm"), kwargs.get("xqm")
        self.calls.append((xnm, xqm))
        return {"ok": True, "data": {"items": list(self._items.get((xnm, xqm), []))}}


class FixtureGrxxTool:
    """GrxxTool stub：返回 grxx.json；记录调用次数。"""

    def __init__(self):
        self._data = _load_json("grxx.json")
        self.fetch_count = 0

    def execute(self, session=None, **kwargs):
        self.fetch_count += 1
        return {"ok": True, "data": self._data}


def _build_kernel(tmp_path_factory):
    kb_db = str(tmp_path_factory.mktemp("kb") / "kb.sqlite")
    state_db = str(tmp_path_factory.mktemp("state") / "state.sqlite")
    return CopilotKernel.build(
        plans_dir=_PLANS_DIR,
        knowledge_db=kb_db,
        ontology_seed=_SEED_PATH,
        rules_json_path=str(_RULES_PATH),
        state_db=state_db,
        cj_tool=FixtureCjTool(),
        grxx_tool=FixtureGrxxTool(),
        enforce_knowledge_gate=False,
    )


# ── Test 1：真实成绩转换 ────────────────────────────────────


def test_fixture_courses_non_empty():
    courses = [_convert_items(raw) for raw in _all_raw_items()]
    assert len(courses) == 18  # 原始条目数
    deduped = dedupe_courses(courses)
    assert len(deduped) == 17  # 内科护理学 58/78 去重为 1


def test_fixture_grade_edge_forms():
    courses = {c.course_name: c for c in (_convert_items(r) for r in _all_raw_items())}

    # 字符串成绩 "85" → 85.0
    assert courses["军事理论"].grade == 85.0
    # 数字成绩 82 → 82.0
    assert courses["思想道德与法治"].grade == 82.0
    # 等级 "合格" → is_passed True
    assert courses["形势与政策"].grade_level == "合格"
    assert courses["形势与政策"].is_passed is True
    # 占位符 "--" → 无成绩、未通过、无等级残留
    assert courses["医学统计学"].grade is None
    assert courses["医学统计学"].grade_level is None
    assert courses["医学统计学"].is_passed is False


def test_fixture_credit_forms():
    courses = {c.course_name: c for c in (_convert_items(r) for r in _all_raw_items())}

    assert courses["大学英语(Ⅰ)"].credits == 3.0  # int 3
    assert courses["护理心理学"].credits == 2.0  # "2"
    assert courses["生理学"].credits == 4.0  # "4.0"
    assert courses["音乐欣赏"].credits == 0.0  # "--" → 0.0


def test_fixture_semester_normalized():
    courses = {c.course_name: c for c in (_convert_items(r) for r in _all_raw_items())}

    assert courses["毛泽东思想和中国特色社会主义理论体系概论"].semester == "2023-2024-2"  # "2023-20242"
    assert courses["护理研究"].semester == "2024-2025-2"  # "20242"
    assert courses["毕业实习"].semester == "2024-2025-2"
    assert courses["基础护理学(Ⅰ)"].semester == "2023-2024-1"  # 规范格式原样


def test_fixture_duplicate_keeps_highest():
    internal = [c for c in (_convert_items(r) for r in _all_raw_items()) if c.course_name == "内科护理学"]
    assert len(internal) == 2  # 58 与 78
    deduped = dedupe_courses(internal)
    assert len(deduped) == 1
    assert deduped[0].grade == 78.0


# ── Test 2：StudentProfile ──────────────────────────────────


def test_fixture_profile_has_hash():
    grxx = _load_json("grxx.json")
    profile = build_student_profile(_all_raw_items(), grxx)

    assert profile.student_id_hash  # 存在
    assert len(profile.student_id_hash) == 64  # SHA-256 hex
    assert profile.student_id_hash != grxx["xh"]  # 不保留明文学号
    assert profile.major == "护理学"
    assert profile.grade == "2023"
    assert profile.credits_earned > 0
    assert len(profile.completed_courses) == 17


# ── Test 3：Kernel 全链路（fixture 数据源）─────────────────


@pytest.fixture(scope="module")
def kernel(tmp_path_factory):
    return _build_kernel(tmp_path_factory)


def test_kernel_get_status_with_real_fixture(kernel):
    student_hash = hash_student_id("2023010001")
    response = kernel.get_status(student_hash)

    assert response.summary
    assert response.evidence
    assert response.response_hash
    assert response.decision.get("status") in ("PASS", "FAIL")
    assert response.facts


def test_second_call_cache_no_fetch(kernel):
    """第二次调用命中 state 缓存：不再访问数据源（教务）。"""
    student_hash = hash_student_id("2023010001")
    cj_tool = kernel._cj_source._tool  # FixtureCjTool 实例

    first = kernel.get_status(student_hash)
    fetch_after_first = cj_tool.fetch_count
    second = kernel.get_status(student_hash)

    assert cj_tool.fetch_count == fetch_after_first  # 第二次零抓取
    assert first.response_hash == second.response_hash  # 缓存命中结果一致


def test_response_cache_hit(kernel):
    """7.2：response_json 缓存命中 —— 不调用数据源、不重跑 ADE、hash 一致。"""
    student_hash = hash_student_id("2023010001")
    cj_tool = kernel._cj_source._tool
    grxx_tool = kernel._grxx_source._tool

    first = kernel.get_status(student_hash, refresh=True)  # 强制真实路径：抓取+ADE+保存
    cj_after = cj_tool.fetch_count
    grxx_after = grxx_tool.fetch_count
    assert cj_after > 0 and grxx_after > 0  # 首次确实发生了抓取

    second = kernel.get_status(student_hash, refresh=False)  # response 缓存命中

    assert cj_tool.fetch_count == cj_after  # 不调用 CjDataSource
    assert grxx_tool.fetch_count == grxx_after  # 不调用 GrxxDataSource
    assert first.response_hash == second.response_hash


def test_get_profile(kernel):
    """7.3：get_profile 返回 snapshot + student + academic_status（不重复查询）。"""
    student_hash = hash_student_id("2023010001")
    data = kernel.get_profile(student_hash)

    assert set(data) == {"snapshot", "student", "academic_status"}
    assert data["student"]["student_id_hash"] == student_hash
    assert data["student"]["major"] == "护理学"
    assert data["academic_status"]["status"] in ("PASS", "FAIL")
    assert data["snapshot"]["snapshot_hash"]

    # 不重复查询：get_profile 后再调 get_status 零抓取
    cj_tool = kernel._cj_source._tool
    after = cj_tool.fetch_count
    kernel.get_profile(student_hash)
    assert cj_tool.fetch_count == after


# ── 真实账号抓取回归（2026-08-08，脱敏后入库）──────────────


def test_real_grxx_list_form_conversion():
    """真实 grxx_tool 返回「中文标签 → 值」键值对列表 → 标准字段 dict。"""
    raw_list = [
        ["学号", "23211050121"],
        ["姓名", "张三"],
        ["专业名称", "英语(050201)"],
        ["年级", "2023"],
        ["学院名称", "外国语学院"],
        ["学制", "4"],
    ]

    class ListGrxxTool:
        def execute(self, session=None, **kwargs):
            return {"ok": True, "data": raw_list}

    result = GrxxDataSource(tool=ListGrxxTool()).fetch(session=None)
    assert result["xh"] == "23211050121"
    assert result["zymc"] == "英语(050201)"
    assert result["nj"] == "2023"
    assert result["jgmc"] == "外国语学院"


def test_real_cj_items_convert():
    """真实 cj 条目：kch 课程代码、xnm/xqm 推导学期、成绩/学分形态。"""
    payload = json.loads((_FIXTURES / "cj_real.json").read_text(encoding="utf-8"))
    items = payload["data"]["items"]
    assert items  # 51 条真实成绩

    courses = dedupe_courses([_convert_items(raw) for raw in items])
    assert courses

    # 学期由 xnm/xqm 推导：xnm=2025, xqm=3 → "2025-2026-1"
    first = next(iter(courses))
    assert first.semester  # 非空
    assert "-" in first.semester
    for raw in items:
        if raw.get("xnm") == 2025 and raw.get("xqm") == 3:
            assert _convert_items(raw).semester == "2025-2026-1"
            break
    else:  # 未找到该学期组合则要求至少存在 xnm 字段
        assert any("xnm" in raw for raw in items)

    # 课程代码来自 kch（真实响应无 kcdm）
    with_code = [c for c in courses if c.course_code]
    assert with_code  # 至少部分课程带 kch 代码


def test_real_profile_build():
    """真实 grxx + cj → StudentProfile（哈希身份 / 专业 / 年级）。"""
    grxx = json.loads((_FIXTURES / "grxx_real.json").read_text(encoding="utf-8"))
    items = json.loads((_FIXTURES / "cj_real.json").read_text(encoding="utf-8"))["data"]["items"]

    profile = build_student_profile(items, grxx)
    assert len(profile.student_id_hash) == 64
    assert "英语" in profile.major
    assert profile.grade == "2023"
    assert profile.completed_courses

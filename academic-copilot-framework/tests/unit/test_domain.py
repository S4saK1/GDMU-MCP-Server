"""
Unit Tests — Domain Entities & Serialization (M1)

Tests for:
- Entity creation (frozen dataclass)
- to_dict / from_dict round-trip
- ToolResponse wrapping
- SchoolProvider field mapping
"""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages"))

from domain.entities import (
    Student, Major, StudentStatus,
    Course, CourseAlias, CourseRecord, SemesterRecord, Transcript,
    Module, TrainingProgram,
    NormalizedCourse,
    GraduationRule, RuleResult,
    CreditReport, GPAReport, MatchReport, ModuleResult,
    GraduationReport, RiskFactor, RiskReport,
    Confidence, ConfidenceBreakdown, DataFreshness,
    AgentContext, DomainEvent,
)
from domain.serialization import to_dict, from_dict
from adapters.tool_schema import ToolResponse, wrap_tool_response, ERROR_CODES
from adapters.school_provider import GDMUProvider


# ============================================================
# Entity Creation Tests
# ============================================================

def test_create_student():
    s = Student(
        student_id="2023010001",
        name="张三",
        major=Major("100201K", "临床医学", "第一临床医学院", "本科", 5),
        grade="2023",
        status=StudentStatus.ENROLLED,
        enrollment_date="2023-09-01",
    )
    assert s.student_id == "2023010001"
    assert s.major.major_code == "100201K"
    assert s.status == StudentStatus.ENROLLED


def test_create_major():
    m = Major("100201K", "临床医学", "第一临床医学院", "本科", 5)
    assert m.college == "第一临床医学院"
    assert m.edu_length == 5


def test_create_course():
    c = Course("MATH1001", "高等数学A", 4.0, "考试")
    assert c.credits == 4.0
    assert c.exam_type == "考试"


def test_create_course_record():
    cr = CourseRecord(
        course_code="MATH1001",
        course_name="高等数学A",
        credits=4.0,
        score=85.0,
        grade_point=3.5,
        exam_type="正常",
        semester="2023-2024-1",
    )
    assert cr.score == 85.0
    assert cr.is_retake is False


def test_create_transcript():
    t = Transcript(
        student_id="2023010001",
        semesters=[
            SemesterRecord(
                semester_id="2023-2024-1",
                year="2023-2024",
                term=1,
                courses=[
                    CourseRecord("MATH1001", "高等数学A", 4.0, 85.0, 3.5, "正常", semester="2023-2024-1"),
                    CourseRecord("ENG1001", "大学英语I", 3.0, 78.0, 2.8, "正常", semester="2023-2024-1"),
                ],
            ),
        ],
        total_credits_earned=7.0,
    )
    assert len(t.semesters) == 1
    assert t.semesters[0].courses[0].course_code == "MATH1001"


def test_create_training_program():
    tp = TrainingProgram(
        plan_id="clinical_medicine_2023_v1",
        major_code="100201K",
        major_name="临床医学",
        college="第一临床医学院",
        grade="2023",
        version="v1",
        total_credits=210.0,
        edu_level="本科",
        edu_length=5,
        effective_from="2023-09-01",
        effective_to=None,
        modules=[
            Module("公共必修", "required", 45.0),
            Module("专业必修", "required", 60.0),
            Module("选修", "elective", 18.0),
        ],
    )
    assert tp.total_credits == 210.0
    assert len(tp.modules) == 3


def test_create_normalized_course():
    nc = NormalizedCourse(
        course_code="ENG1003",
        canonical_name="大学英语（三）",
        aliases=["大学英语Ⅲ", "大英3"],
        credits=3.0,
        module="公共必修",
        sub_module="外语类",
        matched_by="course_code",
        match_confidence=1.0,
    )
    assert nc.canonical_name == "大学英语（三）"
    assert "大英3" in nc.aliases


def test_create_graduation_report():
    gr = GraduationReport(
        student_id="2023010001",
        status="NOT_GRADUATED",
        modules=[
            ModuleResult("公共必修", "required", 45.0, 42.0, 3.0, "INCOMPLETE"),
            ModuleResult("专业必修", "required", 60.0, 60.0, 0.0, "COMPLETE"),
        ],
        total_required=210.0,
        total_earned=184.0,
        total_missing=26.0,
        confidence=0.97,
    )
    assert gr.status == "NOT_GRADUATED"
    assert gr.total_missing == 26.0
    assert len(gr.modules) == 2
    assert gr.modules[0].status == "INCOMPLETE"


def test_create_risk_report():
    rr = RiskReport(
        student_id="2023010001",
        level="MEDIUM",
        score=55.0,
        factors=[
            RiskFactor("学分缺口率", 0.40, 60, "缺口 12.4%"),
            RiskFactor("剩余学期", 0.25, 40, "剩余 2 学期"),
        ],
        confidence=0.90,
    )
    assert rr.level == "MEDIUM"
    assert len(rr.factors) == 2


def test_create_confidence():
    c = Confidence(
        overall=0.97,
        course_match=1.0,
        curriculum=0.98,
        rule=1.0,
        snapshot=0.95,
        breakdown=[
            ConfidenceBreakdown("课程匹配率 98%", 1.0, 0.35),
            ConfidenceBreakdown("培养方案有效", 0.98, 0.25),
        ],
    )
    assert c.overall == 0.97
    assert len(c.breakdown) == 2


def test_create_agent_context():
    ctx = AgentContext(
        context_id="test-uuid",
        state="IDLE",
        created_at="2026-08-04T06:30:00Z",
        student_info=Student(
            "2023010001", "张三",
            Major("100201K", "临床医学", "一院", "本科", 5),
            "2023", StudentStatus.ENROLLED, "2023-09-01",
        ),
    )
    assert ctx.state == "IDLE"
    assert ctx.student_info.name == "张三"


# ============================================================
# Serialization Round-trip Tests
# ============================================================

def test_roundtrip_student():
    original = Student(
        student_id="2023010001",
        name="张三",
        major=Major("100201K", "临床医学", "一院", "本科", 5),
        grade="2023",
        status=StudentStatus.ENROLLED,
        enrollment_date="2023-09-01",
    )
    d = to_dict(original)
    restored = from_dict(Student, d)
    assert restored.student_id == original.student_id
    assert restored.major.major_code == original.major.major_code
    assert restored.status == original.status


def test_roundtrip_transcript():
    original = Transcript(
        student_id="2023010001",
        semesters=[
            SemesterRecord(
                "2023-2024-1", "2023-2024", 1,
                [CourseRecord("MATH1001", "高等数学A", 4.0, 85.0, 3.5, "正常")],
            ),
        ],
        total_credits_earned=4.0,
    )
    d = to_dict(original)
    restored = from_dict(Transcript, d)
    assert restored.student_id == original.student_id
    assert len(restored.semesters) == 1
    assert restored.semesters[0].courses[0].course_code == "MATH1001"


def test_roundtrip_graduation_report():
    original = GraduationReport(
        student_id="2023010001",
        status="NOT_GRADUATED",
        modules=[ModuleResult("公共必修", "required", 45.0, 42.0, 3.0, "INCOMPLETE")],
        total_required=210.0,
        total_earned=184.0,
        total_missing=26.0,
    )
    d = to_dict(original)
    restored = from_dict(GraduationReport, d)
    assert restored.status == original.status
    assert restored.total_earned == original.total_earned


def test_roundtrip_confidence():
    original = Confidence(
        overall=0.97,
        course_match=1.0,
        curriculum=0.98,
        rule=1.0,
        snapshot=0.95,
        breakdown=[ConfidenceBreakdown("测试因子", 0.95, 0.5)],
    )
    d = to_dict(original)
    restored = from_dict(Confidence, d)
    assert restored.overall == 0.97
    assert restored.breakdown[0].factor == "测试因子"


def test_roundtrip_agent_context():
    original = AgentContext(
        context_id="test-uuid",
        state="ANALYZED",
        created_at="2026-08-04T06:30:00Z",
    )
    d = to_dict(original)
    restored = from_dict(AgentContext, d)
    assert restored.context_id == original.context_id
    assert restored.state == original.state


# ============================================================
# ToolResponse Tests
# ============================================================

def test_tool_response_success():
    resp = ToolResponse.success("cj_tool", {"courses": []})
    assert resp.status == "SUCCESS"
    assert resp.metadata.tool_name == "cj_tool"
    assert resp.data == {"courses": []}
    assert resp.error is None
    assert len(resp.warnings) == 0


def test_tool_response_error():
    resp = ToolResponse.error_response("cj_tool", "AUTH_EXPIRED", "登录过期", retryable=True)
    assert resp.status == "ERROR"
    assert resp.error.code == "AUTH_EXPIRED"
    assert resp.error.retryable is True
    assert resp.data is None


def test_tool_response_partial():
    resp = ToolResponse.partial(
        "xsxyqk_tool",
        {"progress": {}},
        [{"code": "DATA_INCOMPLETE", "message": "部分数据缺失", "severity": "MEDIUM"}],
    )
    assert resp.status == "PARTIAL"
    assert len(resp.warnings) == 1
    assert resp.warnings[0].severity == "MEDIUM"


def test_tool_response_to_dict():
    resp = ToolResponse.success("cj_tool", {"total": 42})
    d = resp.to_dict()
    assert d["status"] == "SUCCESS"
    assert d["metadata"]["tool_name"] == "cj_tool"
    assert d["data"]["total"] == 42


def test_wrap_success():
    result = wrap_tool_response("cj_tool", {"courses": [{"kcdm": "MATH1001"}]}, data_source="/cxkz/")
    assert result.status == "SUCCESS"
    assert result.metadata.data_source == "/cxkz/"


def test_wrap_error():
    result = wrap_tool_response("cj_tool", {
        "status": "ERROR",
        "error": {"code": "AUTH_EXPIRED", "message": "过期", "retryable": True}
    })
    assert result.status == "ERROR"
    assert result.error.code == "AUTH_EXPIRED"
    assert result.error.retryable is True


def test_wrap_partial():
    result = wrap_tool_response("xsxyqk_tool", {
        "status": "PARTIAL",
        "data": {"progress": {}},
        "warnings": [{"code": "W001", "message": "test", "severity": "LOW"}],
    })
    assert result.status == "PARTIAL"
    assert len(result.warnings) == 1


def test_error_codes_registry():
    assert "AUTH_EXPIRED" in ERROR_CODES
    assert "KB_NOT_FOUND" in ERROR_CODES
    assert "VALIDATION_FAILED" in ERROR_CODES
    msg, retry = ERROR_CODES["AUTH_EXPIRED"]
    assert "重新登录" in msg
    assert retry is True


# ============================================================
# SchoolProvider Tests
# ============================================================

def test_gdmu_config():
    provider = GDMUProvider()
    config = provider.get_config()
    assert config.school_code == "gdmru"
    assert config.gpa_formula == "weighted_average"
    assert "grades" in config.api_endpoints


def test_gdmu_field_mapping_student():
    provider = GDMUProvider()
    raw = {
        "xh": "2023010001",
        "xm": "张三",
        "zymc": "临床医学",
        "zydm": "100201K",
        "jgmc": "第一临床医学院",
        "nj": "2023",
    }
    mapped = provider.map_fields(raw)
    assert mapped["student_id"] == "2023010001"
    assert mapped["student_name"] == "张三"
    assert mapped["major"] == "临床医学"
    assert mapped["major_code"] == "100201K"


def test_gdmu_field_mapping_course():
    provider = GDMUProvider()
    raw = {
        "kcdm": "MATH1001",
        "kcmc": "高等数学A",
        "xf": "4.0",
        "cj": "85",
        "jd": "3.5",
        "kslx": "正常",
    }
    mapped = provider.map_fields(raw)
    assert mapped["course_code"] == "MATH1001"
    assert mapped["credits"] == 4.0
    assert mapped["score"] == 85.0
    assert mapped["grade_point"] == 3.5


def test_gdmu_field_mapping_partial():
    """Fields not in raw data should not appear in mapped output."""
    provider = GDMUProvider()
    raw = {"xh": "2023010001"}  # Only student_id
    mapped = provider.map_fields(raw)
    assert mapped["student_id"] == "2023010001"
    assert "student_name" not in mapped  # Not in raw


def test_gdmu_parse_semester_dashed():
    provider = GDMUProvider()
    result = provider.parse_semester("2023-2024-1")
    assert result["semester_id"] == "2023-2024-1"
    assert result["year"] == "2023-2024"
    assert result["term"] == 1


def test_gdmu_parse_semester_short():
    provider = GDMUProvider()
    result = provider.parse_semester("20231")
    assert result["semester_id"] == "2023-2024-1"
    assert result["year"] == "2023-2024"
    assert result["term"] == 1


def test_gdmu_compute_gpa():
    provider = GDMUProvider()
    courses = [
        {"grade_point": 4.0, "credits": 3.0},   # 4.0 × 3 = 12.0
        {"grade_point": 3.0, "credits": 4.0},   # 3.0 × 4 = 12.0
        {"grade_point": 2.0, "credits": 2.0},   # 2.0 × 2 = 4.0
    ]
    gpa = provider.compute_gpa(courses)
    # (12 + 12 + 4) / (3 + 4 + 2) = 28 / 9 ≈ 3.11
    assert gpa == 3.11


def test_gdmu_compute_gpa_empty():
    provider = GDMUProvider()
    assert provider.compute_gpa([]) == 0.0


def test_gdmu_compute_gpa_null_gp():
    """Courses with null grade_point should be excluded."""
    provider = GDMUProvider()
    courses = [
        {"grade_point": 4.0, "credits": 3.0},
        {"grade_point": None, "credits": 3.0},   # excluded
    ]
    gpa = provider.compute_gpa(courses)
    assert gpa == 4.0


# ============================================================
# Frozen Dataclass Immutability Tests
# ============================================================

def test_student_is_frozen():
    s = Student("2023010001", "张三", Major("100201K", "临医", "一院", "本科", 5), "2023", StudentStatus.ENROLLED, "2023-09-01")
    try:
        s.name = "李四"  # type: ignore
        assert False, "Should have raised FrozenInstanceError"
    except Exception:
        pass  # Expected — frozen dataclass


def test_major_is_frozen():
    m = Major("100201K", "临医", "一院", "本科", 5)
    try:
        m.major_name = "口腔"  # type: ignore
        assert False, "Should have raised FrozenInstanceError"
    except Exception:
        pass


if __name__ == "__main__":
    # Run all tests manually (pytest recommended for CI)
    import traceback
    tests = [
        (name, obj) for name, obj in globals().items()
        if name.startswith("test_") and callable(obj)
    ]
    passed = 0
    failed = 0
    for name, test_fn in tests:
        try:
            test_fn()
            print(f"  ✓ {name}")
            passed += 1
        except Exception as e:
            print(f"  ✗ {name}: {e}")
            traceback.print_exc()
            failed += 1
    print(f"\n{passed} passed, {failed} failed, {len(tests)} total")
    if failed > 0:
        sys.exit(1)

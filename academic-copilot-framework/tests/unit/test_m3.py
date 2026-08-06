"""M3 Tests — Validation + Curriculum Parser + CEL Engine"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages"))

from domain.entities import CourseRecord
from validation.engine import validate, ValidationResult, ValidationCheck
from validation.curriculum_parser import (
    normalize, normalize_course_record, batch_normalize,
    get_match_rate, get_unmatched, add_alias,
)
from validation.cel_engine import CELEvaluator, RuleContext, evaluate_rules
from domain.entities import GraduationRule

# ============================================================
# Validation Tests
# ============================================================

def test_validate_pass():
    r = validate({
        "student_id": "001",
        "total_credits": 7.0,
        "courses": [
            {"course_code": "M1001", "credits": 4.0, "semester": "2023-1"},
            {"course_code": "E1001", "credits": 3.0, "semester": "2023-1"},
        ],
    })
    assert r.passed is True

def test_validate_credit_mismatch():
    r = validate({
        "student_id": "001",
        "total_credits": 15.0,
        "courses": [
            {"course_code": "M1001", "credits": 4.0},
            {"course_code": "E1001", "credits": 3.0},
        ],
    })
    assert r.passed is False

def test_validate_duplicate():
    r = validate({
        "student_id": "001",
        "total_credits": 8.0,
        "courses": [
            {"course_code": "M1001", "credits": 4.0},
            {"course_code": "M1001", "credits": 4.0},
        ],
    })
    assert r.passed is False

def test_validate_anomaly():
    r = validate({
        "student_id": "001",
        "total_credits": 25.0,
        "courses": [{"course_code": "X", "credits": 25.0, "score": 150}],
    })
    assert r.passed is False

def test_validate_missing_fields():
    r = validate({"total_credits": 10})
    assert r.passed is False

# ============================================================
# Curriculum Parser Tests
# ============================================================

def test_parse_by_code():
    nc = normalize("MATH1001")
    assert nc.course_code == "MATH1001"
    assert nc.canonical_name == "高等数学A"
    assert nc.matched_by == "course_code"
    assert nc.match_confidence == 1.0

def test_parse_by_alias():
    nc = normalize("高数A")
    assert nc.course_code == "MATH1001"
    assert nc.matched_by == "alias"
    assert nc.match_confidence == 0.95

def test_parse_unmatched():
    nc = normalize("不存在的课")
    assert nc.matched_by == "unmatched"
    assert nc.match_confidence == 0.0

def test_parse_course_record():
    cr = CourseRecord("MATH1001", "高等数学A", 4.0, 85.0, 3.5, "正常")
    nc = normalize_course_record(cr)
    assert nc.course_code == "MATH1001"

def test_batch_normalize():
    courses = [
        CourseRecord("MATH1001", "高数A", 4.0, 85.0, 3.5, "正常"),
        CourseRecord("ENG1002", "大英2", 3.0, 88.0, 3.8, "正常"),
        CourseRecord("UNKNOWN", "未知课", 2.0, 70.0, 3.0, "正常"),
    ]
    results = batch_normalize(courses)
    assert len(results) == 3
    assert get_match_rate(results) == 2/3
    assert len(get_unmatched(results)) == 1

def test_add_alias():
    add_alias("TEST001", "测试课程", ["测试"], 2.0, "选修")
    nc = normalize("测试")
    assert nc.course_code == "TEST001"

# ============================================================
# CEL Engine Tests
# ============================================================

def test_cel_module_credits():
    ctx = RuleContext(modules={"公共必修": {"credits": 42.0}})
    result = CELEvaluator().evaluate('module["公共必修"].credits >= 40', ctx)
    assert result is True
    result = CELEvaluator().evaluate('module["公共必修"].credits >= 45', ctx)
    assert result is False

def test_cel_total_credits():
    ctx = RuleContext(totalCredits=160.0)
    result = CELEvaluator().evaluate('totalCredits >= 160', ctx)
    assert result is True
    result = CELEvaluator().evaluate('totalCredits >= 200', ctx)
    assert result is False

def test_cel_certificate():
    ctx = RuleContext(certificates={"CET-4": {"score": 450}})
    result = CELEvaluator().evaluate('certificate["CET-4"].score >= 425', ctx)
    assert result is True
    result = CELEvaluator().evaluate('certificate["CET-4"].score >= 500', ctx)
    assert result is False

def test_cel_all_passed():
    ctx = RuleContext(modules={"体育": {"allPassed": True}})
    result = CELEvaluator().evaluate('module["体育"].courses.allPassed', ctx)
    assert result is True
    ctx2 = RuleContext(modules={"体育": {"allPassed": False}})
    result = CELEvaluator().evaluate('module["体育"].courses.allPassed', ctx2)
    assert result is False

def test_cel_and():
    ctx = RuleContext(modules={"A": {"credits": 10}, "B": {"credits": 20}}, totalCredits=30)
    result = CELEvaluator().evaluate('module["A"].credits >= 10 && module["B"].credits >= 15', ctx)
    assert result is True

def test_cel_or():
    ctx = RuleContext(modules={"A": {"credits": 5}})
    result = CELEvaluator().evaluate('module["A"].credits >= 10 || module["A"].credits >= 3', ctx)
    assert result is True

def test_cel_neq():
    ctx = RuleContext(totalCredits=0)
    result = CELEvaluator().evaluate('totalCredits != 0', ctx)
    assert result is False

def test_evaluate_rules():
    rules = [
        GraduationRule("R001", "公共必修", 'module["公共必修"].credits >= 40', "BLOCKING"),
        GraduationRule("R002", "专业必修", 'module["专业必修"].credits >= 60', "BLOCKING"),
    ]
    ctx = RuleContext(modules={"公共必修": {"credits": 42}, "专业必修": {"credits": 55}})
    results = evaluate_rules(rules, ctx)
    assert len(results) == 2
    assert results[0].passed is True
    assert results[1].passed is False

if __name__ == "__main__":
    import traceback
    tests = [(n, o) for n, o in globals().items() if n.startswith("test_") and callable(o)]
    p = f = 0
    for n, fn in tests:
        try:
            fn(); print(f"  ✓ {n}"); p += 1
        except Exception as e:
            print(f"  ✗ {n}: {e}"); traceback.print_exc(); f += 1
    print(f"\n{p} passed, {f} failed, {len(tests)} total")
    if f: sys.exit(1)

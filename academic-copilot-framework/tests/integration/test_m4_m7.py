"""M4-M7 Integration Tests — Analyzers + Explain + Planner + Policy + Snapshot"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages"))

from domain.entities import AgentContext, Student, Major, StudentStatus, TrainingProgram, Module, Course
from domain.serialization import to_dict, from_dict

from capability.implementations import (
    GetStudentInfoImpl, GetTranscriptImpl, GetGPAImpl,
    GetTrainingProgramImpl,
)
from validation.engine import validate
from validation.curriculum_parser import batch_normalize, get_match_rate
from analyzer.implementations import (
    CreditAnalyzerImpl, GPAAnalyzerImpl, CurriculumMatcherImpl,
    GraduationAnalyzerImpl, RiskAnalyzerImpl, PlanningAnalyzerImpl,
)
from explain.engine import explain_graduation, explain_risk, explain_to_text

# ============================================================
# Build helper
# ============================================================

def build_context() -> AgentContext:
    s = GetStudentInfoImpl().execute("2023010001")
    t = GetTranscriptImpl().execute("2023010001")
    g = GetGPAImpl().execute("2023010001")
    match = CurriculumMatcherImpl().match(AgentContext("t", "READY", "2026-08-04T00:00:00Z", student_info=s, transcript=t))
    return AgentContext(
        context_id="test-m4",
        state="READY",
        created_at="2026-08-04T00:00:00Z",
        student_info=s,
        transcript=t,
        gpa=g,
        curriculum=match,
    )

# ============================================================
# Analyzer Tests
# ============================================================

def test_credit_analyzer():
    ctx = build_context()
    cr = CreditAnalyzerImpl().analyze(ctx)
    assert cr.total_earned > 0
    assert len(cr.by_module) > 0

def test_gpa_analyzer():
    ctx = build_context()
    gpa = GPAAnalyzerImpl().analyze(ctx)
    assert gpa.overall_gpa > 0
    assert len(gpa.semester_trend) > 0

def test_curriculum_matcher():
    ctx = build_context()
    mr = CurriculumMatcherImpl().match(ctx)
    assert mr.match_rate > 0

def test_graduation_analyzer():
    ctx = build_context()
    gr = GraduationAnalyzerImpl().analyze(ctx)
    assert gr.status in ("GRADUATED", "NOT_GRADUATED")
    assert gr.confidence > 0
    assert len(gr.modules) > 0

def test_risk_analyzer():
    ctx = build_context()
    rr = RiskAnalyzerImpl().analyze(ctx)
    assert rr.level in ("LOW", "MEDIUM", "HIGH", "CRITICAL")
    assert len(rr.factors) >= 3

def test_planning_analyzer():
    ctx = build_context()
    pr = PlanningAnalyzerImpl().analyze(ctx, {"action": "graduate"})
    assert pr.student_id
    assert len(pr.recommendations) > 0

# ============================================================
# Explain Engine Tests
# ============================================================

def test_explain_graduation():
    ctx = build_context()
    gr = GraduationAnalyzerImpl().analyze(ctx)
    cr = CreditAnalyzerImpl().analyze(ctx)
    rr = RiskAnalyzerImpl().analyze(ctx)
    tree = explain_graduation(gr, cr, rr)
    assert tree.root_conclusion
    assert len(tree.children) > 0

def test_explain_risk():
    ctx = build_context()
    rr = RiskAnalyzerImpl().analyze(ctx)
    tree = explain_risk(rr)
    assert tree.root_conclusion
    assert len(tree.children) > 0

def test_explain_to_text():
    ctx = build_context()
    gr = GraduationAnalyzerImpl().analyze(ctx)
    tree = explain_graduation(gr)
    text = explain_to_text(tree)
    assert "毕业分析" in text or "NOT_GRADUATED" in text or "GRADUATED" in text

# ============================================================
# Validation + Analyzer Chain Test
# ============================================================

def test_full_pipeline():
    """End-to-end: Validate → Snapshot → Analyze → Explain."""
    # Step 1: Mock raw data
    raw = {
        "student_id": "2023010001",
        "total_credits": 10.0,
        "courses": [
            {"course_code": "MATH1001", "credits": 4.0, "score": 85, "semester": "2023-2024-1"},
            {"course_code": "ENG1001", "credits": 3.0, "score": 78, "semester": "2023-2024-1"},
            {"course_code": "POL1001", "credits": 3.0, "score": 82, "semester": "2023-2024-1"},
        ],
    }
    # Step 2: Validate
    vr = validate(raw)
    assert vr.passed is True, f"Validation failed: {vr.failed_checks}"

    # Step 3: Build context
    ctx = build_context()

    # Step 4: Analyze
    gr = GraduationAnalyzerImpl().analyze(ctx)
    rr = RiskAnalyzerImpl().analyze(ctx)

    # Step 5: Explain
    tree = explain_graduation(gr, credit=None, risk=rr)
    text = explain_to_text(tree)

    # Step 6: Verify traceable output
    assert ctx.student_info.student_id == "2023010001"
    assert gr.confidence >= 0

# ============================================================
# Serialization round-trip (cross-module)
# ============================================================

def test_roundtrip_full_context():
    ctx = build_context()
    d = to_dict(ctx)
    # Verify key fields survived serialization
    assert d["context_id"] == ctx.context_id
    assert d["state"] == ctx.state
    assert d["student_info"]["student_id"] == ctx.student_info.student_id
    # Rebuild from dict — partial deserialization test
    restored = from_dict(AgentContext, d)
    assert restored.context_id == ctx.context_id
    assert restored.state == ctx.state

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

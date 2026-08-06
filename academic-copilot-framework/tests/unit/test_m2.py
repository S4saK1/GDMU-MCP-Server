"""M2 Tests — Capability + Event Bus + Cache"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages"))

from domain.entities import Student, StudentStatus
from domain.event_bus import EventBus, DomainEvent, emit, get_event_bus
from capability.cache_manager import CacheManager, CacheStore, get_cache, TTL_CONFIG
from capability.implementations import (
    GetStudentInfoImpl, GetTranscriptImpl, GetGPAImpl,
    GetTrainingProgramImpl, GetGraduationRulesImpl,
    MatchCourseImpl, CalculateCreditImpl,
    CheckGraduationImpl, AssessRiskImpl, SimulatePlanImpl,
    ValidateDataImpl, PublishEventImpl,
)
import time

# ============================================================
# Event Bus Tests
# ============================================================

def test_event_bus_subscribe_publish():
    bus = EventBus()
    received = []
    bus.subscribe("TranscriptUpdated", lambda e: received.append(e))
    event = DomainEvent(event_type="TranscriptUpdated", payload={"student_id": "001"})
    bus.publish(event)
    assert len(received) == 1
    assert received[0].payload["student_id"] == "001"

def test_event_bus_multiple_subscribers():
    bus = EventBus()
    results = []
    bus.subscribe("TranscriptUpdated", lambda e: results.append(1))
    bus.subscribe("TranscriptUpdated", lambda e: results.append(2))
    bus.publish(DomainEvent(event_type="TranscriptUpdated", payload={}))
    assert results == [1, 2]

def test_event_bus_wrong_type():
    bus = EventBus()
    received = []
    bus.subscribe("TranscriptUpdated", lambda e: received.append(e))
    bus.publish(DomainEvent(event_type="AnalysisFinished", payload={}))
    assert len(received) == 0

def test_emit_global():
    bus = get_event_bus()
    received = []
    bus.subscribe("SnapshotBuilt", lambda e: received.append(e))
    emit("SnapshotBuilt", {"ctx": "test"}, "test_source")
    assert len(received) >= 1

def test_domain_event_defaults():
    e = DomainEvent(event_type="TestEvent", payload={})
    assert e.event_id
    assert e.timestamp

# ============================================================
# Cache Tests
# ============================================================

def test_cache_set_get():
    store = CacheStore()
    store.set("key1", "value1", 60)
    assert store.get("key1") == "value1"

def test_cache_ttl_expired():
    store = CacheStore()
    store.set("key1", "value1", 0)  # Immediately expired
    time.sleep(0.01)
    assert store.get("key1") is None

def test_cache_invalidate():
    store = CacheStore()
    store.set("key1", "val", 60)
    store.invalidate("key1")
    assert store.get("key1") is None

def test_cache_invalidate_prefix():
    store = CacheStore()
    store.set("prefix:a", "val", 60)
    store.set("prefix:b", "val", 60)
    store.set("other:c", "val", 60)
    store.invalidate_prefix("prefix:")
    assert store.get("prefix:a") is None
    assert store.get("prefix:b") is None
    assert store.get("other:c") == "val"

def test_cache_clear():
    store = CacheStore()
    store.set("a", 1, 60)
    store.set("b", 2, 60)
    store.clear()
    assert store.size == 0

def test_cache_manager():
    mgr = CacheManager()
    mgr.set_agent_context("s1", {"data": 1})
    assert mgr.get_agent_context("s1") == {"data": 1}

def test_cache_manager_invalidate_student():
    mgr = CacheManager()
    mgr.set_agent_context("s1", {"d": 1})
    mgr.set_tool_result("cj", "h1", {"x": 1})
    mgr.invalidate_student("s1")
    assert mgr.get_agent_context("s1") is None

def test_ttl_config():
    assert TTL_CONFIG["transcript"] == 86400
    assert TTL_CONFIG["agent_context"] == 300

# ============================================================
# Capability Tests
# ============================================================

def test_get_student_info():
    s = GetStudentInfoImpl().execute("2023010001")
    assert isinstance(s, Student)
    assert s.student_id == "2023010001"
    assert s.status == StudentStatus.ENROLLED

def test_get_transcript():
    t = GetTranscriptImpl().execute("2023010001")
    assert t.student_id == "2023010001"
    assert len(t.semesters) == 2
    assert t.total_credits_earned == 24.0

def test_get_gpa():
    gpa = GetGPAImpl().execute("2023010001")
    assert gpa.overall_gpa > 0
    assert len(gpa.semester_trend) == 2

def test_get_training_program():
    tp = GetTrainingProgramImpl().execute("100201K", "2023")
    assert tp.plan_id == "clinical_medicine_2023_v1"
    assert len(tp.modules) == 4

def test_get_rules():
    rules = GetGraduationRulesImpl().execute("100201K", "2023")
    assert len(rules) == 4
    assert rules[0].rule_id == "R001"

def test_match_course_alias():
    nc = MatchCourseImpl().execute("高数A")
    assert nc.course_code == "MATH1001"
    assert nc.matched_by == "alias"
    assert nc.match_confidence == 0.95

def test_match_course_unmatched():
    nc = MatchCourseImpl().execute("不存在的课")
    assert nc.matched_by == "unmatched"
    assert nc.match_confidence == 0.0

def test_calculate_credit():
    t = GetTranscriptImpl().execute("2023010001")
    tp = GetTrainingProgramImpl().execute("100201K", "2023")
    cr = CalculateCreditImpl().execute(t, tp)
    assert "公共必修" in cr.by_module
    assert cr.total_earned > 0

def test_check_graduation():
    from domain.entities import AgentContext
    s = GetStudentInfoImpl().execute("2023010001")
    t = GetTranscriptImpl().execute("2023010001")
    ctx = AgentContext(context_id="t1", state="READY", created_at="2026-08-04T00:00:00Z", student_info=s, transcript=t)
    gr = CheckGraduationImpl().execute(ctx)
    assert gr.status in ("GRADUATED", "NOT_GRADUATED")
    assert len(gr.modules) > 0

def test_assess_risk():
    from domain.entities import AgentContext
    s = GetStudentInfoImpl().execute("2023010001")
    ctx = AgentContext(context_id="t1", state="READY", created_at="2026-08-04T00:00:00Z", student_info=s)
    rr = AssessRiskImpl().execute(ctx)
    assert rr.level in ("LOW", "MEDIUM", "HIGH", "CRITICAL")
    assert rr.score >= 0

def test_simulate_plan():
    from domain.entities import AgentContext
    s = GetStudentInfoImpl().execute("2023010001")
    ctx = AgentContext(context_id="t1", state="READY", created_at="2026-08-04T00:00:00Z", student_info=s)
    pr = SimulatePlanImpl().execute(ctx, {"action": "retake"})
    assert len(pr.recommendations) > 0

def test_validate_data_pass():
    result = ValidateDataImpl().execute({
        "student_id": "001",
        "total_credits": 10.0,
        "courses": [
            {"course_code": "MATH1001", "credits": 4.0},
            {"course_code": "ENG1001", "credits": 3.0},
            {"course_code": "POL1001", "credits": 3.0},
        ],
    })
    assert result["passed"] is True

def test_validate_data_fail_inconsistent():
    result = ValidateDataImpl().execute({
        "student_id": "001",
        "total_credits": 15.0,  # ≠ actual sum 10.0
        "courses": [
            {"course_code": "MATH1001", "credits": 4.0},
            {"course_code": "ENG1001", "credits": 3.0},
            {"course_code": "POL1001", "credits": 3.0},
        ],
    })
    assert result["passed"] is False

def test_validate_data_duplicate():
    result = ValidateDataImpl().execute({
        "student_id": "001",
        "total_credits": 8.0,
        "courses": [
            {"course_code": "MATH1001", "credits": 4.0},
            {"course_code": "MATH1001", "credits": 4.0},  # duplicate
        ],
    })
    assert result["passed"] is False

def test_publish_event():
    impl = PublishEventImpl()
    impl.execute("AnalysisFinished", {"student_id": "001"})

if __name__ == "__main__":
    import traceback
    tests = [(n, o) for n, o in globals().items() if n.startswith("test_") and callable(o)]
    passed = failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"  ✓ {name}")
            passed += 1
        except Exception as e:
            print(f"  ✗ {name}: {e}")
            traceback.print_exc()
            failed += 1
    print(f"\n{passed} passed, {failed} failed, {len(tests)} total")
    if failed: sys.exit(1)

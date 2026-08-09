"""测试：Golden Dataset 与准确率评估层（Commit 11 Step 8）。

覆盖（≥15）：hash 稳定 / add-get / delete / stats / empty dataset /
MATCH 正样本 / DIFFERENT 分类（PLAN_MISSING / CREDIT_RULE / PRACTICE_RULE /
VERSION_MISMATCH / COURSE_MAPPING / UNKNOWN）/ PENDING / importer 幂等 /
accuracy 计算 / evaluate 输出 / kernel 只读接口 / MCP schema / CLI import /
CLI stats / export 确定性。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.evaluation.importer import (
    classify_differences,
    import_from_reconciliation,
    to_golden_case,
)
from academic_copilot.evaluation.model import (
    DifferenceType,
    GoldenStudentCase,
    case_from_dict,
)
from academic_copilot.evaluation.repository import EvaluationRepository
from academic_copilot.evaluation.service import AccuracyService
from academic_copilot.kernel import CopilotKernel  # noqa: E402
from academic_copilot.mcp import ACADEMIC_TOOL_SPECS, AcademicToolHandler
from academic_copilot.reconciliation.model import (
    ComparisonStatus,
    GraduationAuditRecord,
)
from academic_copilot.reconciliation.repository import ReconciliationRepository

from student.profile import hash_student_id  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "scripts" / "academic_accuracy.py"
_FIXTURES = Path(__file__).resolve().parent / "fixtures"

STUDENT_HASH = hash_student_id("2023010001")
OTHER_HASH = hash_student_id("2023010002")


def _record(student_hash=STUDENT_HASH, **overrides) -> GraduationAuditRecord:
    base = dict(
        student_hash=student_hash,
        major="英语(050201)",
        grade="2023",
        copilot_status="FAIL",
        copilot_missing_credits=14.5,
        copilot_evidence_hash="e" * 64,
        official_status="FAIL",
        official_missing_items=("中医翻译",),
        official_source="教务毕业审核",
        comparison_status=ComparisonStatus.MATCH,
    )
    base.update(overrides)
    return GraduationAuditRecord(**base)


def _case(**overrides) -> GoldenStudentCase:
    base = dict(
        case_id=STUDENT_HASH,
        student_hash=STUDENT_HASH,
        major="英语(050201)",
        grade="2023",
        input_snapshot_hash="e" * 64,
        copilot_status="FAIL",
        official_status="FAIL",
        comparison_status=ComparisonStatus.MATCH,
        difference_types=(),
        notes="",
    )
    base.update(overrides)
    return GoldenStudentCase(**base)


def _seed_cli_repo(db: Path) -> None:
    """往对账仓库写入 2 条记录（1 MATCH + 1 DIFFERENT），供 CLI import。"""
    repo = ReconciliationRepository(db)
    repo.upsert(
        _record(
            official_missing_items=("中医翻译",),
            comparison_status=ComparisonStatus.MATCH,
        )
    )
    repo.upsert(
        _record(
            student_hash=OTHER_HASH,
            official_missing_items=("总学分",),
            comparison_status=ComparisonStatus.DIFFERENT,
        )
    )


# ── 1. hash 稳定（created_at 不参与）─────────────────────


def test_case_hash_stable():
    c1 = _case(created_at="2026-08-01T00:00:00+00:00")
    c2 = _case(created_at="2026-08-02T12:30:00+00:00")
    assert c1.case_hash == c2.case_hash  # 同输入 → 同 hash（时间无关）
    assert c1.case_hash
    c3 = _case(official_status="PASS", created_at="2026-08-03T00:00:00+00:00")
    assert c3.case_hash != c1.case_hash  # 内容变化 → hash 变化


def test_case_hash_deterministic_roundtrip():
    case = _case(
        comparison_status=ComparisonStatus.DIFFERENT,
        difference_types=(DifferenceType.PLAN_MISSING, DifferenceType.CREDIT_RULE),
    )
    restored = case_from_dict(case.to_dict())
    assert restored.case_hash == case.case_hash
    assert restored == case  # frozen dataclass 全字段往返相等


# ── 2. repository add/get/delete ─────────────────────────


def test_repository_add_get(tmp_path):
    repo = EvaluationRepository(tmp_path / "golden.sqlite")
    case = _case()
    repo.add(case)

    stored = repo.get(STUDENT_HASH)
    assert stored == case
    assert stored.case_hash == case.case_hash
    assert repo.get("nonexistent") is None


def test_repository_delete(tmp_path):
    repo = EvaluationRepository(tmp_path / "golden.sqlite")
    repo.add(_case())
    assert repo.delete(STUDENT_HASH) is True
    assert repo.get(STUDENT_HASH) is None
    assert repo.delete(STUDENT_HASH) is False  # 不存在 → False


# ── 3. stats ─────────────────────────────────────────────


def test_repository_stats(tmp_path):
    repo = EvaluationRepository(tmp_path / "golden.sqlite")
    repo.add(_case())  # MATCH
    repo.add(
        _case(
            case_id="h2",
            student_hash="h2",
            comparison_status=ComparisonStatus.DIFFERENT,
            difference_types=(DifferenceType.CREDIT_RULE,),
        )
    )
    repo.add(_case(case_id="h3", student_hash="h3", comparison_status=ComparisonStatus.PENDING))
    stats = repo.stats()
    assert stats["total_cases"] == 3
    assert stats["match_count"] == 1
    assert stats["different_count"] == 1
    assert stats["pending_count"] == 1
    assert stats["accuracy_rate"] == 0.5


def test_stats_empty(tmp_path):
    repo = EvaluationRepository(tmp_path / "golden.sqlite")
    stats = repo.stats()
    assert stats["total_cases"] == 0
    assert stats["match_count"] == 0
    assert stats["different_count"] == 0
    assert stats["pending_count"] == 0
    assert stats["accuracy_rate"] is None  # 无定案样本不伪造数字


# ── 4. importer：MATCH 正样本 / DIFFERENT / PENDING ───────


def test_import_match_positive_sample():
    record = _record(comparison_status=ComparisonStatus.MATCH)
    case = to_golden_case(record)
    assert case.comparison_status == ComparisonStatus.MATCH
    assert case.difference_types == ()  # 正样本无差异
    assert case.case_id == STUDENT_HASH  # case_id 确定性 = student_hash
    assert case.input_snapshot_hash == record.copilot_evidence_hash
    assert case.notes  # 自动摘要


def test_import_different_classified():
    record = _record(
        comparison_status=ComparisonStatus.DIFFERENT,
        official_missing_items=("总学分",),
    )
    case = to_golden_case(record)
    assert case.comparison_status == ComparisonStatus.DIFFERENT
    assert DifferenceType.CREDIT_RULE in case.difference_types


def test_import_pending():
    record = _record(comparison_status=ComparisonStatus.PENDING, official_status="")
    case = to_golden_case(record)
    assert case.comparison_status == ComparisonStatus.PENDING
    assert case.difference_types == ()


def test_import_idempotent(tmp_path):
    golden = EvaluationRepository(tmp_path / "golden.sqlite")
    records = [
        _record(),
        _record(student_hash=OTHER_HASH, comparison_status=ComparisonStatus.PENDING),
    ]
    first = import_from_reconciliation(records, golden)
    assert len(golden.list()) == 2

    again = import_from_reconciliation(records, golden)
    assert len(again) == 2
    assert len(golden.list()) == 2  # 重复导入幂等（按 case_id 覆盖）
    assert golden.get(STUDENT_HASH).case_hash == first[0].case_hash
    # 同一学生重复导入 → case_hash 稳定（created_at 不参与）
    import_from_reconciliation([_record()], golden)
    assert len(golden.list()) == 2
    assert golden.get(STUDENT_HASH).case_hash == first[0].case_hash


# ── 5. 差异分类体系 ──────────────────────────────────────


def test_classify_plan_missing():
    record = _record(
        comparison_status=ComparisonStatus.DIFFERENT, official_missing_items=("中医翻译",)
    )
    types = classify_differences(record)
    assert types == [DifferenceType.PLAN_MISSING]  # 纯课程名默认 → 方案缺课


def test_classify_credit_rule():
    record = _record(
        comparison_status=ComparisonStatus.DIFFERENT, official_missing_items=("总学分",)
    )
    assert DifferenceType.CREDIT_RULE in classify_differences(record)

    # 无官方明细 + copilot 有学分缺口 → CREDIT_RULE（学分口径差异）
    gap = _record(
        comparison_status=ComparisonStatus.DIFFERENT,
        official_missing_items=(),
        copilot_missing_credits=14.5,
    )
    assert classify_differences(gap) == [DifferenceType.CREDIT_RULE]


def test_classify_practice_rule():
    record = _record(
        comparison_status=ComparisonStatus.DIFFERENT, official_missing_items=("毕业实习未完成",)
    )
    assert DifferenceType.PRACTICE_RULE in classify_differences(record)


def test_classify_version_mismatch():
    record = _record(
        comparison_status=ComparisonStatus.DIFFERENT, official_missing_items=("培养方案版本不一致",)
    )
    assert DifferenceType.VERSION_MISMATCH in classify_differences(record)


def test_classify_course_mapping():
    record = _record(
        comparison_status=ComparisonStatus.DIFFERENT, official_missing_items=("课程未匹配本体",)
    )
    assert DifferenceType.COURSE_MAPPING in classify_differences(record)


def test_classify_unknown():
    record = _record(
        comparison_status=ComparisonStatus.DIFFERENT,
        official_missing_items=(),
        copilot_missing_credits=0.0,
    )
    assert classify_differences(record) == [DifferenceType.UNKNOWN]


# ── 6. accuracy 计算 ─────────────────────────────────────


def test_agreement_rate_calculation(tmp_path):
    repo = EvaluationRepository(tmp_path / "golden.sqlite")
    repo.add(_case())
    repo.add(_case(case_id="h2", student_hash="h2"))
    repo.add(
        _case(
            case_id="h3",
            student_hash="h3",
            comparison_status=ComparisonStatus.DIFFERENT,
            difference_types=(DifferenceType.CREDIT_RULE,),
        )
    )
    report = AccuracyService(repo).evaluate()
    assert report["total_cases"] == 3
    assert report["match_count"] == 2
    assert report["different_count"] == 1
    assert report["pending_count"] == 0
    assert report["agreement_rate"] == 0.6667  # 2/(2+1)


def test_evaluate_distribution_and_errors(tmp_path):
    repo = EvaluationRepository(tmp_path / "golden.sqlite")
    repo.add(
        _case(
            case_id="h1",
            student_hash="h1",
            comparison_status=ComparisonStatus.DIFFERENT,
            difference_types=(DifferenceType.CREDIT_RULE,),
        )
    )
    repo.add(
        _case(
            case_id="h2",
            student_hash="h2",
            comparison_status=ComparisonStatus.DIFFERENT,
            difference_types=(DifferenceType.PLAN_MISSING, DifferenceType.CREDIT_RULE),
        )
    )
    report = AccuracyService(repo).evaluate()
    assert report["difference_distribution"] == {
        "CREDIT_RULE": 2,
        "PLAN_MISSING": 1,
    }
    assert report["errors"] == [
        {"case_id": "h1", "difference_types": ["CREDIT_RULE"]},
        {"case_id": "h2", "difference_types": ["CREDIT_RULE", "PLAN_MISSING"]},
    ]


def test_evaluate_empty(tmp_path):
    report = AccuracyService(EvaluationRepository(tmp_path / "golden.sqlite")).evaluate()
    assert report["total_cases"] == 0
    assert report["agreement_rate"] is None
    assert report["difference_distribution"] == {}
    assert report["errors"] == []


# ── 7. kernel 只读接口 ───────────────────────────────────


class _FakeCjTool:
    def execute(self, session=None, **kwargs):
        items = json.loads((_FIXTURES / "real" / "cj_real.json").read_text(encoding="utf-8"))[
            "data"
        ]["items"]
        return {"ok": True, "data": {"items": list(items)}}


class _FakeGrxxTool:
    def execute(self, session=None, **kwargs):
        return {
            "ok": True,
            "data": json.loads((_FIXTURES / "real" / "grxx_real.json").read_text(encoding="utf-8")),
        }


def _fixture_kernel(tmp_path_factory, reconcile_db=None, evaluation_db=None):
    return CopilotKernel.build(
        plans_dir=_FIXTURES / "program",
        knowledge_db=str(tmp_path_factory.mktemp("kb") / "kb.sqlite"),
        ontology_seed=None,
        rules_json_path=None,
        state_db=str(tmp_path_factory.mktemp("state") / "state.sqlite"),
        reconciliation_db=reconcile_db or str(tmp_path_factory.mktemp("rec") / "rec.sqlite"),
        evaluation_db=evaluation_db or str(tmp_path_factory.mktemp("ev") / "ev.sqlite"),
        audit_db=str(tmp_path_factory.mktemp("audit") / "audit.sqlite"),
        cj_tool=_FakeCjTool(),
        grxx_tool=_FakeGrxxTool(),
        enforce_knowledge_gate=False,
    )


def test_kernel_get_accuracy_report(tmp_path_factory):
    """E2E：对账 → 导入 golden → get_accuracy_report；get_status 不受影响。"""
    rec_db = str(tmp_path_factory.mktemp("rec") / "rec.sqlite")
    ev_db = str(tmp_path_factory.mktemp("ev") / "ev.sqlite")
    kernel = _fixture_kernel(tmp_path_factory, reconcile_db=rec_db, evaluation_db=ev_db)

    official = {
        "official_status": "FAIL",
        "missing_items": ["总学分"],
        "official_source": "教务毕业审核",
    }
    kernel.get_audit_reconciliation(STUDENT_HASH, official_record=official)
    records = ReconciliationRepository(rec_db).all()
    import_from_reconciliation(records, EvaluationRepository(ev_db))

    report = kernel.get_accuracy_report()
    assert report["total_cases"] == 1
    assert report["different_count"] == 1
    assert report["agreement_rate"] == 0.0
    assert "CREDIT_RULE" in report["difference_distribution"]

    # 只读：get_status 链路零影响（仍 FAIL，response 缓存一致）
    status = kernel.get_status(STUDENT_HASH)
    assert status.decision.get("status") == "FAIL"


# ── 8. MCP schema ────────────────────────────────────────


class _FakeKernel:
    def __init__(self):
        self.calls = 0

    def get_accuracy_report(self):
        self.calls += 1
        return {
            "total_cases": 5,
            "match_count": 3,
            "different_count": 2,
            "pending_count": 0,
            "agreement_rate": 0.6,
            "difference_distribution": {"CREDIT_RULE": 2},
            "errors": [{"case_id": "h1", "difference_types": ["CREDIT_RULE"]}],
        }


def test_mcp_schema():
    spec = next(s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_accuracy_report")
    # 数据集级工具：无需 student_hash
    assert "required" not in spec["inputSchema"]
    assert spec["inputSchema"]["properties"] == {}

    kernel = _FakeKernel()
    handler = AcademicToolHandler(kernel)
    result = handler.call("academic.get_accuracy_report", {})
    assert result["ok"] is True
    assert set(result["data"]) == {"total_cases", "agreement_rate", "differences"}
    assert result["data"]["total_cases"] == 5
    assert result["data"]["agreement_rate"] == 0.6
    assert result["data"]["differences"] == {"CREDIT_RULE": 2}
    assert kernel.calls == 1


# ── 9. CLI import / stats / export ───────────────────────


def test_cli_import(tmp_path):
    rec_db = tmp_path / "rec.sqlite"
    golden_db = tmp_path / "golden.sqlite"
    _seed_cli_repo(rec_db)

    proc = subprocess.run(
        [
            sys.executable,
            str(_SCRIPT),
            "import",
            "--rec-db",
            str(rec_db),
            "--db",
            str(golden_db),
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(_REPO),
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary == {"imported": 2, "match": 1, "different": 1, "pending": 0}

    # 落库可读
    repo = EvaluationRepository(golden_db)
    assert repo.stats()["total_cases"] == 2
    assert repo.get(OTHER_HASH).comparison_status == ComparisonStatus.DIFFERENT


def test_cli_stats(tmp_path):
    rec_db = tmp_path / "rec.sqlite"
    golden_db = tmp_path / "golden.sqlite"
    _seed_cli_repo(rec_db)
    subprocess.run(
        [sys.executable, str(_SCRIPT), "import", "--rec-db", str(rec_db), "--db", str(golden_db)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(_REPO),
    )

    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), "stats", "--db", str(golden_db), "--json"],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(_REPO),
    )
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["total_cases"] == 2
    assert report["match_count"] == 1
    assert report["different_count"] == 1
    assert report["agreement_rate"] == 0.5
    assert report["difference_distribution"] == {"CREDIT_RULE": 1}


def test_export_deterministic(tmp_path):
    rec_db = tmp_path / "rec.sqlite"
    golden_db = tmp_path / "golden.sqlite"
    _seed_cli_repo(rec_db)
    subprocess.run(
        [sys.executable, str(_SCRIPT), "import", "--rec-db", str(rec_db), "--db", str(golden_db)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(_REPO),
    )

    out1 = tmp_path / "report1.json"
    out2 = tmp_path / "report2.json"
    for out in (out1, out2):
        proc = subprocess.run(
            [sys.executable, str(_SCRIPT), "export", "--db", str(golden_db), "--output", str(out)],
            capture_output=True,
            text=True,
            timeout=60,
            cwd=str(_REPO),
        )
        assert proc.returncode == 0, proc.stderr
    # 同输入同输出：export 确定性（可作回归基线）
    assert out1.read_bytes() == out2.read_bytes()

    payload = json.loads(out1.read_text(encoding="utf-8"))
    assert payload["report"]["total_cases"] == 2
    assert len(payload["cases"]) == 2
    # 确定性：created_at 不参与 → 样本 hash 稳定
    case = payload["cases"][0]
    restored = case_from_dict(case)
    assert restored.case_hash == case["case_hash"]

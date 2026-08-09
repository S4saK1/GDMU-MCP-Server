"""测试：毕业审核对账层（Commit 10 Step 7）。

覆盖（≥10）：hash 稳定 / MATCH / DIFFERENT / PENDING / missing_items 差异 /
official 为空 / kernel 调用 / MCP schema / CLI create / CLI compare（含 show）/
copilot 负载提取（真实 response 形状）/ repository 往返 / compare 接受 response 对象。
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from academic_copilot.kernel import CopilotKernel  # noqa: E402
from academic_copilot.mcp import ACADEMIC_TOOL_SPECS, AcademicToolHandler
from academic_copilot.reconciliation.model import (
    ComparisonStatus,
    GraduationAuditRecord,
)
from academic_copilot.reconciliation.repository import ReconciliationRepository
from academic_copilot.reconciliation.service import (
    compare,
    extract_copilot_payload,
    load_official_record,
)

from student.profile import hash_student_id  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "scripts" / "graduation_reconcile.py"
_FIXTURES = Path(__file__).resolve().parent / "fixtures"
_REAL_RESPONSE = _REPO / "docs" / "examples" / "real_student_response.json"

STUDENT_HASH = hash_student_id("2023010001")


def _record(**overrides) -> GraduationAuditRecord:
    base = dict(
        student_hash=STUDENT_HASH,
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


# ── 1. hash 稳定（created_at 不参与）─────────────────────


def test_record_hash_stable():
    r1 = _record(created_at="2026-08-01T00:00:00+00:00")
    r2 = _record(created_at="2026-08-02T12:30:00+00:00")
    assert r1.record_hash == r2.record_hash  # 同输入 → 同 hash（时间无关）
    assert r1.record_hash
    r3 = _record(copilot_status="PASS", created_at="2026-08-03T00:00:00+00:00")
    assert r3.record_hash != r1.record_hash  # 内容变化 → hash 变化


# ── 2. MATCH ─────────────────────────────────────────────


def test_comparison_match():
    copilot = {"status": "FAIL", "missing_items": ["中医翻译"], "missing_credits": 14.5}
    official = {"status": "FAIL", "missing_items": ["中医翻译"], "source": "教务毕业审核"}
    result = compare(copilot, official)
    assert result["status_match"] is True
    assert result["differences"] == []
    assert result["confidence"] == "HIGH"


# ── 3. DIFFERENT ─────────────────────────────────────────


def test_comparison_different():
    copilot = {"status": "FAIL", "missing_items": [], "missing_credits": 14.5}
    official = {"status": "PASS", "missing_items": [], "source": "教务毕业审核"}
    result = compare(copilot, official)
    assert result["status_match"] is False
    assert {"field": "status", "copilot": "FAIL", "official": "PASS"} in result["differences"]
    assert result["confidence"] == "HIGH"


# ── 4. PENDING（官方未录入）──────────────────────────────


def test_comparison_pending():
    copilot = {"status": "FAIL", "missing_items": ["中医翻译"], "missing_credits": 14.5}
    result = compare(copilot, official_record=None)
    assert result["status_match"] is False
    assert result["confidence"] == "LOW"
    assert any(d["field"] == "official_status" for d in result["differences"])


# ── 5. missing_items 差异（状态一致，明细不同）────────────


def test_missing_items_difference():
    copilot = {
        "status": "FAIL",
        "missing_items": ["中医翻译", "医学英语写作"],
        "missing_credits": 14.5,
    }
    official = {"status": "FAIL", "missing_items": ["中医翻译"], "source": "教务毕业审核"}
    result = compare(copilot, official)
    assert result["status_match"] is True  # 毕业状态一致
    assert result["confidence"] == "MEDIUM"  # 明细有差 → 部分一致
    diff = next(d for d in result["differences"] if d["field"] == "missing_items")
    assert diff["copilot"] == ["医学英语写作"]  # 仅 copilot 侧多出的项
    assert diff["official"] == []


# ── 6. official 为空 ─────────────────────────────────────


def test_official_empty():
    copilot = {"status": "FAIL", "missing_items": [], "missing_credits": 0.0}
    result = compare(copilot, {})
    assert result["confidence"] == "LOW"
    assert result["status_match"] is False
    assert result["differences"]


# ── 7. kernel 调用（真实 fixture 链路，不影响 get_status）─


class _FakeCjTool:
    def execute(self, session=None, **kwargs):
        items = json.loads(
            (_FIXTURES / "real" / "cj_real.json").read_text(encoding="utf-8")
        )["data"]["items"]
        return {"ok": True, "data": {"items": list(items)}}


class _FakeGrxxTool:
    def execute(self, session=None, **kwargs):
        return {
            "ok": True,
            "data": json.loads(
                (_FIXTURES / "real" / "grxx_real.json").read_text(encoding="utf-8")
            ),
        }


def _fixture_kernel(tmp_path_factory, reconcile_db=None):
    return CopilotKernel.build(
        plans_dir=_FIXTURES / "program",
        knowledge_db=str(tmp_path_factory.mktemp("kb") / "kb.sqlite"),
        ontology_seed=None,
        rules_json_path=None,
        state_db=str(tmp_path_factory.mktemp("state") / "state.sqlite"),
        reconciliation_db=reconcile_db or str(tmp_path_factory.mktemp("rec") / "rec.sqlite"),
        cj_tool=_FakeCjTool(),
        grxx_tool=_FakeGrxxTool(),
        enforce_knowledge_gate=False,
    )


def test_kernel_reconciliation(tmp_path_factory):
    rec_db = str(tmp_path_factory.mktemp("rec") / "rec.sqlite")
    kernel = _fixture_kernel(tmp_path_factory, reconcile_db=rec_db)

    official = {
        "official_status": "FAIL",
        "missing_items": [],
        "official_source": "教务毕业审核",
    }
    result = kernel.get_audit_reconciliation(STUDENT_HASH, official_record=official)

    assert set(result) == {"copilot", "official", "comparison"}
    assert result["copilot"]["status"] == "FAIL"
    assert result["copilot"]["missing_credits"] == 14.5
    assert result["copilot"]["missing_items"]  # fixture 缺 10 项
    assert result["official"]["status"] == "FAIL"
    comp = result["comparison"]
    for key in ("status_match", "differences", "confidence", "comparison_status", "record_hash"):
        assert key in comp
    # 状态一致但缺失项未对齐 → DIFFERENT
    assert comp["status_match"] is True
    assert comp["comparison_status"] == ComparisonStatus.DIFFERENT.value
    assert comp["confidence"] == "MEDIUM"

    # 再次调用（同输入）→ record_hash 稳定
    again = kernel.get_audit_reconciliation(STUDENT_HASH, official_record=official)
    assert again["comparison"]["record_hash"] == comp["record_hash"]

    # 记录已持久化（repository 可读）
    stored = ReconciliationRepository(rec_db).get(STUDENT_HASH)
    assert stored is not None
    assert stored.record_hash == comp["record_hash"]
    assert stored.comparison_status == ComparisonStatus.DIFFERENT

    # get_status 链路不受对账影响（仍 FAIL）
    status = kernel.get_status(STUDENT_HASH)
    assert status.decision.get("status") == "FAIL"


def test_kernel_reconciliation_reads_stored_official(tmp_path_factory):
    """official_record 缺省 → 从对账仓库读人工记录（MCP 路径）。"""
    rec_db = str(tmp_path_factory.mktemp("rec") / "rec.sqlite")
    kernel = _fixture_kernel(tmp_path_factory, reconcile_db=rec_db)
    official = {
        "official_status": "FAIL",
        "missing_items": ["中医翻译"],
        "official_source": "教务毕业审核",
    }
    first = kernel.get_audit_reconciliation(STUDENT_HASH, official_record=official)

    # 第二次不传 official_record → 读仓库（明细未对齐 → DIFFERENT）
    result = kernel.get_audit_reconciliation(STUDENT_HASH)
    assert result["official"]["status"] == "FAIL"
    assert result["comparison"]["comparison_status"] == ComparisonStatus.DIFFERENT.value

    # 官方补齐 copilot 全部缺失项 → MATCH（HIGH）
    full = {
        "official_status": "FAIL",
        "missing_items": list(first["copilot"]["missing_items"]),
        "official_source": "教务毕业审核",
    }
    matched = kernel.get_audit_reconciliation(STUDENT_HASH, official_record=full)
    assert matched["comparison"]["comparison_status"] == ComparisonStatus.MATCH.value
    assert matched["comparison"]["confidence"] == "HIGH"

    # 无任何人工记录 → PENDING
    other = hash_student_id("S9999999")
    pending = kernel.get_audit_reconciliation(other)
    assert pending["official"] == {}
    assert pending["comparison"]["comparison_status"] == ComparisonStatus.PENDING.value
    assert pending["comparison"]["confidence"] == "LOW"


# ── 8. MCP schema ────────────────────────────────────────


class _FakeKernel:
    def __init__(self):
        self.calls = []

    def get_audit_reconciliation(self, student_hash, refresh=False, session=None):
        self.calls.append((student_hash, refresh))
        return {
            "copilot": {"status": "FAIL", "missing_credits": 14.5},
            "official": {"status": "FAIL"},
            "comparison": {
                "status_match": True,
                "differences": [],
                "confidence": "HIGH",
                "comparison_status": "MATCH",
                "record_hash": "a" * 64,
            },
        }


def test_mcp_schema():
    spec = next(
        s for s in ACADEMIC_TOOL_SPECS if s["name"] == "academic.get_reconciliation"
    )
    assert spec["inputSchema"]["required"] == ["student_hash"]
    assert set(spec["inputSchema"]["properties"]) == {"student_hash", "refresh"}

    kernel = _FakeKernel()
    handler = AcademicToolHandler(kernel)
    result = handler.call("academic.get_reconciliation", {"student_hash": "h1"})
    assert result["ok"] is True
    assert set(result["data"]) == {"copilot", "official", "comparison"}
    assert kernel.calls == [("h1", False)]

    # 缺 student_hash → 干净拒绝
    missing = handler.call("academic.get_reconciliation", {})
    assert missing["ok"] is False
    assert "student_hash" in missing["error"]


# ── 9/10. CLI create / compare（含 show）─────────────────


def test_cli_create(tmp_path):
    out = tmp_path / "audit.json"
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), "create", "--output", str(out), "--student-hash", "abc"],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(_REPO),
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["student_hash"] == "abc"
    assert data["official_source"] == "教务毕业审核"
    assert data["official_status"] == ""
    assert data["missing_items"] == []
    for key in ("checked_by", "checked_at"):
        assert key in data

    # 已存在 → 拒绝覆盖（除非 --force）
    again = subprocess.run(
        [sys.executable, str(_SCRIPT), "create", "--output", str(out)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(_REPO),
    )
    assert again.returncode == 1


def test_cli_compare_and_show(tmp_path):
    """compare：fixture 模式对账 + 持久化；show：查看记录。"""
    template = tmp_path / "audit.json"
    template.write_text(
        json.dumps(
            {
                "student_hash": STUDENT_HASH,
                "official_source": "教务毕业审核",
                "official_status": "FAIL",
                "missing_items": [],
                "checked_by": "test",
                "checked_at": "2026-08-08",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    db = tmp_path / "rec.sqlite"

    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), "compare", "--record", str(template), "--db", str(db), "--fixture"],
        capture_output=True,
        text=True,
        timeout=180,
        cwd=str(_REPO),
    )
    assert proc.returncode == 0, proc.stderr
    out = proc.stdout
    for label in ("学生:", "Copilot:", "教务:", "对账结论:", "confidence:", "record_hash:"):
        assert label in out, f"missing {label!r} in output:\n{out}"
    assert "DIFFERENT" in out  # 状态一致但 missing_items 未对齐（教务未录缺失项）

    show = subprocess.run(
        [sys.executable, str(_SCRIPT), "show", "--student-hash", STUDENT_HASH, "--db", str(db)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(_REPO),
    )
    assert show.returncode == 0, show.stderr
    assert "对账:" in show.stdout
    assert "record_hash:" in show.stdout

    # show 未找到 → 报错退出
    missing = subprocess.run(
        [sys.executable, str(_SCRIPT), "show", "--student-hash", "nonexistent", "--db", str(db)],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(_REPO),
    )
    assert missing.returncode == 1


# ── 11. copilot 负载提取（真实 response 形状）─────────────


class _FakeResponse:
    """CopilotResponse 鸭子类型（避免测试 import ADE）。"""

    def __init__(self, data):
        self.decision = data["decision"]
        self.facts = tuple(data["facts"])
        self.evidence = tuple(data["evidence"])


def test_extract_copilot_payload_real_shape():
    data = json.loads(_REAL_RESPONSE.read_text(encoding="utf-8"))["response"]
    payload = extract_copilot_payload(_FakeResponse(data))
    assert payload["status"] == "FAIL"
    assert payload["missing_credits"] == 14.5  # evidence credit_gap「学分缺口：14.5」
    assert "中医翻译" in payload["missing_items"]
    assert "总学分要求" in payload["missing_items"]  # facts「缺少：总学分要求」
    assert len(payload["missing_items"]) == 10  # 9 门 missing_required_course + 总学分要求
    assert len(payload["evidence_hash"]) == 64

    # 确定性：同输入重复提取 → 同 evidence_hash
    again = extract_copilot_payload(_FakeResponse(data))
    assert again["evidence_hash"] == payload["evidence_hash"]


def test_compare_accepts_response_object():
    """spec 签名 compare(copilot_response, official_record)：接受 response 对象。"""
    data = json.loads(_REAL_RESPONSE.read_text(encoding="utf-8"))["response"]
    official = {"status": "FAIL", "missing_items": ["中医翻译"]}
    result = compare(_FakeResponse(data), official)
    assert result["status_match"] is True
    assert result["confidence"] == "MEDIUM"


# ── 12. repository 往返 ──────────────────────────────────


def test_repository_roundtrip(tmp_path):
    db = tmp_path / "rec.sqlite"
    repo = ReconciliationRepository(db)
    record = _record()
    repo.upsert(record)

    stored = repo.get(STUDENT_HASH)
    assert stored == record  # 字段与 record_hash 完整往返
    assert stored.record_hash == record.record_hash

    assert repo.list_by_status(ComparisonStatus.MATCH) == [record]
    assert repo.list_by_status("PENDING") == []
    assert len(repo.all()) == 1

    # upsert 覆盖（同一 student_hash）
    other = _record(official_status="PASS", comparison_status=ComparisonStatus.DIFFERENT)
    repo.upsert(other)
    assert repo.get(STUDENT_HASH) == other
    assert len(repo.all()) == 1


# ── 13. 官方模板校验 ─────────────────────────────────────


def test_load_official_record_validation(tmp_path):
    good = tmp_path / "good.json"
    good.write_text(
        json.dumps(
            {
                "student_hash": "h1",
                "official_source": "教务毕业审核",
                "official_status": "FAIL",
                "missing_items": ["中医翻译"],
                "checked_by": "王老师",
                "checked_at": "2026-08-08",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    data = load_official_record(good)
    assert data["official_status"] == "FAIL"
    assert data["missing_items"] == ["中医翻译"]
    assert data["official_source"] == "教务毕业审核"

    bad = tmp_path / "bad.json"
    bad.write_text('{"official_status": "MAYBE"}', encoding="utf-8")
    with pytest.raises(ValueError, match="official_status"):
        load_official_record(bad)

    unknown = tmp_path / "unknown.json"
    unknown.write_text('{"official_status": "FAIL", "pii_name": "张三"}', encoding="utf-8")
    with pytest.raises(ValueError, match="未知字段"):
        load_official_record(unknown)

"""测试：StudentSnapshot 画像快照（Commit 7.1）。

断言：字段完整 / 字段来源为 ADE 输出 / hash 稳定 / JSON 可序列化。
"""

import json

import pytest

from academic_copilot.kernel import CopilotKernel

from student.profile import hash_student_id  # noqa: E402

from academic_copilot.tests.test_real_fixture import (  # noqa: E402
    FixtureCjTool,
    FixtureGrxxTool,
    _PLANS_DIR,
    _RULES_PATH,
    _SEED_PATH,
)

STUDENT_HASH = hash_student_id("2023010001")


@pytest.fixture(scope="module")
def kernel(tmp_path_factory):
    kb = str(tmp_path_factory.mktemp("kb") / "kb.sqlite")
    state = str(tmp_path_factory.mktemp("state") / "state.sqlite")
    return CopilotKernel.build(
        plans_dir=_PLANS_DIR,
        knowledge_db=kb,
        ontology_seed=_SEED_PATH,
        rules_json_path=str(_RULES_PATH),
        state_db=state,
        cj_tool=FixtureCjTool(),
        grxx_tool=FixtureGrxxTool(),
        enforce_knowledge_gate=False,
    )


def test_snapshot_fields_complete(kernel):
    snap = kernel.get_profile(STUDENT_HASH)["snapshot"]
    for key in (
        "student_hash", "major", "grade",
        "credits_completed", "credits_required", "completion_rate",
        "risk_level", "decision_status", "context_hash",
        "created_at", "snapshot_hash",
    ):
        assert key in snap, f"missing field: {key}"
    assert snap["student_hash"] == STUDENT_HASH
    assert snap["credits_required"] > 0
    assert snap["decision_status"] in ("PASS", "FAIL")
    assert snap["completion_rate"] >= 0


def test_snapshot_hash_stable(kernel):
    s1 = kernel.get_profile(STUDENT_HASH)["snapshot"]
    s2 = kernel.get_profile(STUDENT_HASH)["snapshot"]
    assert s1["snapshot_hash"] == s2["snapshot_hash"]
    assert s1["created_at"]  # 时间戳存在但不影响 hash


def test_snapshot_json_serializable(kernel):
    snap = kernel.get_profile(STUDENT_HASH)["snapshot"]
    text = json.dumps(snap, ensure_ascii=False)
    assert json.loads(text)["snapshot_hash"] == snap["snapshot_hash"]


def test_snapshot_values_from_ade(kernel):
    """snapshot 字段必须与 ADE 输出一致（不新增计算逻辑）。"""
    data = kernel.get_profile(STUDENT_HASH)
    snap = data["snapshot"]
    assert snap["risk_level"] == data["academic_status"]["risk_level"]
    assert snap["decision_status"] == data["academic_status"]["status"]
    assert snap["credits_completed"] == data["student"]["credits_earned"]
    assert snap["major"] == data["student"]["major"]
    assert snap["grade"] == data["student"]["grade"]

"""测试：Academic MCP 接口与统一入口（Commit 3）。

- test_tools_list：真实 build_registry（19 个 gdmu_agent 工具）+ 3 个 academic 工具 ≥ 22；
- test_get_status_call：mock kernel → academic.get_status 返回 {ok, data, hash}；
- test_original_server_untouched：server.py 内容哈希不变（tripwire）+ kernel_server 复用而非复制。
"""

import asyncio
import hashlib
import json
import inspect
from pathlib import Path

import pytest

pytest.importorskip("mcp")
from mcp import types  # noqa: E402

import kernel_server as kernel_server_module  # noqa: E402
import server as server_module  # noqa: E402

from copilot.response import CopilotResponse  # noqa: E402

# Commit 3 基线：server.py 内容哈希（tripwire —— 若未来修改 server.py 需同步更新此常量）
_SERVER_PY_SHA256 = "ce9a9c236c8cb30e4e057cd74c41380137948275078f9f455ca5b7d5da32eb07"


class _FakeKernel:
    """CopilotKernel stub：build() 返回固定回答，记录调用。"""

    def __init__(self):
        self.calls = []

    @classmethod
    def build(cls, **kwargs):
        return cls()

    def get_status(self, student_hash, refresh=False, session=None):
        self.calls.append(("get_status", student_hash, refresh))
        return CopilotResponse(
            type="GRADUATION_STATUS",
            summary="当前无法毕业",
            facts=["毕业状态：FAIL", "缺少：实习学分"],
            evidence=[
                {
                    "type": "audit_status",
                    "source": "audit_snapshot",
                    "id": "snap-1",
                    "detail": "FAIL",
                }
            ],
            actions=[],
            decision={"status": "FAIL", "snapshot_id": "snap-1", "risk_level": "HIGH"},
            query_id="q-test",
        )

    def check_risk(self, student_hash, refresh=False, session=None):
        self.calls.append(("check_risk", student_hash, refresh))
        return {
            "risk_level": "HIGH",
            "risk_score": 42.0,
            "evidence": [{"type": "risk_assessment", "id": "risk-1", "detail": "缺学分"}],
        }

    def plan_recovery(self, student_hash, goal=None, refresh=False, session=None):
        self.calls.append(("plan_recovery", student_hash, refresh))
        return [{"kind": "ADD_COURSE", "course": "毕业实习", "credits": 40.0}]

    def get_profile(self, student_hash, refresh=False, session=None):
        self.calls.append(("get_profile", student_hash, refresh))
        return {
            "snapshot": {
                "student_hash": student_hash,
                "decision_status": "FAIL",
                "credits_required": 185.0,
                "credits_completed": 80.0,
                "snapshot_hash": "snap-1",
            },
            "student": {"student_id_hash": student_hash, "major": "护理学", "grade": "2023"},
            "academic_status": {"status": "FAIL", "risk_level": "HIGH", "facts": ["毕业状态：FAIL"]},
        }

    def explain_decision(self, student_hash, refresh=False, session=None):
        self.calls.append(("explain_decision", student_hash, refresh))
        return {
            "status": "FAIL",
            "reasons": [{"type": "missing_requirement", "description": "缺少：总学分", "evidence": []}],
            "missing_items": ["缺少：总学分"],
            "suggested_actions": [],
        }


class _FakeSessionProxy:
    """SessionProxy stub：.get() 直接返回会话对象。"""

    def __init__(self, session):
        self._session = session
        self.calls = 0

    def get(self):
        self.calls += 1
        return self._session


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(kernel_server_module, "CopilotKernel", _FakeKernel)
    monkeypatch.setattr(
        kernel_server_module, "SessionProxy", lambda config: _FakeSessionProxy(object())
    )
    return kernel_server_module.create_kernel_server()


def _list_tools(app):
    handler = app.request_handlers[types.ListToolsRequest]
    result = asyncio.run(handler(None))
    return result.root.tools


def _call_tool(app, name, arguments=None):
    handler = app.request_handlers[types.CallToolRequest]
    request = types.CallToolRequest(
        params=types.CallToolRequestParams(name=name, arguments=arguments or {})
    )
    result = asyncio.run(handler(request))
    return json.loads(result.root.content[0].text)


def test_tools_list(app):
    tools = _list_tools(app)
    names = [t.name for t in tools]

    assert "academic.get_status" in names
    assert "academic.check_risk" in names
    assert "academic.plan_recovery" in names
    assert "academic.get_profile" in names
    assert "academic.explain_decision" in names
    # 真实注册表 19 个数据工具 + 5 个 academic 工具
    assert len(tools) >= 24
    # 数据工具仍在
    assert "cj_tool" in names
    assert "grxx_tool" in names


def test_get_status_call(app):
    result = _call_tool(
        app, "academic.get_status", {"student_hash": "abc123", "refresh": False}
    )

    assert result["ok"] is True
    data = result["data"]
    assert data["summary"]
    assert data["facts"]
    assert data["evidence"]
    assert data["decision"]["status"] == "FAIL"
    assert data["hash"]


def test_check_risk_call(app):
    result = _call_tool(app, "academic.check_risk", {"student_hash": "abc123"})

    assert result["ok"] is True
    assert result["data"]["risk_level"] == "HIGH"
    assert result["data"]["risk_score"] == 42.0
    assert result["data"]["evidence"]


def test_plan_recovery_call(app):
    result = _call_tool(app, "academic.plan_recovery", {"student_hash": "abc123"})

    assert result["ok"] is True
    assert result["data"]["actions"]


def test_get_profile_call(app):
    result = _call_tool(app, "academic.get_profile", {"student_hash": "abc123"})

    assert result["ok"] is True
    assert result["data"]["snapshot"]["student_hash"] == "abc123"
    assert result["data"]["student"]["major"] == "护理学"
    assert result["data"]["academic_status"]["status"] == "FAIL"


def test_explain_decision_call(app):
    result = _call_tool(app, "academic.explain_decision", {"student_hash": "abc123"})

    assert result["ok"] is True
    assert result["data"]["status"] == "FAIL"
    assert result["data"]["reasons"]
    assert "suggested_actions" in result["data"]


def test_get_status_missing_student_hash(app):
    """缺 student_hash 由 MCP SDK 输入校验（inputSchema required）直接拦截。"""
    handler = app.request_handlers[types.CallToolRequest]
    request = types.CallToolRequest(
        params=types.CallToolRequestParams(name="academic.get_status", arguments={})
    )
    result = asyncio.run(handler(request))
    text = result.root.content[0].text
    assert "student_hash" in text
    assert "required" in text


def test_original_server_untouched():
    """server.py 内容哈希不变；kernel_server 复用 gdmu_mcp.server 而非复制实现。"""
    current = hashlib.sha256(
        Path("server.py").read_bytes()
    ).hexdigest()
    assert current == _SERVER_PY_SHA256

    # 复用（import 同一对象），而非内联副本
    assert kernel_server_module.build_registry is server_module.build_registry
    assert kernel_server_module.SessionProxy is server_module.SessionProxy
    assert kernel_server_module._capture_stdout is server_module._capture_stdout
    source = inspect.getsource(kernel_server_module)
    assert "def build_registry" not in source
    assert "class SessionProxy" not in source

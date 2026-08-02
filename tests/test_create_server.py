# -*- coding: utf-8 -*-
"""Tests for create_server handlers (list_tools / call_tool)."""

import asyncio
import json
import logging

import pytest

pytest.importorskip("mcp")
from mcp import types

import server as server_module


class _FakeTool:
    def __init__(self, name, description="desc", result=None, exc=None):
        self.name = name
        self.description = description
        self.parameters = {"type": "object", "properties": {}}
        self.result = {"ok": True, "tool": name} if result is None else result
        self.exc = exc
        self.calls = []

    def execute(self, session=None, **kwargs):
        self.calls.append({"session": session, "kwargs": kwargs})
        if self.exc is not None:
            raise self.exc
        return dict(self.result)


class _FakeRegistry:
    def __init__(self, tools):
        self._tools = {t.name: t for t in tools}
        self._names = list(self._tools) + ["ghost"]

    def list_all(self):
        return list(self._names)

    def get(self, name):
        return self._tools.get(name)


class _FakeSessionProxy:
    def __init__(self, session, error=None):
        self._session = session
        self._error = error
        self.calls = 0

    def get(self):
        self.calls += 1
        if self._error is not None:
            raise RuntimeError(self._error)
        return self._session


@pytest.fixture
def app(monkeypatch):
    login_tool = _FakeTool("login_tool")
    cj_tool = _FakeTool("cj_tool")
    registry = _FakeRegistry([login_tool, cj_tool])
    session = object()
    session_proxy = _FakeSessionProxy(session)

    monkeypatch.setattr(server_module, "build_registry", lambda config: registry)
    monkeypatch.setattr(server_module, "SessionProxy", lambda config: session_proxy)

    return {
        "app": server_module.create_server(),
        "tools": {"login_tool": login_tool, "cj_tool": cj_tool},
        "session": session,
        "session_proxy": session_proxy,
    }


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


def test_list_tools_maps_registry(app):
    tools = _list_tools(app["app"])

    assert [t.name for t in tools] == ["login_tool", "cj_tool"]
    by_name = {t.name: t for t in tools}
    assert by_name["cj_tool"].description == "desc"
    assert by_name["cj_tool"].inputSchema == {"type": "object", "properties": {}}


def test_call_unknown_tool(app):
    result = _call_tool(app["app"], "nope")

    assert result["ok"] is False
    assert "Unknown tool: nope" in result["error"]
    assert "Available:" in result["error"]
    assert "login_tool" in result["error"]


def test_call_login_tool_without_session(app):
    result = _call_tool(app["app"], "login_tool", {"username": "u", "password": "p"})

    assert result["ok"] is True
    tool = app["tools"]["login_tool"]
    assert tool.calls == [
        {"session": None, "kwargs": {"username": "u", "password": "p"}}
    ]
    assert app["session_proxy"].calls == 0


def test_call_login_tool_error(app):
    app["tools"]["login_tool"].exc = ValueError("login failed")

    result = _call_tool(app["app"], "login_tool", {})

    assert result == {"ok": False, "error": "login failed"}


def test_call_requires_valid_session(app):
    app["session_proxy"]._error = "Session file not found: x"

    result = _call_tool(app["app"], "cj_tool", {})

    assert result["ok"] is False
    assert result["error"] == "Session file not found: x"
    assert result["hint"] == "Please run browser_login.py to login first."


def test_call_success_with_session(app):
    result = _call_tool(app["app"], "cj_tool", {"term": "2026-1"})

    assert result == {"ok": True, "tool": "cj_tool"}
    tool = app["tools"]["cj_tool"]
    assert tool.calls == [{"session": app["session"], "kwargs": {"term": "2026-1"}}]


def test_call_tool_error_is_reported_and_logged(app, caplog):
    app["tools"]["cj_tool"].exc = RuntimeError("boom")
    caplog.set_level(logging.ERROR, logger="gdmu_mcp")

    result = _call_tool(app["app"], "cj_tool", {})

    assert result == {"ok": False, "error": "boom"}
    messages = [r.message for r in caplog.records if r.name == "gdmu_mcp"]
    assert "Tool cj_tool failed" in messages

# -*- coding: utf-8 -*-
"""Smoke tests for GDmu MCP Server — covers core infrastructure.

IMPORTANT: server.py depends on the `mcp` PyPI package (>=1.0.0).  Test
classes that need it use pytest.importorskip("mcp") as their first test,
so they are gracefully skipped when running in a bare environment.

Likewise, build_registry tests need `gdmu_agent` (external dependency).
"""

import os
from pathlib import Path

import pytest


# ═════════════════════════════════════════════════════════════════════════
# 1.  Package metadata — always works (no deps)
# ═════════════════════════════════════════════════════════════════════════

class TestPackageMetadata:
    """Test gdmu_mcp package metadata — does NOT need server.py."""

    def test_version(self):
        from gdmu_mcp import __version__

        assert __version__ == "2.0.0"

    def test_license(self):
        from gdmu_mcp import __license__

        assert __license__ == "MIT"

    def test_main_module_entry(self):
        """python -m gdmu_mcp should have a callable main()."""
        from gdmu_mcp.__main__ import main

        assert callable(main)

    def test_server_module_import(self):
        """server.py top-level import — needs mcp."""
        pytest.importorskip("mcp")
        import server  # noqa: F401


# ═════════════════════════════════════════════════════════════════════════
# 2.  Config — needs server.py → needs mcp
# ═════════════════════════════════════════════════════════════════════════

class TestConfig:
    """Default values and env-override behavior."""

    def test_defaults(self):
        pytest.importorskip("mcp")
        from server import Config

        cfg = Config()
        assert cfg.jw_base == "https://jw.gdmu.edu.cn"
        assert cfg.auth_base == "https://authserver.gdmu.edu.cn"
        assert "jziotlogin" in cfg.cas_service
        assert cfg.debug is False

    def test_cas_service_derived_from_jw(self):
        pytest.importorskip("mcp")
        from server import Config

        cfg = Config()
        assert cfg.cas_service == cfg.jw_base + "/sso/jziotlogin"

    def test_debug_flag(self):
        pytest.importorskip("mcp")
        from server import Config

        os.environ.pop("GDMU_DEBUG", None)
        cfg = Config()
        assert cfg.debug is False

        try:
            os.environ["GDMU_DEBUG"] = "1"
            cfg = Config()
            assert cfg.debug is True

            os.environ["GDMU_DEBUG"] = "true"
            cfg = Config()
            assert cfg.debug is True

            os.environ["GDMU_DEBUG"] = "yes"
            cfg = Config()
            assert cfg.debug is True

            os.environ["GDMU_DEBUG"] = "0"
            cfg = Config()
            assert cfg.debug is False
        finally:
            os.environ.pop("GDMU_DEBUG", None)

    def test_custom_jw_base(self):
        pytest.importorskip("mcp")
        from server import Config

        try:
            os.environ["GDMU_JW_BASE"] = "https://jw.example.edu.cn"
            os.environ["GDMU_AUTH_BASE"] = "https://auth.example.edu.cn"
            cfg = Config()
            assert cfg.jw_base == "https://jw.example.edu.cn"
            assert cfg.auth_base == "https://auth.example.edu.cn"
            assert "example.edu.cn" in cfg.cas_service
        finally:
            os.environ.pop("GDMU_JW_BASE", None)
            os.environ.pop("GDMU_AUTH_BASE", None)

    def test_cookie_path_default(self):
        pytest.importorskip("mcp")
        from server import Config

        os.environ.pop("GDMU_COOKIE_PATH", None)
        cfg = Config()
        expected = str(Path(__file__).resolve().parent.parent / "jw_session.json")
        assert cfg.cookie_path == expected


# ═════════════════════════════════════════════════════════════════════════
# 3.  ToolRegistry — no external deps (stub tools only)
# ═════════════════════════════════════════════════════════════════════════

class TestToolRegistry:
    """ToolRegistry is in server.py, so mcp is required for import."""

    def test_empty_registry(self):
        pytest.importorskip("mcp")
        from server import ToolRegistry

        r = ToolRegistry()
        assert r.list_all() == []
        assert r.get("nonexistent") is None

    def test_register_and_get(self):
        pytest.importorskip("mcp")
        from server import ToolRegistry

        r = ToolRegistry()
        fake = _FakeTool("my-test-tool", "A test tool")
        r.register(fake)
        assert r.list_all() == ["my-test-tool"]
        assert r.get("my-test-tool") is fake

    def test_register_multiple(self):
        pytest.importorskip("mcp")
        from server import ToolRegistry

        r = ToolRegistry()
        r.register(_FakeTool("a", ""))
        r.register(_FakeTool("b", ""))
        r.register(_FakeTool("c", ""))
        assert sorted(r.list_all()) == ["a", "b", "c"]

    def test_get_unknown_returns_none(self):
        pytest.importorskip("mcp")
        from server import ToolRegistry

        r = ToolRegistry()
        r.register(_FakeTool("existing", ""))
        assert r.get("missing") is None


# ═════════════════════════════════════════════════════════════════════════
# 4.  SessionProxy — needs mcp for import
# ═════════════════════════════════════════════════════════════════════════

class TestSessionProxy:
    def test_no_cookie_file(self, temp_session_file):
        """Missing cookie file should raise RuntimeError with helpful message."""
        pytest.importorskip("mcp")
        from server import Config, SessionProxy

        cfg = Config()
        cfg.cookie_path = str(temp_session_file)
        sp = SessionProxy(cfg)
        with pytest.raises(RuntimeError, match="Session file not found"):
            sp.get()

    def test_bad_cookie_content(self, temp_session_file):
        """Invalid JSON in cookie file should raise RuntimeError."""
        pytest.importorskip("mcp")
        from server import Config, SessionProxy

        temp_session_file.write_text("not-json", encoding="utf-8")
        cfg = Config()
        cfg.cookie_path = str(temp_session_file)
        sp = SessionProxy(cfg)
        with pytest.raises(RuntimeError, match="Failed to read session file"):
            sp.get()

    def test_empty_cookie_list(self, temp_session_file, monkeypatch):
        """Empty cookie list [ ] — will reach warmup and then fail (no network)."""
        pytest.importorskip("mcp")
        from server import Config, SessionProxy

        class _FakeCookieJar:
            def set(self, *args, **kwargs):
                return None

        class _FakeSession:
            def __init__(self):
                self.headers = {}
                self.cookies = _FakeCookieJar()

            def get(self, *args, **kwargs):
                raise ConnectionError("no network")

        monkeypatch.setattr("requests.Session", _FakeSession)

        temp_session_file.write_text("[]", encoding="utf-8")
        cfg = Config()
        cfg.cookie_path = str(temp_session_file)
        sp = SessionProxy(cfg)
        with pytest.raises(RuntimeError, match="Session warmup failed"):
            sp.get()


# ═════════════════════════════════════════════════════════════════════════
# 5.  build_registry — needs b0th mcp AND gdmu_agent
# ═════════════════════════════════════════════════════════════════════════

class TestBuildRegistry:
    def test_build_registry_count(self):
        pytest.importorskip("mcp")
        pytest.importorskip("gdmu_agent")
        from server import Config, build_registry

        registry = build_registry(Config())
        tools = registry.list_all()
        assert len(tools) == 19, f"Expected 19 tools, got {len(tools)}: {tools}"

    def test_essential_tools_present(self):
        pytest.importorskip("mcp")
        pytest.importorskip("gdmu_agent")
        from server import Config, build_registry

        registry = build_registry(Config())
        tools = set(registry.list_all())
        for essential in ("cj_tool", "kb_tool", "ks_tool", "gpa_tool", "login_tool"):
            assert essential in tools, f"Missing essential tool: {essential}"


# ═════════════════════════════════════════════════════════════════════════
# Helpers
# ═════════════════════════════════════════════════════════════════════════

class _FakeTool:
    """Minimal tool stub for registry tests."""

    def __init__(self, name: str, description: str):
        self.name = name
        self.description = description
        self.parameters = {"type": "object", "properties": {}}

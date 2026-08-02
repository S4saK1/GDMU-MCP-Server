# -*- coding: utf-8 -*-
"""Tests for main() entry point and the __main__ guard."""

import asyncio
import logging
import runpy
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

pytest.importorskip("mcp")
import server as server_module


class _FakeApp:
    def __init__(self):
        self.run_args = None

    def create_initialization_options(self):
        return "init-options"

    async def run(self, read_stream, write_stream, init_options):
        self.run_args = (read_stream, write_stream, init_options)


def test_main_runs_stdio_server(monkeypatch, caplog):
    fake_app = _FakeApp()
    read_stream = object()
    write_stream = object()

    @asynccontextmanager
    async def fake_stdio_server():
        yield read_stream, write_stream

    monkeypatch.setattr(server_module, "create_server", lambda: fake_app)
    monkeypatch.setattr(server_module, "stdio_server", fake_stdio_server)
    caplog.set_level(logging.INFO, logger="gdmu_mcp")

    asyncio.run(server_module.main())

    assert fake_app.run_args == (read_stream, write_stream, "init-options")
    assert "GDmu MCP Server started" in caplog.text


def test_main_guard_runs_as_script(monkeypatch):
    calls = []

    def fake_asyncio_run(coro):
        calls.append(coro)
        coro.close()

    monkeypatch.setattr(asyncio, "run", fake_asyncio_run)
    runpy.run_path(str(Path(server_module.__file__)), run_name="__main__")

    assert len(calls) == 1

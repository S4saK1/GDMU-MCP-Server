# -*- coding: utf-8 -*-
"""Shared fixtures and helpers for GDmu MCP tests.

IMPORTANT: Do NOT import from server.py in this file — server.py depends on
mcp/gdmu_agent which may not be installed.  Each test file manages its own
imports via pytest.importorskip().
"""

import json
from pathlib import Path

import pytest


@pytest.fixture
def temp_session_file(tmp_path: Path) -> Path:
    """A writable path for a temporary session file."""
    p = tmp_path / "jw_session.json"
    return p


@pytest.fixture
def sample_cookies_json() -> str:
    """Realistic CAS session cookie payload as JSON string (no real secrets)."""
    cookies = [
        {
            "name": "CASTGC",
            "value": "TGT-dummy",
            "domain": "authserver.gdmu.edu.cn",
            "path": "/",
            "secure": True,
        },
        {
            "name": "iPlanetDirectoryPro",
            "value": "dummy",
            "domain": "jw.gdmu.edu.cn",
            "path": "/",
            "secure": False,
        },
    ]
    return json.dumps(cookies)

"""Tests for SessionProxy success paths and warmup behavior."""

import json
from typing import ClassVar

import pytest

pytest.importorskip("mcp")


class _FakeCookieJar:
    def __init__(self):
        self.entries = []

    def set(self, name, value, domain=None, path=None, secure=None):
        self.entries.append(
            {"name": name, "value": value, "domain": domain, "path": path, "secure": secure}
        )


class _FakeResponse:
    def __init__(self, url):
        self.url = url


class _FakeSession:
    instances: ClassVar[list] = []
    response_url = "https://jw.gdmu.edu.cn/xtgl/index_initMenu.html"
    raise_exc = None

    def __init__(self):
        self.headers = {}
        self.cookies = _FakeCookieJar()
        self.get_calls = []
        _FakeSession.instances.append(self)

    def get(self, url, **kwargs):
        self.get_calls.append((url, kwargs))
        if _FakeSession.raise_exc is not None:
            raise _FakeSession.raise_exc
        return _FakeResponse(_FakeSession.response_url)


@pytest.fixture
def fake_session(monkeypatch):
    _FakeSession.instances = []
    _FakeSession.response_url = "https://jw.gdmu.edu.cn/xtgl/index_initMenu.html"
    _FakeSession.raise_exc = None
    monkeypatch.setattr("requests.Session", _FakeSession)
    return _FakeSession


@pytest.fixture
def proxy_config(temp_session_file):
    from server import Config

    cfg = Config()
    cfg.cookie_path = str(temp_session_file)
    return cfg


def test_get_success_assembles_cookies_and_warms_up(
    fake_session, proxy_config, temp_session_file, sample_cookies_json
):
    from server import SessionProxy

    temp_session_file.write_text(sample_cookies_json, encoding="utf-8")
    sp = SessionProxy(proxy_config)

    session = sp.get()

    inst = fake_session.instances[0]
    assert session is inst
    assert inst.headers["User-Agent"].startswith("Mozilla/5.0")
    assert inst.get_calls == [
        (
            "https://jw.gdmu.edu.cn/xtgl/index_initMenu.html",
            {"timeout": 30, "allow_redirects": True},
        )
    ]
    assert inst.cookies.entries == [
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


def test_get_cookie_defaults_path_and_secure(fake_session, proxy_config, temp_session_file):
    from server import SessionProxy

    cookies = json.dumps([{"name": "n", "value": "v", "domain": "d"}])
    temp_session_file.write_text(cookies, encoding="utf-8")
    sp = SessionProxy(proxy_config)

    sp.get()

    entry = fake_session.instances[0].cookies.entries[0]
    assert entry["path"] == "/"
    assert entry["secure"] is False


def test_get_caches_session(fake_session, proxy_config, temp_session_file, sample_cookies_json):
    from server import SessionProxy

    temp_session_file.write_text(sample_cookies_json, encoding="utf-8")
    sp = SessionProxy(proxy_config)

    first = sp.get()
    second = sp.get()

    assert first is second
    assert len(fake_session.instances) == 1
    assert len(fake_session.instances[0].get_calls) == 1


def test_get_detects_session_expired(
    fake_session, proxy_config, temp_session_file, sample_cookies_json
):
    from server import SessionProxy

    temp_session_file.write_text(sample_cookies_json, encoding="utf-8")
    fake_session.response_url = "https://authserver.gdmu.edu.cn/authserver/login?service=x"
    sp = SessionProxy(proxy_config)

    with pytest.raises(RuntimeError, match="Session expired"):
        sp.get()


def test_get_warmup_failure(fake_session, proxy_config, temp_session_file, sample_cookies_json):
    import requests

    from server import SessionProxy

    temp_session_file.write_text(sample_cookies_json, encoding="utf-8")
    fake_session.raise_exc = requests.ConnectionError("boom")
    sp = SessionProxy(proxy_config)

    with pytest.raises(RuntimeError, match="Session warmup failed: boom"):
        sp.get()


def test_get_error_is_cached(fake_session, proxy_config, temp_session_file, sample_cookies_json):
    import requests

    from server import SessionProxy

    temp_session_file.write_text(sample_cookies_json, encoding="utf-8")
    fake_session.raise_exc = requests.ConnectionError("boom")
    sp = SessionProxy(proxy_config)

    with pytest.raises(RuntimeError, match="Session warmup failed"):
        sp.get()
    with pytest.raises(RuntimeError, match="Session warmup failed"):
        sp.get()

    assert len(fake_session.instances) == 1

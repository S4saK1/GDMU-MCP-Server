# ruff: noqa: S101  （pytest 测试天然使用 assert，与既有测试口径一致）
"""测试：Academic Copilot Web UI — Dashboard API HTTP 层（Commit 29 Step 8）。

webui/server.py（stdlib ThreadingHTTPServer）：
- /api/health /api/students /api/dashboard 端点契约；
- 错误契约：{ok:false, error:{code, detail}} + HTTP 400/404/405；
- 静态资源：dist 优先，开发源白名单（styles/ src/ + index.html）；
- 安全：路径穿越防护、白名单扩展名、CSP / nosniff 头、不暴露
  registry / release / audit / sqlite 端点；
- 并发：ThreadingHTTPServer 多线程可并行响应。

覆盖（≈25）：A. API 端点（9）/ B. 错误契约（6）/ C. 静态资源（7）/
D. 安全头 + 并发（3）。
"""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import tempfile
import threading
from pathlib import Path

import pytest

from academic_copilot.kernel import CopilotKernel
from academic_copilot.webui.server import (
    _DIST_DIR,
    _FRONTEND_DIR,
    create_server,
)

_DEMO_HASH = "e3b8bdfe1d68a13a"


def _kernel() -> CopilotKernel:
    """fixture 路径 kernel + tmp 仓库（零写入真实 data/ sqlite）。"""
    from academic_copilot.evaluation.repository import EvaluationRepository
    from academic_copilot.knowledge_audit.repository import AuditRepository
    from academic_copilot.knowledge_registry.release_repository import (
        KnowledgeReleaseRepository,
    )
    from academic_copilot.knowledge_registry.repository import (
        KnowledgeRegistryRepository,
    )
    from academic_copilot.reconciliation.repository import (
        ReconciliationRepository,
    )

    tmp = Path(tempfile.mkdtemp(prefix="webui-server-test-"))
    return CopilotKernel(
        application=None,
        state_repo=None,
        cj_source=None,
        grxx_source=None,
        reconciliation_repo=ReconciliationRepository(tmp / "recon.sqlite"),
        evaluation_repo=EvaluationRepository(tmp / "eval.sqlite"),
        registry_repo=KnowledgeRegistryRepository(tmp / "registry.sqlite"),
        release_repo=KnowledgeReleaseRepository(tmp / "release.sqlite"),
        audit_repo=AuditRepository(tmp / "audit.sqlite"),
    )


@contextlib.contextmanager
def _serve(monkeypatch=None, frontend_dir: Path | None = None,
           dist_dir: Path | None = None):
    """临时端口起服；可注入静态目录（默认指向真实 frontend/）。

    只注入 frontend_dir 时，dist 固定指向不存在的子目录，避免真实
    frontend/dist 构建产物干扰静态根选择。
    """
    if monkeypatch is not None:
        if frontend_dir is not None:
            monkeypatch.setattr("academic_copilot.webui.server._FRONTEND_DIR",
                                frontend_dir)
        monkeypatch.setattr(
            "academic_copilot.webui.server._DIST_DIR",
            dist_dir if dist_dir is not None
            else (frontend_dir / "dist" if frontend_dir is not None else _DIST_DIR),
        )
    server = create_server(port=0)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield host, port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _get(host: str, port: int, path: str) -> tuple[int, dict, dict]:
    conn = http.client.HTTPConnection(host, port, timeout=10)
    conn.request("GET", path)
    response = conn.getresponse()
    body = response.read().decode("utf-8", errors="replace")
    headers = {k.lower(): v for k, v in response.getheaders()}
    conn.close()
    try:
        payload = json.loads(body) if body else {}
    except json.JSONDecodeError:
        payload = {}
    return response.status, payload, headers


# ═══ A. API 端点（9）═════════════════════════════════════


def test_health_ok(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(host, port, "/api/health")
    assert status == 200
    assert payload["ok"] is True
    assert payload["service"] == "academic-copilot-webui"


def test_health_content_type_json(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        _, _, headers = _get(host, port, "/api/health")
    assert headers["content-type"].startswith("application/json")


def test_students_list(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(host, port, "/api/students")
    assert status == 200
    students = payload["data"]["students"]
    assert len(students) == 2
    for row in students:
        assert set(row.keys()) == {
            "student_hash", "major", "major_code", "label",
        }


def test_dashboard_ok(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(host, port, f"/api/dashboard?student={_DEMO_HASH}")
    assert status == 200
    assert payload["ok"] is True
    assert payload["data"]["gpa"] is not None
    assert payload["data"]["risk_level"] in ("LOW", "MEDIUM", "HIGH")
    assert payload["data"]["college"] == "外国语学院"


def test_dashboard_version_param(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(
            host, port, f"/api/dashboard?student={_DEMO_HASH}&version=2025"
        )
    assert status == 200
    assert payload["data"]["version"] == "2025"


def test_dashboard_unknown_student(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(host, port, "/api/dashboard?student=nope")
    assert status == 404
    assert payload["error"]["code"] == "STUDENT_NOT_FOUND"


def test_dashboard_unknown_version(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(
            host, port, f"/api/dashboard?student={_DEMO_HASH}&version=1999"
        )
    assert status == 404
    assert payload["error"]["code"] == "MAJOR_NOT_FOUND"


def test_api_does_not_expose_internals(monkeypatch):
    """registry / release / audit / sqlite 等内部端点一律 404。"""
    with _serve(monkeypatch) as (host, port):
        for path in ("/api/registry", "/api/release", "/api/audit",
                     "/api/gate", "/api/kernel", "/api/state"):
            status, payload, _ = _get(host, port, path)
            assert status == 404, path
            assert payload["error"]["code"] == "NOT_FOUND"


def test_concurrent_requests(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        results: list[int] = []
        errors: list[Exception] = []

        def _hit():
            try:
                status, _, _ = _get(host, port, "/api/health")
                results.append(status)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=_hit) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
    assert not errors
    assert results == [200] * 6


# ═══ B. 错误契约（6）═════════════════════════════════════


def test_dashboard_missing_student_param(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(host, port, "/api/dashboard")
    assert status == 400
    assert payload["error"]["code"] == "MISSING_STUDENT"


def test_unknown_api_endpoint(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(host, port, "/api/does-not-exist")
    assert status == 404
    assert payload["error"]["code"] == "NOT_FOUND"


def test_post_method_not_allowed(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        conn = http.client.HTTPConnection(host, port, timeout=10)
        conn.request("POST", "/api/dashboard")
        response = conn.getresponse()
        body = response.read().decode()
        allow = response.getheader("Allow")
        conn.close()
    assert response.status == 405
    assert allow == "GET"
    assert "METHOD_NOT_ALLOWED" in body


def test_error_payload_shape(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        _, payload, _ = _get(host, port, "/api/dashboard?student=nope")
    assert set(payload.keys()) == {"ok", "error"}
    assert set(payload["error"].keys()) == {"code", "detail"}
    assert payload["ok"] is False


def test_dashboard_quiet_on_garbage_query(monkeypatch):
    """畸形查询参数不崩溃（不返回 500）。"""
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(host, port, "/api/dashboard?student=")
    assert status == 400
    assert payload["error"]["code"] == "MISSING_STUDENT"


def test_dashboard_encoded_student(monkeypatch):
    """URL 编码的 student 参数可解析。"""
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(
            host, port, "/api/dashboard?student=student_demo"
        )
    assert status == 200
    assert payload["data"]["student_hash"] == _DEMO_HASH


# ═══ C. 静态资源（7）═════════════════════════════════════


def _make_frontend(tmp_path: Path) -> Path:
    root = tmp_path / "frontend"
    (root / "styles").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "index.html").write_text(
        "<!doctype html><title>ACADEMIC COPILOT</title>", encoding="utf-8"
    )
    (root / "styles" / "tokens.css").write_text(":root{}", encoding="utf-8")
    (root / "src" / "main.js").write_text("export const x = 1;", encoding="utf-8")
    (root / "package.json").write_text("{}", encoding="utf-8")
    (root / "secret.txt").write_text("top secret", encoding="utf-8")
    (root.parent / "outside.txt").write_text("outside", encoding="utf-8")
    return root


def test_static_index_dev(monkeypatch, tmp_path):
    root = _make_frontend(tmp_path)
    with _serve(monkeypatch, frontend_dir=root) as (host, port):
        for path in ("/", "/index.html"):
            status, _payload, headers = _get(host, port, path)
            assert status == 200, path
            assert headers["content-type"].startswith("text/html")


def test_static_whitelisted_prefixes(monkeypatch, tmp_path):
    root = _make_frontend(tmp_path)
    with _serve(monkeypatch, frontend_dir=root) as (host, port):
        status, _, headers = _get(host, port, "/styles/tokens.css")
        assert status == 200
        assert headers["content-type"].startswith("text/css")
        status, _, _ = _get(host, port, "/src/main.js")
        assert status == 200


def test_static_dev_blocks_non_whitelisted(monkeypatch, tmp_path):
    root = _make_frontend(tmp_path)
    with _serve(monkeypatch, frontend_dir=root) as (host, port):
        for path in ("/package.json", "/secret.txt", "/vite.config.js"):
            status, _, _ = _get(host, port, path)
            assert status == 404, path


def test_static_path_traversal_blocked(monkeypatch, tmp_path):
    root = _make_frontend(tmp_path)
    with _serve(monkeypatch, frontend_dir=root) as (host, port):
        attempts = (
            "/../outside.txt",
            "/%2e%2e/outside.txt",
            "/..%2Foutside.txt",
            "/styles/../secret.txt",
            "/styles/%2e%2e/secret.txt",
            "/..%5C..%5Coutside.txt",
        )
        for path in attempts:
            status, _, _ = _get(host, port, path)
            assert status == 404, path


def test_static_forbidden_extensions(monkeypatch, tmp_path):
    root = _make_frontend(tmp_path)
    (root / "data.sqlite").write_bytes(b"sqlite")
    (root / "config.json").write_text("{}", encoding="utf-8")
    with _serve(monkeypatch, frontend_dir=root) as (host, port):
        for path in ("/data.sqlite", "/config.json", "/.gitignore"):
            status, _, _ = _get(host, port, path)
            assert status == 404, path


def test_static_dist_mode(monkeypatch, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<title>built</title>", encoding="utf-8")
    (dist / "assets" / "app-abc123.js").write_text("console.log(1)", encoding="utf-8")
    root = _make_frontend(tmp_path)
    with _serve(monkeypatch, frontend_dir=root, dist_dir=dist) as (host, port):
        status, _, _ = _get(host, port, "/assets/app-abc123.js")
        assert status == 200
        status, _, _ = _get(host, port, "/")
        assert status == 200


def test_real_frontend_served():
    """真实 frontend/（构建产物优先）可被静态服务。"""
    if not (_FRONTEND_DIR / "index.html").exists():
        pytest.skip("frontend/index.html 尚未创建")
    server = create_server(port=0)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection(host, port, timeout=10)
        conn.request("GET", "/")
        response = conn.getresponse()
        body = response.read().decode("utf-8", errors="replace")
        headers = {k.lower(): v for k, v in response.getheaders()}
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    assert response.status == 200
    assert "ACADEMIC COPILOT" in body
    assert headers["content-type"].startswith("text/html")


# ═══ D. 安全头（3）═══════════════════════════════════════


def test_csp_header_present(monkeypatch, tmp_path):
    root = _make_frontend(tmp_path)
    with _serve(monkeypatch, frontend_dir=root) as (host, port):
        _, _, headers = _get(host, port, "/")
    assert "default-src 'self'" in headers["content-security-policy"]


def test_nosniff_header(monkeypatch, tmp_path):
    root = _make_frontend(tmp_path)
    with _serve(monkeypatch, frontend_dir=root) as (host, port):
        _, _, headers = _get(host, port, "/api/health")
    assert headers["x-content-type-options"] == "nosniff"


def test_server_binds_localhost():
    server = create_server(port=0)
    host, _ = server.server_address
    server.server_close()
    assert host == "127.0.0.1"


def test_server_queries_do_not_write_real_data():
    """默认装配的服务器查询前后，真实 data/*.sqlite 哈希不变（零写入）。"""
    data_dir = Path(__file__).resolve().parent.parent / "data"
    targets = [p for p in data_dir.glob("*.sqlite") if p.exists()]
    assert targets
    before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in targets}
    server = create_server(port=0)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for _ in range(2):
            status, payload, _ = _get(host, port, f"/api/dashboard?student={_DEMO_HASH}")
            assert status == 200
            assert payload["ok"] is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    after = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in targets}
    assert before == after


# ═══ E. Commit 30 Web Application 端点（9）════════════════


def test_profile_endpoint(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(
            host, port, f"/api/profile?student={_DEMO_HASH}"
        )
    assert status == 200
    assert payload["data"]["major"] == "英语"
    assert payload["data"]["college"] == "外国语学院"
    assert len(payload["data"]["modules"]) == 5


def test_courses_endpoint(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(
            host, port, f"/api/courses?student={_DEMO_HASH}"
        )
    assert status == 200
    assert payload["data"]["count"] == 109
    assert payload["data"]["courses"][0]["id"] == "ENG001"


def test_course_endpoint(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(
            host, port, f"/api/course?student={_DEMO_HASH}&id=ENG001"
        )
    assert status == 200
    assert payload["data"]["course"]["name"] == "中国文化概要"


def test_course_endpoint_not_found(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(
            host, port, f"/api/course?student={_DEMO_HASH}&id=NOPE"
        )
    assert status == 404
    assert payload["error"]["code"] == "COURSE_NOT_FOUND"


def test_course_endpoint_missing_id(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(
            host, port, f"/api/course?student={_DEMO_HASH}"
        )
    assert status == 400
    assert payload["error"]["code"] == "INVALID_REQUEST"


def test_graduation_endpoint(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(
            host, port, f"/api/graduation?student={_DEMO_HASH}"
        )
    assert status == 200
    data = payload["data"]
    assert data["total_credit"] == 124.0
    assert data["student"]["completed_credits"] == 87.5
    assert len(data["modules"]) == 5


def test_system_endpoint(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        status, payload, _ = _get(host, port, "/api/system")
    assert status == 200
    data = payload["data"]
    assert data["mode"] == "READ ONLY"
    assert data["agent"] == "DISABLED"
    assert data["llm"] == "DISABLED"
    assert data["rag"] == "DISABLED"
    assert len(data["majors"]) >= 1


def test_new_endpoints_missing_student_400(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        for path in ("/api/profile", "/api/courses",
                     "/api/course?id=ENG001", "/api/graduation"):
            status, payload, _ = _get(host, port, path)
            assert status == 400, path
            assert payload["error"]["code"] == "MISSING_STUDENT", path


def test_system_endpoint_no_internal_governance(monkeypatch):
    """HTTP 层 system 视图不含 registry / release / audit 内容。"""
    with _serve(monkeypatch) as (host, port):
        _, payload, _ = _get(host, port, "/api/system")
    serialized = str(payload["data"]).lower()
    for marker in ("registry", "release", "audit", "sqlite"):
        assert marker not in serialized


def test_new_endpoints_csp_header(monkeypatch):
    with _serve(monkeypatch) as (host, port):
        _, _, headers = _get(host, port, "/api/system")
    assert "default-src 'self'" in headers["content-security-policy"]

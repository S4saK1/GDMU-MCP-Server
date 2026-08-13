"""Academic Copilot Web UI — Dashboard API + 静态资源服务器（Commit 29）。

stdlib 实现（http.server.ThreadingHTTPServer），**零新增 Python 依赖**：

    GET /                  → 前端 index.html（dist 存在用构建产物，否则开发源）
    GET /styles/*, /src/*  → 前端静态资源（仅开发源模式）
    GET /assets/*          → 构建产物静态资源（dist 模式）
    GET /api/health        → {ok: true, service, version}
    GET /api/students      → fixture 学生清单（demo 模式，仅哈希 / 专业 / 代码）
    GET /api/dashboard     → 公开 Dashboard View Model（?student= &version=）

安全边界：
- 默认绑定 127.0.0.1（本地开发）；静态文件路径穿越防护（resolve + 前缀校验，
  拒绝 .. / \\ / 空字节；白名单扩展名）；
- 前端只消费公开 View Model：不暴露 kernel / registry / release / audit /
  sqlite / 数据库路径；
- 响应带 CSP / nosniff 头；错误统一 JSON 契约 {ok:false, error:{code, detail}}。

架构边界（Commit 29 Step 15）：Web UI → Dashboard API → Academic Dashboard
→ Context / Plan / Explanation。本层只做参数解析与结果包装，不包含任何
业务判定；全部指标来自 Academic Dashboard（前端零计算）。
"""

from __future__ import annotations

import argparse
import json
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from academic_copilot.kernel import CopilotKernel
from academic_copilot.webui.view import (
    DashboardAPIError,
    build_course_view_model,
    build_courses_view_model,
    build_dashboard_view_model,
    build_graduation_view_model,
    build_profile_view_model,
    build_system_view_model,
    list_student_fixtures,
)

__all__ = ["create_server", "main"]

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787

# 开发源模式静态白名单（只允许样式 / 源码，禁止 node_modules / 配置文件）
_DEV_ALLOWED_PREFIXES = ("styles/", "src/")
# 允许的静态扩展名（拒绝 .py / .sqlite / .json 配置等）
_ALLOWED_EXTENSIONS = frozenset(
    {".html", ".css", ".js", ".mjs", ".svg", ".png", ".jpg", ".jpeg",
     ".webp", ".ico", ".map", ".txt", ".woff2"}
)
# 内容类型（按扩展名）
_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".map": "application/json",
    ".txt": "text/plain; charset=utf-8",
    ".woff2": "font/woff2",
}

_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; "
    "connect-src 'self'; "
    "font-src 'self'; "
    "base-uri 'self'; "
    "form-action 'self'"
)

_FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
_DIST_DIR = _FRONTEND_DIR / "dist"


def _static_root() -> Path:
    """静态根：dist（构建产物）优先，否则开发源目录。"""
    return _DIST_DIR if _DIST_DIR.is_dir() else _FRONTEND_DIR


def _read_static(request_path: str) -> tuple[bytes | None, str | None]:
    """路径穿越防护 + 白名单的静态读取。

    返回 (body, content_type)；不可服务 → (None, None)。
    """
    if "%" in request_path:
        request_path = unquote(request_path)
    if "\x00" in request_path:
        return None, None
    rel = request_path.lstrip("/")
    if not rel or rel.endswith("/"):
        rel = "index.html"
    if ".." in rel.split("/") or "\\" in rel:
        return None, None
    ext = Path(rel).suffix.lower()
    if ext not in _ALLOWED_EXTENSIONS:
        return None, None
    root = _static_root()
    if root == _DIST_DIR:
        # 构建产物目录内任意白名单文件（无前缀限制）
        pass
    else:
        # 开发源模式：只允许 index.html 与白名单前缀
        if rel != "index.html" and not rel.startswith(_DEV_ALLOWED_PREFIXES):
            return None, None
    target = (root / rel).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError:
        return None, None
    try:
        body = target.read_bytes()
    except (OSError, ValueError):
        return None, None
    return body, _CONTENT_TYPES.get(ext, "application/octet-stream")


class _Handler(BaseHTTPRequestHandler):
    """单请求处理器（kernel 由 create_server 注入类属性）。"""

    kernel: CopilotKernel | None = None
    server_version = "AcademicCopilotWebUI/0.1"

    # ── 公共响应 ──────────────────────────────────────────

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._send_common_headers()
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(
        self, body: bytes, content_type: str, status: int = 200
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self._send_common_headers()
        self.end_headers()
        self.wfile.write(body)

    def _send_common_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", _CONTENT_SECURITY_POLICY)
        self.send_header("Referrer-Policy", "no-referrer")

    def _send_error_json(self, status: int, code: str, detail: str) -> None:
        self._send_json(
            {"ok": False, "error": {"code": code, "detail": detail}},
            status=status,
        )

    # ── 路由 ──────────────────────────────────────────────

    # BaseHTTPRequestHandler 要求 do_GET / do_POST 命名（N802 豁免）
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/health":
            self._handle_health()
            return
        if path == "/api/students":
            self._handle_students()
            return
        if path == "/api/dashboard":
            self._handle_dashboard(parse_qs(parsed.query))
            return
        if path == "/api/profile":
            self._handle_profile(parse_qs(parsed.query))
            return
        if path == "/api/courses":
            self._handle_courses(parse_qs(parsed.query))
            return
        if path == "/api/course":
            self._handle_course(parse_qs(parsed.query))
            return
        if path == "/api/graduation":
            self._handle_graduation(parse_qs(parsed.query))
            return
        if path == "/api/system":
            self._handle_system()
            return
        if path.startswith("/api/"):
            self._send_error_json(404, "NOT_FOUND", f"unknown api endpoint: {path}")
            return
        body, content_type = _read_static(path)
        if body is None:
            self._send_error_json(404, "NOT_FOUND", "resource not found")
            return
        self._send_bytes(body, content_type)

    def do_POST(self) -> None:
        self.send_response(405)
        self.send_header("Allow", "GET")
        self._send_common_headers()
        self.end_headers()
        self.wfile.write(
            b'{"ok":false,"error":{"code":"METHOD_NOT_ALLOWED",'
            b'"detail":"only GET is supported"}}'
        )

    # ── API handlers ──────────────────────────────────────

    def _handle_health(self) -> None:
        self._send_json(
            {"ok": True, "service": "academic-copilot-webui", "version": "0.1.0"}
        )

    def _handle_students(self) -> None:
        try:
            students = list_student_fixtures()
        except Exception as e:  # noqa: BLE001 —— fixture 读取失败 → 500
            self._send_error_json(500, "INTERNAL_ERROR", str(e))
            return
        self._send_json({"ok": True, "data": {"students": students}})

    def _handle_dashboard(self, query: dict[str, list[str]]) -> None:
        student = self._first(query, "student")
        version = self._first(query, "version")
        try:
            model = build_dashboard_view_model(
                self.kernel, student, version=version
            )
        except DashboardAPIError as e:
            self._send_error_json(e.http_status, e.code, e.detail)
            return
        except Exception as e:  # noqa: BLE001 —— 兜底 500，不泄露内部细节
            self._send_error_json(
                500, "INTERNAL_ERROR", f"dashboard query failed: {type(e).__name__}"
            )
            return
        self._send_json({"ok": True, "data": model})

    def _dispatch_view(self, builder) -> None:
        """通用只读视图分发（Commit 30）：builder() → {ok, data} / 错误契约。"""
        try:
            model = builder()
        except DashboardAPIError as e:
            self._send_error_json(e.http_status, e.code, e.detail)
            return
        except Exception as e:  # noqa: BLE001 —— 兜底 500，不泄露内部细节
            self._send_error_json(
                500, "INTERNAL_ERROR", f"view query failed: {type(e).__name__}"
            )
            return
        self._send_json({"ok": True, "data": model})

    def _handle_profile(self, query: dict[str, list[str]]) -> None:
        student = self._first(query, "student")
        version = self._first(query, "version")
        self._dispatch_view(
            lambda: build_profile_view_model(self.kernel, student, version=version)
        )

    def _handle_courses(self, query: dict[str, list[str]]) -> None:
        student = self._first(query, "student")
        version = self._first(query, "version")
        self._dispatch_view(
            lambda: build_courses_view_model(self.kernel, student, version=version)
        )

    def _handle_course(self, query: dict[str, list[str]]) -> None:
        student = self._first(query, "student")
        version = self._first(query, "version")
        course_id = self._first(query, "id")
        self._dispatch_view(
            lambda: build_course_view_model(
                self.kernel, student, version=version, course_id=course_id
            )
        )

    def _handle_graduation(self, query: dict[str, list[str]]) -> None:
        student = self._first(query, "student")
        version = self._first(query, "version")
        self._dispatch_view(
            lambda: build_graduation_view_model(self.kernel, student, version=version)
        )

    def _handle_system(self) -> None:
        self._dispatch_view(build_system_view_model)

    @staticmethod
    def _first(query: dict[str, list[str]], key: str) -> str:
        values = query.get(key) or []
        return values[0] if values else ""

    # ── 日志（静默，避免刷屏）────────────────────────────

    def log_message(self, format: str, *args: Any) -> None:
        return


def create_server(
    host: str = DEFAULT_HOST,
    port: int = 0,
    kernel: CopilotKernel | None = None,
) -> ThreadingHTTPServer:
    """装配 ThreadingHTTPServer（默认 127.0.0.1 + 临时端口）。

    kernel 缺省按 fixture 路径构造（scripts/academic_dashboard.py 同口径：
    application/state/cj/grxx 全部 None —— 只走 data/students + 知识数据集，
    零网络、零 ADE 判定链）；registry / release / audit / evaluation /
    reconciliation 仓库注入 **临时目录**——Dashboard 查询链路不使用这些
    仓库，Web UI 层保证对真实 data/*.sqlite **零写入**。
    """
    if kernel is None:
        kernel = _build_fixture_kernel()
    _Handler.kernel = kernel
    server = ThreadingHTTPServer((host, port), _Handler)
    server.daemon_threads = True
    return server


def _build_fixture_kernel() -> CopilotKernel:
    """fixture 路径 + 临时仓库的只读 kernel（零写入真实 data/ sqlite）。"""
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

    tmp = Path(tempfile.mkdtemp(prefix="academic-copilot-webui-"))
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Academic Copilot Web UI（Dashboard API + 静态资源）"
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="监听端口（默认 8787）")
    args = parser.parse_args(argv)

    server = create_server(host=args.host, port=args.port)
    host, port = server.server_address
    static = _static_root()
    print(f"Academic Copilot Web UI → http://{host}:{port}  (static: {static})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

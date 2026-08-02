"""GDmu MCP Server — 独立可部署的 MCP Server，包装 gdmu_agent 工具 (19 tools)。

启动:  python server.py
前置:  1. pip install gdmu-agent mcp playwright
       2. python browser_login.py 登录一次
"""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from io import StringIO
from pathlib import Path
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

logging.basicConfig(level=logging.WARNING, format="[gdmu-mcp] %(message)s", stream=sys.stderr)
logger = logging.getLogger("gdmu_mcp")


class Config:
    def __init__(self) -> None:
        self.jw_base = os.getenv("GDMU_JW_BASE", "https://jw.gdmu.edu.cn")
        self.auth_base = os.getenv("GDMU_AUTH_BASE", "https://authserver.gdmu.edu.cn")
        self.cas_service = os.getenv("GDMU_CAS_SERVICE", self.jw_base + "/sso/jziotlogin")
        self.cookie_path = os.getenv(
            "GDMU_COOKIE_PATH",
            str(Path(__file__).resolve().parent / "jw_session.json"),
        )
        self.debug = os.getenv("GDMU_DEBUG", "").lower() in ("1", "true", "yes")


@contextmanager
def _capture_stdout() -> Iterator[None]:
    old = sys.stdout
    sys.stdout = StringIO()
    try:
        yield
    finally:
        captured = sys.stdout.getvalue()
        sys.stdout = old
        if captured.strip():
            logger.debug("stdout: %s", captured[:200])


class SessionProxy:
    def __init__(self, config: Config):
        self.config = config
        self._session: Any = None
        self._loaded = False
        self._error: str | None = None

    def get(self) -> Any:
        if self._error:
            raise RuntimeError(self._error)
        if self._loaded:
            return self._session
        self._loaded = True

        cp = Path(self.config.cookie_path)
        if not cp.exists():
            self._error = f"Session file not found: {cp}. Please run browser_login.py first."
            raise RuntimeError(self._error)

        try:
            cookies = json.loads(cp.read_text("utf-8"))
        except Exception as e:  # noqa: BLE001
            self._error = f"Failed to read session file: {e}"
            raise RuntimeError(self._error)

        import requests

        s = requests.Session()
        s.headers.update(
            {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        )
        for c in cookies:
            s.cookies.set(
                c["name"],
                c["value"],
                domain=c["domain"],
                path=c.get("path", "/"),
                secure=bool(c.get("secure", False)),
            )

        try:
            jw = self.config.jw_base
            r = s.get(jw + "/xtgl/index_initMenu.html", timeout=30, allow_redirects=True)
            if "authserver" in r.url and "login" in r.url:
                self._error = "Session expired. Please re-run browser_login.py."
                self._session = None
                raise RuntimeError(self._error)
        except RuntimeError:
            raise
        except Exception as e:  # noqa: BLE001
            self._error = f"Session warmup failed: {e}"
            raise RuntimeError(self._error)

        self._session = s
        logger.info("Session validated")
        return self._session


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Any] = {}

    def register(self, tool: Any) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Any:
        return self._tools.get(name)

    def list_all(self) -> list[str]:
        return list(self._tools.keys())


def build_registry(config: Config) -> ToolRegistry:
    registry = ToolRegistry()

    from gdmu_agent.config import Config as AgentConfig

    agent_cfg = AgentConfig(cookie_path=config.cookie_path)

    # Core tools
    from gdmu_agent.tools.academic_profile_tool import AcademicProfileTool

    # NEW: additional student tools
    from gdmu_agent.tools.cdjy_tool import CdjyTool
    from gdmu_agent.tools.cj_tool import CjTool
    from gdmu_agent.tools.conflict_tool import ConflictTool
    from gdmu_agent.tools.countdown_tool import CountdownTool
    from gdmu_agent.tools.course_select_tool import CourseSelectTool
    from gdmu_agent.tools.credit_simulator_tool import CreditSimulatorTool
    from gdmu_agent.tools.cxbm_tool import CxbmTool
    from gdmu_agent.tools.gpa_tool import GpaTool
    from gdmu_agent.tools.graduation_analyzer_tool import GraduationAnalyzerTool
    from gdmu_agent.tools.graduation_planner_tool import GraduationPlannerTool
    from gdmu_agent.tools.grxx_tool import GrxxTool
    from gdmu_agent.tools.kb_tool import KbTool
    from gdmu_agent.tools.kjgl_tool import KjglTool
    from gdmu_agent.tools.ks_tool import KsTool
    from gdmu_agent.tools.login_tool import LoginTool
    from gdmu_agent.tools.warning_tool import WarningTool
    from gdmu_agent.tools.xsjc_tool import XsjcTool
    from gdmu_agent.tools.xsxyqk_tool import XsxyqkTool

    registry.register(LoginTool(config=agent_cfg))
    registry.register(CjTool(config=agent_cfg))
    registry.register(GpaTool(config=agent_cfg))
    registry.register(KbTool(config=agent_cfg))
    registry.register(KsTool(config=agent_cfg))
    registry.register(GrxxTool(config=agent_cfg))
    registry.register(XsxyqkTool(config=agent_cfg))
    registry.register(ConflictTool(config=agent_cfg))
    registry.register(CountdownTool(config=agent_cfg))
    registry.register(CourseSelectTool(config=agent_cfg))
    registry.register(WarningTool(config=agent_cfg))
    registry.register(CdjyTool(config=agent_cfg))
    registry.register(CxbmTool(config=agent_cfg))
    registry.register(KjglTool(config=agent_cfg))
    registry.register(XsjcTool(config=agent_cfg))
    registry.register(AcademicProfileTool(config=agent_cfg))
    registry.register(GraduationAnalyzerTool(config=agent_cfg))
    registry.register(GraduationPlannerTool(config=agent_cfg))
    registry.register(CreditSimulatorTool(config=agent_cfg))

    return registry


def create_server() -> Server:
    config = Config()
    registry = build_registry(config)
    session_proxy = SessionProxy(config)

    app = Server("gdmu-mcp")

    @app.list_tools()  # type: ignore[no-untyped-call, untyped-decorator]
    async def list_tools() -> list[Tool]:
        tools: list[Tool] = []
        for name in registry.list_all():
            tool = registry.get(name)
            if tool is None:
                continue
            tools.append(
                Tool(name=tool.name, description=tool.description, inputSchema=tool.parameters)
            )
        return tools

    @app.call_tool()  # type: ignore[untyped-decorator]
    async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
        tool = registry.get(name)
        if tool is None:
            return [
                TextContent(
                    type="text",
                    text=json.dumps(
                        {
                            "ok": False,
                            "error": f"Unknown tool: {name}. Available: {', '.join(registry.list_all())}",
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                )
            ]

        if name == "login_tool":
            with _capture_stdout():
                try:
                    result = tool.execute(session=None, **arguments)
                except Exception as e:  # noqa: BLE001
                    result = {"ok": False, "error": str(e)}
            return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]

        try:
            session = session_proxy.get()
        except RuntimeError as e:
            return [
                TextContent(
                    type="text",
                    text=json.dumps(
                        {
                            "ok": False,
                            "error": str(e),
                            "hint": "Please run browser_login.py to login first.",
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                )
            ]

        with _capture_stdout():
            try:
                result = tool.execute(session=session, **arguments)
            except Exception as e:
                logger.exception("Tool %s failed", name)
                result = {"ok": False, "error": str(e)}

        return [TextContent(type="text", text=json.dumps(result, ensure_ascii=False, indent=2))]

    return app


async def main() -> None:
    server = create_server()
    async with stdio_server() as (read_stream, write_stream):
        logger.info("GDmu MCP Server started (19 tools)")
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())

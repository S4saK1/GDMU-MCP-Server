"""Academic Copilot Kernel MCP Server — 统一入口。

已有 19 个 gdmu_agent 数据工具（复用根 server.py 的 Config / SessionProxy /
_capture_stdout / build_registry，零复制）+ 3 个 academic.* 决策工具（Kernel）。

启动：python kernel_server.py
前置：jw_session.json（python browser_login.py）
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from typing import Any

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import TextContent, Tool

import server as gdmu_server  # noqa: F401  根 server.py（gdmu_mcp/server.py 仅转发到它）
from server import Config, SessionProxy, _capture_stdout, build_registry
from academic_copilot.kernel import CopilotKernel
from academic_copilot.mcp import ACADEMIC_TOOL_SPECS, AcademicToolHandler

logging.basicConfig(
    level=logging.WARNING, format="[kernel-mcp] %(message)s", stream=sys.stderr
)
logger = logging.getLogger("kernel_server")

_ACADEMIC_NAMES = frozenset(spec["name"] for spec in ACADEMIC_TOOL_SPECS)

# 本机系统代理（127.0.0.1:10808 等）会劫持教务直连（浏览器走 PAC 直连可通，
# requests 全量走代理超时）；显式把教务域名加入 NO_PROXY 绕过。
for _host in ("jw.gdmu.edu.cn", "authserver.gdmu.edu.cn", "gdmu.edu.cn"):
    _no_proxy = os.environ.get("NO_PROXY", "")
    if _host not in _no_proxy:
        os.environ["NO_PROXY"] = (_no_proxy + "," + _host).strip(",")


def _text(payload: dict) -> list[TextContent]:
    return [
        TextContent(type="text", text=json.dumps(payload, ensure_ascii=False, indent=2))
    ]


def _call_academic(handler, session_proxy, name: str, arguments: dict) -> list[TextContent]:
    try:
        session = session_proxy.get()
    except RuntimeError as e:
        return _text(
            {
                "ok": False,
                "error": str(e),
                "hint": "Please run browser_login.py to login first.",
            }
        )
    with _capture_stdout():
        try:
            result = handler.call(name, arguments, session=session)
        except Exception as e:  # noqa: BLE001
            logger.exception("Academic tool %s failed", name)
            result = {"ok": False, "error": str(e)}
    return _text(result)


def create_kernel_server() -> Server:
    """装配：19 数据工具（复用 build_registry）+ 3 academic 工具，单进程。"""
    config = Config()
    registry = build_registry(config)
    session_proxy = SessionProxy(config)
    handler = AcademicToolHandler(CopilotKernel.build())

    app = Server("academic-copilot-kernel")

    @app.list_tools()  # type: ignore[no-untyped-call, untyped-decorator]
    async def list_tools() -> list[Tool]:
        tools = [
            Tool(
                name=tool.name,
                description=tool.description,
                inputSchema=tool.parameters,
            )
            for name in registry.list_all()
            if (tool := registry.get(name)) is not None
        ]
        tools.extend(
            Tool(
                name=spec["name"],
                description=spec["description"],
                inputSchema=spec["inputSchema"],
            )
            for spec in ACADEMIC_TOOL_SPECS
        )
        return tools

    @app.call_tool()  # type: ignore[untyped-decorator]
    async def call_tool(name: str, arguments: dict[str, Any]) -> list[TextContent]:
        if name in _ACADEMIC_NAMES:
            return _call_academic(handler, session_proxy, name, arguments or {})

        tool = registry.get(name)
        if tool is None:
            return _text(
                {
                    "ok": False,
                    "error": (
                        f"Unknown tool: {name}. "
                        f"Available: {', '.join(registry.list_all())}"
                    ),
                }
            )
        if name == "login_tool":
            with _capture_stdout():
                try:
                    result = tool.execute(session=None, **arguments)
                except Exception as e:  # noqa: BLE001
                    result = {"ok": False, "error": str(e)}
            return _text(result)

        try:
            session = session_proxy.get()
        except RuntimeError as e:
            return _text(
                {
                    "ok": False,
                    "error": str(e),
                    "hint": "Please run browser_login.py to login first.",
                }
            )
        with _capture_stdout():
            try:
                result = tool.execute(session=session, **arguments)
            except Exception as e:  # noqa: BLE001
                logger.exception("Tool %s failed", name)
                result = {"ok": False, "error": str(e)}
        return _text(result)

    return app


async def main() -> None:
    server = create_kernel_server()
    async with stdio_server() as (read_stream, write_stream):
        logger.info(
            "Academic Copilot Kernel MCP Server started "
            f"({len(ACADEMIC_TOOL_SPECS)} academic tools)"
        )
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())

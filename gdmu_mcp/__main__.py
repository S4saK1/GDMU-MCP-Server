# -*- coding: utf-8 -*-
"""
python -m gdmu_mcp 入口。
启动 MCP Server: python -m gdmu_mcp
"""


def main() -> None:
    from gdmu_mcp.server import main as _main
    _main()


if __name__ == "__main__":
    main()

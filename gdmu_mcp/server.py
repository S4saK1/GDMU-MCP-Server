# -*- coding: utf-8 -*-
"""GDmu MCP Server module — 包级入口，转发到根目录 server.py。"""

import sys
from pathlib import Path


# 将包根目录加入 sys.path，使根目录 server.py 可导入
_pkg_root = str(Path(__file__).resolve().parent.parent)
if _pkg_root not in sys.path:
    sys.path.insert(0, _pkg_root)


def main() -> None:
    """Entry point for 'gdmu-mcp' console script."""
    import server
    import asyncio
    asyncio.run(server.main())


if __name__ == "__main__":
    main()

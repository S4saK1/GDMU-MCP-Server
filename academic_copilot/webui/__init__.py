"""Academic Copilot Web UI — Dashboard API 层（Commit 29 — Academic Copilot V3 Interface）。

在 Commit 28 AcademicDashboard（View Layer）之上增加**可展示、可交互的
Web Interface**：

    Academic Dashboard（Commit 28）
        │  view.py：只读组合 → 公开 Dashboard View Model
        ▼
    Dashboard API（webui/server.py，stdlib http.server）
        │  fetch（同源）
        ▼
    Academic Copilot Web UI（frontend/，Vite + 原生 JS，无 UI 框架）

- view.py    公开 View Model 组合 + 错误契约（可脱离 HTTP 测试）；
- server.py  stdlib ThreadingHTTPServer：静态资源 + /api/* JSON 端点。

边界（Commit 29 Step 15）：
- Web UI 只消费公开 View Model，**不得成为新的业务逻辑层**；
- 前端零计算：GPA / 风险 / 学分 / 规划 / 解释全部来自 Dashboard；
- 只读：不写 registry / release / audit / gate / state / sqlite；
- 无 Agent / 无 LLM / 无 RAG / 无向量数据库 / 无自动决策；
- 数据源仅为 fixture 学生（data/students/*.json）+ 知识数据集，
  前端不出现真实个人信息（只允许 student_hash / fixture / mock）。
"""

from academic_copilot.webui.server import create_server, main
from academic_copilot.webui.view import (
    DashboardAPIError,
    build_dashboard_view_model,
    list_student_fixtures,
)

__all__ = [
    "DashboardAPIError",
    "build_dashboard_view_model",
    "create_server",
    "list_student_fixtures",
    "main",
]

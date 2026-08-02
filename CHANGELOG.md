# Changelog

All notable changes to the GDmu MCP Server project.

## [2.0.0] - 2026-08-02

### Added
- 4 new comprehensive tools (F13–F16), 19 MCP tools in total:
  - `get_academic_profile` — 学业画像聚合（专业/年级/绩点/四六级/毕业学分等 10 维）
  - `graduation_analyzer` — 毕业审核体检（已修/未修学分、缺失模块、毕业风险等级、预计毕业时间）
  - `graduation_planner` — 毕业规划（按考研/就业/留学/出国目标安排剩余学期课程）
  - `credit_simulator` — 学分模拟器（挂科/退课/新增/补考对毕业与绩点的影响）
- Full test suite: 37 tests with 100% line coverage of `server.py`
  - `_capture_stdout`、SessionProxy 成功/失败路径、create_server 全部 handler、`main()` 与 `__main__` 入口
- Type annotations for mypy strict-mode compliance
- Line length (≤100) compliance across the codebase

### Changed
- Package version bumped to `2.0.0`（`pyproject.toml`、`gdmu_mcp/__init__.py`）
- README 与 docs 更新为 19 个工具、2.0.0 版本
- `gdmu-agent` 移入可选 extra（`gdmu-mcp[agent]`），避免 PyPI 发布前阻断
  `pip install -e ".[dev]"` 与 CI 安装
- `mcp` 依赖锁定 `>=1.0.0,<2.0.0`：server.py 使用 1.x 的
  `Server.list_tools()` / `call_tool()` 装饰器 API，mcp 2.x 已移除

### Fixed
- `test_build_registry_count` 过期的工具数断言：15 → 19
- 测试不再发起真实网络请求（SessionProxy 测试全部 mock）
- `.gitignore` 排除 `.workbuddy/` 本地缓存目录
- CI 安装失败：`gdmu-agent>=0.1.0` 尚未发布到 PyPI，改为可选依赖后
  CI 在无该包时跳过 2 个 `build_registry` 测试（`importorskip`），其余全绿
- CI lint/类型检查失败：BOM、编码声明、import 排序、盲捕获异常、
  `ClassVar` 注解等 33 处 ruff 问题全部清理；mypy strict 通过

## [0.1.0] - 2026-07-28

### Added
- 15 MCP tools: 6 core queries, 4 analytics, 4 info lookups, 1 login
- `browser_login.py` for CAS + MFA browser-based authentication
- `server.py` as standalone MCP Server entry point
- Support for 正方 V-9.0 + CAS SSO
- Session warmup validation on server start
- Environment variable configuration via `.env` or env vars
- **GitHub 发布支持**:
  - 独立 `pyproject.toml` 包配置，支持 `pip install gdmu-mcp`
  - PyPI 自动发布 CI（GitHub Actions）
  - `python -m gdmu_mcp` 模块入口
  - GitHub Release 触发自动发布
  - TestPyPI 手动发布通道
- MIT License

### Core Query Tools
- `cj_tool` - Grade query by semester
- `kb_tool` - Course schedule
- `ks_tool` - Exam arrangements
- `grxx_tool` - Student profile (34 fields)
- `xsxyqk_tool` - Academic progress / graduation status
- `course_select_tool` - One-click course enrollment with 4-gate safety

### Analytics Tools
- `gpa_tool` - GPA trend with semester breakdown
- `conflict_tool` - Schedule time conflict detection
- `countdown_tool` - Exam countdown with 3-day urgent flag
- `warning_tool` - Academic warning & failed course check

### Info Tools
- `cdjy_tool` - Available classroom search
- `cxbm_tool` - Course retake registration status
- `kjgl_tool` - CET-4/6, computer rank exam registration
- `xsjc_tool` - Awards and disciplinary records

### Login Tool
- `login_tool` - CAS authentication (direct/vpn/atrust modes)

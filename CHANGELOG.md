# Changelog

All notable changes to the GDmu MCP Server project.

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

# Contributing to GDmu MCP

欢迎贡献！无论是 Bug 报告、功能建议还是 Pull Request，都值得感谢。

## 行为准则

- 尊重每一位贡献者
- 保持技术讨论的专业性和友善
- 代码优先，论证先行

## 贡献方式

### 报告 Bug

1. 先查看 [Issues](https://github.com/S4saK1/GDMU-MCP-Server/issues) 是否已存在
2. 提交 Issue 时请包含：
   - 运行环境（OS、Python 版本）
   - 完整错误日志
   - 复现步骤
   - 预期行为 vs 实际行为

### 提交功能请求

1. 先在 Issues 中描述你想要的功能
2. 讨论通过后再开始实现
3. 提交 PR 时关联对应 Issue

### 提交 Pull Request

1. Fork 本仓库
2. 创建功能分支：`git checkout -b feature/your-feature`
3. 安装开发环境：

   ```bash
   pip install -e ".[dev]"
   playwright install chromium
   ```

4. 代码需包含 type hints 和 docstrings
5. 确保测试通过：

   ```bash
   pytest
   ```

6. 提交 PR，描述清楚改动内容和动机
7. 等待 CI 通过 + Code Review

### 代码规范

- Python 3.10+
- 必须使用 type hints
- docstrings 遵循 Google 风格
- 遵循 PEP 8（由 ruff 自动检查）
- 新增功能必须附带 pytest 测试
- `server.py` 行覆盖率保持 100%（运行 `pytest --cov=server` 验证）

## 新增工具指南

1. 在 `gdmu_agent/tools/` 下新建工具类，实现 `ToolProtocol`
2. 定义 `name`、`description`、`parameters`（JSON Schema）、`execute()`
3. 在 `gdmu_agent/tools/__init__.py` 中注册
4. 在 `server.py` 的 `build_registry()` 中添加
5. 在 `tests/` 下编写测试用例

## 发布流程

项目维护者执行以下步骤发布新版本：

```bash
# 1. 更新版本号（pyproject.toml）
# 2. 更新 CHANGELOG.md
# 3. 本地验证：pytest && ruff check . && mypy server.py browser_login.py gdmu_mcp/
# 4. 打 Tag 并推送
git tag v2.0.0
git push origin v2.0.0
# 5. GitHub Actions 自动发布到 PyPI
```

---

> ⚠️ **合规提醒**：本项目对接教务系统并涉及账号认证，贡献前请阅读 [README.md](README.md) 中的合规条款。任何包含个人账号信息、Cookie、Token 或绕过 MFA 自动化逻辑的 PR 将被拒绝。

---

*感谢你为开源教育工具做出的贡献！*

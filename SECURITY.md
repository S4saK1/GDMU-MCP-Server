# Security Policy

本安全策略覆盖仓库全部内容：`gdmu_mcp`（教务 MCP 桥）、`academic_copilot/`
（学业知识库与决策内核）、`academic-copilot-framework/`（ADE 学业决策引擎）与
`frontend/`（WebUI）。

## Supported Versions

| 版本线 | 支持状态 |
| --- | --- |
| 当前开发主线（main，未打 tag 的近期提交） | 支持 |
| v1.0.0-rc1 及更早 | 不再维护 |

> 正式版本策略：首个稳定 release 打出后，仅维护最近一条 release 线；
> 更早版本仅提供安全通告，不提供修复。

## Reporting a Vulnerability

发现安全问题时，**请勿提交公开 Issue**。

1. 邮件联系维护者：`liaogengqin@gmail.com`，标题格式 `[SEC] <组件> <简述>`。
2. 邮件请包含：
   - 影响版本（commit / tag）
   - 组件（gdmu_mcp / academic_copilot / ade / frontend / 其他）
   - 最小复现（输入 + 实际行为 vs 预期行为）
   - 影响评估（数据泄露 / 未授权访问 / 破坏完整性 / 其他）
3. 收到后 72 小时内确认，5 个工作日内给出修复计划与时间表。
4. 默认采用 90 天协调披露：修复发布后再公开细节。

## 安全模型要点

- **会话数据不出本机**：教务登录会话（`jw_session.json`、Cookie 等）仅存于
  用户本地，仓库不跟踪、不上传、不写入审计快照；`*.sqlite`、`*.session.json`
  均在 `.gitignore` 中排除。
- **Demo 数据脱敏**：仓库内所有样例学生数据均为合成或已掩码（学号 `2321****`、
  姓名 `测试学生` 等），不含真实身份证号 / 手机号 / 未掩码学号。
- **来源诚实**：培养方案数据集的 `source_type` / `source_note` 显式区分
  `official`（真实来源整理，注明来源文件）与 `imported`（公开资料导入，未逐门
  核验、不构成官方依据），禁止将整理数据表述为官方认证。
- **审计快照不可变**：决策判定生成字节级可复现的审计快照与 Replay Hash，
  任何篡改都会导致校验失败。

## 已知边界（by design）

- 实时教务采集仅面向**本人账号**的学业数据分析与研究用途，见
  [DISCLAIMER.md](DISCLAIMER.md)；批量采集 / 未授权访问不属于本工具目标场景。
- 开源构建的 MCP 桥依赖 `gdmu-agent` 运行时包（开发期由私有仓库提供）；
  在正式发布前，实时采集功能需要使用者自行提供该依赖。

## 依赖与供应链

- Python 依赖锁定在 `requirements.txt`；前端依赖锁定在 `frontend/package-lock.json`。
- CI（`.github/workflows/`）只使用 GitHub-hosted runner 与官方 action，
  发布凭据一律通过 GitHub Secrets 注入，不落盘明文。

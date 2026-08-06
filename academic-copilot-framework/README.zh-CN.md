# ADE - Academic Decision Engine（学业决策引擎）

确定性、可解释、可重放的毕业审核 / 风险分析 / 补修规划 / What-if 模拟引擎。

## 特性

- **确定性**：同输入必同输出，Replay hash 与 AuditSnapshot 字节级可复现
- **可解释**：五层证据链 `Rule -> Requirement -> Matched Course -> Evidence -> Decision`
- **Matcher**：Academic Ontology 驱动的课程解析（别名/等价/替代/依赖）
- **Planner / Simulation**：RecoveryPlanner 与 WhatIfSimulator
- **Copilot**：自然语言 -> 结构化意图 -> 带证据的回答
- **多专业**：护理学 / 临床医学 / 医学检验技术 / 医学影像学 / 口腔医学
- **Release 工程**：`ade doctor` 健康检查 + CI 流水线 + Windows 安装器

## 5 分钟快速开始

```bash
cd packages/ade
python -m compiler.cli knowledge build --verify   # 构建知识库
python -m compiler.cli doctor                     # 健康检查

cd ../examples
python 01_basic_status.py                          # Student -> Audit -> Response
python 04_what_if.py                               # What-if 模拟
```

打开 `playground/index.html` 与 `benchmark/index.html`。

## 文档导航

- [Architecture Handbook](docs/architecture/01-overview.md)
- [API Reference](docs/api/README.md)
- [Quick Start](docs/QUICKSTART.md)
- [FAQ](docs/FAQ.md)
- [ADR Index](docs/adr/README.md)
- [Paper](paper/ADE.pdf)

## 测试

```bash
cd packages/ade && python -m pytest tests -q
cd validation && python -m pytest tests -q
```

## 许可

MIT

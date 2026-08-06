# ADE — Academic Decision Engine

**确定性 · 可解释 · 可重放的学业决策引擎**（v1.0.0-rc1）

本目录是 ADE 的完整实现：编译培养方案、解析成绩单、判定毕业、冻结审计快照、生成补修计划，全程可解释、可重放、无 LLM 参与计算。

仓库总览与快速开始见 [根 README](../README.md)。

---

## 快速开始

```bash
cd packages/ade
python -m compiler.cli knowledge build --verify   # 构建知识库（5 专业）
python -m compiler.cli doctor                      # 健康检查

cd ../examples
python 01_basic_status.py                          # Student → Audit → Response
python 04_what_if.py                               # What-if 模拟
```

## 目录

```text
packages/ade/       核心引擎（compiler/knowledge/rule/decision/audit/
                    matcher/copilot/planner/simulation/risk/api）
validation/         验证工作区（golden cases + benchmark + coverage）
docs/               架构手册 / API 参考 / ADR 索引 / 图
examples/           8 个可运行示例
demo/               演示学生（Alice / Bob / Charlie）
playground/         交互式 Playground
benchmark/          Benchmark 可视化
plugins/            插件 SDK
installer/          Windows 安装器脚手架
paper/              学术论文（MD + PDF）
scripts/            生成器（docs / api / demo / changelog / release notes）
```

## Benchmark

| 指标 | 数值 |
|---|---|
| Rule Accuracy（护理学） | 95% |
| Matcher Accuracy | 100% |
| 专业 / CANONICAL / 合成成绩单 | 5 / 50 / 500 |

详见 [validation/benchmarks](validation/benchmarks)。

## 文档

- [架构手册](docs/architecture/01-overview.md)
- [API 参考](docs/api/README.md)
- [ADR 索引](docs/adr/README.md)
- [Quick Start](docs/QUICKSTART.md) · [FAQ](docs/FAQ.md) · [CONTRIBUTING](docs/CONTRIBUTING.md)

## 测试

```bash
cd packages/ade && python -m pytest tests -q    # 426 tests
cd validation && python -m pytest tests -q      # 241 tests
```

## 许可

MIT（引用请用 [CITATION.cff](CITATION.cff)）。

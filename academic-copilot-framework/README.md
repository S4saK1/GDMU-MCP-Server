# Academic Copilot Framework (ACF)

> **面向正方 V-9.0 全系列高校的高可靠毕业分析框架**  
> 架构版本：v3.1 Final | 状态：M0 — Architecture Freeze

---

## 五层架构

```
Presentation    →  LLM Agent (规划 + 解释 + 交互)
Orchestration   →  Planner (任务编排)
Business        →  Capability + Analyzer (确定性计算)
Validation      →  Validation + Policy + Rule (校验与控制)
Infrastructure  →  MCP Tool + Cache + KB (数据获取)
```

## 目录结构

```
academic-copilot-framework/
├── docs/
│   ├── architecture.md          ← 架构设计文档 v3.1
│   ├── adr/                     ← 架构决策记录
│   │   ├── ADR-0001-why-cel.md
│   │   ├── ADR-0002-llm-not-calculate.md
│   │   ├── ADR-0003-validation-before-analysis.md
│   │   └── ADR-0004-capability-no-llm.md
│   └── rfc/                     ← 接口变更提案
│
├── packages/
│   ├── domain/                  ← Domain Entities (M0 Frozen)
│   │   ├── __init__.py
│   │   └── entities.py          ← 15 core entities, frozen dataclasses
│   ├── capability/              ← Capability Layer (contracts, impl in M2)
│   │   ├── __init__.py
│   │   └── contracts.py         ← 14 capability interfaces
│   ├── analyzer/                ← Analysis Engine (contracts, impl in M4)
│   │   ├── __init__.py
│   │   └── contracts.py         ← 7 analyzer interfaces
│   ├── planner/                 ← Planner (contracts, impl in M5)
│   ├── policy/                  ← Policy Layer (contracts, impl in M5)
│   ├── validation/              ← Validation Layer (contracts, impl in M3)
│   ├── explain/                 ← Explain Engine (contracts, impl in M4)
│   ├── adapters/                ← School Adapters (GDMU first)
│   └── sdk/                     ← Public SDK
│
├── examples/                    ← Usage examples
├── tests/
│   ├── unit/
│   └── integration/
└── tools/                       ← Dev tooling
```

## M0 交付物

- [x] 仓库目录结构（五层架构）
- [x] Domain Entities — 15 个核心实体，全部 frozen dataclass
- [x] Capability Contracts — 14 个抽象接口
- [x] Analyzer Contracts — 7 个抽象接口
- [x] ADR-0001 ~ ADR-0004 — 架构决策记录
- [x] M0 Frozen: 核心实体字段不可改

## 下一步（M1）

按 M0 冻结的 Contract 开始实现（Contract-first）。

1. Domain Package 补充 `__eq__`、序列化/反序列化
2. Tool Layer 统一 JSON Schema 改造
3. SchoolProvider 字段映射

## 核心原则

- **零幻觉**：LLM 不参与任何计算
- **先验证，再分析**：Validation Layer 是强制关卡
- **Fail Closed**：数据不可用时拒绝输出
- **可追溯**：每个结论可追溯到 Tool + Rule + 数据时间
- **LLM 只是 UI**：换模型不影响下面四层

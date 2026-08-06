# ADR-0001: 选择 CEL 作为毕业规则表达式语言

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None

---

## Context

毕业规则需要一种表达式语言来表达类似 `公共必修 ≥ 40 学分 且 体育全部通过` 的条件。候选方案有三：

1. **自定义 DSL**：自己设计语法 + 自己维护解析器
2. **JSON 规则配置**：`{ "type": "module_credit_gte", "params": { "min": 40 } }`
3. **CEL (Common Expression Language)**：Google 开源的表达式语言
4. **JsonLogic**：纯 JSON 格式的规则引擎

## Decision

**选择 CEL (Common Expression Language) 作为默认规则表达式语言，JsonLogic 作为备选。**

CEL 表达式示例：
```cel
module["公共必修"].credits >= 40 && module["体育"].courses.allPassed
```

理由：
- CEL 是 Google 维护的工业标准，Kubernetes、Terraform、Istio 等 100+ 项目使用
- 有现成的 Go、Java、Python（cel-python）解析器，不需要自己写
- 类型安全——编译期检查表达式合法性
- AI（GPT/Claude/Gemini）可直接生成 CEL 表达式，降低人工编写门槛
- 比 JSON 规则配置可读性强，比自定义 DSL 维护成本低

## Consequences

**正面**：
- 规则变更不需要升级解析器，只需改 `.cel` 文件
- AI 可辅助生成规则，降低录入门槛
- 新学校接入时，规则编写更直观

**负面**：
- Python 生态的 CEL 库（cel-python）不如 Go/Java 成熟，可能需要评估
- 如 cel-python 不满足需求，需降级为 JsonLogic（纯 JSON，无额外依赖）

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 自定义 DSL | 需自己维护词法/语法解析器，长期维护负担重；AI 无法直接生成 |
| 纯 JSON 规则 | 嵌套深、可读性差、"公共必修≥40"需要 5 层嵌套 JSON |
| JsonLogic | 作为备选保留——纯 JSON 格式，零依赖，适合 Python 环境。若 cel-python 不满足，可无缝切换 |

## References

- [CEL Specification](https://github.com/google/cel-spec)
- [cel-python](https://github.com/google/cel-python)
- [JsonLogic](https://jsonlogic.com/)
- RFC-0005: CEL Rule Context

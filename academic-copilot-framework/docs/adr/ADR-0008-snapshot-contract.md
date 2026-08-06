# ADR-0008: Student Snapshot Contract — 语义化 API 冻结

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None

---

## Context

Student Snapshot 是整个 ADE 的唯一对外输出——LLM Agent 永远只读取 Snapshot。这意味着 Snapshot 本质上是一个 **API 契约**。如果 Snapshot 的字段随意删除、重命名，LLM 的 Prompt 和 Explain 逻辑必须跟着改，系统稳定性无从保证。

需要正式冻结 Snapshot 的 Schema，并定义字段变更的规则。

## Decision

### 冻结清单（v1.0）

以下字段一旦进入生产，**不可删除、不可重命名**。只能通过增加新字段来扩展。

```json
{
  "context_id": "string (required, immutable)",    // UUID，唯一标识此快照
  "snapshot_version": "string (required)",          // "1.0.0"
  "state": "string (required)",                     // "ANALYZED" | "PARTIAL" | "FAILED"
  "created_at": "string (required, ISO 8601)",      // 生成时间
  "ttl_seconds": "int (required)",                  // 缓存有效期

  // ─── 核心数据组件 ───
  "student": {},            // 学生基本信息（Student 实体）
  "transcript": {},         // 成绩单摘要（TranscriptSummary）
  "curriculum_match": {},   // 课程匹配结果（MatchSummary）
  "graduation": {},         // 毕业审核结果（GraduationResult）
  "risk": {},               // 风险评估（RiskResult）

  // ─── 元数据组件 ───
  "confidence": {},         // 多维可信度
  "validation": {},         // 校验结果
  "data_freshness": {},     // 数据时效
  "meta": {}                // 学校/引擎版本信息
}
```

### 核心组件内部结构

每个组件遵循相同模式：`data` + `provenance`。

#### student

```json
{
  "data": {
    "student_id": "string (required)",
    "name": "string (required)",
    "college": "string",
    "major": "string",
    "major_code": "string",
    "grade": "string",
    "edu_level": "string",
    "edu_length": "int",
    "current_semester": "int",
    "status": "string"          // "在读" | "休学" | "毕业" | "退学"
  },
  "provenance": {
    "source": "jw.gdmu.edu.cn",
    "source_type": "zhengfang_v9_grxx_tool",
    "fetched_at": "ISO 8601"
  }
}
```

#### transcript

```json
{
  "data": {
    "total_courses_taken": "int (required)",
    "total_passed": "int (required)",
    "total_failed": "int (required)",
    "total_credits_earned": "float (required)",
    "overall_gpa": "float (required)",
    "by_category": {
      "<category_name>": { "earned": "float", "required": "float", "missing": "float" }
    },
    "gpa_trend": [{ "semester": "string", "gpa": "float" }],
    "failed_courses": [{ "course_code": "string", "course_name": "string", "semester": "string", "original_score": "float", "retake_status": "string", "retake_score": "float" }]
  },
  "provenance": {
    "source": "jw.gdmu.edu.cn",
    "source_type": "zhengfang_v9_cj_tool",
    "fetched_at": "ISO 8601",
    "data_as_of": "date"
  }
}
```

#### curriculum_match

```json
{
  "data": {
    "total_matched": "int (required)",
    "total_unmatched": "int (required)",
    "match_rate": "float (required)",
    "matched_by_method": {
      "course_code": "int",
      "exact_name": "int",
      "alias": "int",
      "fuzzy": "int",
      "manual_rule": "int"
    },
    "unmatched_courses": [{ "course_code": "string", "course_name_raw": "string", "credits": "float", "reason": "string" }],
    "substitutions_applied": [{ "required": "string", "taken": "string", "credits_counted": "float", "treatment": "string" }]
  },
  "provenance": {
    "source": "ADE Knowledge Database",
    "plan_id": "string",
    "plan_version": "string",
    "compiled_at": "ISO 8601"
  }
}
```

#### graduation

```json
{
  "data": {
    "status": "string (required)",            // "GRADUATED" | "NOT_GRADUATED"
    "sub_status": "string",                   // "in_progress" | "at_risk" | "critical"
    "total_required": "float (required)",
    "total_earned": "float (required)",
    "total_missing": "float (required)",
    "completion_percentage": "float",

    "reason": ["string"],                     // 人类可读摘要列表
    "evidence": [                             // 结构化证据列表
      {
        "type": "string",                     // "course_missing" | "course_failed" | "module_incomplete"
        "course_code": "string",
        "course_name": "string",
        "credits": "float",
        "module": "string",
        "status": "string"
      }
    ],

    "module_results": [{
      "module_name": "string (required)",
      "status": "string (required)",          // "COMPLETE" | "INCOMPLETE"
      "required": "float",
      "earned": "float",
      "missing": "float",
      "missing_courses": [{ "course_code": "string", "course_name": "string", "credits": "float", "status": "string" }]
    }],

    "special_requirements": [{
      "name": "string",
      "status": "string",                     // "PASSED" | "NOT_PASSED" | "NOT_CHECKED"
      "score": "float"
    }]
  },
  "provenance": {
    "source": "ADE Audit Engine",
    "engine_version": "string",
    "rule_set_id": "string",
    "computed_at": "ISO 8601"
  }
}
```

#### risk

```json
{
  "data": {
    "level": "string (required)",             // "LOW" | "MEDIUM" | "HIGH" | "CRITICAL"
    "score": "float (required)",              // 0-100
    "factors": [{
      "name": "string (required)",
      "weight": "float (required)",
      "score": "float (required)",
      "detail": "string (required)"           // 人类可读说明
    }]
  },
  "provenance": {
    "source": "ADE Risk Scorer",
    "model_version": "string",
    "computed_at": "ISO 8601"
  }
}
```

#### confidence

```json
{
  "match": "float (required)",    // 课程匹配置信度
  "audit": "float (required)",    // 审核逻辑置信度
  "risk": "float (required)",     // 风险预测置信度
  "overall": "float (required)"   // 综合可信度
}
```

### 字段变更规则

| 操作 | 允许？ | 条件 |
|------|--------|------|
| 新增顶层字段 | ✅ | 新字段必须有 `required` 标注 |
| 新增嵌套字段 | ✅ | 新增字段不能改变已有字段的语义 |
| 删除字段 | ❌ | 已冻结字段永不可删除——如需废弃，新增 `_deprecated: true` 标记 |
| 重命名字段 | ❌ | 永远不允许——重命名 = 删除旧字段 + 新增新字段 |
| 改变字段类型 | ❌ | `string → int` 是破坏性变更——需要新版本 Snapshot Schema（v2） |
| 改变字段 required 状态 | ❌ | `required → optional` 或 `optional → required` 都是破坏性变更 |

### 版本演进策略

```
Snapshot v1.0  (当前冻结) —— 包含 student/transcript/curriculum_match/graduation/risk
Snapshot v1.1  (未来扩展) —— 追加字段，不删除不重命名
Snapshot v2.0  (破坏性变更) —— 需要新 RFC + 迁移计划
```

## Consequences

**正面**：
- Snapshot 作为 LLM 的唯一 API，字段冻结后 LLM Prompt 稳定——不会因为 Schema 变更而需要重新调试 Prompt
- 变更规则明确——开发者知道什么能做、什么不能做
- `provenance` 嵌入每个组件——LLM 知道"这条数据从哪来、什么时候获取的"

**负面**：
- 冻结是单向的——字段只能加不能删。如果某个字段设计错误，只能标记 `_deprecated`，无法真正移除
- 需要在 Reviewer 和 CI 中强制执行字段变更规则（如 JSON Schema 校验）

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 不冻结 Snapshot | LLM Prompt 不稳定——每次 Schema 变更都要重新调试。Snapshot 是 API，不是内部实现 |
| 用版本号标记每个字段 | 增加复杂度（每个字段都有 version），而 Snapshot 整体版本号已足够 |
| 用 GraphQL 风格 | 增加 LLM 理解成本——LLM 对 JSON 的支持远好于 GraphQL |

## References

- [ADE 架构设计 v3.0 §9: Student Snapshot](../../../../docs/training-program-kb-architecture.md)
- [ACF Domain Model: AgentContext](../../packages/domain/entities.py)
- RFC-0004: AgentContext (Snapshot)

# Academic Knowledge Dataset（Commit 23 修正 — Real Dataset Integration）

> 结构化知识优先：把**广东医科大学真实存在的 10 个本科专业**培养方案接入
> Academic Copilot 的 Registry → Release → Gate → Compile → Kernel Runtime
> 流水线。本提交只交付知识数据 + 流水线 + 只读查询接口，
> **不引入 Agent、不引入 LLM 推理层** —— 定位是 Structured Academic
> Knowledge System，不是 AI Agent System。

## 1. 设计哲学：为什么结构化知识先行

Academic Copilot 的毕业判定能力完全由知识驱动（培养方案 → 编译 → 规则引擎）。
如果知识以散落的 PDF / 人工 JSON 存在，任何上层能力（对账、解释、规划）
都建立在不可审计的地基上。

本数据集层把知识定义为**三个文件 + 一个模型**：

```text
Raw Academic Documents（真实培养方案 plan JSON / 公开资料）
        │
        ▼
Knowledge Parser（复用 knowledge_pipeline：parse_training_program 语义口径）
        │
        ▼
Structured Knowledge Package（major.json + courses.json + graduation.json）
        │
        ▼
Registry（登记：确定性 artifact_id / source_hash，DRAFT 起步）
        │
        ▼
Release（发布：必需资产 APPROVED 后才能 publish，禁止自动审批/自动发布）
        │
        ▼
Knowledge Gate（五项检查：release 存在 / RELEASED / 必需资产 / APPROVED / 哈希一致）
        │
        ▼
Compile（Compile Gate → build_projection → ade.sqlite）
        │
        ▼
Kernel Load（CopilotKernel.build，Gate 强制开启，fail-fast）
        │
        ▼
Academic Copilot Runtime（KnowledgeRepository + RuntimeKnowledgeQuery + MCP 只读查询）
```

### 四条不可动摇的原则

1. **确定性**：artifact_id / source_hash / release_hash / gate_hash 全部
   时间无关。同输入 → 同哈希。
2. **版本意识**：知识以 `major_code × version` 为版本单元；registry / release
   双库记录；同 major 单一生效发布。
3. **治理不变**：Registry / Gate / Release / Audit 的既有语义**零改动**——
   本层只新增数据 + 组合逻辑。
4. **不制造真实性**：真实来源（仓库内 plan 文件）标 `official` 并注明来源；
   无法确认的标 `imported` 并声明「公开资料整理，不构成官方依据」。
   禁止编造课程、禁止自动补课程、禁止自动生成别名。

## 2. Schema（`academic_copilot/data/schema/`）

| 文件 | 内容 | 关键字段 |
| --- | --- | --- |
| `major.schema.json` | 专业元数据 | name / major_code(6位或6位+T) / college / degree / duration / version / academic_year / total_credits / source_type / source_note |
| `course.schema.json` | 课程集合 | courses[]: id / name / credits / semester / type / module |
| `graduation.schema.json` | 毕业要求 | total_credits / modules[]: {module, name, type, required_credits, rules} / requirements |

- `source_type` 枚举：`official`（真实来源，source_note 注明来源文件）/
  `imported`（公开资料导入待核验，**不构成官方依据**）——**不再使用 fixture**；
- 课程 `type`：`required / elective / track / practice / thesis / certificate`；
- 毕业 `requirements`：`{required, elective, practice, thesis: {credits}}`，
  与 modules 学分和一致（validator 校验）；
- 规则类型：`minimum_course_count` / `minimum_credits` / `must_complete_course`。

## 3. 数据集结构（`academic_copilot/data/knowledge/`）

首批 10 个专业（版本 2025）：

| major_code | 专业 | 学院 | 学位 | 学制 | 总学分 | source_type |
| --- | --- | --- | --- | --- | --- | --- |
| 050201 | 英语 | 外国语学院 | 文学学士 | 4 | 124 | official* |
| 100201 | 临床医学 | 第一临床医学院 | 医学学士 | 5 | 230 | imported |
| 101101 | 护理学 | 护理学院 | 理学学士 | 4 | 185 | official* |
| 100701 | 药学 | 药学院 | 理学学士 | 4 | 170 | imported |
| 080910T | 数据科学与大数据技术 | 信息工程学院 | 工学学士 | 4 | 165 | imported |
| 120102 | 信息管理与信息系统 | 信息工程学院 | 管理学学士 | 4 | 160 | imported |
| 082601 | 生物医学工程 | 生物医学工程学院 | 工学学士 | 4 | 168 | imported |
| 101011T | 智能医学工程 | 生物医学工程学院 | 工学学士 | 4 | 170 | imported |
| 101001 | 医学检验技术 | 医学技术学院 | 理学学士 | 4 | 172 | imported |
| 101003 | 医学影像技术 | 医学技术学院 | 理学学士 | 4 | 170 | imported |

\* **official（真实来源）**：`英语` 派生自 `academic_copilot/tests/fixtures/program/english_2023.json`
（124 学分，5 个语义模块，109 门课程）；`护理学` 派生自
`academic-copilot-framework/data/plans/gdmru/护理学_2023_v1.json`
（185 学分，17 个模块，55 门课程）——**课程/学分/模块全部来自源 plan，零编造**。

其余 8 个为 `imported`（公开资料整理导入，`source_note` 显式声明
「未与官方培养方案文档逐门核验，不构成官方依据」）——不制造真实性。

### 生成 / 派生

```bash
# 8 个 imported 专业（确定性重生成）
python scripts/generate_academic_dataset.py

# 2 个 official 专业（从真实 plan 派生）
python scripts/derive_dataset_from_plan.py \
    academic_copilot/tests/fixtures/program/english_2023.json --version 2025 --prefix ENG
python scripts/derive_dataset_from_plan.py \
    academic-copilot-framework/data/plans/gdmru/护理学_2023_v1.json \
    --version 2025 --prefix NUR --degree 理学学士 --major-code 101101
```

真实方案直接进入现有 pipeline（`parse_training_program` → `CurriculumModel`
→ `build_plan_dict` → ADE projection）——**不重新设计第二套课程模型**。

## 4. Validator（`knowledge_dataset/validator.py`，Commit 23 修正增强）

错误级检查（11 项）：
- `major_required_fields`：name / major_code（6 位或 6 位+T）/ degree / duration / version / total_credits
- `reality_fields`：**source_type（official|imported）/ academic_year / source_note（不得伪造官方声明）**
- `courses_required_fields`：id / name / credits>0 / type 合法 / semester 范围
- `course_unique_ids`：id / 课程名唯一
- `graduation_required_fields`：模块非空 / 学分 >= 0 / type 合法 / 模块标识唯一
- `rule_types_valid`：规则类型已知；must_complete_course 引用真实课程 id
- `course_reference_valid`：课程 module 必须指向已声明毕业模块
- `credit_consistency`：模块学分和 ≈ total_credits（**真实方案容差 max(1.0, 1%)**，
  如 护理学 模块和 184 vs 总学分 185 放行）
- `course_credit_bound`：**必修课程学分和 <= graduation total_credits**（课程完整性）
- `requirements_consistency`：requirements 与模块学分和一致（必修/选修/实践/论文）
- `version_consistency`：courses/graduation 的 major_code / major_name / version 与 major 一致

警告级（真实方案允许偏差，不阻断）：模块列举课程学分和 < required_credits
（如 英语 必修课 90 vs 列举课程和 77——源方案自身口径）。

## 5. Registry / Release 流程（不变式保持）

```text
Dataset → Loader → Validator → Registry(PLAN/SEMANTIC/SEED/COVERAGE, DRAFT)
        → 人工审批(APPROVED) → Release(--by 必填) → Gate(五项检查)
        → Compile(build_projection) → Kernel
```

- `scripts/import_knowledge_dataset.py --major 050201 --version 2025`：加载 →
  校验（失败即退出）→ 登记 4 资产（DRAFT，幂等）→ manifest；
- `scripts/create_knowledge_release.py --major 050201 --version 2025 --by 教务管理员`：
  dataset → registry → artifact validation → release creation → gate check →
  compile；**不自动审批、不自动发布、无 bypass**；
- `register_missing_package`：重复登记不覆盖人工 APPROVED 状态。

## 6. Runtime Query（`knowledge_dataset/query.py`）

`RuntimeKnowledgeQuery(plan, package=None)` 只读回答：

| 方法 | 回答 |
| --- | --- |
| `get_major_info()` | 专业 / 学院 / 学位 / 总学分 / 课程数 / 模块数 |
| `get_course_list()` | 课程清单（模块 + 学分） |
| `get_credit_requirement()` | 学分要求（模块 required_credits + 课程数） |
| `get_graduation_requirement()` | 毕业要求（总学分 + 模块 + 必修/选修/实践/论文） |

## 7. MCP 展示接口（`academic.get_major_knowledge`）

**查询接口，不是 Agent。** 参数 `{major, version}`（major 支持专业名 /
专业代码 / `名称(代码)` 三种形态）：

```json
{
  "major": "医学影像技术",
  "version": "2025"
}
→ {
  "major": "医学影像技术", "major_code": "101003",
  "college": "医学技术学院", "degree": "理学学士",
  "total_credit": 170.0, "modules": 7, "course_count": 62,
  "source_type": "imported", "graduation_requirements": {...}
}
```

未知专业 → `{ok: false, error: {code: "MAJOR_NOT_FOUND"}}`。
实现：`CopilotKernel.get_major_knowledge()`（只读 data/knowledge）+
`AcademicToolHandler.get_major_knowledge()`（MCP 边界包装）。

## 8. 与既有治理层的关系

| 层 | 本提交行为 | 改动 |
| --- | --- | --- |
| Registry / Release / Gate / Audit / Compile | 只调用既有接口 | 零改动 |
| ADE / packages/ade | 只读：KnowledgeRepository + 编译产物 | 零改动 |
| server.py / gdmu_mcp/ | 不触碰 | 零改动 |
| kernel.py | 新增只读 get_major_knowledge 视图 | 新增方法 |
| mcp.py | 新增 academic.get_major_knowledge（19 个工具） | 新增工具 |

## 9. 质量门槛

```bash
python -m pytest -q            # 836 passed（771 基线 + 65 新增）
python -m compileall academic_copilot   # 零错误
ruff check <新增/修改文件>      # 零告警（非测试文件）
```

## 10. 架构总览

```text
Academic Knowledge（data/knowledge 10 专业 + schema）
        │
 Dataset Layer（loader → validator → plan 转换，复用 pipeline parser/generator）
        │
 Registry（PLAN/SEMANTIC/SEED/COVERAGE，DRAFT → 人工 APPROVED）
        │
 Release（RELEASED，同 major 单一生效）
        │
 Gate（Knowledge Gate 五项检查 + Compile Gate + Audit 观察者）
        │
 Compile（build_projection → ade.sqlite）
        │
 Kernel（CopilotKernel.build，Gate 强制开启）
        │
 Academic Copilot Runtime（KnowledgeRepository + RuntimeKnowledgeQuery + MCP 只读查询）
```

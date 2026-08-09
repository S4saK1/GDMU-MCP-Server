# ENGLISH_KNOWLEDGE_ADAPTER — 英语专业知识库接入

> Commit 6：解决 RC 唯一阻塞 PROGRAM_NOT_FOUND。
> 让 ADE KnowledgeRepository 识别 英语(050201) 2023 级，真实成绩 → 英语培养方案 → ADE 决策。

---

## 1. 现有知识管线分析（Step 1）

### 1.1 编译输入目录

| 项 | 路径 |
|---|---|
| plan JSON 根 | `packages/ade/data/plans/{major_dir}/`（gdmru/clinical/med_image/med_test/stomatology + 新增 english/） |
| 知识库产物 | `data/ade.sqlite`（`knowledge build` 全量重建） |
| 本体 seed | `packages/ade/knowledge/ontology/data/*_seed.json`（可选；plan 课程自动注册 canonical） |

### 1.2 各专业来源与结构

| 专业 | plan 目录 | major_name | total_credits | 课程数 |
|---|---|---|---|---|
| 护理学 | gdmru | 护理学 | 185.0 | 55 |
| 临床医学 | clinical | 临床医学 | 252.0 | 53 |
| 医学影像学 | med_image | 医学影像学 | 220.0 | 46 |
| 医学检验技术 | med_test | 医学检验技术 | 196.0 | 46 |
| 口腔医学 | stomatology | 口腔医学 | 221.0 | 49 |
| **英语(050201)** | **english** | **英语(050201)** | **124.0** | **109** |

### 1.3 Plan JSON 结构（ir 格式）

```json
{
  "ir_version": "1.0.0",
  "school": {"name": "广东医科大学", "code": "gdmru"},
  "college": {"name": "外国语学院"},
  "major": {"name": "英语(050201)", "code": "050201"},
  "grade": "2023",
  "total_credits": 124.0,
  "edu_level": "本科", "edu_length": 4, "degree": "文学学士",
  "module_groups": [{"group_name": "必修课", "modules": [{
      "name": "必修课", "type": "required", "min_credits": 90.0,
      "courses": [{"name": "综合英语（Ⅰ）", "credits": 3.5, ...}]}]}],
  "special_requirements": [], "warnings": [], "meta": {...}
}
```

### 1.4 编译入口与 program_id 规则

- 入口：`python -m knowledge.cli knowledge build --json-root data/plans --db data/ade.sqlite`（loader → mapper → writer → builder，`build_projection` 全量重建，事务保护）。
- program_id：`SHA256("{school}:{college}:{major}:{grade}:{year}")[:16]`（[identity.py](../academic-copilot-framework/packages/ade/knowledge/identity.py)）——**同身份字段 → 同 program_id**，跨环境确定。
- 本体：`OntologyRepository.from_compiled_json(plan, seed)` → `build_ontology_data` 把 **plan 模块课程注册为 canonical**（模块归属来自 plan），seed 只补充别名/等价/依赖/替代。

## 2. 英语方案数据源（Step 2）

权威来源：**`training_programs/2023/英语.json`**（gdmu_reverse 既有培养方案解析文件，`gdmu_agent.rules.curriculum` 的权威口径，含"2023/英语.json 总要求 124.0 = 必修 90.0 + 选修 34.0"实测记录）。

转换（生成器 `_gen_english_plan.py`，一次性，已删除）：

- 必修课（90.0）→ `required` module；选修课（34.0）→ `elective` module；
- 课程名剥离 `"{类别} {必修|选修} "` 与 `"实践内容 专业实践 "` 前缀 → 真实课程名（109 门，去重、剔除"小计"/占位行）；
- 真实成绩单（51 门）归一化命中 38 门；人工精选 4 条别名（体育半角括号/就业教育序号/口译空格变体）入 `english_seed.json`；
- 方案外课程（思政/军事理论/大学数学等）不映射——仍计入总学分（`transcript.total_credits_earned`），仅不影响模块学分归属。

产出：

| 文件 | 说明 |
|---|---|
| `packages/ade/data/plans/english/英语_2023_v1.json` | ADE plan JSON（109 课程 / 124 学分） |
| `packages/ade/knowledge/ontology/data/english_seed.json` | 4 条真实别名 |
| `academic_copilot/tests/fixtures/program/english_2023.json` | 回归 fixture（同上，脱敏） |

## 3. 编译与验证（Step 3）

```
knowledge build --verify
→ loader: 6 TrainingPrograms（5 现有 + 英语）
→ writer: projection written to data/ade.sqlite
→ verify: 6 programs —— 英语(050201) id=7a8dbc7821111fb0 credits=124.0 courses=109

find_by_major("gdmru", "英语(050201)", "2023") → ProgramContext ✓
find_by_major("gdmru", "护理学", "2023")       → ProgramContext ✓（回归）
```

## 4. 约束合规

- ADE decision/matcher/规则代码：**零修改**（全部为新增数据 + 运行既有 build 流程）；
- kernel：零修改（`--plans-dir`/`--seed` 为通用配置参数，非英语特判）；
- 新增：2 个数据文件 + 1 个 fixture + 3 个测试 + `copilot_check.py` 通用参数。

## 5. 已知限制

- 决策粒度为**总学分级**（kernel 默认规则 `totalCredits >= 124`）；模块级（必修90/选修34）细分需按专业规则 JSON（未来可把 module_groups 编译为 CEL 规则）；
- 方案文件若有更新（training_programs/*.json），重跑 `knowledge build` 即可同步。

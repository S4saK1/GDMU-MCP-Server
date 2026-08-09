# KNOWLEDGE_PIPELINE_USAGE — 新增专业接入指南

> Commit 12：Multi-Major Knowledge Pipeline 使用手册。
> 目标：把「新专业培养方案接入 ADE」从小时级人工流程压缩为**分钟级 + 人工审核**。

---

## 新增专业五步流程

### 1. 准备培养方案

把培养方案整理为教学大纲风格 JSON（`docs/KNOWLEDGE_PIPELINE_DESIGN.md` §2 形态 A）：

```json
{
  "schema_version": "2.0",
  "source": "gdmru_curriculum_2023_handbook",
  "major": "临床医学",
  "grade": "2023",
  "total_credits": 240.0,
  "module_groups": [
    {
      "group_name": "通识教育课程",
      "modules": [
        {"name": "人文素养", "type": "mandatory", "min_credits": 42.0,
         "courses": [{"name": "思想道德与法治", "credits": 3.0}, ["体育", 4.0]]}
      ]
    }
  ]
}
```

要点：
- `type` 可省略（按模块名关键词自动分类：必修/选修/方向/实践/证书）；
- `courses` 支持 `{name, credits}` 对象与 `[name, credits]` 对；
- 已有的已编译 plan JSON（IR 形态）可直接作为输入回灌（英语/护理回归验证）。

### 2. 运行 pipeline

```bash
# 预览（不写任何文件）：先看分类是否合理
python scripts/knowledge_pipeline.py preview 培养方案.json [--transcript 成绩单.json] [--json]

# build：输出 ADE plan JSON + ontology seed + coverage 报告
python scripts/knowledge_pipeline.py build 培养方案.json \
    --out-dir data/plans/<major>/ \
    --transcript academic_copilot/tests/fixtures/real/cj_real.json   # 历史成绩样本（可选）
```

产物：
| 文件 | 说明 |
|---|---|
| `data/plans/<major>/<专业>_<年级>_v1.json` | ADE plan JSON（`module_groups` + `metadata.modules`） |
| `data/plans/<major>/<专业>_<年级>_seed.json` | 低风险归一化等价别名（综合英语(Ⅰ)→综合英语（Ⅰ）等，confidence 0.9） |
| coverage 报告（stdout / --json） | 方案课程 vs 历史成绩命中率 + 未匹配清单 |

### 3. 人工审核 warnings 与候选

- **warnings**：`UNKNOWN` 模块（无法分类）、空模块、缺学分 —— 逐个确认或补 type；
- **seed candidates**（`⚠ 候选(待确认)`，**不自动写入**）：
  - `ordinal_variant`（confidence 0.85）：`体育(一)→体育`，确认序号归并合理性；
  - `real_transcript_fuzzy`（confidence 0.7）：包含/近似匹配，确认后才并入 seed。
- 确认方式：把候选条目复制进 seed JSON 的 `aliases` 数组（或直接编辑 seed 文件）。

### 4. knowledge build

既有编译流程（**零修改**）：

```bash
python -m knowledge.cli knowledge build --json-root data/plans --db data/ade.sqlite
# 或通过 CopilotKernel.build() 自动构建（知识库缺失时）
```

验证：`find_by_major("gdmru", "<专业>", "<年级>")` 命中；`academic.get_status` 正常判定。

### 5. accuracy 验证

接入后走对账链路沉淀 golden dataset（Commit 10-11）：

```bash
python scripts/graduation_reconcile.py compare --record <人工录入> ...
python scripts/academic_accuracy.py import && python scripts/academic_accuracy.py stats
```

- `agreement_rate` 低且 `difference_distribution` 含 `COURSE_MAPPING` → 回第 3 步补 seed aliases；
- 含 `PLAN_MISSING` → 方案课程缺失，回第 1 步核对培养方案；
- 每 Commit 回归对比基线 JSON（`academic_accuracy.py export`）。

## 常用命令速查

| 命令 | 用途 |
|---|---|
| `preview 方案.json` | 只看分类与产物（不写文件） |
| `build 方案.json --out-dir DIR` | 生成全部产物 |
| `audit 方案.json --transcript X --seed Y` | 只跑覆盖审计（读已有产物） |
| `academic.get_knowledge_pipeline_status`（MCP） | 专业数量 / 方案版本 / 语义元数据覆盖率 |

## 接入耗时评估

| 步骤 | 耗时 | 自动化程度 |
|---|---|---|
| 1. 准备培养方案 | 10-30 分钟 | 人工（方案 PDF → JSON 整理） |
| 2. 运行 pipeline | < 1 分钟 | 全自动 |
| 3. 人工审核 | 5-15 分钟 | 半自动（warnings/候选逐条确认） |
| 4. knowledge build | < 1 分钟 | 全自动（既有流程） |
| 5. accuracy 验证 | 30-60 分钟 | 半自动（对账人工录入） |
| **合计** | **约 1-2 小时** | 对比 Commit 6 英语人工接入（数小时）显著下降 |

瓶颈已从「写转换脚本 + 手挑别名」转移到「人工确认」——这正是 pipeline 的设计目标。

## 约束

- `server.py` / `gdmu_mcp/` / `packages/ade/` 零改动；ADE 引擎零修改；
- pipeline 只生成数据文件，编译走既有 `knowledge build`；
- 高风险 alias（序号/模糊变体）**永不自动写入**；
- 分类无课程名硬编码（只读 type/模块名/结构标记）。

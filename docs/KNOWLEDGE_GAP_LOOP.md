# KNOWLEDGE_GAP_LOOP — 培养方案知识反馈闭环

> Commit 9：让系统「发现培养方案缺什么」→「给出建议」→「人工确认」→「未来自动补方案」。
> 原则：**只发现和建议，绝不自动修改培养方案**——修改权始终在人工/教务口径。

---

## 1. 为什么会出现培养方案缺失

真实学生成绩单（英语 050201，2026-08-08 抓取，51 门）经 Commit 8 归因后，约 19 学分课程无法归属到培养方案模块：

| 缺口类型 | 课程 | 学分 | 原因 |
|---|---|---|---|
| 方案清单未含 | 习近平新时代中国特色社会主义思想概论 / 毛泽东思想和中国特色社会主义理论体系概论 / 马克思主义基本原理 / 马克思主义中国化进程与青年学生使命担当 | 9.5 | 思政课在编译后的英语方案中缺失 |
| 方案清单未含 | 军事理论 | 2.5 | 军训/军事理论模块未入方案 |
| 方案清单未含 | 大学数学（一）精讲 / 科学技术史 | 4.0 | 通识拓展课未入方案 |
| 方案清单未含 | 创新创业实践课程（一） | 1.0 | 实践拓展课未入方案 |
| 方案仅含同类课 | 英语阅读(Ⅰ) | 2.0 | 方案仅含 英语阅读（Ⅱ），(Ⅰ) 缺失 |

> 根因：`training_programs/2023/英语.json` → ADE plan JSON 的编译过程中，上述课程未被收录（或源方案本身未列出）。**不是归属错误，是方案清单缺口**（Commit 8 审计结论）。

## 2. Gap 如何被发现

```
成绩单 (51 门)                培养方案 (109 门)
      │                            │
      └──┬── build_attribution_report（Commit 8，多级匹配）──┐
         │        L1 精确 / L2 归一化 / L3 别名               │
         └────────────────────────────────────────────────────┘
                         │
                 AttributionReport
              unmatched_courses（未归属）
                         │
         build_gap_report（Commit 9，本闭环）
                         │
                 KnowledgeGapReport
         {program_id, coverage_rate, gaps[], suggestions[]}
```

- **复用而非复制**：Gap Analyzer 只消费 Commit 8 的 `unmatched_courses`，匹配逻辑零复制；
- **类别推断数据驱动**：`data/course_categories.json`（exact 表 + 关键词表），代码零硬编码；
- **发现即 CANDIDATE**：gap 生成后状态为 `CANDIDATE`，不自动确认、不自动改方案。

## 3. 人工确认流程

```
发现（自动）→ CANDIDATE
      │
      ▼ 人工核对教务官方培养方案
   ├─ 确认缺失 → CONFIRMED → 进入补全流程（见 §4）
   ├─ 方案外课程 → IGNORED（如过期课程/停开课/非本专业课程）
   └─ 无法判断 → UNKNOWN（保持候选，等待更多证据）
```

| status | 含义 | 是否自动发生 |
|---|---|---|
| UNKNOWN | 类别未确定 | 自动（类别推断未命中） |
| CANDIDATE | 已给出类别推断，等待人工确认 | 自动（缺口发现即此状态） |
| CONFIRMED | 人工确认：方案确实缺失 | 人工 |
| IGNORED | 人工决定：非方案课程，不补入 | 人工 |

## 4. 如何未来自动生成 Patch（设计预留，本 Commit 不实现）

CONFIRMED 的 gap 可驱动方案补全，流程设计（未落地）：

```
CONFIRMED gap 列表
      │
      ▼
1. 按 source_program + category_guess 分组
      │
      ▼
2. 生成 patch 草案（JSON diff）：
   { "op": "add_course", "major": "英语(050201)", "grade": "2023",
     "course": { "name": "军事理论", "credits": 2.5 },
     "module": "MANDATORY", "category": "MILITARY",
     "based_on": "KnowledgeGap.confidence=0.95" }
      │
      ▼
3. 人工审批 → 合并进 training_programs/2023/英语.json
      │
      ▼
4. 重跑 knowledge build → 覆盖率自动提升 → 新 gap 重新生成
```

**闭环衡量指标**：coverage_rate（课程）+ 学分覆盖率随确认的 patch 单调上升，直到未归属课程全部 CONFIRMED 或 IGNORED。

## 5. 英语专业真实报告（2026-08-08 真实成绩单 fixture）

```
Knowledge Gap Report
coverage:     课程覆盖率 82.3%（42/51）   学分覆盖率 83.0%（92.5/111.5）
missing:      9 门 / 19.0 学分
```

| # | 课程 | 学分 | category | confidence |
|---|---|---|---|---|
| 1 | 军事理论 | 2.5 | MILITARY | 0.95 |
| 2 | 英语阅读(Ⅰ) | 2.0 | MAJOR | 0.95 |
| 3 | 马克思主义中国化进程与青年学生使命担当 | 1.0 | POLITICAL | 0.95 |
| 4 | 马克思主义基本原理 | 2.5 | POLITICAL | 0.95 |
| 5 | 科学技术史 | 2.0 | GENERAL_EDUCATION | 0.95 |
| 6 | 毛泽东思想和中国特色社会主义理论体系概论 | 3.0 | POLITICAL | 0.95 |
| 7 | 大学数学（一）精讲 | 2.0 | GENERAL_EDUCATION | 0.95 |
| 8 | 习近平新时代中国特色社会主义思想概论 | 3.0 | POLITICAL | 0.95 |
| 9 | 创新创业实践课程（一） | 1.0 | PRACTICE | 0.95 |

**19 学分 9 门全部完成分类**（5 门 POLITICAL / 2 门 GENERAL_EDUCATION / 各 1 门 MILITARY、MAJOR、PRACTICE），全部状态 CANDIDATE。

## 6. 复现命令

```bash
# 离线（fixture，CI/演示）
python scripts/knowledge_gap.py --major 英语 --grade 2023 \
  --transcript academic_copilot/tests/fixtures/real/cj_real.json \
  --grxx academic_copilot/tests/fixtures/real/grxx_real.json

# 真实会话（需 jw_session.json）
python scripts/knowledge_gap.py --major 英语 --grade 2023
```

## 7. 边界与合规

- **不修改方案**：本闭环任何路径都不写 `training_programs/` / ADE plan JSON；
- **不参与毕业判定**：gap 只描述「方案覆盖不足」，不改变 get_status 结果；
- **类别不猜**：`data/course_categories.json` 未命中的课程 → UNKNOWN + confidence 0，绝不硬编码猜测；
- **确定性**：同输入 → 同 report_hash（sha256，含 gaps/suggestions/coverage）。

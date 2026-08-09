# CURRICULUM_COVERAGE_AUDIT — 课程覆盖率审计

> Commit 8：解决「24 学分黑洞」——真实学生 109.5 学分中有约 24 学分无法归属培养方案模块。

---

## 1. 问题来源

Commit 7.2 语义层暴露：真实英语(050201)学生 totalCredits=109.5，但语义归因完成度仅 85.5，约 24 学分课程无法归属方案模块。原因：**语义归因只做课程名交集，缺少别名与归一化层**。

## 2. 匹配策略（多级，禁止猜测归属）

| 级别 | 规则 | confidence |
|---|---|---|
| L1 | 课程名**精确匹配**方案课程 | EXACT |
| L2 | **归一化匹配**：去空格 / 全角→半角 / 括号统一 / 罗马数字与中文数字→阿拉伯 | FUZZY |
| L3 | **现有别名表**（english_seed.json aliases / MAJOR_ALIASES） | ALIAS |
| L4 | 未命中 → **UNMATCHED**（如实输出，不自动归类） | UNMATCHED |

实现：[academic_copilot/curriculum/attribution.py](../academic_copilot/curriculum/attribution.py)

## 3. 覆盖率（2026-08-08 真实英语账号）

```
方案课程: 109
学生课程: 51
已归属:   42（覆盖率 82.4%）
未归属:   9（19.0 学分）
```

模块汇总（真实）：

| 模块 | required | completed | 课程数 |
|---|---|---|---|
| mandatory | 90.0 | 65.5 | 29 |
| optional | 34.0 | 16.0 | 9 |
| track | 0.0 | 7.0 | 3 |
| practice | 0.0 | 4.0 | 1 |

## 4. UNKNOWN 处理原则

未归属课程**绝不自动归类**（无匹配 = 无证据）。9 门未归属（19.0 学分）组成：

| 课程 | 学分 | 类别 | 说明 |
|---|---|---|---|
| 习近平新时代中国特色社会主义思想概论 | 3.0 | 思政 | 方案清单未含 |
| 毛泽东思想和中国特色社会主义理论体系概论 | 3.0 | 思政 | 方案清单未含 |
| 马克思主义基本原理 | 2.5 | 思政 | 方案清单未含 |
| 马克思主义中国化进程与青年学生使命担当 | 1.0 | 思政 | 方案清单未含 |
| 军事理论 | 2.5 | 军事 | 方案清单未含 |
| 大学数学（一）精讲 | 2.0 | 通识拓展 | 方案清单未含 |
| 科学技术史 | 2.0 | 通识拓展 | 方案清单未含 |
| 英语阅读(Ⅰ) | 2.0 | 专业课 | 方案仅含 英语阅读（Ⅱ） |
| 创新创业实践课程（一） | 1.0 | 实践拓展 | 方案清单未含 |

> 注：原「24 学分黑洞」中 5 学分（体育(一/二)、大学生就业创业教育(一)、英汉/汉英口译空格变体）已被 L3 别名层回收；剩余 19 学分为方案清单外的真实课程——**是方案清单缺口，不是归属错误**。

## 5. 后续人工补充入口

1. **方案清单补全**：对账教务官方培养方案，把 9 门未归属课程（思政/军事/拓展）按官方口径补入 `training_programs/2023/英语.json` → 重跑 `knowledge build` + plan 生成器 → 覆盖率自动提升；
2. **别名补充**：`english_seed.json` aliases 追加真实名称变体（L3 自动生效）；
3. **人工确认**：每门 UNMATCHED 课程的归属决定权在教务口径，Kernel 不猜测（`scripts/curriculum_coverage.py` 输出的未归属清单即人工审核输入）。

## 6. 复现命令

```bash
python scripts/curriculum_coverage.py --major 英语 --grade 2023 \
  --transcript academic_copilot/tests/fixtures/real/cj_real.json \
  --grxx academic_copilot/tests/fixtures/real/grxx_real.json \
  --seed academic-copilot-framework/packages/ade/knowledge/ontology/data/english_seed.json
```

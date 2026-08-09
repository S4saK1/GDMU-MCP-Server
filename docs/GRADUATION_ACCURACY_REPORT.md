# GRADUATION_ACCURACY_REPORT — 毕业判定准确率对账

> Commit 5 Task 2 / Commit 6：Academic Copilot 结果 vs 学校教务毕业审核人工对比。

---

## 英语专业案例（2026-08-08 真实账号）

| 项目 | 教务结果 | Copilot 结果 | 一致 |
|---|---|---|---|
| 总学分 | 待填写（教务毕业审核页） | 124.0（方案要求） | 待确认 |
| 已完成 | 待填写 | 109.5（51 门真实课程） | 待确认 |
| 缺少课程/要求 | 待填写 | 缺「总学分要求」~14.5 学分 | 待确认 |
| 毕业状态 | 待填写 | FAIL（evidence 11 条） | 待确认 |

对账步骤：教务打开该生「毕业审核」页面逐项回填；`python scripts/copilot_check.py --plans-dir academic-copilot-framework/packages/ade/data/plans/english --seed academic-copilot-framework/packages/ade/knowledge/ontology/data/english_seed.json` 复现 Copilot 侧。

---

## 2026-08-08 真实账号对账（结论先行）

**✅ PROGRAM_NOT_FOUND 已解除（Commit 6：英语专业知识库接入）。**

| 项目 | 状态 |
|---|---|
| 真实数据链路（登录/成绩/学籍） | ✅ 通过（51 条真实成绩、34 项学籍、MCP 22 工具） |
| 培养方案匹配 | ✅ `find_by_major("gdmru", "英语(050201)", "2023")` 命中 |
| 毕业判定 | ✅ FAIL（109.5/124.0 学分，evidence 11 条，hash 缓存一致） |
| 教务人工对比 | ⏸ 待人工对照教务毕业审核页面回填上表「教务结果」列 |

---

## 对比对象

| 项 | 值 |
|---|---|
| 学生 | 护理学 2023 级（fixture 学生，脱敏） |
| Copilot 数据源 | `academic_copilot/tests/fixtures/real/` |
| ADE 方案 | `gdmru/护理学_2023_v1` + `product_v1/rules.json` |
| 对账方式 | 人工查看教务毕业审核页面后回填 |

## 对比表（fixture 链路数值，可复现）

| 项目 | 教务结果 | Copilot 结果 | 一致 |
|---|---|---|---|
| 总学分 | 待填写（教务页面） | 82.0（17 门已修课程） | 待确认 |
| 必修课程 | 待填写 | 15 门必修/实践（2 门选修/实践含 0 学分条目） | 待确认 |
| 毕业要求 | 待填写 | FAIL：缺「总学分 ≥ 185.0」「公共卫生」 | 待确认 |
| 风险等级 | 待填写 | HIGH（score 101.0） | 待确认 |

## Copilot 侧明细（fixture 链路，可复现）

```
Decision: FAIL
Missing:  总学分 ≥ 185.0 / 公共卫生
Risk:     HIGH 101.0
Evidence: 11 条（audit_status + risk_assessment + coverage_gap）
Hash:     571811e0…（确定性，同输入重复调用一致）
```

## 对账方法（真实环境）

1. 教务系统打开学生「毕业审核」页面，记录：总学分、必修/选修完成度、缺失要求、审核结论；
2. 本机运行 `python scripts/copilot_check.py`（或 MCP 调 `academic.get_status`）；
3. 逐项回填上表「教务结果」「一致」列；
4. 不一致项优先排查：① 学期抓取遗漏 ② 课程名未进本体（matcher 未命中）③ 培养方案版本差异。

## 已知口径差异（记录在案）

| 差异 | 说明 | 处置 |
|---|---|---|
| 学分口径 | ADE 只计「匹配到本体」的课程学分（匹配口径更严格） | 非 bug；需对齐可在 bridge 配置 |
| 缺课口径 | 正方「毕业审核」按教务内部方案，ADE 按编译方案 + 规则文件 | 规则文件按专业选用 `validation/cases/<major>/*_rules_real.json` |
| 专业覆盖 | 知识库仅编译 5 专业；真实学生（英语）被 PROGRAM_NOT_FOUND 拦截 | 编译该专业方案后自动解除 |

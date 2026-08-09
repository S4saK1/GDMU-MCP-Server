# ACCURACY_EVALUATION — Golden Dataset 与准确率评估框架

> Commit 11：在对账层（Commit 10）之上建立**长期准确率评估体系**——
> 把人工对账结论沉淀为可复用的黄金样本（Golden Dataset），
> 度量「Copilot 与教务的对齐率」随每次 Commit 的变化。
> 原则：**只沉淀、只评估，绝不修改任何判定**——ADE 引擎零改动，
> `get_status` / `get_audit_reconciliation` 链路零影响。

---

## 1. 为什么需要 Golden Dataset

对账层（Commit 10）解决了「Copilot 说了什么 vs 教务说了什么」的单次比较，
但记录本身**会随每次对账被覆盖**（`student_hash` 主键），无法回答：

| 问题 | 没有 Golden Dataset 时 |
|---|---|
| 准确率是升了还是降了？ | 无法回答（记录是瞬时的，无基线） |
| 差异集中在哪类根因？ | 无法回答（差异明细不归档） |
| 这次修规则后回归了吗？ | 无法量化（没有固定样本集） |

Golden Dataset 把对账记录**固化成不可变样本**（`case_hash` 指纹），
形成可跨版本比较的基线：

```
教务数据 → Bridge → ADE → … → Reconciliation（人工对账）
                                          │  CLI import
                                          ▼
                               Golden Dataset（golden_cases.sqlite）
                                          │  只读
                                          ▼
                               Accuracy Report（agreement_rate + 差异分布）
```

- **Copilot = 预测引擎**，教务毕业审核 = 唯一 ground truth；
- 黄金样本 = 「一对已对账的输入/输出」（Copilot 判定 + 官方结论 + 差异分类）；
- 评估指标只度量**对齐率**，不评判「哪边对」——那是人工与回归流程的事。

## 2. 样本生命周期

```
人工录入官方结果 → compare（对账） → GraduationAuditRecord
                                        │
                                        ▼  python scripts/academic_accuracy.py import
                                    GoldenStudentCase（case_id = student_hash，幂等覆盖）
                                        │
                    ┌───────────────────┴────────────────────┐
                    ▼                                        ▼
              stats / MCP 只读评估                    export 确定性 JSON（回归基线）
```

| 阶段 | 状态 | 说明 |
|---|---|---|
| 采集 | `PENDING` | 官方结果未录入，样本未定案（不进准确率分母） |
| 定案 | `MATCH` | 正样本：状态 + 缺失项明细完全一致 |
| 定案 | `DIFFERENT` | 负样本：按差异明细自动分类（改进输入） |
| 回归 | 全量 | 每次 Commit 重跑 `stats` 对比 `agreement_rate` 与基线 |

样本不可变性：`case_hash` 为确定性哈希（**created_at 不参与**），
同一输入任意时间重建得到同一指纹；重复导入按 `case_id` 幂等覆盖，
不产生重复样本。

数据合规：只存 `student_hash`（脱敏哈希）与 `input_snapshot_hash`
（Copilot 证据链哈希），**不保存学号/姓名等 PII**。

## 3. 评估口径

**毕业判定不是分类模型，不强套 precision/recall 等 ML 指标**（官方判定只有
PASS/FAIL 且正负样本天然失衡、无阈值可调），统一口径：

```
agreement_rate = MATCH / (MATCH + DIFFERENT)
```

- PENDING 未定案，不进分母；
- 无定案样本时 `agreement_rate = null`（不伪造数字）；
- 该指标 = 「Copilot 与教务的对齐率」，不是「教务正确率」。

`AccuracyService.evaluate()` 输出：

```json
{
  "total_cases": 3,
  "match_count": 2,
  "different_count": 1,
  "pending_count": 0,
  "agreement_rate": 0.6667,
  "difference_distribution": {"CREDIT_RULE": 1},
  "errors": [
    {"case_id": "h1", "difference_types": ["CREDIT_RULE"]}
  ]
}
```

- `difference_distribution`：DIFFERENT 样本的**根因分布**（跨样本计数）；
- `errors`：全部 DIFFERENT 样本（每条差异都是改进输入）。

## 4. 差异分类体系

`difference_types` 枚举（DIFFERENT 样本自动分类，确定性关键词启发式，
只读对账记录字段，不重跑判定）：

| 类型 | 含义 | 触发信号（官方缺失项文本） |
|---|---|---|
| `PLAN_MISSING` | 培养方案缺失课程 | 纯课程名 / 「缺少…」默认归类 |
| `COURSE_MAPPING` | 课程映射失败（未匹配本体/别名） | 「未匹配/未识别/映射/别名」 |
| `CREDIT_RULE` | 学分口径/规则差异 | 「学分/绩点/学时」；或官方无明细且 Copilot 有学分缺口 |
| `PRACTICE_RULE` | 实践环节规则差异 | 「实习/实践/实训/实验/毕业设计/论文」 |
| `VERSION_MISMATCH` | 培养方案版本差异 | 「方案/版本/培养计划」 |
| `UNKNOWN` | 无法归类 | 无任何信号时兜底 |

注：分类是**启发式**，不是判决——它只为回归提供分组入口；
根因确认仍由人工在回归流程中完成。当前分类只依赖对账记录字段
（官方缺失项文本 + 学分缺口），`COURSE_MAPPING` 在官方明细明确
标注映射失败时触发；如需更细粒度区分，可扩展 importer 接收
Copilot 侧 `missing_items`（对账层暂未持久化该字段）。

## 5. 用法

### CLI

```bash
# 1. 从对账仓库导入黄金样本（幂等；默认读 academic_copilot/data/reconciliation.sqlite）
python scripts/academic_accuracy.py import [--rec-db PATH] [--db PATH] [--json]

# 2. 查看准确率统计
python scripts/academic_accuracy.py stats [--db PATH] [--json]

# 3. 导出确定性 JSON 报告（同输入同输出，可作回归基线；--output 缺省写 stdout）
python scripts/academic_accuracy.py export [--db PATH] [--output PATH]
```

### Kernel（只读）

```python
kernel.get_accuracy_report()
# → {total_cases, match_count, different_count, pending_count,
#    agreement_rate, difference_distribution, errors}
```

### MCP

```
academic.get_accuracy_report  {}   （数据集级，无需 student_hash）
→ { ok, data: { total_cases, agreement_rate, differences } }
```

`differences` = 差异分布（`{类型: 次数}`）。只读评估仓库，无副作用。

## 6. 如何提高准确率

`agreement_rate` 的每个百分点都对应可操作的 DIFFERENT 样本（`errors` 列表）：

| 差异类型 | 常见根因 | 处置 |
|---|---|---|
| `PLAN_MISSING` | 课程不在编译方案/知识库 | 补方案课程（Commit 9 Knowledge Gap 流程） |
| `COURSE_MAPPING` | 课程名未匹配本体/别名缺失 | 补 seed aliases（Commit 8 L3 链路） |
| `CREDIT_RULE` | totalCredits 规则 / 规则文件口径 | 对齐 `validation/cases/<major>/*_rules_real.json` |
| `PRACTICE_RULE` | 实习/实践环节规则差异 | 核对方案实践模块要求与规则文件 |
| `VERSION_MISMATCH` | 学生年级对应方案版本错 | 确认 `find_by_major` 命中的方案版本 |
| `UNKNOWN` | 信号不足 | 人工判读后回填，必要时扩展分类信号 |

改进循环：**修规则/本体/方案 → 重跑对账 → 重新 import → 对比 stats**
（样本按 `case_id` 幂等覆盖，不会污染基线）。

## 7. 回归流程

1. **建基线**：`export` 当前 `report + cases` 为基线 JSON（git 管理）；
2. **改代码**（规则/本体/方案/bridge，禁止改 ADE 引擎）；
3. **回归**：重跑 `import`（同批对账记录）→ `stats`；
4. **对比**：`agreement_rate` 不低于基线；逐条 `errors` 确认：
   - 类型分布变化是否与改动方向一致（如补别名后 `COURSE_MAPPING` 应减少）；
   - 不允许「修 A 学生引入 B 学生 DIFFERENT」的静默回归；
5. **固化**：确认无误后更新基线 JSON，记录本次改动对准确率的影响。

## 8. 边界与禁止事项

| 约束 | 状态 |
|---|---|
| `server.py` / `gdmu_mcp/` / `packages/ade/` | **零改动**（tripwire 测试持续校验 server.py hash） |
| ADE 引擎 | 零修改：评估层只读对账记录与评估仓库 |
| `get_status()` | 不受影响：`get_accuracy_report` 独立只读，不触碰 state/ADE/对账链路 |
| 判定修改 | **绝不自动修改任何判定**：import 是纯转换，evaluate 是只读聚合 |
| PII | 不保存学号、姓名等原始信息（student_hash 为脱敏哈希） |

---

**下一步建议**：回填真实教务对账（`graduation_reconcile.py compare`）沉淀首批
样本 → `import` 建立基线 → 按 §6 处置 DIFFERENT → 每 Commit 回归对比 `agreement_rate`。

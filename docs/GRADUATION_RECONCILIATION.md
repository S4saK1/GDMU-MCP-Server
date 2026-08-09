# GRADUATION_RECONCILIATION — 毕业审核对账层

> Commit 10：在 Copilot 与教务之间建立**人工校验对账层**——
> 记录「Copilot 预测结果 vs 教务官方毕业审核结果」，量化差异、沉淀 golden dataset。
> 原则：**只记录、只比较，绝不修改任何判定**——ADE 引擎零改动，`get_status` 链路零影响。

---

## 1. 为什么需要人工审核层

当前链路（Commit 1–9）：

```
教务真实数据 → Bridge → ADE → Curriculum Semantic → Course Attribution → Knowledge Gap
```

存在一个**核心未解问题**：

> **ADE 总学分判定结果 ≠ Semantic Module Attribution 结果**

- ADE 判定按编译后的 `totalCredits` 规则 + 规则文件（`validation/.../rules.json`）；
- Semantic Attribution 按方案 `metadata.modules` 逐模块计算完成学分；
- 两者口径不同：ADE 只计「匹配到本体」的课程，语义层按模块聚合——对同一学生
  可能给出不同的缺口结论（如 ADE 缺 14.5 总学分，模块层面某模块缺口另算）。

**对账层解决的不是「哪个对」，而是「差多少、差在哪、是否与教务一致」。**
没有人工对账，系统无法回答三个最基本的问题：

| 问题 | 没有对账层时 |
|---|---|
| Copilot 判定对了吗？ | 无法回答（无 ground truth 记录） |
| 差距有多大？ | 无法量化（只有一次性的 GRADUATION_ACCURACY_REPORT 手工表格） |
| 下次怎么改？ | 只能靠感觉（无结构化差异样本） |

## 2. Copilot 不是替代教务

- **教务毕业审核 = 唯一 ground truth**。学生在教务系统「毕业审核」页面的结论
  （总学分 / 缺失要求 / 审核结果）是官方口径；
- **Copilot = 预测引擎**。它的判定来自编译方案 + 规则 + 本体匹配，天生与教务口径
  存在差异（方案版本、匹配严格度、规则文件差异）——这些差异是**待对账的输入**，
  不是 bug；
- **对账层 = 度量工具**。它把「Copilot 说了什么」与「教务说了什么」并排记录，
  供人工判断差异根因（学期抓取遗漏 / 课程未进本体 / 方案版本差异），
  但不替人工下「谁对谁错」的结论。

## 3. 数据流

```
                     ┌──────────────────────────────────────────┐
 人工录入（模板 JSON）│  docs/templates/graduation_audit_template.json │
 教务毕业审核结果     └──────────────────────────────────────────┘
        │  CLI compare --record <path>
        ▼
 ┌─────────────────┐      ┌────────────────────┐
 │ Reconciliation  │      │ CopilotKernel      │
 │ Service         │◄─────│ .get_status()      │  （response 缓存命中零 ADE 调用）
 │ .compare()      │      └────────────────────┘
 └─────────────────┘              │
        │  {status_match, differences, confidence}
        ▼
 ┌────────────────────────────────────────────────┐
 │ GraduationAuditRecord（student_hash 主键）       │
 │ comparison_status: MATCH / DIFFERENT / PENDING  │
 │ record_hash：确定性哈希（created_at 不参与）      │
 └────────────────────────────────────────────────┘
        │
        ▼
 MCP  academic.get_reconciliation → {copilot, official, comparison}
 CLI  show → 查看已存记录
```

- **MCP 路径**（`academic.get_reconciliation`）：只读仓库中已持久化的人工记录并重算对账；
- **CLI 路径**（`compare`）：先导入人工录入 → 再跑对账 → 持久化完整记录；
- 对账记录独立存储（`reconciliation.sqlite`），与 student_state 缓存完全隔离。

## 4. 对账语义

`compare(copilot_response, official_record)` 输出：

```json
{
  "status_match": true,
  "differences": [
    {"field": "status", "copilot": "FAIL", "official": "PASS"},
    {"field": "missing_items", "copilot": ["医学英语写作"], "official": []}
  ],
  "confidence": "HIGH"
}
```

| 字段 | 含义 |
|---|---|
| `status_match` | 毕业状态（PASS/FAIL）是否一致；官方未录入恒为 `false` |
| `differences[].field` | `status` / `missing_items` / `official_status` |
| `differences[].copilot/official` | 该字段两侧的实际值（缺失项只列**单侧独有**的项） |
| `confidence` | 对账**结论**的可靠度（≠ 任一侧判定的置信度） |

`comparison_status`（记录级结论）：

| 值 | 判定条件 |
|---|---|
| `MATCH` | 状态一致 且 缺失项明细完全一致 |
| `DIFFERENT` | 状态不一致，或缺失项明细不一致（即使状态一致） |
| `PENDING` | 官方结果未录入，无法对账 |

`confidence`：

| 值 | 条件 |
|---|---|
| `HIGH` | 双侧数据完整：完全一致，或状态明确不一致（差异确凿） |
| `MEDIUM` | 状态一致但缺失项明细有差异（部分一致） |
| `LOW` | 官方未录入 / 数据不完整（PENDING） |

`record_hash` 确定性：**created_at 不参与哈希**——同一对账输入任意时间重跑
得到同一 hash，可作审计指纹与去重键。

## 5. 用法

### CLI

```bash
# 1. 生成人工录入空模板（默认写入 docs/templates/）
python scripts/graduation_reconcile.py create [--student-hash X]

# 2. 教务打开「毕业审核」页面，回填模板：
#    official_status: PASS 或 FAIL；missing_items: 教务列出的缺失要求
#    （不填任何学号/姓名等 PII，student_hash 已是脱敏哈希）

# 3. 执行对账（fixture 模式零网络；真实模式默认走教务 cookie）
python scripts/graduation_reconcile.py compare --record <path> [--fixture] [--json]

# 4. 查看已存记录
python scripts/graduation_reconcile.py show --student-hash X [--json]
```

### MCP

```
academic.get_reconciliation  { "student_hash": "…" }
→ { ok, data: { copilot: {status, missing_credits, missing_items, evidence_hash},
                official: {status, missing_items, source},
                comparison: {status_match, differences, confidence,
                             comparison_status, record_hash} } }
```

## 6. 如何提高准确率

对账层的产出是**差异样本**——每条 `DIFFERENT` 都是改进入口：

| 差异模式 | 常见根因 | 处置 |
|---|---|---|
| 状态一致，缺失项不同 | 教务按内部方案，Copilot 按编译方案 | 对齐规则文件（`validation/cases/<major>/*_rules_real.json`） |
| Copilot 多列缺失项 | 课程未匹配本体 / 别名缺失 | 补 seed aliases（Commit 8 L3 链路） |
| Copilot 少列缺失项 | 学期抓取遗漏 / 方案版本旧 | 检查 bridge 学期覆盖、更新编译方案 |
| 状态不一致（FAIL vs PASS） | 学分口径 / 规则差异 | 优先排查 totalCredits 规则与规则文件 |

流程建议：`compare` → 人工读 `differences` → 定位根因 → 修规则/本体/方案 →
重跑 `compare` 验证 → 该学生转 `MATCH` 后再回填官方结论。

## 7. 如何收集 golden dataset

对账记录按 `comparison_status` 存储，天然可分集：

```python
from academic_copilot.reconciliation.repository import ReconciliationRepository

repo = ReconciliationRepository("data/reconciliation.sqlite")
matches    = repo.list_by_status("MATCH")       # 一致的样本
differents = repo.list_by_status("DIFFERENT")   # 不一致的样本（改进输入）
```

- 每新增一批学生对账后，`MATCH / (MATCH + DIFFERENT)` 即**当前对账准确率**
  （注意：这是「Copilot 与教务的对齐率」，不是教务正确率）；
- `DIFFERENT` 样本（student_hash + copilot_evidence_hash + 差异明细）导出后，
  可用于：① 离线复现（`compare` 支持 dict 输入，无需 ADE）② 校准规则文件
  ③ 度量每次 Commit 后对齐率是否提升；
- 数据合规：记录只含 `student_hash`（脱敏哈希），**不保存学号/姓名/身份证等 PII**
  （模板 `checked_by` 仅限操作人标识，可选填）。

## 8. 边界与禁止事项

| 约束 | 状态 |
|---|---|
| `server.py` / `gdmu_mcp/` / `packages/ade/` | **零改动**（tripwire 测试持续校验 server.py hash） |
| ADE 引擎 | 零修改：对账层只读 `get_status` 输出（缓存命中零 ADE 调用） |
| `get_status()` | 不受影响：对账走独立方法 + 独立存储 |
| 判定修改 | **绝不自动修改任何判定**：compare 是纯函数，Kernel 对账方法只做读取/比较/持久化 |
| PII | 不保存学号、姓名等原始信息（student_hash 为脱敏哈希） |

---

**下一步建议**：接入真实教务对账（回填 `GRADUATION_ACCURACY_REPORT.md` 的「教务结果」
列 → `compare` 生成首批 DIFFERENT 样本）→ 按 §6 处置差异 → 统计对齐率。

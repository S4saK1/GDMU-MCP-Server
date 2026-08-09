"""毕业审核对账层（Commit 10）——记录 Copilot 预测 vs 教务官方审核结果。

- model.py      GraduationAuditRecord + ComparisonStatus（MATCH/DIFFERENT/PENDING）
- repository.py ReconciliationRepository（SQLite，按 comparison_status 过滤）
- service.py    compare() 纯函数 + copilot 负载提取 + 官方模板校验

定位：人工校验层。只记录、只比较；绝不修改任何判定（ADE / get_status 零影响）。
"""

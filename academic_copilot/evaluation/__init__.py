"""Golden Dataset 与准确率评估层（Commit 11）。

- model.py      GoldenStudentCase + DifferenceType（PLAN_MISSING / COURSE_MAPPING /
                CREDIT_RULE / PRACTICE_RULE / VERSION_MISMATCH / UNKNOWN）
- repository.py EvaluationRepository（SQLite golden_cases：add/get/list/delete/stats）
- importer.py   从 GraduationAuditRecord 导入（MATCH → 正样本；DIFFERENT → 自动分类）
- service.py    AccuracyService.evaluate()（agreement_rate + difference_distribution）

定位：长期准确率度量层。只读/只沉淀评估数据；**绝不修改任何判定**
（ADE / get_status / reconciliation 链路零影响）。
"""

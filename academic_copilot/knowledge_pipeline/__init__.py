"""Multi-Major Knowledge Pipeline（Commit 12 / Commit 19）。

- model.py          PipelineInput / ParsedProgram / GeneratedArtifacts / SeedArtifacts
- parser.py         parse_training_program()：培养方案 → 语义模块（六类识别）
- generator.py      generate_ade_plan()：ParsedProgram → ADE plan JSON（+ metadata.modules）
- seed_generator.py generate_seed()：alias 候选（低风险 aliases + 待审 candidates）
- coverage.py       build_coverage_report()：方案 vs 成绩单覆盖审计
- compile.py        compile_knowledge()：**ADE 知识编译边界**（Commit 19）——
                    Compile Gate → build_projection，plan JSON → ade.sqlite

定位：接入自动化层。只**生成数据文件**；不修改任何判定
（ADE / get_status / reconciliation / evaluation 链路零影响）。
"""

__version__ = "1.1.0"

from academic_copilot.knowledge_pipeline.compile import (
    CompileContext,
    compile_knowledge,
    resolve_compile_context,
)

__all__ = ["CompileContext", "compile_knowledge", "resolve_compile_context"]

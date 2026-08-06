"""
ADE — Academic Decision Engine

ACF 的确定性业务核心引擎。
输入: Transcript + TrainingProgram + GraduationRules
输出: StudentSnapshot (含 reason + evidence + provenance)
"""

__version__ = "0.1.0"       # Compiler version
__build__ = "M3.6"         # Current milestone
__frozen__ = True          # Compiler frozen — batch compile 35 programs with this version

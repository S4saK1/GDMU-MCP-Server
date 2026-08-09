"""Academic Knowledge MVP Dataset 生成器（Commit 23 修正）。

从内嵌数据定义确定性生成 8 个「导入待核验（imported）」专业的 knowledge/ 数据集：

    academic_copilot/data/knowledge/
        <major_code>_<major_name>/<version>/
            major.json
            courses.json
            graduation.json

（另 2 个专业 —— 英语 / 护理学 —— 由 scripts/derive_dataset_from_plan.py
从仓库内真实培养方案文件派生，source_type=official。）

设计约束：
- **确定性**：无时间戳；sort_keys + ensure_ascii=False 序列化（同输入 → 同文件）；
- **来源诚实**：所有本脚本产出的数据集 source_type=imported，source_note 显式
  声明「公开资料整理导入，未与官方培养方案文档逐门核验，不构成官方依据」——
  **不伪造官方声明**；
- **学分一致性**：脚本断言 ① 各模块 required_credits 之和 == total_credits；
  ② 每个模块的课程学分和 >= required_credits；③ course id/课程名唯一；
  ④ 每个 minimum_course_count 规则满足（模块课程数 >= 值）；
- **必须可复现**：数据定义集中在下方 _MAJORS，重新运行本脚本应产出逐字节相同的文件。

本脚本只生成数据文件；不触碰 registry / release / ADE。
"""

# ruff: noqa: S101 — 生成器内置不变量断言（违反即失败，防止产出坏数据）

from __future__ import annotations

import json
from pathlib import Path

# 模块分类（生成专业统一口径，与 knowledge_dataset 模型 / ADE IR 类型映射一致）
_MODULE_KEYS = (
    "general_required",   # 通识必修课  MANDATORY
    "general_optional",   # 通识选修课  OPTIONAL
    "major_basic",        # 学科基础课  MANDATORY
    "major_core",         # 专业核心课  MANDATORY
    "major_optional",     # 专业选修课  OPTIONAL
    "practice",           # 实践教学环节 PRACTICE
    "thesis",             # 毕业论文    PRACTICE
)

_MODULE_NAMES = {
    "general_required": "通识必修课",
    "general_optional": "通识选修课",
    "major_basic": "学科基础课",
    "major_core": "专业核心课",
    "major_optional": "专业选修课",
    "practice": "实践教学环节",
    "thesis": "毕业论文（设计）",
}

# 模块 → 课程 type（Commit 23 修正字段）
_TYPE_BY_KEY = {
    "general_required": "required",
    "general_optional": "elective",
    "major_basic": "required",
    "major_core": "required",
    "major_optional": "elective",
    "practice": "practice",
    "thesis": "thesis",
}

# 模块 → 语义层 ModuleType
_MODULE_TYPE_BY_KEY = {
    "general_required": "MANDATORY",
    "general_optional": "OPTIONAL",
    "major_basic": "MANDATORY",
    "major_core": "MANDATORY",
    "major_optional": "OPTIONAL",
    "practice": "PRACTICE",
    "thesis": "PRACTICE",
}

_SCHOOL = {"name": "广东医科大学", "code": "gdmru"}

_SOURCE_NOTE = (
    "广东医科大学公开资料整理导入（专业与课程结构）；未与官方培养方案文档"
    "逐门核验，不构成任何官方依据。"
)

# 每专业：
#   modules: {key: (required_credits, min_course_count_rule)}
#   courses: {key: [(course_id, name, credits, semester, required), ...]}
# 课程学分和必须 >= required_credits（生成器断言）；required=True 表示必修。
_MAJORS: list[dict] = [
    {
        "major_id": "080910T", "major_name": "数据科学与大数据技术", "college": "信息工程学院",
        "degree_type": "工学学士", "version": "2025", "total_credits": 165.0,
        "edu_length": 4,
        "modules": {
            "general_required": (32.0, 10),
            "general_optional": (8.0, 3),
            "major_basic": (48.0, 12),
            "major_core": (46.0, 14),
            "major_optional": (16.0, 5),
            "practice": (11.0, 3),
            "thesis": (4.0, 1),
        },
        "courses": {
            "general_required": [
                ("POL001", "思想道德与法治", 3.0, 1, True),
                ("POL002", "中国近现代史纲要", 2.5, 1, True),
                ("POL003", "马克思主义基本原理", 2.5, 2, True),
                ("POL004", "毛泽东思想和中国特色社会主义理论体系概论", 3.0, 3, True),
                ("POL005", "习近平新时代中国特色社会主义思想概论", 3.0, 3, True),
                ("POL006", "形势与政策", 2.0, 1, True),
                ("PE001", "体育（一）", 1.5, 1, True),
                ("PE002", "体育（二）", 1.5, 2, True),
                ("PE003", "体育（三）", 1.5, 3, True),
                ("PE004", "体育（四）", 1.5, 4, True),
                ("PSY001", "大学生心理健康", 2.0, 1, True),
                ("MIL001", "军事理论", 2.0, 1, True),
                ("INN001", "创新创业基础", 2.0, 2, True),
                ("ENG301", "大学英语（一）", 2.5, 1, True),
                ("ENG302", "大学英语（二）", 2.5, 2, True),
                ("LAB001", "劳动教育", 1.0, 4, True),
            ],
            "general_optional": [
                ("ART001", "艺术鉴赏", 2.0, 2, False),
                ("CUL001", "中国传统文化", 2.0, 3, False),
                ("SCI001", "自然科学概论", 2.0, 4, False),
                ("CAR001", "职业规划与就业指导", 2.0, 5, False),
            ],
            "major_basic": [
                ("MTH101", "高等数学（一）", 4.0, 1, True),
                ("MTH102", "高等数学（二）", 4.0, 2, True),
                ("MTH103", "线性代数", 3.0, 1, True),
                ("MTH104", "概率论与数理统计", 3.5, 2, True),
                ("MTH105", "离散数学", 3.5, 2, True),
                ("CSE101", "数据结构", 4.0, 3, True),
                ("CSE107", "数据库原理", 3.5, 3, True),
                ("CSE102", "操作系统", 3.5, 4, True),
                ("CSE104", "计算机网络", 3.5, 4, True),
                ("DSD101", "Python程序设计", 3.5, 1, True),
                ("DSD102", "Java程序设计", 3.0, 2, True),
                ("DSD103", "C语言程序设计", 3.0, 1, True),
                ("DSD104", "大数据技术导论", 2.0, 1, True),
                ("CSE103", "计算机组成原理", 4.0, 3, True),
            ],
            "major_core": [
                ("DSD201", "数据挖掘", 3.5, 5, True),
                ("DSD202", "机器学习", 3.5, 5, True),
                ("DSD203", "大数据存储技术", 3.5, 4, True),
                ("DSD204", "大数据处理技术", 3.5, 5, True),
                ("DSD205", "数据可视化", 3.0, 5, True),
                ("DSD206", "统计分析", 3.0, 4, True),
                ("DSD207", "数据采集与治理", 3.0, 4, True),
                ("DSD208", "数据仓库", 3.5, 5, True),
                ("DSD209", "推荐系统", 4.0, 6, True),
                ("DSD210", "深度学习导论", 4.0, 6, True),
                ("DSD211", "数据安全", 2.5, 6, True),
                ("DSD212", "云计算技术", 3.0, 5, True),
                ("DSD213", "分布式系统", 3.0, 6, True),
                ("DSD214", "大数据平台运维", 3.0, 6, True),
            ],
            "major_optional": [
                ("DSD301", "自然语言处理", 2.0, 6, False),
                ("DSD302", "计算机视觉", 2.0, 6, False),
                ("DSD303", "时间序列分析", 2.0, 6, False),
                ("DSD304", "商业智能", 2.0, 6, False),
                ("DSD305", "数据产品设计", 2.0, 7, False),
                ("DSD306", "强化学习", 2.0, 7, False),
                ("DSD307", "图数据挖掘", 2.0, 7, False),
                ("DSD308", "数据伦理", 2.0, 7, False),
            ],
            "practice": [
                ("PRC001", "军事技能训练", 2.0, 1, True),
                ("PRC002", "课程设计", 2.0, 4, True),
                ("PRC003", "大数据综合实训", 3.0, 6, True),
                ("PRC004", "专业实习", 3.0, 7, True),
                ("PRC005", "社会实践", 1.0, 3, True),
            ],
            "thesis": [
                ("THS001", "毕业论文（设计）", 4.0, 8, True),
            ],
        },
    },
    {
        "major_id": "082601", "major_name": "生物医学工程", "college": "生物医学工程学院",
        "degree_type": "工学学士", "version": "2025", "total_credits": 168.0,
        "edu_length": 4,
        "modules": {
            "general_required": (32.0, 10),
            "general_optional": (8.0, 3),
            "major_basic": (50.0, 12),
            "major_core": (44.0, 12),
            "major_optional": (16.0, 5),
            "practice": (14.0, 3),
            "thesis": (4.0, 1),
        },
        "courses": {
            "general_required": [
                ("POL001", "思想道德与法治", 3.0, 1, True),
                ("POL002", "中国近现代史纲要", 2.5, 1, True),
                ("POL003", "马克思主义基本原理", 2.5, 2, True),
                ("POL004", "毛泽东思想和中国特色社会主义理论体系概论", 3.0, 3, True),
                ("POL005", "习近平新时代中国特色社会主义思想概论", 3.0, 3, True),
                ("POL006", "形势与政策", 2.0, 1, True),
                ("PE001", "体育（一）", 1.5, 1, True),
                ("PE002", "体育（二）", 1.5, 2, True),
                ("PE003", "体育（三）", 1.5, 3, True),
                ("PE004", "体育（四）", 1.5, 4, True),
                ("PSY001", "大学生心理健康", 2.0, 1, True),
                ("MIL001", "军事理论", 2.0, 1, True),
                ("INN001", "创新创业基础", 2.0, 2, True),
                ("ENG301", "大学英语（一）", 2.5, 1, True),
                ("ENG302", "大学英语（二）", 2.5, 2, True),
                ("LAB001", "劳动教育", 1.0, 4, True),
            ],
            "general_optional": [
                ("ART001", "艺术鉴赏", 2.0, 2, False),
                ("CUL001", "中国传统文化", 2.0, 3, False),
                ("SCI001", "自然科学概论", 2.0, 4, False),
                ("CAR001", "职业规划与就业指导", 2.0, 5, False),
            ],
            "major_basic": [
                ("MTH101", "高等数学（一）", 4.0, 1, True),
                ("MTH102", "高等数学（二）", 4.0, 2, True),
                ("MTH103", "线性代数", 3.0, 1, True),
                ("MTH104", "概率论与数理统计", 3.0, 2, True),
                ("PHY101", "大学物理", 3.5, 1, True),
                ("CHE101", "基础化学", 3.0, 1, True),
                ("CHE102", "有机化学", 3.0, 2, True),
                ("ANA001", "人体解剖学", 3.5, 1, True),
                ("PHY102", "生理学", 3.5, 2, True),
                ("BIO001", "生物化学", 3.5, 2, True),
                ("ELE001", "电路分析基础", 3.5, 2, True),
                ("ELE002", "模拟电子技术", 3.5, 3, True),
                ("ELE003", "数字电子技术", 3.5, 3, True),
                ("BME001", "医学工程导论", 2.0, 1, True),
                ("CSE105", "程序设计基础", 3.5, 1, True),
            ],
            "major_core": [
                ("BME101", "生物医学信号处理", 3.5, 4, True),
                ("BME102", "医学图像处理", 3.5, 4, True),
                ("BME103", "医学仪器原理", 3.5, 5, True),
                ("BME104", "医学传感器", 3.0, 4, True),
                ("BME105", "生物力学", 3.0, 5, True),
                ("BME106", "康复工程", 3.0, 6, True),
                ("BME107", "医疗器械监管", 2.5, 6, True),
                ("BME108", "医学电子学", 3.5, 5, True),
                ("BME109", "嵌入式医学系统", 3.5, 5, True),
                ("BME110", "医学信息学", 3.0, 4, True),
                ("BME111", "医学影像设备", 3.5, 6, True),
                ("BME112", "生物材料", 3.5, 5, True),
                ("BME113", "临床工程导论", 2.5, 6, True),
                ("BME114", "医疗人工智能", 2.5, 6, True),
            ],
            "major_optional": [
                ("BME201", "脑机接口", 2.0, 6, False),
                ("BME202", "手术机器人", 2.0, 6, False),
                ("BME203", "医学虚拟现实", 2.0, 6, False),
                ("BME204", "生物信号建模", 2.0, 6, False),
                ("BME205", "医疗器械营销", 2.0, 7, False),
                ("BME206", "医用光学", 2.0, 7, False),
                ("BME207", "组织工程", 2.0, 7, False),
                ("BME208", "数字医疗", 2.0, 7, False),
            ],
            "practice": [
                ("PRC001", "军事技能训练", 2.0, 1, True),
                ("PRC002", "电子课程设计", 2.0, 4, True),
                ("PRC003", "生物医学工程综合实训", 3.0, 6, True),
                ("PRC004", "专业实习", 5.0, 7, True),
                ("PRC005", "社会实践", 2.0, 3, True),
            ],
            "thesis": [
                ("THS001", "毕业论文（设计）", 4.0, 8, True),
            ],
        },
    },
    {
        "major_id": "100201", "major_name": "临床医学", "college": "第一临床医学院",
        "degree_type": "医学学士", "version": "2025", "total_credits": 230.0,
        "edu_length": 5,
        "modules": {
            "general_required": (40.0, 10),
            "general_optional": (8.0, 3),
            "major_basic": (60.0, 12),
            "major_core": (76.0, 15),
            "major_optional": (20.0, 5),
            "practice": (22.0, 3),
            "thesis": (4.0, 1),
        },
        "courses": {
            "general_required": [
                ("POL001", "思想道德与法治", 3.0, 1, True),
                ("POL002", "中国近现代史纲要", 2.5, 1, True),
                ("POL003", "马克思主义基本原理", 2.5, 2, True),
                ("POL004", "毛泽东思想和中国特色社会主义理论体系概论", 3.0, 3, True),
                ("POL005", "习近平新时代中国特色社会主义思想概论", 3.0, 3, True),
                ("POL006", "形势与政策", 2.0, 1, True),
                ("PE001", "体育（一）", 1.5, 1, True),
                ("PE002", "体育（二）", 1.5, 2, True),
                ("PE003", "体育（三）", 1.5, 3, True),
                ("PE004", "体育（四）", 1.5, 4, True),
                ("PSY001", "大学生心理健康", 2.0, 1, True),
                ("MIL001", "军事理论", 2.0, 1, True),
                ("IT001", "信息技术基础", 3.0, 2, True),
                ("INN001", "创新创业基础", 2.0, 2, True),
                ("CHI001", "大学语文", 2.0, 1, True),
                ("ETH001", "医学伦理学", 3.0, 3, True),
                ("COM001", "医患沟通", 2.0, 4, True),
                ("LAB001", "劳动教育", 2.0, 4, True),
            ],
            "general_optional": [
                ("ART001", "艺术鉴赏", 2.0, 2, False),
                ("MED001", "医学史", 2.0, 3, False),
                ("SCI001", "自然科学专题", 2.0, 4, False),
                ("CAR001", "职业生涯规划", 2.0, 5, False),
            ],
            "major_basic": [
                ("PHY001", "医用物理学", 3.0, 1, True),
                ("CHE001", "基础化学", 3.0, 1, True),
                ("CHE002", "有机化学", 3.0, 2, True),
                ("ANA001", "系统解剖学", 5.0, 1, True),
                ("HIS001", "组织学与胚胎学", 3.0, 1, True),
                ("CEL001", "细胞生物学", 2.5, 1, True),
                ("PHY002", "生理学", 4.0, 2, True),
                ("BIO001", "生物化学", 4.0, 2, True),
                ("MIC001", "医学微生物学", 3.0, 2, True),
                ("IMM001", "医学免疫学", 2.5, 2, True),
                ("PAR001", "人体寄生虫学", 2.0, 3, True),
                ("PAT001", "病理学", 4.0, 3, True),
                ("PAT002", "病理生理学", 3.0, 3, True),
                ("PHA001", "药理学", 4.0, 3, True),
                ("GEN001", "医学遗传学", 2.0, 3, True),
                ("MOL001", "分子生物学", 3.0, 3, True),
                ("FUN001", "机能实验学", 3.0, 2, True),
                ("STA001", "医用统计学", 3.0, 4, True),
                ("PRE001", "预防医学", 3.0, 4, True),
            ],
            "major_core": [
                ("DIA001", "诊断学", 5.0, 4, True),
                ("IMA001", "医学影像学", 3.0, 4, True),
                ("SUR001", "外科学总论", 3.0, 4, True),
                ("TCM001", "中医学基础", 2.5, 4, True),
                ("FOR001", "法医学", 2.0, 4, True),
                ("INT001", "内科学", 8.0, 5, True),
                ("SUR002", "外科学", 8.0, 5, True),
                ("OBG001", "妇产科学", 4.0, 6, True),
                ("PED001", "儿科学", 4.0, 6, True),
                ("NEU001", "神经病学", 2.5, 6, True),
                ("PSY002", "精神病学", 2.0, 6, True),
                ("INF001", "传染病学", 2.5, 6, True),
                ("DER001", "皮肤性病学", 2.0, 6, True),
                ("OPH001", "眼科学", 2.0, 6, True),
                ("ENT001", "耳鼻咽喉科学", 2.0, 6, True),
                ("ORA001", "口腔科学", 2.0, 6, True),
                ("NUC001", "核医学", 1.5, 7, True),
                ("EME001", "急诊医学", 2.5, 7, True),
                ("GEN002", "全科医学", 2.0, 7, True),
                ("REH001", "康复医学", 2.0, 7, True),
                ("CLS001", "临床技能学", 3.0, 5, True),
                ("EBM001", "循证医学", 2.0, 5, True),
                ("EPI001", "临床流行病学", 2.0, 6, True),
                ("ONC001", "肿瘤学概论", 2.0, 7, True),
                ("GER001", "老年医学", 1.5, 7, True),
                ("MED002", "医学心理学", 1.5, 5, True),
                ("ULT001", "超声医学", 1.5, 7, True),
            ],
            "major_optional": [
                ("MEL001", "医学英语", 2.0, 5, False),
                ("CHS001", "社区卫生服务", 2.0, 6, False),
                ("HOS001", "医院管理学", 2.0, 7, False),
                ("MIN001", "医学信息学", 2.0, 5, False),
                ("TCM002", "中医养生", 2.0, 6, False),
                ("NUT001", "临床营养学", 2.0, 6, False),
                ("SLP001", "睡眠医学", 2.0, 7, False),
                ("PAM001", "疼痛医学", 2.0, 7, False),
                ("RES001", "医学科研设计", 2.0, 5, False),
                ("MHU001", "医学人文", 2.0, 6, False),
            ],
            "practice": [
                ("PRC001", "军事技能训练", 2.0, 1, True),
                ("PRC002", "早期临床实践", 2.0, 2, True),
                ("PRC003", "临床见习", 4.0, 6, True),
                ("PRC004", "毕业实习", 12.0, 9, True),
                ("PRC005", "社会实践", 2.0, 4, True),
            ],
            "thesis": [
                ("THS001", "毕业论文（设计）", 4.0, 8, True),
            ],
        },
    },
    {
        "major_id": "100701", "major_name": "药学", "college": "药学院",
        "degree_type": "理学学士", "version": "2025", "total_credits": 170.0,
        "edu_length": 4,
        "modules": {
            "general_required": (34.0, 10),
            "general_optional": (8.0, 3),
            "major_basic": (44.0, 10),
            "major_core": (50.0, 12),
            "major_optional": (16.0, 5),
            "practice": (14.0, 3),
            "thesis": (4.0, 1),
        },
        "courses": {
            "general_required": [
                ("POL001", "思想道德与法治", 3.0, 1, True),
                ("POL002", "中国近现代史纲要", 2.5, 1, True),
                ("POL003", "马克思主义基本原理", 2.5, 2, True),
                ("POL004", "毛泽东思想和中国特色社会主义理论体系概论", 3.0, 3, True),
                ("POL005", "习近平新时代中国特色社会主义思想概论", 3.0, 3, True),
                ("POL006", "形势与政策", 2.0, 1, True),
                ("PE001", "体育（一）", 1.5, 1, True),
                ("PE002", "体育（二）", 1.5, 2, True),
                ("PE003", "体育（三）", 1.5, 3, True),
                ("PE004", "体育（四）", 1.5, 4, True),
                ("PSY001", "大学生心理健康", 2.0, 1, True),
                ("MIL001", "军事理论", 2.0, 1, True),
                ("IT001", "信息技术基础", 3.0, 2, True),
                ("INN001", "创新创业基础", 2.0, 2, True),
                ("LAB001", "劳动教育", 1.5, 4, True),
                ("CHI001", "大学语文", 1.5, 1, True),
            ],
            "general_optional": [
                ("ART001", "艺术鉴赏", 2.0, 2, False),
                ("CUL001", "中国传统文化", 2.0, 3, False),
                ("SCI001", "自然科学概论", 2.0, 4, False),
                ("CAR001", "职业规划与就业指导", 2.0, 5, False),
            ],
            "major_basic": [
                ("CHE101", "无机化学", 4.0, 1, True),
                ("CHE102", "有机化学", 4.0, 2, True),
                ("CHE103", "分析化学", 4.0, 2, True),
                ("CHE104", "物理化学", 3.0, 3, True),
                ("ANA001", "人体解剖生理学", 4.0, 1, True),
                ("BIO001", "生物化学", 4.0, 2, True),
                ("MIC001", "微生物学与免疫学", 3.0, 2, True),
                ("BOT001", "药用植物学", 3.0, 2, True),
                ("MTH001", "高等数学", 4.0, 1, True),
                ("PHY001", "大学物理", 3.0, 1, True),
                ("STA001", "数理统计", 2.0, 3, True),
                ("PHA002", "药学导论", 2.0, 1, True),
                ("SPE001", "波谱解析", 2.0, 4, True),
                ("INS001", "仪器分析", 2.0, 3, True),
            ],
            "major_core": [
                ("PHA101", "药理学", 5.0, 3, True),
                ("PHA102", "药物化学", 4.0, 3, True),
                ("PHA103", "药剂学", 5.0, 4, True),
                ("PHA104", "药物分析", 4.0, 4, True),
                ("PHA105", "生药学", 3.0, 3, True),
                ("PHA106", "天然药物化学", 3.5, 4, True),
                ("PHA107", "药事管理学", 2.5, 5, True),
                ("PHA108", "生物药剂学与药代动力学", 3.0, 4, True),
                ("PHA109", "药物毒理学", 2.0, 5, True),
                ("PHA110", "临床药学", 3.0, 5, True),
                ("PHA111", "中药学", 2.5, 4, True),
                ("PHA112", "药物合成反应", 2.5, 5, True),
                ("PHA113", "药学研究方法", 2.0, 6, True),
                ("PHA114", "生物药物学", 3.0, 5, True),
                ("PHA115", "医院药学", 2.0, 6, True),
                ("PHA116", "调剂学", 3.0, 5, True),
            ],
            "major_optional": [
                ("PHA201", "药物经济学", 2.0, 5, False),
                ("PHA202", "医药市场营销", 2.0, 5, False),
                ("PHA203", "药学英语", 2.0, 5, False),
                ("PHA204", "药物设计学", 2.0, 6, False),
                ("PHA205", "制药工艺学", 2.0, 6, False),
                ("PHA206", "药品质量管理", 2.0, 6, False),
                ("PHA207", "医药物流", 2.0, 6, False),
                ("PHA208", "药源性疾病", 2.0, 6, False),
            ],
            "practice": [
                ("PRC001", "军事技能训练", 2.0, 1, True),
                ("PRC002", "药学实验综合", 2.0, 3, True),
                ("PRC003", "药厂实习", 4.0, 6, True),
                ("PRC004", "毕业实习", 4.0, 7, True),
                ("PRC005", "社会实践", 2.0, 4, True),
            ],
            "thesis": [
                ("THS001", "毕业论文（设计）", 4.0, 8, True),
            ],
        },
    },
    {
        "major_id": "101001", "major_name": "医学检验技术", "college": "医学技术学院",
        "degree_type": "理学学士", "version": "2025", "total_credits": 172.0,
        "edu_length": 4,
        "modules": {
            "general_required": (34.0, 10),
            "general_optional": (8.0, 3),
            "major_basic": (44.0, 10),
            "major_core": (50.0, 12),
            "major_optional": (14.0, 5),
            "practice": (18.0, 3),
            "thesis": (4.0, 1),
        },
        "courses": {
            "general_required": [
                ("POL001", "思想道德与法治", 3.0, 1, True),
                ("POL002", "中国近现代史纲要", 2.5, 1, True),
                ("POL003", "马克思主义基本原理", 2.5, 2, True),
                ("POL004", "毛泽东思想和中国特色社会主义理论体系概论", 3.0, 3, True),
                ("POL005", "习近平新时代中国特色社会主义思想概论", 3.0, 3, True),
                ("POL006", "形势与政策", 2.0, 1, True),
                ("PE001", "体育（一）", 1.5, 1, True),
                ("PE002", "体育（二）", 1.5, 2, True),
                ("PE003", "体育（三）", 1.5, 3, True),
                ("PE004", "体育（四）", 1.5, 4, True),
                ("PSY001", "大学生心理健康", 2.0, 1, True),
                ("MIL001", "军事理论", 2.0, 1, True),
                ("IT001", "信息技术基础", 3.0, 2, True),
                ("INN001", "创新创业基础", 2.0, 2, True),
                ("CHI001", "大学语文", 1.5, 1, True),
                ("LAB001", "劳动教育", 1.5, 4, True),
            ],
            "general_optional": [
                ("ART001", "艺术鉴赏", 2.0, 2, False),
                ("CUL001", "中国传统文化", 2.0, 3, False),
                ("SCI001", "自然科学概论", 2.0, 4, False),
                ("CAR001", "职业规划与就业指导", 2.0, 5, False),
            ],
            "major_basic": [
                ("CHE101", "无机化学", 4.0, 1, True),
                ("CHE102", "有机化学", 4.0, 2, True),
                ("CHE103", "分析化学", 4.0, 2, True),
                ("ANA001", "人体解剖学", 3.0, 1, True),
                ("PHY002", "生理学", 4.0, 2, True),
                ("BIO001", "生物化学", 4.0, 2, True),
                ("MIC001", "医学微生物学", 3.0, 2, True),
                ("IMM001", "医学免疫学", 3.0, 2, True),
                ("PAT001", "病理学", 3.0, 3, True),
                ("MLT001", "临床检验基础", 4.0, 3, True),
                ("STA001", "医用统计学", 3.0, 3, True),
                ("MTH001", "高等数学", 3.0, 1, True),
                ("INS001", "检验仪器分析", 2.0, 3, True),
            ],
            "major_core": [
                ("MLT101", "临床生物化学检验", 4.0, 4, True),
                ("MLT102", "临床免疫学检验", 3.5, 4, True),
                ("MLT103", "临床微生物学检验", 4.0, 4, True),
                ("MLT104", "临床血液学检验", 4.0, 4, True),
                ("MLT105", "临床分子生物学检验", 3.5, 5, True),
                ("MLT106", "临床检验仪器学", 3.5, 5, True),
                ("MLT107", "临床实验室管理学", 2.5, 5, True),
                ("MLT108", "输血检验技术", 3.0, 5, True),
                ("MLT109", "临床寄生虫学检验", 2.5, 5, True),
                ("MLT110", "检验质量控制", 2.5, 6, True),
                ("MLT111", "临床检验方法学", 3.5, 6, True),
                ("MLT112", "医学检验专业英语", 2.5, 6, True),
                ("MLT113", "检验信息学", 2.5, 6, True),
                ("MLT114", "临床细胞学检验", 3.0, 6, True),
                ("MLT115", "流式细胞术", 2.5, 6, True),
                ("MLT116", "急诊检验", 3.0, 6, True),
            ],
            "major_optional": [
                ("MLT201", "药物检测技术", 2.0, 6, False),
                ("MLT202", "环境检验", 2.0, 6, False),
                ("MLT203", "食品检验", 2.0, 6, False),
                ("MLT204", "基因诊断技术", 2.0, 7, False),
                ("MLT205", "肿瘤标志物检验", 2.0, 7, False),
                ("MLT206", "出凝血检验", 2.0, 7, False),
                ("MLT207", "医学检验前沿", 2.0, 7, False),
            ],
            "practice": [
                ("PRC001", "军事技能训练", 2.0, 1, True),
                ("PRC002", "检验综合实验", 2.0, 3, True),
                ("PRC003", "临床见习", 2.0, 5, True),
                ("PRC004", "毕业实习", 10.0, 7, True),
                ("PRC005", "社会实践", 2.0, 4, True),
            ],
            "thesis": [
                ("THS001", "毕业论文（设计）", 4.0, 8, True),
            ],
        },
    },
    {
        "major_id": "101003", "major_name": "医学影像技术", "college": "医学技术学院",
        "degree_type": "理学学士", "version": "2025", "total_credits": 170.0,
        "edu_length": 4,
        "modules": {
            "general_required": (34.0, 10),
            "general_optional": (8.0, 3),
            "major_basic": (46.0, 12),
            "major_core": (48.0, 14),
            "major_optional": (14.0, 5),
            "practice": (16.0, 3),
            "thesis": (4.0, 1),
        },
        "courses": {
            "general_required": [
                ("POL001", "思想道德与法治", 3.0, 1, True),
                ("POL002", "中国近现代史纲要", 2.5, 1, True),
                ("POL003", "马克思主义基本原理", 2.5, 2, True),
                ("POL004", "毛泽东思想和中国特色社会主义理论体系概论", 3.0, 3, True),
                ("POL005", "习近平新时代中国特色社会主义思想概论", 3.0, 3, True),
                ("POL006", "形势与政策", 2.0, 1, True),
                ("PE001", "体育（一）", 1.5, 1, True),
                ("PE002", "体育（二）", 1.5, 2, True),
                ("PE003", "体育（三）", 1.5, 3, True),
                ("PE004", "体育（四）", 1.5, 4, True),
                ("PSY001", "大学生心理健康", 2.0, 1, True),
                ("MIL001", "军事理论", 2.0, 1, True),
                ("IT001", "信息技术基础", 3.0, 2, True),
                ("INN001", "创新创业基础", 2.0, 2, True),
                ("CHI001", "大学语文", 1.5, 1, True),
                ("LAB001", "劳动教育", 1.5, 4, True),
            ],
            "general_optional": [
                ("ART001", "艺术鉴赏", 2.0, 2, False),
                ("CUL001", "中国传统文化", 2.0, 3, False),
                ("SCI001", "自然科学概论", 2.0, 4, False),
                ("CAR001", "职业规划与就业指导", 2.0, 5, False),
            ],
            "major_basic": [
                ("MTH101", "高等数学", 3.5, 1, True),
                ("PHY101", "大学物理", 4.0, 1, True),
                ("CHE101", "基础化学", 3.0, 1, True),
                ("ANA001", "人体解剖学", 4.0, 1, True),
                ("PHY102", "生理学", 3.5, 2, True),
                ("PAT001", "病理学", 3.0, 3, True),
                ("MRT001", "医学影像解剖学", 3.5, 2, True),
                ("ELE001", "电路基础", 3.0, 2, True),
                ("ELE002", "电子技术", 3.5, 2, True),
                ("MRT002", "医学影像设备学", 3.5, 3, True),
                ("MRT003", "医学影像信息学", 2.5, 3, True),
                ("MRT004", "医学影像技术导论", 2.0, 1, True),
                ("MRT005", "断层解剖学", 3.5, 3, True),
                ("STA001", "医学统计", 3.5, 3, True),
            ],
            "major_core": [
                ("MRT101", "医学影像检查技术学", 4.0, 3, True),
                ("MRT102", "X线摄影技术", 3.5, 4, True),
                ("MRT103", "CT检查技术", 3.5, 4, True),
                ("MRT104", "MRI检查技术", 3.5, 5, True),
                ("MRT105", "超声检查技术", 3.5, 4, True),
                ("MRT106", "核医学检查技术", 3.0, 5, True),
                ("MRT107", "介入放射学技术", 3.0, 5, True),
                ("MRT108", "医学影像诊断学", 4.0, 5, True),
                ("MRT109", "影像质量控制", 3.0, 6, True),
                ("MRT110", "放射治疗技术", 3.0, 6, True),
                ("MRT111", "医学图像处理", 3.5, 5, True),
                ("MRT112", "影像设备维修", 2.5, 6, True),
                ("MRT113", "放射防护", 2.5, 6, True),
                ("MRT114", "影像诊断学基础", 3.0, 4, True),
                ("MRT115", "数字影像技术", 2.5, 6, True),
            ],
            "major_optional": [
                ("MRT201", "医学影像英语", 2.0, 6, False),
                ("MRT202", "影像后处理技术", 2.0, 6, False),
                ("MRT203", "医学3D打印", 2.0, 7, False),
                ("MRT204", "人工智能影像", 2.0, 6, False),
                ("MRT205", "分子影像", 2.0, 7, False),
                ("MRT206", "功能影像", 2.0, 7, False),
                ("MRT207", "医学影像科研方法", 2.0, 7, False),
            ],
            "practice": [
                ("PRC001", "军事技能训练", 2.0, 1, True),
                ("PRC002", "影像技术综合实训", 3.0, 5, True),
                ("PRC003", "临床见习", 2.0, 6, True),
                ("PRC004", "毕业实习", 8.0, 7, True),
                ("PRC005", "社会实践", 1.0, 4, True),
            ],
            "thesis": [
                ("THS001", "毕业论文（设计）", 4.0, 8, True),
            ],
        },
    },
    {
        "major_id": "101011T", "major_name": "智能医学工程", "college": "生物医学工程学院",
        "degree_type": "工学学士", "version": "2025", "total_credits": 170.0,
        "edu_length": 4,
        "modules": {
            "general_required": (32.0, 10),
            "general_optional": (8.0, 3),
            "major_basic": (46.0, 12),
            "major_core": (48.0, 14),
            "major_optional": (16.0, 5),
            "practice": (16.0, 3),
            "thesis": (4.0, 1),
        },
        "courses": {
            "general_required": [
                ("POL001", "思想道德与法治", 3.0, 1, True),
                ("POL002", "中国近现代史纲要", 2.5, 1, True),
                ("POL003", "马克思主义基本原理", 2.5, 2, True),
                ("POL004", "毛泽东思想和中国特色社会主义理论体系概论", 3.0, 3, True),
                ("POL005", "习近平新时代中国特色社会主义思想概论", 3.0, 3, True),
                ("POL006", "形势与政策", 2.0, 1, True),
                ("PE001", "体育（一）", 1.5, 1, True),
                ("PE002", "体育（二）", 1.5, 2, True),
                ("PE003", "体育（三）", 1.5, 3, True),
                ("PE004", "体育（四）", 1.5, 4, True),
                ("PSY001", "大学生心理健康", 2.0, 1, True),
                ("MIL001", "军事理论", 2.0, 1, True),
                ("INN001", "创新创业基础", 2.0, 2, True),
                ("ENG301", "大学英语（一）", 2.5, 1, True),
                ("ENG302", "大学英语（二）", 2.5, 2, True),
                ("LAB001", "劳动教育", 1.0, 4, True),
            ],
            "general_optional": [
                ("ART001", "艺术鉴赏", 2.0, 2, False),
                ("CUL001", "中国传统文化", 2.0, 3, False),
                ("SCI001", "自然科学概论", 2.0, 4, False),
                ("CAR001", "职业规划与就业指导", 2.0, 5, False),
            ],
            "major_basic": [
                ("MTH101", "高等数学（一）", 4.0, 1, True),
                ("MTH102", "高等数学（二）", 4.0, 2, True),
                ("MTH103", "线性代数", 3.0, 1, True),
                ("MTH104", "概率论与数理统计", 3.0, 2, True),
                ("PHY101", "大学物理", 3.0, 1, True),
                ("ANA001", "人体解剖学", 3.5, 1, True),
                ("PHY102", "生理学", 3.5, 2, True),
                ("DSD101", "Python程序设计", 3.5, 1, True),
                ("CSE101", "数据结构", 3.5, 3, True),
                ("IME001", "医学人工智能导论", 2.0, 1, True),
                ("CSE105", "程序设计基础", 3.0, 1, True),
                ("CSE107", "数据库原理", 3.5, 3, True),
                ("MTH105", "离散数学", 3.5, 2, True),
                ("ELE001", "电路基础", 3.0, 2, True),
            ],
            "major_core": [
                ("IME101", "机器学习", 3.5, 4, True),
                ("IME102", "深度学习", 3.5, 4, True),
                ("IME103", "医学图像处理", 3.5, 5, True),
                ("IME104", "医学信号处理", 3.5, 5, True),
                ("IME105", "医学影像诊断基础", 3.0, 5, True),
                ("IME106", "智能诊断系统", 3.5, 5, True),
                ("IME107", "医学自然语言处理", 3.0, 6, True),
                ("IME108", "医学知识图谱", 3.0, 6, True),
                ("IME109", "智能康复", 3.0, 6, True),
                ("IME110", "医疗大数据分析", 3.5, 6, True),
                ("IME111", "医学信息系统", 3.0, 4, True),
                ("IME112", "生物信息学", 3.0, 5, True),
                ("IME113", "智能医学实验", 3.5, 6, True),
                ("IME114", "医疗器械智能监管", 2.5, 6, True),
                ("IME115", "智能穿戴设备", 1.5, 7, True),
                ("IME116", "临床决策支持系统", 1.5, 7, True),
            ],
            "major_optional": [
                ("IME201", "医学增强现实", 2.0, 6, False),
                ("IME202", "数字孪生医疗", 2.0, 6, False),
                ("IME203", "智能手术导航", 2.0, 7, False),
                ("IME204", "医学机器人", 2.0, 7, False),
                ("IME205", "健康物联网", 2.0, 6, False),
                ("IME206", "医学3D打印", 2.0, 7, False),
                ("IME207", "智能医院管理", 2.0, 7, False),
                ("IME208", "医学伦理与AI", 2.0, 6, False),
            ],
            "practice": [
                ("PRC001", "军事技能训练", 2.0, 1, True),
                ("PRC002", "人工智能课程设计", 2.0, 4, True),
                ("PRC003", "医学信息综合实训", 3.0, 6, True),
                ("PRC004", "专业实习", 6.0, 7, True),
                ("PRC005", "社会实践", 3.0, 3, True),
            ],
            "thesis": [
                ("THS001", "毕业论文（设计）", 4.0, 8, True),
            ],
        },
    },
    {
        "major_id": "120102", "major_name": "信息管理与信息系统", "college": "信息工程学院",
        "degree_type": "管理学学士", "version": "2025", "total_credits": 160.0,
        "edu_length": 4,
        "modules": {
            "general_required": (32.0, 10),
            "general_optional": (8.0, 3),
            "major_basic": (44.0, 10),
            "major_core": (40.0, 12),
            "major_optional": (18.0, 5),
            "practice": (14.0, 4),
            "thesis": (4.0, 1),
        },
        "courses": {
            "general_required": [
                ("POL001", "思想道德与法治", 3.0, 1, True),
                ("POL002", "中国近现代史纲要", 2.5, 1, True),
                ("POL003", "马克思主义基本原理", 2.5, 2, True),
                ("POL004", "毛泽东思想和中国特色社会主义理论体系概论", 3.0, 3, True),
                ("POL005", "习近平新时代中国特色社会主义思想概论", 3.0, 3, True),
                ("POL006", "形势与政策", 2.0, 1, True),
                ("PE001", "体育（一）", 1.5, 1, True),
                ("PE002", "体育（二）", 1.5, 2, True),
                ("PE003", "体育（三）", 1.5, 3, True),
                ("PE004", "体育（四）", 1.5, 4, True),
                ("PSY001", "大学生心理健康", 2.0, 1, True),
                ("MIL001", "军事理论", 2.0, 1, True),
                ("ENG301", "大学英语（一）", 2.5, 1, True),
                ("ENG302", "大学英语（二）", 2.5, 2, True),
                ("INN001", "创新创业基础", 2.0, 2, True),
                ("LAB001", "劳动教育", 1.0, 4, True),
            ],
            "general_optional": [
                ("ART001", "艺术鉴赏", 2.0, 2, False),
                ("CUL001", "中国传统文化", 2.0, 3, False),
                ("SCI001", "自然科学概论", 2.0, 4, False),
                ("CAR001", "职业规划与就业指导", 2.0, 5, False),
            ],
            "major_basic": [
                ("MGT001", "管理学原理", 3.0, 1, True),
                ("ECO001", "经济学原理", 3.0, 2, True),
                ("MTH101", "高等数学（一）", 4.0, 1, True),
                ("MTH102", "高等数学（二）", 4.0, 2, True),
                ("MTH103", "线性代数", 3.0, 1, True),
                ("MTH104", "概率论与数理统计", 3.0, 2, True),
                ("ACC001", "会计学基础", 3.0, 2, True),
                ("STA001", "统计学", 3.0, 3, True),
                ("CSE105", "程序设计基础", 3.5, 1, True),
                ("CSE101", "数据结构", 3.5, 3, True),
                ("CSE107", "数据库原理", 3.5, 3, True),
                ("CSE104", "计算机网络", 3.0, 4, True),
                ("MTH106", "运筹学", 2.5, 4, True),
                ("IS001", "信息系统导论", 2.0, 1, True),
            ],
            "major_core": [
                ("IS101", "管理信息系统", 3.5, 3, True),
                ("IS102", "信息系统分析与设计", 3.0, 4, True),
                ("IS103", "信息系统项目管理", 3.0, 5, True),
                ("IS104", "数据仓库与数据挖掘", 3.0, 5, True),
                ("IS105", "信息资源管理", 2.5, 4, True),
                ("IS106", "电子商务", 2.5, 5, True),
                ("IS107", "商务智能", 2.5, 5, True),
                ("IS108", "企业资源规划", 3.0, 6, True),
                ("IS109", "决策支持系统", 3.5, 6, True),
                ("IS110", "IT服务管理", 2.5, 6, True),
                ("IS111", "信息安全与保密", 2.5, 4, True),
                ("IS112", "数据分析与可视化", 3.0, 5, True),
                ("IS113", "大数据技术基础", 3.0, 6, True),
                ("IS114", "信息化战略规划", 2.5, 6, True),
            ],
            "major_optional": [
                ("IS201", "客户关系管理", 2.0, 5, False),
                ("IS202", "供应链管理", 2.0, 5, False),
                ("IS203", "移动商务", 2.0, 5, False),
                ("IS204", "电子政务", 2.0, 6, False),
                ("IS205", "社交媒体分析", 2.0, 6, False),
                ("IS206", "数字营销", 2.0, 6, False),
                ("IS207", "业务流程管理", 2.0, 6, False),
                ("IS208", "数据治理", 2.0, 6, False),
                ("IS209", "知识管理", 2.0, 6, False),
            ],
            "practice": [
                ("PRC001", "军事技能训练", 2.0, 1, True),
                ("PRC002", "课程设计", 2.0, 4, True),
                ("PRC003", "信息系统综合实训", 3.0, 5, True),
                ("PRC004", "专业实习", 4.0, 6, True),
                ("PRC005", "社会实践", 2.0, 3, True),
                ("PRC006", "毕业实习", 1.0, 7, True),
            ],
            "thesis": [
                ("THS001", "毕业论文（设计）", 4.0, 8, True),
            ],
        },
    },
]


def _build_major(major: dict) -> dict:
    """专业定义 → major.json 文档（Commit 23 修正字段）。"""
    return {
        "schema_version": "1.0",
        "name": major["major_name"],
        "major_code": major["major_id"],
        "college": major["college"],
        "degree": major["degree_type"],
        "duration": major["edu_length"],
        "version": major["version"],
        "academic_year": major["version"],
        "total_credits": major["total_credits"],
        "source_type": "imported",
        "source_note": _SOURCE_NOTE,
        "provenance": {
            "school": _SCHOOL,
            "data_class": "imported",
            "generated_by": "scripts/generate_academic_dataset.py",
        },
    }


def _build_courses(major: dict) -> dict:
    """专业定义 → courses.json 文档（Commit 23 修正字段）。"""
    courses = []
    for module_key in _MODULE_KEYS:
        for course_id, name, credits, semester, _required in major["courses"].get(
            module_key, []
        ):
            courses.append(
                {
                    "id": course_id,
                    "name": name,
                    "credits": credits,
                    "semester": semester,
                    "type": _TYPE_BY_KEY[module_key],
                    "module": module_key,
                }
            )
    return {
        "schema_version": "1.0",
        "major_code": major["major_id"],
        "major_name": major["major_name"],
        "version": major["version"],
        "source_type": "imported",
        "courses": courses,
    }


def _build_graduation(major: dict) -> dict:
    """专业定义 → graduation.json 文档（模块 + 规则 + requirements）。"""
    modules = []
    for module_key in _MODULE_KEYS:
        required_credits, min_course_count = major["modules"][module_key]
        rules = [
            {"type": "minimum_course_count", "value": min_course_count},
            *major.get("extra_rules", {}).get(module_key, []),
        ]
        modules.append(
            {
                "module": module_key,
                "name": _MODULE_NAMES[module_key],
                "type": _MODULE_TYPE_BY_KEY[module_key],
                "required_credits": required_credits,
                "rules": rules,
            }
        )
    sums = {k: major["modules"][k][0] for k in _MODULE_KEYS}
    requirements = {
        "required": {
            "credits": sums["general_required"] + sums["major_basic"] + sums["major_core"]
        },
        "elective": {"credits": sums["general_optional"] + sums["major_optional"]},
        "practice": {"credits": sums["practice"] + sums["thesis"]},
        "thesis": {"credits": sums["thesis"]},
    }
    return {
        "schema_version": "1.0",
        "major_code": major["major_id"],
        "major_name": major["major_name"],
        "version": major["version"],
        "total_credits": major["total_credits"],
        "source_type": "imported",
        "modules": modules,
        "requirements": requirements,
    }


def _assert_invariants(major: dict) -> None:
    """生成前不变量断言（违反 → 直接失败，防止产出坏数据）。"""
    module_sum = sum(major["modules"][k][0] for k in _MODULE_KEYS)
    assert abs(module_sum - major["total_credits"]) < 1e-6, (
        f"{major['major_id']} 模块学分和 {module_sum} != total_credits "
        f"{major['total_credits']}"
    )
    all_ids: list[str] = []
    all_names: list[str] = []
    for module_key in _MODULE_KEYS:
        items = major["courses"].get(module_key, [])
        credit_sum = sum(c[2] for c in items)
        required_credits = major["modules"][module_key][0]
        assert credit_sum + 1e-6 >= required_credits, (
            f"{major['major_id']}/{module_key} 课程学分和 {credit_sum} < "
            f"required_credits {required_credits}"
        )
        min_courses = major["modules"][module_key][1]
        assert len(items) >= min_courses, (
            f"{major['major_id']}/{module_key} 课程数 {len(items)} < "
            f"minimum_course_count {min_courses}"
        )
        for cid, name, _, _, _ in items:
            assert cid not in all_ids, f"重复 course_id: {cid}"
            assert name not in all_names, f"重复课程名: {name}"
            all_ids.append(cid)
            all_names.append(name)
        # must_complete_course 规则必须引用真实课程
        for rule in major.get("extra_rules", {}).get(module_key, []):
            assert rule["type"] == "must_complete_course"
            assert rule["value"] in all_ids, (
                f"must_complete_course 引用不存在的课程: {rule['value']}"
            )


def main() -> int:
    output_root = Path(__file__).resolve().parents[1] / "academic_copilot" / "data" / "knowledge"
    written = 0
    for major in _MAJORS:
        _assert_invariants(major)
        out_dir = output_root / f"{major['major_id']}_{major['major_name']}" / major["version"]
        out_dir.mkdir(parents=True, exist_ok=True)
        documents = {
            "major.json": _build_major(major),
            "courses.json": _build_courses(major),
            "graduation.json": _build_graduation(major),
        }
        for filename, doc in documents.items():
            path = out_dir / filename
            text = json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
            path.write_text(text, encoding="utf-8")
            written += 1
        print(
            f"✅ {major['major_id']} {major['major_name']} "
            f"(total={major['total_credits']}, 学分分解通过)"
        )
    print(f"共生成 {written} 个文件 → {output_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

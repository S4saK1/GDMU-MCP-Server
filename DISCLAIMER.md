# 免责声明 / Disclaimer

> 本声明以中文为准，英文翻译仅供参考。
> The Chinese version shall prevail; the English translation is for reference only.

## 一、工具性质

本工具（GDMU-MCP-Server / ADE — Academic Decision Engine）是一个 **学业数据分析与研究工具**，旨在辅助学生个人：

- 解析培养方案，生成课程匹配结果
- 分析个人成绩单，评估学业进展
- 模拟毕业判定与补修规划

**本工具不绕过任何学校的技术安全措施，不提供任何未经授权的系统访问能力。**

## 二、使用限制

使用者须严格遵守以下限制：

1. **本人账号原则**：仅限使用本人的教务系统账号登录与查询。**严禁**使用他人账号登录，严禁批量采集、导出或分析他人数据。
2. **合规使用原则**：使用者必须遵守所在高校的学生手册、教务处规定以及选课/考试等相关管理制度。**严禁**利用本工具实施任何破坏选课公平性、干扰系统正常运行的行为。
3. **研究用途原则**：本工具仅供个人学习、学术研究与技术探索使用。**严禁**用于商业目的或任何违反中华人民共和国法律法规的活动。
4. **数据保护原则**：使用者对其通过本工具获取的个人数据负有保密义务，不得擅自公开、传播或用于本声明授权范围之外的用途。

## 三、不构成正式建议

本工具输出的所有分析结果（包括但不限于毕业风险判定、学分统计、课程匹配建议、补修计划）均为**基于规则的自动计算**，仅供参考，**不构成学校教务处、学院或任何教育主管部门的正式结论**。涉及毕业资格、学位授予等关键事项，请以学校官方文件为准。

## 四、功能边界

本仓库核心为学业分析引擎与个人数据只读查询示例。仓库引用的扩展工具包（如 `gdmu-agent`）仅用于数据获取与分析，**不得**被修改、扩展或用于自动化选课提交、预约抢课等干扰教务系统正常运行的操作。使用者如通过任何渠道对上述功能进行二次开发或使用，相关责任由使用者自行承担。

## 五、知识产权与第三方系统

本工具通过公开的浏览器自动化技术（Playwright）与 HTTP 协议与第三方信息系统（广东医科大学教务系统，基于正方 V-9.0）进行交互，交互方式基于使用者本人持有的合法账号和会话凭证。本仓库**不包含也未分发**：

- 任何教务系统的源代码、数据库或内部文档
- 任何他人的登录凭据、Cookie 或隐私数据
- 任何用于绕过系统安全机制的破解工具

## 六、责任限制

在适用法律允许的最大范围内，**本工具的开发者与贡献者不承担**因使用或无法使用本工具而产生的任何直接、间接、附带、特殊或后果性损害的责任，包括但不限于：

- 因违反学校规定导致的纪律处分
- 因数据误用导致的个人信息泄露
- 因自动化操作导致的教务系统账号受限
- 因分析结果偏差导致的学业决策失误

**使用本工具即表示你已阅读、理解并同意自行承担全部使用风险。**

---

## Disclaimer (English)

### 1. Nature of the Tool

This tool (GDMU-MCP-Server / ADE — Academic Decision Engine) is an **academic data analysis and research tool** designed to assist individual students in:

- Parsing degree plans and generating course matching results
- Analyzing personal transcripts and assessing academic progress
- Simulating graduation eligibility and remediation planning

This tool does **not** circumvent any institutional technical safeguards, nor does it provide any unauthorized access capability.

### 2. Usage Restrictions

Users must comply with the following:

1. **Own Account Only**: Use only your own academic system credentials. Prohibited: using another person's account, bulk data collection, or analysis of others' data.
2. **Lawful Use**: Users must comply with their institution's student handbook, academic regulations, and applicable laws. Prohibited: any activity that disrupts system operation or undermines course selection fairness.
3. **Research Purposes Only**: For personal study, academic research, and technical exploration. Prohibited: commercial use or any activity violating PRC laws.
4. **Data Protection**: Users are responsible for keeping their personal data confidential.

### 3. No Official Advice

All analysis outputs (including graduation risk assessment, credit statistics, course matching, and remediation plans) are **automated rule-based computations for reference only**. They do **not** constitute official conclusions from any educational authority. Consult official institutional documents for critical decisions.

### 4. Functional Boundary

The core of this repository is an academic analysis engine and read-only personal-data query examples. Any extension packages referenced by the repository (e.g., `gdmu-agent`) are intended solely for data retrieval and analysis. They **must not** be modified, extended, or used for automated course-selection submission, scheduled course-grabbing, or any other activity that disrupts academic system operation. Users who develop or use such functionality through any channel assume full responsibility for their actions.

### 5. Intellectual Property & Third-Party Systems

This tool interacts with third-party information systems via publicly documented browser automation (Playwright) and HTTP protocols, using the user's own authorized credentials and session tokens. This repository does **not** contain or distribute:

- Any source code, databases, or internal documentation of academic systems
- Any login credentials, cookies, or private data of others
- Any tools designed to bypass system security measures

### 6. Limitation of Liability

To the maximum extent permitted by applicable law, **the developers and contributors assume no liability** for any direct, indirect, incidental, special, or consequential damages arising from the use of or inability to use this tool, including but not limited to:

- Disciplinary action for violating institutional policies
- Personal data breaches due to misuse
- Account restrictions due to automated operations
- Academic decision errors due to inaccurate analysis results

**By using this tool, you acknowledge that you have read, understood, and agree to assume all risks associated with its use.**

---

## 联系方式 / Contact

如对本声明有任何疑问，请通过 GitHub Issues 联系仓库维护者。
For questions regarding this disclaimer, please contact the maintainer via GitHub Issues.

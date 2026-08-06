# ADR-0006: Compiler MVP 设计决策

- **Status**: Accepted
- **Date**: 2026-08-04
- **Deciders**: ACF 架构组
- **Supersedes**: None

---

## Context

ADE 的入口是 Curriculum Compiler——将学校发布的 PDF/Word 培养方案转换为标准化 JSON。Compiler MVP 需要做出一系列工程决策：支持哪些 PDF 格式、AST Schema 如何设计、IR 是否固定、第一个目标文档选哪个。

## Decision

### 决策 1：第一个目标文档

**选择：广东医科大学 2023 版 护理学专业 培养方案 PDF**

理由：
- Compiler 的第一个目标应该是验证 Parser→AST→IR→JSON 流水线，不是验证复杂的毕业规则
- 护理学 4 年制，课程数约 40-50 门，模块结构清晰——适合做 Compiler 的 Hello World
- 临床医学 5 年制、260 学分、80 门课、含实习/创新/论文等复杂模块——适合做 Regression Test（v0.2），不适合做 MVP 第一个目标
- 先走通简单的，再挑战复杂的——Parser Debug 效率高很多

目标阶梯：
```
MVP (v0.1):     护理学 2023 版     ← Compiler Hello World
Regression:     临床医学 2023 版    ← 复杂场景验证
Stress:         口腔医学 2023 版    ← 边界案例
```

### 决策 2：PDF 格式假设

Compiler MVP **不直接处理扫描版 PDF**。只支持：

| PDF 类型 | 支持程度 | 处理方式 |
|----------|----------|----------|
| 可复制文本的 PDF | ✅ 完整支持 | pdfplumber 直接提取 |
| 纯表格型 PDF | ✅ 完整支持 | pdfplumber 表格模式 |
| 扫描版 PDF（纯图片） | ⚠️ 降级 | 提示"请提供可编辑版本" |
| Word .docx | ✅ 完整支持 | python-docx 直接解析 |

理由：
- 广东医科大官网发布的培养方案是可复制文本的 PDF
- OCR 管线（Tesseract/PaddleOCR）留到 v0.2
- MVP 先解决"能跑的"，再解决"所有格式都能跑的"

### 决策 3：AST Schema（含 Source Location）

AST 节点采用 JSON 表示，每个节点携带 `node_type`、`parser_confidence` 和 **`source_location`**（PDF 原文位置）：

```json
{
  "node_type": "module_section",
  "module_name": "专业核心课程",
  "module_type": "required",
  "parser_confidence": 0.95,
  "source_location": {
    "page": 8,
    "line_start": 32,
    "line_end": 35,
    "bbox": [72, 340, 540, 420]
  },
  "children": [
    {
      "node_type": "course_entry",
      "course_name": "内科学",
      "course_code": null,
      "code_status": "missing",
      "credits": 12.0,
      "exam_type": "考试",
      "recommended_semester": 5,
      "parser_confidence": 0.98,
      "source_location": {
        "page": 8,
        "line_start": 40,
        "line_end": 40,
        "bbox": [72, 460, 540, 478]
      },
      "raw_text": "CLI2001  内科学  12  考试  第5学期"
    }
  ]
}
```

**为什么需要 Source Location**：
- Debug Parser 时直接跳到 PDF 对应位置验证
- 人工复核界面可以高亮原文区域
- Explain Engine 可以生成"此课程来自培养方案 PDF 第 8 页"

**节点类型枚举**：

| node_type | 说明 | 携带字段 |
|-----------|------|----------|
| `document` | 根节点 | `school_name`, `college_name`, `major_name`, `grade` |
| `meta_section` | 元信息区（总学分、学制等） | `total_credits`, `edu_length`, `degree` |
| `module_group` | 模块组（如"通识教育课程"） | `group_name` |
| `module_section` | 模块（如"公共必修"） | `module_name`, `module_type`, `min_credits` |
| `course_entry` | 课程条目 | `course_name`, `course_code`, `credits`, `exam_type`, `semester` |
| `special_requirement` | 特殊要求（四级/体测/论文） | `req_name`, `req_detail` |
| `unknown` | 未能识别的段落 | `raw_text` |

### 决策 4：IR 格式

IR（Intermediate Representation）是 AST 到 JSON 之间的标准化中间层。**IR 格式固定，不随 PDF 排版变化。**

```json
{
  "ir_version": "1.0.0",
  "school": {"name": "广东医科大学", "code": "gdmru"},
  "college": {"name": "第一临床医学院"},
  "major": {"name": "临床医学", "code": null},
  "grade": "2023",
  "total_credits": 260.0,
  "edu_level": "本科",
  "edu_length": 5,
  "module_groups": [
    {
      "group_name": "通识教育课程",
      "modules": [
        {
          "name": "公共必修",
          "type": "required",
          "min_credits": 45.0,
          "courses": [
            {
              "code": null,
              "name": "高等数学A",
              "credits": 4.0,
              "type": "required",
              "exam_type": "考试",
              "semester": 1,
              "raw_name": "高等数学A",
              "ast_confidence": 0.97
            }
          ]
        }
      ]
    }
  ],
  "special_requirements": [],
  "warnings": [
    "课程代码未提取（PDF 中无代码列）",
    "总学分声明 260，模块累计 258（差异 0.8%）"
  ],
  "meta": {
    "source_file": "临床医学2023版培养方案.pdf",
    "compiled_at": "2026-08-04T...",
    "pipeline_version": "0.1.0",
    "parser_confidence": 0.92
  }
}
```

**IR 的关键约定**：
- `code: null` 是合法的——表示 PDF 中没有课程代码。必须配合 `code_status` 字段标注缺失原因
- `code_status` 枚举：`missing`（PDF 无代码）| `generated`（自动生成）| `confirmed`（人工确认）| `mapped`（从别名库反查）| `deprecated`（旧代码已废弃）
- `warnings` 必须原样保留——供后续人工复核界面展示
- `ast_confidence` 标注每个课程的解析可信度——低于 0.70 的标记为"需人工确认"
- IR 不包含 `aliases`——Normalizer 负责补充
- IR 不包含 `plan_id`——Compiler 负责生成
- **IR 一经生成，不允许后续任何阶段修改。** Matcher、Audit、Snapshot 只能 Read IR，不能 Write。保证"一行数据，一个真相"。

### 决策 5：课程代码缺省策略

当 PDF 中无课程代码时，Compiler MVP 不自动生成，而是**标记 `code_status: "missing"` + `course_code: null`**，留到人工复核界面处理。

`code_status` 状态机：

```
missing ──(人工补充)──→ confirmed
missing ──(别名库反查)──→ mapped
confirmed ──(方案升级,代码变更)──→ deprecated
```

理由：
- 只用 `null` 无法区分"还没填"和"确定没有"——`code_status` 提供语义
- 自动生成代码（如 `AUTO0001`）在 Matcher 中无意义——需人工确认
- 状态机让代码的生命周期可追踪

### 决策 6：Validator 阈值配置化

Validator 阻断阈值通过 `validator.yaml` 配置文件管理，不硬编码：

```yaml
# validator.yaml
credit_gap:
  block: 5    # 偏差 > 5% 阻断
  warn: 2     # 偏差 > 2% 警告

code_missing_rate:
  block: 50   # 缺失率 > 50% 阻断
  warn: 20    # 缺失率 > 20% 警告

module_count_min: 2  # 最少模块数

ast_confidence:
  review: 0.70  # 低于此值的节点标记为"需人工确认"
```

理由：
- 不同学校对学分偏差的容忍度不同（有的 ±3%，有的 ±5%）
- 配置文件可直接纳入 Git 版本管理（`validator_gdmru.yaml` vs `validator_other_school.yaml`）
- 改配置不需要改代码——降低学校特例的维护成本

## Consequences

**正面**：
- AST node_type + parser_confidence + source_location 使解析过程可审计、可定位
- IR 格式固定 + 不可变——下游模块不会"不小心修改"上游数据
- code_status 状态机让课程代码缺省不再是简单的 null——生命周期可追踪
- Validator 阈值配置化——不同学校的容忍度差异不需要改代码
- 先做护理学——集中兵力，4 年制 40-50 门课，Parser Debug 效率远高于临床医学

**负面**：
- 不支持扫描版 PDF——如果学校只发布扫描版，需要先 OCR
- source_location 依赖 pdfplumber 的坐标提取——跨 PDF 引擎可能有精度差异
- 护理学的方案结构可能与临床医学有差异——Regression 阶段可能需要调整 Parser 规则

## Alternatives Considered

| 方案 | 拒绝原因 |
|------|----------|
| 直接 AST → JSON，跳过 IR | AST 携带 PDF 排版细节（如字号、缩进），与最终 JSON Standard 耦合过紧。IR 作为解耦层，让 Compiler = AST→IR + IR→JSON 两个独立步骤 |
| 课程代码自动生成（如 `AUTO_0001`） | 自动生成的代码在 Matcher 中无意义——与教务系统代码不对应。人工确认是唯一可靠的来源 |
| 同时支持扫描版 PDF | 增加 PaddleOCR/Tesseract 依赖和大量边缘情况处理，MVP 应聚焦核心流程 |

## References

- [ADE 架构设计 v3.0 §2: Curriculum Compiler](../../../../docs/training-program-kb-architecture.md)
- [广东医科大学 2023 版临床医学培养方案](https://jw.gdmu.edu.cn)（待下载）

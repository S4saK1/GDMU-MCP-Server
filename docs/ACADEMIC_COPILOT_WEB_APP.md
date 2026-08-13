# ACADEMIC_COPILOT_WEB_APP — Academic Copilot Web Application Layer

> Commit 30（Academic Copilot Web Application）：在 Commit 29 Web UI
> 之上，把「单页 Dashboard Demo」升级为真正的 Web Application 信息架构。
>
> **同一套 2Advanced-inspired 视觉语言**：不重新设计 Commit 29，只在
> 该视觉体系内扩展页面结构。
>
> 产品定位不变：**Structured Academic Knowledge System**，**不是** AI
> Agent / LLM Chatbot / 自动化学业决策系统。所有页面都是只读
> Academic Knowledge Views。
>
> **明确声明：Web UI 是 presentation layer，不是 intelligence layer。**
> 全部数据来自后端只读 View Model 回声；前端不包含任何业务逻辑 / 计算 /
> 判定，不写任何数据。

---

## 1. Web Application Architecture

```
                 Web UI（frontend/，Vite + 原生 JS，无框架）
                   │  fetch（同源，仅 /api/*）
                   ▼
             Dashboard API（academic_copilot/webui/server.py，stdlib）
                   │  view.py：只读组合 → 公开 View Model
                   ▼
        Kernel（kernel.py：get_academic_dashboard / get_academic_context /
                AcademicViewService / DatasetLoader——全部只读查询）
                   │
        ┌──────────┼──────────┐
        ▼          ▼          ▼
     Context    Plan    Explanation（Commit 25/26/27）
                   │
        Knowledge Dataset → Registry → Release → Gate → Compile
```

- App Shell：Header / Navigation / Page Container / Status Bar / Footer；
- Hash Router（`#/dashboard | #/profile | #/courses | #/graduation | #/system`）；
- 每页独立 Loading / Empty / Error / Retry；
- 演示模式：只加载仓库 fixture 学生（`student_hash` 确定性哈希）。

## 2. Page Structure

| 路由 | 页面 | 内容 | 数据源 |
|---|---|---|---|
| `#/dashboard` | 概览 | 学业状态（GPA/风险/学分）→ 专业信息 → 培养方案 → 学业规划 → 核心课程状态 → 风险说明 | `/api/dashboard` |
| `#/profile` | 专业 | 专业名称/代码/学院/学位/学制/版本/总学分/课程数 + 培养模块表（模块/类型/学分/课程数） | `/api/profile` |
| `#/courses` | 课程 | 搜索（名称/ID）+ 模块/类型/学期过滤 + 课程列表（桌面表格 / 移动卡片）+ 课程详情面板 | `/api/courses`、`/api/course` |
| `#/graduation` | 毕业 | 毕业要求总览（总学分/已完成/剩余）+ 培养要求（模块/必修/选修/实践/论文，可展开） | `/api/graduation` |
| `#/system` | 系统 | 系统架构链 + 数据版本/来源/运行模式 + AI Agent/LLM/RAG/Vector DB 状态 + 已接入专业 | `/api/system` |

## 3. API Contract（Commit 30）

与 Commit 29 同风格：query-param + `{ok, data}` / `{ok:false, error:{code, detail}}`。

| 端点 | 用途 |
|---|---|
| `GET /api/dashboard?student=` | 学业总览（Commit 29，19 字段） |
| `GET /api/profile?student=&version=` | 专业信息 + 培养模块（知识数据集回声） |
| `GET /api/courses?student=&version=` | 完整课程列表（109 门，按 id 排序；**前端只做展示过滤**） |
| `GET /api/course?student=&id=` | 单门课程（不存在 → COURSE_NOT_FOUND 404） |
| `GET /api/graduation?student=&version=` | 毕业要求 + 学生学分回声（只组合不重算） |
| `GET /api/system` | 只读系统元数据（**不含** registry/release/audit 内容） |

错误契约：400 MISSING_STUDENT / INVALID_REQUEST；404 STUDENT_NOT_FOUND /
MAJOR_NOT_FOUND / COURSE_NOT_FOUND；405；500（不泄露内部细节）。

## 4. Chinese Localization

所有用户可见文字默认中文；英文仅作小型 HUD secondary label。

| 域 | 后端值 | 展示 |
|---|---|---|
| 风险 | LOW / MEDIUM / HIGH | 低风险 / 中风险 / 高风险 |
| GPA | excellent/good/normal/risk/unknown | 优秀 / 良好 / 正常 / 风险 / 未知 |
| 课程类型 | required/elective/track/practice/thesis/certificate | 必修 / 选修 / 方向选修 / 实践 / 毕业论文 / 证书 |
| 模块类型 | MANDATORY/OPTIONAL/TRACK/PRACTICE/CERTIFICATE | 必修 / 选修 / 方向选修 / 实践 / 证书 |
| 毕业要求 | required/elective/practice/thesis | 必修要求 / 选修要求 / 实践要求 / 毕业论文要求 |

映射集中在 `src/l10n.js`（presentation mapping，**不修改 backend canonical value**，
有测试锁定）。

## 5. 2Advanced-inspired Design System

延续 Commit 29（`styles/tokens.css` 等）：

- deep navy 背景 + cyan glow + 细边框 + HUD 四角括号 + monospace 技术标签
  + 锐利矩形面板 + 轻微网格/扫描线；**不引入** SaaS / Material / Apple /
  Tailwind / Bootstrap 风格；
- 中文正文：PingFang SC / Microsoft YaHei / Segoe UI（可读性优先）；
- 技术标签：monospace（GPA / RISK / COURSE ID / VERSION / HASH）；
- 新页面组件（`styles/pages.css`）：页头 `//` 前缀 + HUD label、数据表
  （课程/模块）、课程工具栏、详情面板、毕业要求分区、系统架构链。

## 6. Interaction

- 导航：点击 → hash 切换 → active 状态同步（`router.js`）；
- 课程搜索：输入即过滤（作用于名称/ID 已有字段）；模块/类型/学期下拉过滤；
- 课程详情：点击行 → 详情面板；`关闭 ×` / Escape 关闭；
- 毕业要求：模块/必修/选修/实践/论文分区展开/收起（aria-expanded）；
- 键盘：Tab / Enter / Space / Escape 全支持；课程行是按钮语义。

## 7. Accessibility

- 语义化 landmarks（header / nav aria-label="主导航" / main / footer）+ skip link；
- `aria-expanded` / `aria-controls`（可展开面板）、`role=progressbar` +
  aria-valuenow、风险 `role=img + aria-label` + 文字标签、`role=status
  aria-live=polite` 状态行、课程列表 `aria-label` 行按钮；
- `:focus-visible` 高对比焦点环；正文对比度 ≥ 4.5:1；
- `prefers-reduced-motion: reduce` → 动效关闭（JS + CSS 双保险）。

## 8. Responsive

- Desktop ≥1024：三状态格 + 三面板行 + 双栏；
- Tablet 768–1023：状态格 2+1，导航换行横滚；
- Mobile <768：单列、导航横滚、次要 HUD 芯片隐藏、**课程表 → 卡片列表**
  （禁止整页横向滚动，有 E2E 断言）。

## 9. Security

- 前端源码禁止出现 API_KEY / PASSWORD / COOKIE / STUDENT_ID / ID_CARD /
  PHONE（静态扫描测试锁定）；
- API 客户端只允许白名单 `/api/*` 端点；**无法**触达 sqlite / registry /
  release / audit / gate（404 + 静态扫描 + 端点测试三重锁定）；
- 服务器默认绑定 127.0.0.1；路径穿越防护 + 扩展名白名单 + CSP / nosniff；
- 服务器与测试注入临时仓库——对真实 `data/*.sqlite` **零写入**
  （哈希前后不变测试锁定）；
- `/api/system` 只暴露数据集元数据，不暴露任何治理内容。

## 10. Testing

| 套件 | 数量 | 覆盖 |
|---|---|---|
| pytest（webui） | 77 | View Model 契约 / 错误契约 / 端点 / 安全 / 零写入 |
| vitest | 122 | Router 12 / Dashboard 13 / Profile 11 / Courses 17 / Graduation 12 / Localization 11 / Security 6 / A11y 6 / API 13 / Interaction 3 / States 6 / Risk 6 |
| Playwright E2E | 5 页 | 渲染 / 导航 / 中文 / 搜索 / 过滤 / 详情 / 展开收起 / 移动端 |

## 11. Read-only Guarantees

- 无 Agent / LLM / RAG / Vector Database；
- 无自动选课 / 抢课 / 改成绩 / 改学生数据 / 自动毕业审核 / 自动发布；
- 不修改 Registry / Release / Audit lifecycle；
- 前端零计算：GPA / 风险 / 学分 / 规划 / 解释 / 毕业要求全部回声 View Model；
- 课程/模块数据全部来自真实 Knowledge Dataset（不编造、不自动生成）。

## 12. Future Extension Points

- 新页面：在 `src/pages/` 增加模块 + `ROUTES` 注册 + 后端薄端点；
- 课程详情直链：`/api/course?id=` 已就绪；
- 更细粒度毕业数据：后端 `graduation.json` 扩展后，前端展示层直接回声；
- 视觉语言扩展：继续在 `styles/pages.css` 内追加组件，保持 tokens 统一。

## 13. Run

```bash
# 后端 API + 静态资源（默认 127.0.0.1:8787）
python -m academic_copilot.webui.server

# 前端开发 / 测试
cd frontend && npm run dev
cd frontend && npm run lint && npm run build && npm test
```

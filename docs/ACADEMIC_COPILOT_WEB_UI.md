# ACADEMIC_COPILOT_WEB_UI — Academic Copilot V3 Interface

> Commit 29（Academic Copilot V3 Interface）：在 Commit 28 Academic Dashboard
> View Layer 之上构建 **Academic Copilot 第一版 Web UI**——可展示、可交互的
> Command Center 界面。
>
> 视觉方向：**2Advanced V3 / early-2000s experimental digital interface
> inspired**（强烈的空间感 / 深色背景 / chrome-glass 质感 / cyan-blue-white
> 高光 / 科技 HUD / 动态导航 / 非传统 Dashboard 布局）。
>
> **重要声明：本界面只借鉴 visual language / interaction language /
> composition / motion principles / early-2000s digital aesthetic，
> 不是 2Advanced 的复制品。** 本仓库不包含任何 2Advanced logo、图片、
> Flash 素材、HTML 或动画文件，也不声称与 2Advanced 有任何关联。
> 最终品牌完全属于 **Academic Copilot**（原创 SVG 菱形轨道标识）。

---

## 1. UI Architecture

```
                 Web UI（frontend/，Vite + 原生 JS，无 UI 框架）
                   │  fetch（同源，仅 /api/*）
                   ▼
             Dashboard API（academic_copilot/webui/server.py，stdlib http.server）
                   │  view.py：只读组合 → 公开 Dashboard View Model
                   ▼
        Academic Dashboard（Commit 28，kernel.get_academic_dashboard）
                   │
        ┌──────────┼──────────┐
        ▼          ▼          ▼
     Context     Plan    Explanation（Commit 25/26/27）
```

- **Web UI 只消费公开 View Model，不得成为新的业务逻辑层**；
- 前端零计算：GPA / 风险 / 学分 / 毕业进度 / 规划 / 解释全部来自 API；
- 身份信息（major_code / college / degree / course_count / total_credit）
  与 GPA 分类（gpa_level）、毕业进度（completion_rate）由 API 层从
  知识数据集 / Context 回声（只组合不重算）；
- 零写入：不触碰 registry / release / audit / gate / state / sqlite；
- 无 Agent / 无 LLM / 无 RAG / 无向量数据库 / 无自动决策 / 无自动选课。

## 2. Stack（Step 1 决策）

仓库无既有前端技术栈（无 package.json / React / Vite / Tailwind），
选择**最轻量**组合：

| 层 | 技术 | 理由 |
|---|---|---|
| 构建 | Vite 6（构建工具，非 UI 框架） | 原生 ES Modules，产物 11 kB JS / 18 kB CSS |
| 语言 | 原生 JS（ES2022） | 无框架，符合「禁止无理由引入大型 UI Framework」 |
| 样式 | CSS Custom Properties + 原生 CSS | 设计系统全部为 CSS 变量 |
| 测试 | Vitest + happy-dom | 与 Vite 同生态，0 配置 |
| Lint | ESLint 9（flat config） | eslint:recommended |
| API 服务器 | Python stdlib `http.server` | 零新增 pip 依赖，与既有 pyproject 隔离 |

## 3. Design System（Step 3）

`frontend/styles/tokens.css` 定义全部设计令牌：

| 令牌 | 值（示意） | 用途 |
|---|---|---|
| `--bg-primary / --bg-secondary` | `#04060c / #0a101d` | 近黑深海军蓝背景 |
| `--surface / --surface-glass` | `#0c1424 / rgba(12,20,36,.66)` | 面板 / glass 质感 |
| `--text-primary / -secondary / -muted` | `#e6efff / #9db1d4 / #6d82a8` | 文本层级（≥4.5:1 对比） |
| `--cyan / --blue / --electric-blue / --white` | — | 品牌高光 |
| `--success / --warning / --danger` | — | LOW / MEDIUM / HIGH 风险 |
| `--chrome-light / --chrome-dark` | `#dfe9ff / #070b14` | 金属质感渐变 |
| `--border / --border-strong / --glow / --shadow` | — | 边框 / 辉光 / 阴影 |
| `--font-mono / --font-ui` | — | 英文技术体 / 中文现代 sans |

视觉语言要点：

- **背景**：近黑 + 三处柔和 radial 高光 + 中心淡出网格 +
  SVG data-URI 噪点（<1 KB，无网络）。无视频 / 大图 / 在线资源 / WebGL；
- **排版**：英文 UI 走 monospace（`letter-spacing` 拉开），中文正文走
  `Segoe UI / PingFang SC / Microsoft YaHei`——不牺牲可读性，不使用像素字体；
- **组件**：chrome 面板（顶部 cyan 渐变亮线 + 四角括号 HUD 光效）、
  分段进度（24 段，非 Bootstrap 进度条）、学分 SVG 环、风险三格仪表。

## 4. Components（Step 4/5）

```
App Shell（frontend/index.html）
├── Global Navigation   PROFILE / CURRICULUM / COURSES / GRADUATION /
│                       PLANNING / KNOWLEDGE（hover glow + active；
│                       后五项为 placeholder，仅高亮 + 状态提示）
├── System Header       ACADEMIC COPILOT 品牌 + SYSTEM // ONLINE 状态点
├── Main Experience
│   └── Academic Dashboard
│       ├── ACADEMIC STATE（视觉中心）
│       │   ├── GPA 2.75 + NORMAL（gpa_level 回声）
│       │   ├── RISK HIGH（三格仪表 + 文字标签，非纯颜色）
│       │   └── CREDITS 87.5 / 124.0（SVG 环 + 24 段进度 + %）
│       ├── PROFILE      英语 / 050201 / 外国语学院 / 文学学士 / 109 COURSES
│       ├── CURRICULUM   COMPLETED / REQUIRED / REMAINING / COMPLETION
│       ├── PLANNING     REMAINING CREDITS + NEXT ACTION（recommendations[0] 回声）
│       ├── CORE COURSE STATUS（可展开：explanations[].evidence.missing_courses）
│       └── EXPLANATION  [01][02]… 编号解释项 + EVIDENCE chips + RULE
└── System Status       KNOWLEDGE SYSTEM v2025 // ONLINE + dashboard_hash
```

组件文件：`src/view/render.js`（渲染，幂等）、`src/interaction.js`
（导航 / 面板展开 / Demo 切换）、`src/motion.js`（入场编排）、
`src/api.js`（API 客户端 + 类型化错误）、`src/format.js` / `src/risk.js`
（纯函数映射）。

## 5. API Boundary（Step 8/14/15）

| 端点 | 契约 |
|---|---|
| `GET /api/health` | `{ok:true, service, version}` |
| `GET /api/students` | `{ok:true, data:{students:[{student_hash, major, major_code, label}]}}`（仅 fixture 哈希） |
| `GET /api/dashboard?student=<hash\|stem>&version=` | 公开 View Model（19 字段，见 `webui/view.py:VIEW_MODEL_FIELDS`） |

错误契约：`{ok:false, error:{code, detail}}` + HTTP 400（缺参）/
404（STUDENT_NOT_FOUND / MAJOR_NOT_FOUND）/ 405 / 500。

安全边界：

- 前端代码中不存在 API_KEY / password / student_id / 身份证 / phone /
  cookie / session / 数据库路径 / sqlite 连接——只消费公开 View Model；
- 禁止 `frontend → sqlite / registry / release / audit`：所有内部端点
  一律 404（有测试锁定）；
- 服务器默认绑定 `127.0.0.1`；静态服务有路径穿越防护（resolve + 前缀 +
  扩展名白名单）与 CSP / nosniff 头；
- Demo 模式只加载仓库 fixture 学生（`data/students/*.json`），
  前端只持有 `student_hash`（确定性脱敏哈希）。

## 6. Motion（Step 7）

信息优先：不做 Flash intro、不阻塞操作、无大型循环动画。

```
background fade（0ms）→ system init（140ms）→ academic state + SVG 环绘制
（360ms）→ metrics reveal（640ms）→ panels settle（900ms）
总时长 ≈ 1.35s < 1.5s
```

- 全部为 CSS transition / keyframe + DOM 类切换；无 WebGL / Three.js；
- 渐进增强：无 JS 时元素默认可见（`html.motion` 后才隐藏）；
- `prefers-reduced-motion: reduce` → JS 分支与 CSS 媒体查询双重关闭。

## 7. Responsive（Step 10）

- **Desktop ≥1024**：三状态格横排 + 三面板行 + 双栏下面板（主体验）；
- **Tablet 768–1023**：状态格 2+1，面板行 2 列，导航换行横滚；
- **Mobile <768**：全部单列、导航折叠为横滚条，数据层级不破坏。

## 8. Accessibility（Step 11）

- 语义化：`<header>/<nav aria-label="主导航">/<main>/<footer>` + skip link；
- 键盘：原生 button/a 焦点，Enter/Space 切换面板，Escape 关闭展开面板；
- aria：`aria-expanded`/`aria-controls`（可展开面板）、`role=progressbar`
  + aria-valuenow、风险 `role=img + aria-label` + 文字标签（非纯颜色）、
  `role=status aria-live=polite`（加载/错误/演示切换状态行）；
- `:focus-visible` 高对比焦点环；正文对比度 ≥4.5:1；
- `prefers-reduced-motion` 全量支持（见 §6）。

## 9. Performance（Step 12）

| 指标 | 值 |
|---|---|
| JS bundle | 11.0 kB（gzip 4.3 kB） |
| CSS | 17.9 kB（gzip 4.5 kB） |
| 图片 | 0（无外部资源） |
| 动画 | CSS + SVG + DOM，无 WebGL / 大型动画框架 |
| 背景 | 渐变 + 网格 + 内联 SVG 噪点，无视频 / 大图 |

## 10. Tests（Step 13）

前端（vitest，`frontend/tests/`，43 项 ≥ 40）：

| 分类 | 数量 |
|---|---|
| Dashboard Rendering | 12 |
| API Mapping | 8 |
| Risk States（LOW/MEDIUM/HIGH） | 6 |
| Loading / Empty / Error | 6 |
| Interaction | 5 |
| Accessibility | 6 |

Python（pytest，`academic_copilot/tests/test_webui_view.py` +
`test_webui_server.py`，47 项）：View Model 契约 / 错误契约 / Demo 学生 /
安全边界 / HTTP 端点 / 路径穿越 / 并发 / 安全头。

## 11. Run（本地启动）

```bash
# 后端 API + 静态资源（默认 127.0.0.1:8787）
python -m academic_copilot.webui.server

# 前端开发（热更新；API 由上面服务器提供）
cd frontend && npm run dev

# 质量门
cd frontend && npm run lint && npm run build && npm test
```

# MCP Tools / Functions 目录

> 覆盖：`gdmu_mcp/server.py` 注册的 19 个工具（真实对外）、`gdmu_agent` 中未注册的 2 个工具、ADE 的 5 个决策工具契约（未接线）。文件位置均基于当前源码。

## 1. 已注册到 MCP Server 的 19 个工具

注册点：`server.py:build_registry()`（与 `gdmu_reverse/src/gdmu_agent/mcp/server.py:_build_registry()` 重复）。实现类位于 `gdmu_reverse/src/gdmu_agent/tools/`。

### 1.1 `login_tool`
- 文件：`gdmu_reverse/src/gdmu_agent/tools/login_tool.py`（类 `LoginTool`）。
- 输入：`mode`（direct/vpn/atrust，可选）。
- 输出：`{"ok": bool, "data": ..., "error": ...}`。
- 副作用：交互式登录向导（`onboarding.py`），可能写 cookie 文件。
- 数据来源：CAS 认证 + 本地向导；无数据查询。
- 依赖 GDMU：是。
- 适合直接暴露给 LLM：否（交互式、凭据输入，MCP 下应提示用户在外部完成）。
- 适合提升为 Runtime Service：是（登录/刷新 token 属于服务端职责）。
- 适合封装成 Workflow：是（登录→校验→失效重登是典型流程）。

### 1.2 `cj_tool`（成绩查询）
- 文件：`tools/cj_tool.py`（类 `CjTool`）。
- 输入：`xnm`、`xqm`（可选；缺省自动探测 2023–2026 学期）。
- 输出：`{"ok", "data": {"items": [...], "_auto_semester"?}, "error"}`。
- 副作用：无写操作。
- 数据来源：`gdmu_self.get_cj`（遗留脚本）或 `POST jw.gdmu.edu.cn/cjcx/cjcx_cxXsgrcj.html?doType=query`。
- 依赖 GDMU：是。
- 适合 LLM：是（只读）。
- 适合 Runtime Service：是（可缓存、可增量同步）。
- 适合 Workflow：是（成绩同步是学业上下文更新的输入）。

### 1.3 `gpa_tool`（GPA 趋势）
- 文件：`tools/gpa_tool.py`（类 `GpaTool`）。
- 输入：无。
- 输出：学期加权 GPA 趋势。
- 副作用：无。
- 数据来源：内部调用 `cj_tool` 遍历学期。
- 依赖 GDMU：是（间接）。
- 适合 LLM：是；Runtime Service：是；Workflow：是（画像/预警输入）。

### 1.4 `kb_tool`（课表）
- 文件：`tools/kb_tool.py`（类 `KbTool`）。
- 输入：`xnm`、`xqm`（可选，默认当前学期）。
- 输出：课表条目。
- 副作用：无。
- 数据来源：`gdmu_self.get_kb` 或 `POST jw.gdmu.edu.cn/kbcx/xskbcx_cxXsgrkb.html`。
- 依赖 GDMU：是。
- 适合 LLM：是；Runtime Service：是（缓存 6h）；Workflow：是（冲突检测输入）。

### 1.5 `ks_tool`（考试安排）
- 文件：`tools/ks_tool.py`（类 `KsTool`）。
- 输入：`xnm`、`xqm`（可选，自动探测）。
- 输出：考试条目。
- 副作用：无。
- 数据来源：`gdmu_self.get_ksxx` 或 `POST jw.gdmu.edu.cn/kwgl/kscx_cxXsksxxIndex.html`。
- 依赖 GDMU：是。
- 适合 LLM：是；Runtime Service：是；Workflow：是（倒计时/提醒输入）。

### 1.6 `grxx_tool`（学籍信息）
- 文件：`tools/grxx_tool.py`（类 `GrxxTool`）。
- 输入：无。
- 输出：34 字段学籍信息。
- 副作用：无。
- 数据来源：`gdmu_self.get_grxx/parse_grxx` 或 `POST jw.gdmu.edu.cn/xsxxxggl/xsgrxxwh_cxXsgrxx.html`。
- 依赖 GDMU：是。
- 适合 LLM：是（注意 PII）；Runtime Service：是（身份上下文）；Workflow：是（画像输入）。

### 1.7 `xsxyqk_tool`（学业完成情况）
- 文件：`tools/xsxyqk_tool.py`（类 `XsxyqkTool`）。
- 输入：无。
- 输出：已修学分/在修学分/必修选修完成度/GPA/毕业资格。
- 副作用：写本地缓存（`.cache/`，TTL 1h）。
- 数据来源：Playwright 渲染 `jw.gdmu.edu.cn/xsxyqk/xsxyqk_cxXsxyqkIndex.html`（主路径），缓存/requests 回退。
- 依赖 GDMU：是。
- 适合 LLM：是；Runtime Service：是（SSR 页面抓取应后台化）；Workflow：是（毕业/预警核心输入）。

### 1.8 `conflict_tool`（课表冲突）
- 文件：`tools/conflict_tool.py` + `analytics/conflict.py`。
- 输入：`xnm`、`xqm`（可选）。
- 输出：重叠课程列表。
- 副作用：无。
- 数据来源：内部调用 `kb_tool`。
- 依赖 GDMU：间接是。
- 适合 LLM：是；Runtime Service：是；Workflow：是。

### 1.9 `countdown_tool`（考试倒计时）
- 文件：`tools/countdown_tool.py` + `analytics/countdown.py`。
- 输入：无。
- 输出：考试安排 + 距今天数 + 3 天临考标记。
- 副作用：无。
- 数据来源：内部调用 `ks_tool`。
- 依赖 GDMU：间接是。
- 适合 LLM：是；Runtime Service：是（通知触发点）；Workflow：是。

### 1.10 `course_select_tool`（一键选课提交）
- 文件：`tools/course_select_tool.py` + `analytics/course_select.py`。
- 输入：`confirmed`(bool)、`xkkz_id`、`window_start/window_end`、`textbook`(bool)。
- 输出：阶段结果（`gate_blocked`/预览/提交结果）。
- 副作用：**写操作**：提交选课（可能含教材预订）；写审计日志（`analytics/course_select.py:write_audit_log`）。
- 数据来源：`POST jw.gdmu.edu.cn/xsxk/zzxkyzb_cxZzxkYzbDisplay.html`（预填表提交）。
- 安全机制：四道闸门（窗口期/限流/确认/会话）一票否决，两阶段确认。
- 依赖 GDMU：是。
- 适合直接暴露给 LLM：否（写操作 + 强副作用；需人类确认前置，且当前无用户级鉴权）。
- 适合 Runtime Service：是（须收敛为受控写接口 + 审计）。
- 适合 Workflow：是（确认→提交→结果通知）。

### 1.11 `warning_tool`（学业预警）
- 文件：`tools/warning_tool.py` + `analytics/warning.py`。
- 输入：无。
- 输出：学分缺口 + 挂科记录结构化预警。
- 副作用：可能触发 `notify()`（终端/日志通知）；依赖 `Scheduler`。
- 数据来源：`cj_tool` + `xsxyqk_tool`。
- 依赖 GDMU：间接是。
- 适合 LLM：是；Runtime Service：是（应后台定期运行）；Workflow：是（风险检测）。

### 1.12 `cdjy_tool`（空闲教室）
- 文件：`tools/cdjy_tool.py`。
- 输入：`xqh_id/jxl_id/xqj/jcd/zc`。
- 输出：空闲教室列表。
- 副作用：无。
- 数据来源：`POST jw.gdmu.edu.cn/cdjy/cdjy_cxKxcdlb.html`。
- 依赖 GDMU：是。
- 适合 LLM：是；Runtime Service：是；Workflow：否（单点查询）。

### 1.13 `cxbm_tool`（重修报名）
- 文件：`tools/cxbm_tool.py`。
- 输入：`xnm`、`xqm`。
- 输出：已报名重修课程及状态。
- 副作用：无。
- 数据来源：`POST jw.gdmu.edu.cn/cxbm/cxbm_cxXscxbmIndex.html`、`cxbm_cxXscxbmList.html`。
- 依赖 GDMU：是。
- 适合 LLM：是；Runtime Service：是；Workflow：是（重修规划输入）。

### 1.14 `kjgl_tool`（考级/教学项目报名）
- 文件：`tools/kjgl_tool.py`。
- 输入：无。
- 输出：四六级/计算机/普通话报名与缴费状态。
- 副作用：无。
- 数据来源：`POST jw.gdmu.edu.cn/kjgl/kjbm_cxXskjbm.html`。
- 依赖 GDMU：是。
- 适合 LLM：是；Runtime Service：是；Workflow：是（画像“英语情况”输入）。

### 1.15 `xsjc_tool`（奖惩记录）
- 文件：`tools/xsjc_tool.py`。
- 输入：无。
- 输出：奖励/处分记录。
- 副作用：无。
- 数据来源：`POST jw.gdmu.edu.cn/xsjcgl/jlxxwh_getXsJlxx.html`、`xscfxxwh_getXsCfxx.html`。
- 依赖 GDMU：是。
- 适合 LLM：是（PII 敏感）；Runtime Service：是；Workflow：否。

### 1.16 `get_academic_profile`（学业画像）
- 文件：`tools/academic_profile_tool.py` + `analytics/profile.py`。
- 输入：`include_detail`(bool)。
- 输出：10 维画像（专业/年级/学院/培养方案/修读/GPA/英语/体育/创新/毕业学分），带 `source_status`/`confidence`。
- 副作用：无。
- 数据来源：`xsxyqk_tool` + `cj_tool` + `grxx_tool` + `kjgl_tool` + `rules/curriculum.load_plan_file`。
- 依赖 GDMU：是。
- 适合 LLM：是；Runtime Service：是（聚合服务）；Workflow：是（会话上下文构建）。

### 1.17 `graduation_analyzer`（毕业审核）
- 文件：`tools/graduation_analyzer_tool.py` + `rules/curriculum.py` + `rules/risk.py`。
- 输入：`xh`（可选，缺省会话学号）。
- 输出：已修/未修课程、缺失模块、风险等级（星级 1-5 + 高中低）、预计毕业时间。
- 副作用：无。
- 数据来源：`cj_tool`、`grxx_tool`、`xsxyqk_tool`、`training_programs/*.json`。
- 依赖 GDMU：是。
- 适合 LLM：是；Runtime Service：是；Workflow：是（Graduation Engine 的当前替代品）。

### 1.18 `graduation_planner`（毕业规划）
- 文件：`tools/graduation_planner_tool.py` + `analytics/planner.py`。
- 输入：`goal`（考研/就业/留学/出国，必填）、`prefer_semesters`。
- 输出：剩余学期排课计划（每学期学分上限 25，按目标优先级分配）。
- 副作用：无。
- 数据来源：`cj_tool`/`grxx_tool`/`xsxyqk_tool` + 方案文件。
- 依赖 GDMU：是（学期标签 2026 起硬编码）。
- 适合 LLM：是；Runtime Service：是（应改用 ADE 确定性 Planner 或对齐其模型）；Workflow：是。

### 1.19 `credit_simulator`（学分模拟）
- 文件：`tools/credit_simulator_tool.py` + `analytics/simulator.py`。
- 输入：`assumptions`（`course_fail/course_drop/course_add/retake_pass/gpa_change`，最多 10 条）。
- 输出：baseline/after/deltas + 预计毕业时间。
- 副作用：无。
- 数据来源：`cj_tool`/`grxx_tool`/`xsxyqk_tool`（本地纯计算）。
- 依赖 GDMU：中（常量 GDMU 化）。
- 适合 LLM：是；Runtime Service：是；Workflow：是（What-if）。

## 2. gdmu_agent 中存在但未注册到本仓库 MCP Server 的工具

### 2.1 `auto_grab_tool`（预约抢课调度）
- 文件：`tools/auto_grab_tool.py` + `analytics/auto_grab.py`。
- 输入：`action`(create/status/cancel/list)、`confirmed`、`name`、`windows`、`retry`、`notification_level`。
- 输出：任务状态/预览/结果。
- 副作用：注册 `Scheduler` 后台任务，到点自动触发选课提交；写调度配置（`~/.gdmu_agent_scheduler.json`）；通知。
- 数据来源：内部调用 `course_select_tool` 提交逻辑。
- 依赖 GDMU：是。
- 适合直接暴露给 LLM：否（自动写操作）。
- 适合 Runtime Service：是（必须服务端受控）。
- 适合 Workflow：是（定时触发 + 重试 + 通知的完整工作流）。

### 2.2 `course_advisor_tool`（选课分析）
- 文件：`tools/course_advisor_tool.py`。
- 输入：`include_conflict_check`、`include_retake_check`。
- 输出：学分大盘 + 挂科清单 + 优先级选课建议。
- 副作用：无。
- 数据来源：`cj_tool`/`kb_tool`/`cxbm_tool` + 分析。
- 依赖 GDMU：是。
- 适合 LLM：是；Runtime Service：是；Workflow：是（选课决策支持）。

## 3. ADE 决策工具契约（5 个，未接线到任何服务器）

位置：`academic-copilot-framework/packages/ade/adapters/mcp/{schemas.py,tools.py}`，类 `MCPToolset`。

| 工具 | 输入 | 输出 | 数据来源 | 副作用 | GDMU 依赖 |
|---|---|---|---|---|---|
| `academic.get_status` | `student_profile` | 毕业状态 + 证据 | ADE 决策/审计引擎 | 无 | 否 |
| `academic.check_risk` | `student_profile` | 风险等级 + 原因 | ADE 风险引擎 | 无 | 否 |
| `academic.what_if` | `student_profile` + `operations` | 投影状态 + diff | ADE 模拟引擎 | 无 | 否 |
| `academic.plan_recovery` | `student_profile` + `goal` | 补救方案列表 | ADE Planner | 无 | 否 |
| `academic.explain_decision` | `student_profile` + `query_text` | 人类可读解释 | ADE 回答 | 无 | 否 |

评估：均适合直接暴露给 LLM（只读、确定性、带证据）；更适合提升为 Runtime Service（决策服务）；更适合封装成 Workflow（`student_profile` 获取是前置步骤）。**当前没有任何 MCP/REST 服务器实例化 `MCPToolset`。**

## 4. 汇总评估表

| 工具 | 读/写 | 适合 LLM 直连 | 适合 Runtime Service | 适合 Workflow |
|---|---|---|---|---|
| login_tool | 写 | 否 | 是 | 是 |
| cj_tool / gpa_tool / kb_tool / ks_tool / grxx_tool / xsxyqk_tool / conflict_tool / countdown_tool / cdjy_tool / cxbm_tool / kjgl_tool / xsjc_tool | 读 | 是 | 是 | 视场景 |
| get_academic_profile / graduation_analyzer / graduation_planner / credit_simulator / warning_tool / course_advisor_tool | 读 | 是 | 是 | 是 |
| course_select_tool / auto_grab_tool | **写** | **否** | **是（受控）** | **是** |
| ADE academic.* (5) | 读 | 是 | 是 | 是 |

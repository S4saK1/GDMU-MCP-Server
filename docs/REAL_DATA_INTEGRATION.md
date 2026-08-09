# REAL_DATA_INTEGRATION — GDMU Academic Copilot Kernel MVP 真实数据联调报告

> Commit 4/5：真实数据接入与加固。
> 2026-08-08 已用**真实账号**完成部分联调（登录/成绩/学籍真实抓取）；毕业判定受「专业未接入知识库」限制，见 §Real Data Result。

---

## Environment

| 项 | 值 |
|---|---|
| Python | 3.11.9（pytest/运行环境） |
| OS | Windows（win32） |
| 测试日期 | 2026-08-08 |
| 网络 | 本机存在系统代理 127.0.0.1:10808（v2ray 类）——浏览器走 PAC 直连可通，Python requests 全量走代理会超时；**入口已加 NO_PROXY 绕过**（见 Issues #4） |

---

## Real Data Result（2026-08-08 真实账号验收）

| 模块 | 状态 | 说明 |
|---|---|---|
| 登录 | ✅ PASS | 真实 cookie（browser_login 扫码）；`SessionProxy` warmup 1.3s 停留在教务菜单页 |
| 成绩获取 | ✅ PASS | cj 接口 200；2023–2026 × (3,12) 学期循环，共抓取 **51 条真实成绩**（含重修去重对） |
| 学籍获取 | ✅ PASS | grxx 34 项中文标签列表 → 标准字段归一化（xh 掩码后入库） |
| 培养方案匹配 | ❌ FAIL | 真实学生专业「英语(050201)」不在 ADE 已编译 5 专业内 → `PROGRAM_NOT_FOUND` **干净拒绝**（不做推测判定） |
| ADE 决策 | ⏸ 未执行 | 依赖方案匹配；匹配成功后的决策路径已由 fixture 全链路验证（nursing 案例 PASS/FAIL 均通过） |
| MCP 输出 | ✅ PASS | tools/list = 22；真实调用返回结构化错误 `{ok:false, error:{code:"PROGRAM_NOT_FOUND", detail}}` |

真实调用示例（MCP，学号已哈希）：

```json
{"ok": false, "error": {"code": "PROGRAM_NOT_FOUND", "detail": "training program not found"}}
```

脱敏产出：
- `docs/examples/real_student_response.json`（真实链路记录，无 PII）
- `academic_copilot/tests/fixtures/real/cj_real.json`（51 条，白名单字段，PII 自检通过）
- `academic_copilot/tests/fixtures/real/grxx_real.json`（学业字段白名单，xh 掩码）

---

## Issues Found

| # | 原始问题 | 修复方式 | 修改文件 |
|---|---|---|---|
| 1 | `grxx_tool` 真实返回为「中文标签 → 值」键值对列表（学号/姓名/专业名称…），非 dict | 新增 `_GRXX_LABEL_MAP` 标签映射 + `_normalize_grxx`，列表→标准字段 dict | [bridge.py](../academic_copilot/bridge.py) |
| 2 | 真实 cj 响应**无 `xq` 字段**，学期在 `xnm`/`xqm`（3=第一学期、12=第二学期） | 新增 `_semester_from`：优先 xq，缺省由 xnm+xqm 推导 `YYYY-YYYY-T` | [bridge.py](../academic_copilot/bridge.py) |
| 3 | 课程代码字段是 `kch` 而非文档假设的 `kcdm` | `_convert_items` 回退读取 `kcdm` → `kch` | [bridge.py](../academic_copilot/bridge.py) |
| 4 | 系统代理 127.0.0.1:10808 劫持 Python 请求（authserver 可通、jw 超时） | 入口把教务域名加入 `NO_PROXY`（kernel_server、copilot_check） | [kernel_server.py](../kernel_server.py)、[scripts/copilot_check.py](../scripts/copilot_check.py) |
| 5 | 真实专业「英语(050201)」未接入 ADE 知识库 | 新增 `PROGRAM_NOT_FOUND` 结构化错误契约，干净拒绝；需编译英语培养方案或用已接入专业账号复测 | [mcp.py](../academic_copilot/mcp.py) |
| 6 | fixture 初版含 PII（学号原文/姓名/电话/住址） | 白名单重生成 + 断言自检（不得含姓名/学号/证件/电话/地址） | [fixtures/real/](../academic_copilot/tests/fixtures/real/) |

---

## 沙箱内测试结果

```
pytest academic_copilot/tests --no-cov
============================= 46 passed ==============================
```

---

## 复测前置条件（真实毕业判定）

1. **编译「英语(050201)」培养方案**：`packages/ade/compiler` 流水线（PDF → plan JSON → knowledge build）后自动接入；或
2. **改用已接入专业账号**（护理学/临床医学/医学影像学/医学检验技术/口腔医学）重跑 `python scripts/copilot_check.py`，即可完成 ADE 决策 + 教务人工对账（[GRADUATION_ACCURACY_REPORT.md](GRADUATION_ACCURACY_REPORT.md)）。

## 结论

真实数据链路（登录→成绩→学籍→bridge→MCP）全部打通并有 fixture 回归保护；毕业判定被「知识库专业覆盖」边界正确拦截——架构按设计干净拒绝而非硬判。RC 验收的唯一待办是把真实学生所属专业编入知识库（或换专业），此后 `academic.get_status` 即可产出真实证据链判定。

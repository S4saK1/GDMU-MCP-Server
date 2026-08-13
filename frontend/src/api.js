// ══════════════════════════════════════════════════════════════════
// API 客户端（Commit 29 Step 8）
// Web UI 唯一数据入口：/api/*（同源 Dashboard API）。
// 前端零计算：GPA / 风险 / 学分 / 规划 / 解释全部来自 View Model。
// 不含任何凭据 / 学生个人信息；只传 student_hash（fixture 标识）。
// ══════════════════════════════════════════════════════════════════

export class DashboardError extends Error {
  constructor(code, detail, httpStatus) {
    super(detail || `HTTP ${httpStatus || "?"}`);
    this.name = "DashboardError";
    this.code = code || "HTTP_ERROR";
    this.detail = detail || "";
    this.httpStatus = httpStatus || 0;
  }
}

/**
 * GET 一个 JSON 端点并校验 {ok: true} 契约。
 * 失败统一抛 DashboardError{code, detail, httpStatus}。
 */
export async function fetchJSON(url, { signal } = {}) {
  let response;
  try {
    response = await fetch(url, { signal });
  } catch (error) {
    if (error.name === "AbortError") {
      throw new DashboardError("TIMEOUT", "请求超时", 0);
    }
    throw new DashboardError("NETWORK", String(error.message || error), 0);
  }
  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok || !payload || payload.ok !== true) {
    const err = (payload && payload.error) || {};
    throw new DashboardError(
      err.code || "HTTP_ERROR",
      err.detail || `HTTP ${response.status}`,
      response.status,
    );
  }
  return payload.data;
}

/** 公开 Dashboard View Model（?student= 为 fixture student_hash / stem）。 */
export function getDashboard(student, { version = "", signal } = {}) {
  const params = new URLSearchParams({ student });
  if (version) params.set("version", version);
  return fetchJSON(`/api/dashboard?${params.toString()}`, { signal });
}

/** demo 模式：fixture 学生清单（仅哈希 / 专业 / 代码 / 标签）。 */
export function getStudents(signal) {
  return fetchJSON("/api/students", { signal });
}

// ── Commit 30 — Web Application 只读端点 ─────────────────

/** 专业信息（培养方案 / 模块表格；student 解析专业，version 缺省 2025）。 */
export function getProfile(student, { version = "", signal } = {}) {
  const params = new URLSearchParams({ student });
  if (version) params.set("version", version);
  return fetchJSON(`/api/profile?${params.toString()}`, { signal });
}

/** 课程列表（完整数据集；搜索 / 过滤由前端展示层完成，API 不重算）。 */
export function getCourses(student, { version = "", signal } = {}) {
  const params = new URLSearchParams({ student });
  if (version) params.set("version", version);
  return fetchJSON(`/api/courses?${params.toString()}`, { signal });
}

/** 单门课程（课程详情；id 不存在 → DashboardError COURSE_NOT_FOUND）。 */
export function getCourse(student, courseId, { version = "", signal } = {}) {
  const params = new URLSearchParams({ student, id: courseId });
  if (version) params.set("version", version);
  return fetchJSON(`/api/course?${params.toString()}`, { signal });
}

/** 毕业要求（总览 + 模块 + 学生学分回声）。 */
export function getGraduation(student, { version = "", signal } = {}) {
  const params = new URLSearchParams({ student });
  if (version) params.set("version", version);
  return fetchJSON(`/api/graduation?${params.toString()}`, { signal });
}

/** 系统信息（只读元数据；不含 registry / release / audit）。 */
export function getSystem(signal) {
  return fetchJSON("/api/system", { signal });
}

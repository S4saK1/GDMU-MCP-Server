// ══════════════════════════════════════════════════════════════════
// 中文本地化（Commit 30 Step 10）
// 所有用户可见文字默认中文；英文仅作为小型 HUD secondary label。
// 这是 **presentation mapping**：绝不修改 backend canonical value。
// 例如后端返回 "HIGH" → 显示「高风险」，后端字段值保持不变。
// ══════════════════════════════════════════════════════════════════

// ── 风险等级（backend: LOW / MEDIUM / HIGH）──
export const RISK_LABELS = {
  LOW: "低风险",
  MEDIUM: "中风险",
  HIGH: "高风险",
  UNKNOWN: "未知",
};

export function riskLabel(level) {
  const key = String(level || "").toUpperCase();
  return RISK_LABELS[key] || RISK_LABELS.UNKNOWN;
}

// ── GPA 分类（backend: excellent / good / normal / risk / unknown）──
export const GPA_CLASS_LABELS = {
  excellent: "优秀",
  good: "良好",
  normal: "正常",
  risk: "风险",
  unknown: "未知",
};

export function gpaClassLabel(level) {
  const key = String(level || "").toLowerCase();
  return GPA_CLASS_LABELS[key] || "";
}

// ── 课程类型（backend course.type: required / elective / track / practice / thesis / certificate）──
export const COURSE_TYPE_LABELS = {
  required: "必修",
  elective: "选修",
  track: "方向选修",
  practice: "实践",
  thesis: "毕业论文",
  certificate: "证书",
};

export function courseTypeLabel(type) {
  const key = String(type || "").toLowerCase();
  return COURSE_TYPE_LABELS[key] || "未知";
}

// ── 模块类型（backend module.type: MANDATORY / OPTIONAL / TRACK / PRACTICE / CERTIFICATE）──
export const MODULE_TYPE_LABELS = {
  MANDATORY: "必修",
  OPTIONAL: "选修",
  TRACK: "方向选修",
  PRACTICE: "实践",
  CERTIFICATE: "证书",
  UNKNOWN: "未知",
};

export function moduleTypeLabel(type) {
  const key = String(type || "").toUpperCase();
  return MODULE_TYPE_LABELS[key] || MODULE_TYPE_LABELS.UNKNOWN;
}

// ── 毕业要求键（backend requirements: required / elective / practice / thesis）──
export const REQUIREMENT_LABELS = {
  required: "必修要求",
  elective: "选修要求",
  practice: "实践要求",
  thesis: "毕业论文要求",
};

export function requirementLabel(key) {
  return REQUIREMENT_LABELS[String(key || "").toLowerCase()] || String(key || "");
}

// ── 通用状态文案（Loading / Empty / Error）──
export const MESSAGES = {
  loading: "正在读取数据……",
  loadingProfile: "正在读取培养方案……",
  loadingCourses: "正在读取课程数据……",
  loadingGraduation: "正在读取毕业要求……",
  empty: "暂无数据",
  emptyCourses: "没有符合条件的课程",
  emptyStructure: "暂无结构化数据",
  error: "无法读取学业数据",
  errorHint: "请稍后重试",
  retry: "重试",
  notFound: "未找到",
  searchPlaceholder: "搜索课程（名称 / 课程 ID）……",
  all: "全部",
};

// ── HUD 导航标签（小号英文 secondary label）──
export const NAV_HUD = {
  dashboard: "OVERVIEW",
  profile: "PROFILE",
  courses: "COURSES",
  graduation: "GRADUATION",
  system: "SYSTEM",
};

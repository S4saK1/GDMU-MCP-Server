// ══════════════════════════════════════════════════════════════════
// 风险状态 → 展示映射（Commit 29 Step 5.4）
// 风险等级本身来自 API（LOW / MEDIUM / HIGH）；本模块只做
// 确定性「等级 → 视觉基调」映射（纯函数，可单测）。
// LOW=success 绿 / MEDIUM=warning 琥珀 / HIGH=danger 红，
// 视觉差异明显但不过度动画化；未识别等级 → neutral 兜底。
// ══════════════════════════════════════════════════════════════════

export const RISK_ORDER = ["LOW", "MEDIUM", "HIGH"];

export const RISK_META = {
  LOW: { tone: "success", label: "LOW", activeIndex: 0, segClass: "risk-seg--low" },
  MEDIUM: { tone: "warning", label: "MEDIUM", activeIndex: 1, segClass: "risk-seg--medium" },
  HIGH: { tone: "danger", label: "HIGH", activeIndex: 2, segClass: "risk-seg--high" },
};

const NEUTRAL = {
  tone: "neutral",
  label: "UNKNOWN",
  activeIndex: -1,
  segClass: "",
};

/** 风险等级（API 值）→ {tone, label, activeIndex, segClass}。 */
export function riskMeta(level) {
  const key = String(level || "").toUpperCase();
  return RISK_META[key] || { ...NEUTRAL, label: key || NEUTRAL.label };
}

/** 风险等级 → 徽标 CSS 类（badge--success/warning/danger/neutral）。 */
export function riskBadgeClass(level) {
  return `badge--${riskMeta(level).tone}`;
}

// ══════════════════════════════════════════════════════════════════
// 纯展示格式化（Commit 29 Step 5）
// 只做数字→文本的确定性格式转换；不计算任何学业指标
// （GPA / 风险 / 学分 / 规划 / 解释全部来自 API View Model）。
// ══════════════════════════════════════════════════════════════════

export const GPA_CLASS_LABELS = {
  excellent: "EXCELLENT",
  good: "GOOD",
  normal: "NORMAL",
  risk: "RISK",
  unknown: "",
};

/** GPA → 两位小数字符串；无值 → "—"（不伪造）。 */
export function formatGpa(gpa) {
  if (gpa === null || gpa === undefined || Number.isNaN(Number(gpa))) {
    return "—";
  }
  return Number(gpa).toFixed(2);
}

/** 学分 → 一位小数。 */
export function formatCredits(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(1) : "—";
}

/** 0-1 进度 → 百分比字符串；非法 → "—"。 */
export function formatPercent(rate) {
  const number = Number(rate);
  if (!Number.isFinite(number) || number < 0 || number > 1) return "—";
  return `${Math.round(number * 100)}%`;
}

/** 进度比 clamp 到 [0, 1]（防异常数据破坏进度条）。 */
export function clampRatio(rate) {
  const number = Number(rate);
  if (!Number.isFinite(number)) return 0;
  return Math.min(1, Math.max(0, number));
}

/** gpa_level（后端 classify_gpa 输出）→ 展示标签；空 → ""。 */
export function gpaClassLabel(level) {
  const key = String(level || "").toLowerCase();
  return GPA_CLASS_LABELS[key] ?? "";
}

/** 学分视图 → 展示字段（全部回声 API，不重算）。 */
export function creditsView(credits) {
  const completed = Number((credits && credits.completed_credits) || 0);
  const required = Number((credits && credits.required_credits) || 0);
  const remaining = Number((credits && credits.remaining_credits) || 0);
  return {
    completed: formatCredits(completed),
    required: formatCredits(required),
    remaining: formatCredits(remaining),
  };
}

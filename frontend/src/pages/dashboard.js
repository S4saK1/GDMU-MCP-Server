// ══════════════════════════════════════════════════════════════════
// 概览页（学业状态）—— Commit 29 Dashboard，Commit 30 中文化。
// 静态结构在 index.html #page-dashboard；本模块负责数据填充（复用
// view/render.js 的既有渲染器，元素 id 契约保持不变）。
// 信息层级（Step 4）：学业状态 → 专业信息 → 培养方案 → 学业规划 →
// 核心课程状态 → 风险说明。
// ══════════════════════════════════════════════════════════════════

import { getDashboard } from "../api.js";
import * as render from "../view/render.js";

/** 概览页：加载 View Model → 填充静态 Dashboard 结构。 */
export async function renderDashboardPage(container, ctx) {
  render.setSystemOnline(false);
  render.showLoading();
  try {
    const data = await ctx.fetchWithTimeout((signal) =>
      getDashboard(ctx.student, { signal }),
    );
    render.renderDashboard(data);
    render.setSystemOnline(true);
    render.setStatusLine(`在线 // 视图哈希 ${data.dashboard_hash.slice(0, 12)}`);
  } catch (error) {
    render.setSystemOnline(false);
    render.showError(error, () => renderDashboardPage(container, ctx));
  }
}

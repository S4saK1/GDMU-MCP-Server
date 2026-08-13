// ══════════════════════════════════════════════════════════════════
// 专业页（Commit 30 Step 5）—— 专业信息 + 培养模块
// 数据全部来自 /api/profile（真实 Knowledge Dataset 回声）；
// 禁止编造模块 / 自动生成模块 / 自动生成课程。
// ══════════════════════════════════════════════════════════════════

import { getProfile } from "../api.js";
import { MESSAGES, moduleTypeLabel } from "../l10n.js";
import {
  kvGrid,
  pageShell,
  showPageError,
  showPageLoading,
} from "./common.js";

export function formatProfileValue(value, fallback = "暂无数据") {
  return value === null || value === undefined || value === "" ? fallback : value;
}

/** 专业信息 + 培养模块表（纯渲染，可单测）。 */
export function renderProfile(container, data) {
  container.replaceChildren();
  const overviewTitle = document.createElement("h2");
  overviewTitle.className = "page-section";
  overviewTitle.textContent = "专业信息";
  container.appendChild(overviewTitle);

  container.appendChild(
    kvGrid([
      ["专业名称", formatProfileValue(data.major)],
      ["专业代码", formatProfileValue(data.major_code)],
      ["所属学院", formatProfileValue(data.college)],
      ["学位", formatProfileValue(data.degree)],
      ["学制", formatProfileValue(data.duration ? `${data.duration} 年` : "")],
      ["培养方案版本", formatProfileValue(data.version)],
      ["总学分", formatProfileValue(data.total_credit)],
      ["课程数量", formatProfileValue(data.course_count)],
    ]),
  );

  if (data.source_note) {
    const note = document.createElement("p");
    note.className = "source-note mono";
    note.textContent = `数据来源 // ${data.source_note}`;
    container.appendChild(note);
  }

  const modulesTitle = document.createElement("h2");
  modulesTitle.className = "page-section";
  modulesTitle.textContent = "培养模块";
  container.appendChild(modulesTitle);

  const modules = data.modules || [];
  if (!modules.length) {
    const empty = document.createElement("p");
    empty.className = "empty-panel";
    empty.textContent = MESSAGES.emptyStructure;
    container.appendChild(empty);
    return;
  }

  const table = document.createElement("table");
  table.className = "data-table";
  table.setAttribute("aria-label", "培养模块列表");
  const thead = document.createElement("thead");
  thead.innerHTML =
    "<tr><th scope='col'>模块</th><th scope='col'>类型</th>" +
    "<th scope='col'>学分</th><th scope='col'>课程数</th></tr>";
  table.appendChild(thead);
  const tbody = document.createElement("tbody");
  for (const module of modules) {
    const tr = document.createElement("tr");
    const cells = [
      module.name || module.module || "—",
      moduleTypeLabel(module.type),
      formatProfileValue(module.required_credits),
      formatProfileValue(module.course_count),
    ];
    for (const cell of cells) {
      const td = document.createElement("td");
      td.textContent = cell;
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  container.appendChild(table);
}

/** 专业页：fetch → 渲染（Loading / Error / Retry）。 */
export async function renderProfilePage(container, ctx) {
  const body = pageShell(container, "专业信息", "ACADEMIC PROFILE");
  showPageLoading(body, MESSAGES.loadingProfile);
  try {
    const data = await ctx.fetchWithTimeout((signal) =>
      getProfile(ctx.student, { signal }),
    );
    renderProfile(body, data);
  } catch (error) {
    showPageError(body, error, () => renderProfilePage(container, ctx));
  }
}

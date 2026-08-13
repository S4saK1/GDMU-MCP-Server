// ══════════════════════════════════════════════════════════════════
// 毕业页（Commit 30 Step 7）—— 毕业要求总览 + 培养要求
// 数据来自 /api/graduation（graduation.json 真实结构回声）；
// 数据集缺失细粒度字段 → 「暂无结构化数据」，不生成假数据。
// ══════════════════════════════════════════════════════════════════

import { getGraduation } from "../api.js";
import { MESSAGES, moduleTypeLabel, requirementLabel } from "../l10n.js";
import {
  pageShell,
  showPageError,
  showPageLoading,
} from "./common.js";

export const REQUIREMENT_KEYS = ["required", "elective", "practice", "thesis"];

function formatCredits(value) {
  return value === null || value === undefined ? "暂无结构化数据" : String(value);
}

/** 毕业要求总览（三个核心指标，回声 API）。 */
export function renderGraduationOverview(container, data) {
  const metrics = document.createElement("div");
  metrics.className = "grad-metrics";
  const student = data.student || {};
  const items = [
    ["总学分要求", data.total_credit, "REQUIRED CREDITS"],
    ["已完成学分", student.completed_credits, "COMPLETED"],
    ["剩余学分", student.remaining_credits, "REMAINING"],
  ];
  for (const [label, value, hud] of items) {
    const cell = document.createElement("div");
    cell.className = "grad-metric";
    const key = document.createElement("span");
    key.className = "cell-label";
    key.textContent = label;
    const val = document.createElement("span");
    val.className = "cell-value";
    val.textContent = formatCredits(value);
    const caption = document.createElement("span");
    caption.className = "cell-caption mono";
    caption.textContent = hud;
    cell.append(key, val, caption);
    metrics.appendChild(cell);
  }
  container.appendChild(metrics);
}

/** 培养要求分区（可展开：模块要求 / 必修要求 / 选修要求 / 实践要求 / 毕业论文要求）。 */
export function renderRequirementSections(container, data, { onToggle } = {}) {
  const title = document.createElement("h2");
  title.className = "page-section";
  title.textContent = "培养要求";
  container.appendChild(title);

  const wrap = document.createElement("div");
  wrap.className = "requirement-list";

  // 模块要求（毕业模块表）
  const modules = data.modules || [];
  if (modules.length) {
    const section = document.createElement("section");
    section.className = "requirement-item";
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "requirement-toggle";
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-controls", "req-modules");
    toggle.innerHTML =
      `<span class="panel-index">模块要求 MODULES</span>` +
      `<span class="panel-title">模块要求</span><span class="chevron" aria-hidden="true">+</span>`;
    const body = document.createElement("div");
    body.className = "requirement-body";
    body.id = "req-modules";
    body.hidden = true;
    const table = document.createElement("table");
    table.className = "data-table";
    table.setAttribute("aria-label", "毕业模块要求");
    table.innerHTML =
      "<thead><tr><th scope='col'>模块</th><th scope='col'>类型</th>" +
      "<th scope='col'>要求学分</th><th scope='col'>课程数</th></tr></thead>";
    const tbody = document.createElement("tbody");
    for (const module of modules) {
      const tr = document.createElement("tr");
      const cells = [
        module.name || module.module || "—",
        moduleTypeLabel(module.type),
        formatCredits(module.required_credits),
        formatCredits(module.course_count),
      ];
      for (const cell of cells) {
        const td = document.createElement("td");
        td.textContent = cell;
        tr.appendChild(td);
      }
      tbody.appendChild(tr);
    }
    table.appendChild(tbody);
    body.appendChild(table);
    toggle.addEventListener("click", () => {
      const open = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!open));
      body.hidden = open;
      if (onToggle) onToggle("modules", !open);
    });
    section.append(toggle, body);
    wrap.appendChild(section);
  }

  // 必修 / 选修 / 实践 / 论文要求（requirements 回声；缺失 → 暂无结构化数据）
  const requirements = data.requirements || {};
  for (const key of REQUIREMENT_KEYS) {
    const entry = requirements[key];
    const section = document.createElement("section");
    section.className = "requirement-item";
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "requirement-toggle";
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-controls", `req-${key}`);
    toggle.innerHTML =
      `<span class="panel-index">${requirementLabel(key).toUpperCase()}</span>` +
      `<span class="panel-title">${requirementLabel(key)}</span>` +
      `<span class="chevron" aria-hidden="true">+</span>`;
    const body = document.createElement("div");
    body.className = "requirement-body";
    body.id = `req-${key}`;
    body.hidden = true;
    const credits = entry && entry.credits !== undefined ? entry.credits : null;
    const row = document.createElement("p");
    row.className = "requirement-credits";
    row.textContent =
      credits === null ? MESSAGES.emptyStructure : `${requirementLabel(key)}：${credits} 学分`;
    body.appendChild(row);
    toggle.addEventListener("click", () => {
      const open = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!open));
      body.hidden = open;
      if (onToggle) onToggle(key, !open);
    });
    section.append(toggle, body);
    wrap.appendChild(section);
  }
  container.appendChild(wrap);
}

/** 毕业页：fetch → 渲染。 */
export async function renderGraduationPage(container, ctx) {
  const body = pageShell(container, "毕业要求", "GRADUATION");
  showPageLoading(body, MESSAGES.loadingGraduation);
  try {
    const data = await ctx.fetchWithTimeout((signal) =>
      getGraduation(ctx.student, { signal }),
    );
    renderGraduation(body, data);
  } catch (error) {
    showPageError(body, error, () => renderGraduationPage(container, ctx));
  }
}

/** 毕业页完整渲染（纯函数，可单测）。 */
export function renderGraduation(container, data) {
  container.replaceChildren();
  const overviewTitle = document.createElement("h2");
  overviewTitle.className = "page-section";
  overviewTitle.textContent = "毕业要求总览";
  container.appendChild(overviewTitle);
  renderGraduationOverview(container, data);
  renderRequirementSections(container, data);
}

// ══════════════════════════════════════════════════════════════════
// 系统页（Commit 30 Step 8）—— 展示 Academic Copilot 本身
// 只读元数据（/api/system）：数据版本 / 数据来源 / 运行模式 /
// AI Agent / LLM / RAG / Vector DB 状态 + 已接入专业清单。
// 明确体现：Structured Academic Knowledge System，非 AI Agent 系统。
// ══════════════════════════════════════════════════════════════════

import { getSystem } from "../api.js";
import { kvGrid, pageShell, showPageError, showPageLoading } from "./common.js";

export const ARCHITECTURE_CHAIN = [
  "Knowledge Dataset",
  "Registry",
  "Release",
  "Gate",
  "Compile",
  "Kernel",
  "Academic View",
  "Web UI",
];

/** 架构链（CSS/SVG 竖直流向，只读展示）。 */
export function renderArchitecture(container) {
  const title = document.createElement("h2");
  title.className = "page-section";
  title.textContent = "系统架构";
  container.appendChild(title);
  const chain = document.createElement("ol");
  chain.className = "arch-chain";
  for (const node of ARCHITECTURE_CHAIN) {
    const item = document.createElement("li");
    item.className = "arch-node";
    item.textContent = node;
    chain.appendChild(item);
  }
  container.appendChild(chain);
}

/** 运行状态（模式 / AI / LLM / RAG…）。 */
export function renderStatus(container, data) {
  const title = document.createElement("h2");
  title.className = "page-section";
  title.textContent = "运行状态";
  container.appendChild(title);
  container.appendChild(
    kvGrid([
      ["数据版本", data.version || "暂无数据"],
      ["数据来源", data.source_note || "暂无数据"],
      ["运行模式", data.mode || "READ ONLY"],
      ["AI Agent", data.agent || "DISABLED"],
      ["LLM", data.llm || "DISABLED"],
      ["RAG", data.rag || "DISABLED"],
      ["Vector Database", data.vector_db || "DISABLED"],
    ]),
  );
}

/** 已接入专业清单（只读数据集元数据）。 */
export function renderMajors(container, majors) {
  const title = document.createElement("h2");
  title.className = "page-section";
  title.textContent = `已接入专业（${majors.length}）`;
  container.appendChild(title);
  if (!majors.length) {
    const empty = document.createElement("p");
    empty.className = "empty-panel";
    empty.textContent = "暂无结构化数据";
    container.appendChild(empty);
    return;
  }
  const list = document.createElement("ul");
  list.className = "major-list";
  for (const major of majors) {
    const item = document.createElement("li");
    item.className = "major-item mono";
    item.textContent = `${major.major_name} // ${major.major_code} // v${major.version}`;
    list.appendChild(item);
  }
  container.appendChild(list);
}

/** 系统页：fetch → 渲染。 */
export async function renderSystemPage(container, ctx) {
  const body = pageShell(container, "系统", "SYSTEM");
  showPageLoading(body, "正在读取系统信息……");
  try {
    const data = await ctx.fetchWithTimeout((signal) => getSystem(signal));
    renderSystem(body, data);
  } catch (error) {
    showPageError(body, error, () => renderSystemPage(container, ctx));
  }
}

/** 系统页完整渲染（纯函数，可单测）。 */
export function renderSystem(container, data) {
  container.replaceChildren();
  renderArchitecture(container);
  renderStatus(container, data);
  renderMajors(container, data.majors || []);
}

// ══════════════════════════════════════════════════════════════════
// 页面共用（Commit 30 Step 12/13）
// 每个页面：页头（中文标题 + HUD label）、Loading / Empty / Error / Retry。
// 错误提示不向用户暴露 traceback / 数据库文件路径 / Python 异常。
// ══════════════════════════════════════════════════════════════════

import { MESSAGES } from "../l10n.js";

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/** 页面骨架：返回 .page-body 容器。 */
export function pageShell(container, title, hud) {
  container.replaceChildren();
  const head = document.createElement("div");
  head.className = "page-head";
  head.innerHTML =
    `<h1>${escapeHtml(title)} <span class="hud-label">${escapeHtml(hud)}</span></h1>`;
  const body = document.createElement("div");
  body.className = "page-body";
  container.append(head, body);
  return body;
}

export function showPageLoading(container, message) {
  container.replaceChildren();
  const wrap = document.createElement("div");
  wrap.className = "state-placeholder";
  wrap.innerHTML =
    `<span class="spinner" aria-hidden="true"></span>` +
    `<span>${escapeHtml(message || MESSAGES.loading)}</span>`;
  container.appendChild(wrap);
}

export function showPageEmpty(container, message) {
  container.replaceChildren();
  const wrap = document.createElement("div");
  wrap.className = "empty-panel";
  wrap.textContent = message || MESSAGES.empty;
  container.appendChild(wrap);
}

export function showPageError(container, error, onRetry) {
  container.replaceChildren();
  const wrap = document.createElement("div");
  wrap.className = "error-panel";
  wrap.setAttribute("role", "alert");
  const code = (error && error.code) || "ERROR";
  const title = document.createElement("div");
  title.className = "error-code";
  title.textContent = `${MESSAGES.error} // ${code}`;
  const hint = document.createElement("p");
  hint.textContent = MESSAGES.errorHint;
  wrap.appendChild(title);
  wrap.appendChild(hint);
  if (typeof onRetry === "function") {
    const retry = document.createElement("button");
    retry.className = "retry-btn";
    retry.type = "button";
    retry.textContent = MESSAGES.retry;
    retry.addEventListener("click", onRetry);
    wrap.appendChild(retry);
  }
  container.appendChild(wrap);
}

/** 中文小表（kv 网格）。 */
export function kvGrid(entries) {
  const grid = document.createElement("div");
  grid.className = "kv-grid";
  for (const [key, value] of entries) {
    const item = document.createElement("div");
    item.className = "kv-item";
    const label = document.createElement("span");
    label.className = "kv-key";
    label.textContent = key;
    const valueEl = document.createElement("span");
    valueEl.className = "kv-value";
    valueEl.textContent = value;
    item.append(label, valueEl);
    grid.appendChild(item);
  }
  return grid;
}

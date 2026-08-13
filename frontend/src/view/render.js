// ══════════════════════════════════════════════════════════════════
// DOM 渲染（Commit 29 Step 4-6）
// 全部数据来自公开 Dashboard View Model（API 回声）——
// 本层只做展示组织，不计算任何学业指标。
// 每个渲染函数幂等：重复调用覆盖旧内容。
// ══════════════════════════════════════════════════════════════════

import {
  clampRatio,
  creditsView,
  formatCredits,
  formatGpa,
  formatPercent,
  gpaClassLabel,
} from "../format.js";
import { riskBadgeClass, riskMeta } from "../risk.js";
import { setRingProgress } from "../motion.js";

const $ = (id) => document.getElementById(id);

/** 学分分段条（未来感可视化，非 Bootstrap 进度条）。 */
export function buildSegBar(container, ratio, { count = 24, labeled = false } = {}) {
  const clamped = clampRatio(ratio);
  const filled = Math.round(clamped * count);
  container.replaceChildren();
  for (let i = 0; i < count; i += 1) {
    const seg = document.createElement("span");
    seg.className = "seg";
    if (i < filled) seg.classList.add("is-filled");
    container.appendChild(seg);
  }
  container.setAttribute("aria-valuenow", String(Math.round(clamped * 100)));
  if (labeled) {
    const label = document.createElement("span");
    label.className = "cell-caption";
    label.textContent = formatPercent(clamped);
    container.appendChild(label);
  }
  return filled;
}

// ── 1. Academic State（视觉中心）──────────────────────────

export function renderAcademicState(data) {
  const gpa = $("gpa-value");
  const gpaClass = $("gpa-class");
  if (gpa) gpa.textContent = formatGpa(data.gpa);
  if (gpaClass) gpaClass.textContent = gpaClassLabel(data.gpa_level);

  const risk = riskMeta(data.risk_level);
  const riskValue = $("risk-value");
  if (riskValue) {
    riskValue.textContent = risk.label;
    riskValue.className = `cell-value risk-label--${risk.tone}`;
  }
  const meter = $("risk-meter");
  if (meter) {
    meter.setAttribute("aria-label", `风险等级：${risk.label}`);
    const segments = meter.querySelectorAll(".risk-seg");
    segments.forEach((seg, index) => {
      seg.classList.toggle("is-active", index === risk.activeIndex);
    });
  }

  const credits = creditsView(data.credits);
  const creditsValue = $("credits-value");
  if (creditsValue) creditsValue.textContent = `${credits.completed} / ${credits.required}`;

  const ratio = clampRatio(data.completion_rate);
  const bar = $("credits-bar");
  if (bar) buildSegBar(bar, ratio, { count: 24 });
  const pct = $("credits-ring-pct");
  if (pct) pct.textContent = formatPercent(ratio);
  setRingProgress($("credits-ring-arc"), ratio);
}

// ── 2. Academic Identity ─────────────────────────────────

export function renderIdentity(data) {
  const set = (id, value) => {
    const el = $(id);
    if (el) el.textContent = value;
  };
  set("id-major", data.major || "—");
  set("id-code", data.major_code || "—");
  set("id-college", data.college || "—");
  set("id-degree", data.degree || "—");
  set("id-courses", String(data.course_count ?? "—"));
  set("id-total", formatCredits(data.total_credit));
  const status = $("identity-status");
  if (status) {
    status.textContent = data.academic_status || "UNKNOWN";
    status.className = `badge ${riskBadgeClass(data.risk_level)}`;
  }
}

// ── 3. Academic Progress（CURRICULUM）────────────────────

export function renderCurriculum(data) {
  const credits = creditsView(data.credits);
  const set = (id, value) => {
    const el = $(id);
    if (el) el.textContent = value;
  };
  set("cur-completed", credits.completed);
  set("cur-required", credits.required);
  set("cur-remaining", credits.remaining);
  const pct = formatPercent(clampRatio(data.completion_rate));
  set("cur-pct", pct);
  const bar = $("cur-bar");
  if (bar) buildSegBar(bar, clampRatio(data.completion_rate), { count: 24 });
}

// ── 4. Academic Plan ─────────────────────────────────────

export function renderPlanning(data) {
  const remaining = creditsView(data.credits).remaining;
  const el = $("plan-remaining");
  if (el) el.textContent = remaining;
  const actions = data.recommendations || [];
  const action = $("plan-action");
  if (action) {
    action.textContent = actions.length
      ? actions[0].text || "—"
      : "保持节奏（KEEP PACE）";
  }
  const note = $("plan-note");
  if (note) note.textContent = data.plan_summary || "";
}

// ── 5. Core Course Status（可展开，数据来自 API）─────────

export function renderCorePanel(data) {
  const explanations = data.explanations || [];
  const core = explanations.find((item) => item.type === "CORE_COURSE_MISSING");
  const missing = core && Array.isArray(core.evidence.missing_courses)
    ? core.evidence.missing_courses
    : [];
  const count = $("core-count");
  if (count) {
    count.textContent = `${String(missing.length).padStart(2, "0")} MISSING`;
    count.className = `badge ${missing.length ? "badge--danger" : "badge--success"}`;
  }
  const list = $("core-list");
  if (list) {
    list.replaceChildren();
    for (const course of missing) {
      const item = document.createElement("li");
      item.textContent = course;
      list.appendChild(item);
    }
  }
  return missing;
}

// ── 6. Explanation ───────────────────────────────────────

export function renderExplanations(data) {
  const list = $("explanation-list");
  const summary = $("explanation-summary");
  if (summary) summary.textContent = data.risk_summary || "";
  if (!list) return;
  list.replaceChildren();
  const items = data.explanations || [];
  items.forEach((item, index) => {
    const li = document.createElement("li");
    li.className = "expl-item";

    const head = document.createElement("div");
    head.className = "expl-head";
    const indexEl = document.createElement("span");
    indexEl.className = "expl-index";
    indexEl.textContent = `[${String(index + 1).padStart(2, "0")}]`;
    const typeEl = document.createElement("span");
    typeEl.className = "expl-type";
    typeEl.textContent = item.type || "";
    const titleEl = document.createElement("strong");
    titleEl.className = "expl-title";
    titleEl.textContent = item.title || "";
    head.append(indexEl, typeEl, titleEl);
    li.appendChild(head);

    if (item.description) {
      const desc = document.createElement("p");
      desc.className = "expl-desc";
      desc.textContent = item.description;
      li.appendChild(desc);
    }

    const evidence = item.evidence && typeof item.evidence === "object"
      ? Object.entries(item.evidence)
      : [];
    if (evidence.length) {
      const chips = document.createElement("div");
      chips.className = "expl-evidence";
      for (const [key, value] of evidence) {
        const keyChip = document.createElement("span");
        keyChip.className = "evidence-chip evidence-chip--key";
        keyChip.textContent = key;
        const valueChip = document.createElement("span");
        valueChip.className = "evidence-chip";
        valueChip.textContent = Array.isArray(value)
          ? `${value.length} ITEMS`
          : String(value);
        chips.append(keyChip, valueChip);
      }
      li.appendChild(chips);
    }

    if (item.rule) {
      const rule = document.createElement("div");
      rule.className = "expl-rule";
      rule.textContent = `RULE // ${item.rule}`;
      li.appendChild(rule);
    }

    list.appendChild(li);
  });
}

// ── 7. Footer / demo meta ────────────────────────────────

export function renderFooter(data) {
  const version = $("footer-version");
  if (version) version.textContent = `v${data.version || "2025"} // ONLINE`;
  const hash = $("footer-hash");
  if (hash) hash.textContent = data.dashboard_hash ? `HASH ${data.dashboard_hash}` : "";
}

export function renderDemoMeta(data) {
  const meta = $("demo-meta");
  if (!meta) return;
  const code = data.major_code || "--";
  meta.textContent = `${data.major || "--"} // ${code} // v${data.version || "2025"}`;
}

/** 全部视图一次渲染（幂等）。 */
export function renderDashboard(data) {
  renderAcademicState(data);
  renderIdentity(data);
  renderCurriculum(data);
  renderPlanning(data);
  renderCorePanel(data);
  renderExplanations(data);
  renderFooter(data);
  renderDemoMeta(data);
}

// ── Demo select ──────────────────────────────────────────

export function populateDemoSelect(select, students) {
  select.replaceChildren();
  for (const student of students) {
    const option = document.createElement("option");
    option.value = student.student_hash;
    option.textContent = `${student.major} // ${student.major_code} // ${student.label}`;
    select.appendChild(option);
  }
}

// ── 状态：loading / empty / error ────────────────────────

export function setStatusLine(message) {
  const line = $("status-line");
  if (line) line.textContent = message;
}

export function setSystemOnline(online) {
  const dot = $("status-dot");
  const status = $("system-status");
  if (dot) dot.classList.toggle("is-online", online);
  if (status) status.textContent = online ? "SYSTEM // ONLINE" : "SYSTEM // OFFLINE";
}

export function showLoading() {
  setStatusLine("INITIALIZING // SYNCHRONIZING ACADEMIC STATE");
  for (const id of ["gpa-value", "risk-value", "credits-value"]) {
    const el = $(id);
    if (el) {
      el.textContent = "--";
      el.classList.remove("skeleton");
    }
  }
  removeErrorPanel();
}

export function showEmpty() {
  setStatusLine("NO DATA // EMPTY VIEW MODEL");
}

export function showError(error, onRetry) {
  removeErrorPanel();
  const code = (error && error.code) || "ERROR";
  const detail = (error && error.detail) || String(error || "");
  setStatusLine(`ERROR // ${code} — ${detail}`);

  const panel = document.createElement("div");
  panel.className = "error-panel";
  panel.id = "error-panel";
  panel.setAttribute("role", "alert");
  const heading = document.createElement("div");
  heading.className = "error-code";
  heading.textContent = `SYSTEM FAULT // ${code}`;
  const body = document.createElement("p");
  body.textContent = detail;
  panel.appendChild(heading);
  panel.appendChild(body);
  if (typeof onRetry === "function") {
    const retry = document.createElement("button");
    retry.className = "retry-btn";
    retry.type = "button";
    retry.textContent = "RETRY // 重试";
    retry.addEventListener("click", onRetry);
    panel.appendChild(retry);
  }
  const shell = $("main") || document.body;
  const state = $("academic-state");
  shell.insertBefore(panel, state || shell.firstChild);
}

export function removeErrorPanel() {
  const panel = $("error-panel");
  if (panel) panel.remove();
}

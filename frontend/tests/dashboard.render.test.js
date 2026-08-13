// Dashboard Rendering（10 项）— Commit 29 Step 13
// render.js 渲染契约：Academic State 中心 + 身份 / 进度 / 规划 /
// 核心课程（可展开）/ 解释，全部来自 View Model（前端零计算）。

import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  renderAcademicState,
  renderCorePanel,
  renderCurriculum,
  renderDashboard,
  renderExplanations,
  renderIdentity,
  renderPlanning,
} from "../src/view/render.js";
import { demoData, mountShell } from "./helpers/dom.js";

beforeEach(() => {
  mountShell();
});

describe("dashboard rendering", () => {
  it("renders GPA value to 2 decimals from the view model", () => {
    renderAcademicState(demoData());
    expect(document.getElementById("gpa-value").textContent).toBe("2.75");
  });

  it("renders GPA classification label from backend gpa_level", () => {
    renderAcademicState(demoData());
    expect(document.getElementById("gpa-class").textContent).toBe("NORMAL");
  });

  it("renders risk label and lights the matching meter segment", () => {
    renderAcademicState(demoData({ risk_level: "HIGH" }));
    const value = document.getElementById("risk-value");
    const segments = document.querySelectorAll(".risk-seg");
    expect(value.textContent).toBe("HIGH");
    expect(value.classList.contains("risk-label--danger")).toBe(true);
    expect(segments[2].classList.contains("is-active")).toBe(true);
    expect(segments[0].classList.contains("is-active")).toBe(false);
  });

  it("renders credits as completed / required without recomputation", () => {
    renderAcademicState(demoData());
    expect(document.getElementById("credits-value").textContent).toBe("87.5 / 124.0");
  });

  it("renders completion ring offset and percent from completion_rate", () => {
    renderAcademicState(demoData({ completion_rate: 0.7056 }));
    const arc = document.getElementById("credits-ring-arc");
    expect(document.getElementById("credits-ring-pct").textContent).toBe("71%");
    expect(parseFloat(arc.style.strokeDashoffset)).toBeCloseTo(
      175.93 * (1 - 0.7056),
      1,
    );
  });

  it("fills the segmented progress bar proportionally", () => {
    renderAcademicState(demoData({ completion_rate: 0.5 }));
    const filled = document.querySelectorAll("#credits-bar .seg.is-filled").length;
    const total = document.querySelectorAll("#credits-bar .seg").length;
    expect(total).toBe(24);
    expect(filled).toBe(12);
  });

  it("renders academic identity fields", () => {
    renderIdentity(demoData());
    expect(document.getElementById("id-major").textContent).toBe("英语");
    expect(document.getElementById("id-code").textContent).toBe("050201");
    expect(document.getElementById("id-college").textContent).toBe("外国语学院");
    expect(document.getElementById("id-degree").textContent).toBe("文学学士");
    expect(document.getElementById("id-courses").textContent).toBe("109");
    expect(document.getElementById("id-total").textContent).toBe("124.0");
  });

  it("renders curriculum progress values and completion percent", () => {
    renderCurriculum(demoData());
    expect(document.getElementById("cur-completed").textContent).toBe("87.5");
    expect(document.getElementById("cur-required").textContent).toBe("124.0");
    expect(document.getElementById("cur-remaining").textContent).toBe("36.5");
    expect(document.getElementById("cur-pct").textContent).toBe("71%");
  });

  it("renders planning: remaining credits and first recommendation as next action", () => {
    renderPlanning(demoData());
    expect(document.getElementById("plan-remaining").textContent).toBe("36.5");
    expect(document.getElementById("plan-action").textContent).toContain("尚缺 36.5 学分");
    expect(document.getElementById("plan-note").textContent).toContain("缺失核心课程");
  });

  it("renders the core-course expandable panel from API evidence", () => {
    const missing = renderCorePanel(demoData());
    expect(missing).toEqual(["英语语法", "综合英语(1)"]);
    expect(document.getElementById("core-count").textContent).toBe("02 MISSING");
    expect(document.querySelectorAll("#core-list li").length).toBe(2);
  });

  it("renders explanation items with index, evidence chips and rule", () => {
    renderExplanations(demoData());
    const items = document.querySelectorAll(".expl-item");
    expect(items.length).toBe(2);
    expect(items[0].querySelector(".expl-index").textContent).toBe("[01]");
    expect(items[1].querySelector(".expl-index").textContent).toBe("[02]");
    expect(items[1].querySelector(".expl-title").textContent).toBe("缺失核心课程");
    expect(items[1].querySelectorAll(".evidence-chip").length).toBeGreaterThan(0);
    expect(items[0].querySelector(".expl-rule").textContent).toContain(
      "explanation.rules:credit_gap",
    );
  });

  it("renderDashboard is idempotent (re-render keeps data stable)", () => {
    renderDashboard(demoData());
    renderDashboard(demoData());
    expect(document.getElementById("gpa-value").textContent).toBe("2.75");
    expect(document.querySelectorAll(".expl-item").length).toBe(2);
  });

  it("renderDashboardPage wires the router context into the static dashboard", async () => {
    const { renderDashboardPage } = await import("../src/pages/dashboard.js");
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: vi.fn().mockResolvedValue({ ok: true, data: demoData() }),
    });
    const container = document.createElement("div");
    await renderDashboardPage(container, {
      student: "e3b8bdfe1d68a13a",
      fetchWithTimeout: (fn) => fn({}),
    });
    expect(document.getElementById("gpa-value").textContent).toBe("2.75");
    expect(document.getElementById("system-status").textContent).toBe("SYSTEM // ONLINE");
    expect(document.getElementById("status-line").textContent).toContain("视图哈希");
  });
});

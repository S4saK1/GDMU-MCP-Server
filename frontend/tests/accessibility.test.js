// Accessibility（5 项）— Commit 29 Step 13 / Step 11
// 语义化 HTML / 键盘焦点 / aria 契约 / prefers-reduced-motion / aria-live。
// 运行时断言走 happy-dom；静态契约直接检查源文件（防止回归）。

import { beforeEach, describe, expect, it } from "vitest";
import { runEntrance } from "../src/motion.js";
import { renderAcademicState, setStatusLine } from "../src/view/render.js";
import { demoData, mountShell, readSource } from "./helpers/dom.js";

const INDEX_HTML = readSource("index.html");
const BASE_CSS = readSource("styles/base.css");
const MOTION_CSS = readSource("styles/motion.css");

beforeEach(() => {
  document.documentElement.className = "";
  mountShell();
});

describe("accessibility", () => {
  it("index.html uses semantic landmarks and a skip link", () => {
    expect(INDEX_HTML).toMatch(/<header class="site-header"/);
    expect(INDEX_HTML).toMatch(/<nav class="main-nav"/);
    expect(INDEX_HTML).toMatch(/aria-label="主导航"/);
    expect(INDEX_HTML).toMatch(/<main class="shell"/);
    expect(INDEX_HTML).toMatch(/<footer class="site-footer"/);
    expect(INDEX_HTML).toMatch(/class="skip-link" href="#main"/);
    expect(INDEX_HTML).toMatch(/lang="zh-CN"/);
  });

  it("interactive controls carry aria state and progress bars are labelled", () => {
    expect(INDEX_HTML).toMatch(/id="core-toggle"[^>]*aria-expanded="false"/);
    expect(INDEX_HTML).toMatch(/aria-controls="core-body"/);
    expect(INDEX_HTML).toMatch(/role="img" aria-label="风险等级：待定"/);
    expect(INDEX_HTML).toMatch(/role="progressbar" aria-valuemin="0"/);
    expect(INDEX_HTML).toMatch(/role="status" aria-live="polite"/);
    expect(INDEX_HTML).toMatch(/aria-label="选择演示学生"/);
  });

  it("focus visibility is defined in the base stylesheet", () => {
    expect(BASE_CSS).toMatch(/:focus-visible\s*\{/);
    expect(BASE_CSS).toMatch(/outline/);
  });

  it("prefers-reduced-motion disables motion at runtime and in CSS", () => {
    // base.css 提供全局 reduce 媒体查询；motion.css 提供 JS 分支类
    expect(BASE_CSS).toMatch(/@media \(prefers-reduced-motion: reduce\)/);
    expect(MOTION_CSS).toMatch(/html\.motion-reduced/);
    // 运行时：模拟 reduce → runEntrance 立即完成，不加任何 stage
    window.matchMedia = () => ({ matches: true });
    runEntrance();
    const root = document.documentElement;
    expect(root.classList.contains("motion-reduced")).toBe(true);
    expect(root.classList.contains("motion-done")).toBe(true);
    expect(root.classList.contains("stage-state")).toBe(false);
  });

  it("status line is an aria-live region that announces updates", () => {
    setStatusLine("ONLINE // DATA SYNCHRONIZED");
    const line = document.getElementById("status-line");
    expect(line.getAttribute("role")).toBe("status");
    expect(line.getAttribute("aria-live")).toBe("polite");
    expect(line.textContent).toContain("ONLINE");
  });

  it("rendered data keeps text-based risk labels (not color-only)", () => {
    // 风险既有文字标签又有色彩/分段（避免纯颜色传达信息）
    expect(INDEX_HTML).toMatch(/id="risk-value"/);
    renderAcademicState(demoData({ risk_level: "HIGH" }));
    expect(document.getElementById("risk-value").textContent).toBe("HIGH");
  });
});

// Interaction（3 项）— Commit 30 Step 12
// 面板展开/折叠（aria-expanded）、Escape 关闭、Demo 学生切换。
// （导航 active 状态已由 router.js 管理，见 router.test.js。）

import { beforeEach, describe, expect, it, vi } from "vitest";
import { bindDemoSelect, bindPanelToggles } from "../src/interaction.js";

beforeEach(() => {
  document.body.innerHTML = `
    <div class="status-line" id="status-line" role="status" aria-live="polite"></div>
    <section class="panel" id="p1">
      <button class="panel-header panel-header--toggle" id="t1" type="button" aria-expanded="false" aria-controls="b1">
        CORE <span class="badge badge--danger" id="core-count">02 MISSING</span><span class="chevron">+</span>
      </button>
      <div class="panel-body panel-body--collapse" id="b1"><div><ul class="course-list" id="core-list"></ul></div></div>
    </section>
    <select id="demo-select"></select>
  `;
});

describe("interaction", () => {
  it("clicking the core toggle expands the panel and sets aria-expanded", () => {
    bindPanelToggles(document);
    const toggle = document.getElementById("t1");
    toggle.click();
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(toggle.closest(".panel").classList.contains("is-open")).toBe(true);
  });

  it("clicking the toggle again collapses the panel", () => {
    bindPanelToggles(document);
    const toggle = document.getElementById("t1");
    toggle.click();
    toggle.click();
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(toggle.closest(".panel").classList.contains("is-open")).toBe(false);
  });

  it("Escape closes open panels; demo select change fires callback", () => {
    bindPanelToggles(document);
    document.getElementById("t1").click();
    expect(document.getElementById("t1").getAttribute("aria-expanded")).toBe("true");

    const onChange = vi.fn();
    bindDemoSelect(document.getElementById("demo-select"), onChange);
    const select = document.getElementById("demo-select");
    select.innerHTML = '<option value="0b15863394cc9d1a">demo</option>';
    select.value = "0b15863394cc9d1a";
    select.dispatchEvent(new Event("change"));
    expect(onChange).toHaveBeenCalledWith("0b15863394cc9d1a");

    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(document.getElementById("t1").getAttribute("aria-expanded")).toBe("false");
  });
});

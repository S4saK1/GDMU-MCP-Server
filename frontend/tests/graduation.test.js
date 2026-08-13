// Graduation（12 项）— Commit 30 Step 7 / Step 16
// 毕业要求总览 + 培养要求（模块/必修/选修/实践/论文）可展开分区。
// 数据来自 /api/graduation（graduation.json 真实结构回声）。

import { beforeEach, describe, expect, it, vi } from "vitest";
import { MESSAGES } from "../src/l10n.js";
import {
  renderGraduation,
  renderGraduationPage,
  renderRequirementSections,
} from "../src/pages/graduation.js";

export const GRADUATION_FIXTURE = {
  major: "英语",
  major_code: "050201",
  version: "2025",
  total_credit: 124.0,
  source_type: "official",
  requirements: {
    required: { credits: 90.0 },
    elective: { credits: 34.0 },
    practice: { credits: 0.0 },
    thesis: { credits: 0 },
  },
  modules: [
    { module: "必修课", name: "必修课", type: "MANDATORY", required_credits: 90.0, course_count: 34 },
    { module: "选修课", name: "选修课", type: "OPTIONAL", required_credits: 34.0, course_count: 32 },
    { module: "专业方向选修课", name: "专业方向选修课", type: "TRACK", required_credits: 0.0, course_count: 38 },
    { module: "实践课程", name: "实践课程", type: "PRACTICE", required_credits: 0.0, course_count: 5 },
    { module: "证书", name: "证书", type: "CERTIFICATE", required_credits: 0.0, course_count: 0 },
  ],
  student: { completed_credits: 87.5, required_credits: 124.0, remaining_credits: 36.5 },
};

beforeEach(() => {
  document.body.innerHTML = "<main id='main'></main>";
});

describe("graduation page", () => {
  it("renders the overview title 毕业要求总览", () => {
    const container = document.createElement("div");
    renderGraduation(container, GRADUATION_FIXTURE);
    expect(container.textContent).toContain("毕业要求总览");
  });

  it("renders the three core metrics from the view model", () => {
    const container = document.createElement("div");
    renderGraduation(container, GRADUATION_FIXTURE);
    const text = container.textContent;
    expect(text).toContain("总学分要求");
    expect(text).toContain("已完成学分");
    expect(text).toContain("剩余学分");
    expect(text).toContain("124");
    expect(text).toContain("87.5");
    expect(text).toContain("36.5");
  });

  it("renders 暂无结构化数据 for missing metric values", () => {
    const container = document.createElement("div");
    renderGraduation(container, { ...GRADUATION_FIXTURE, student: {} });
    expect(container.textContent).toContain(MESSAGES.emptyStructure);
  });

  it("renders the 培养要求 section with a modules toggle", () => {
    const container = document.createElement("div");
    renderGraduation(container, GRADUATION_FIXTURE);
    const toggles = [...container.querySelectorAll(".requirement-toggle")];
    expect(toggles.length).toBe(5);
    expect(toggles[0].textContent).toContain("模块要求");
  });

  it("renders all five graduation modules in the module table", () => {
    const container = document.createElement("div");
    renderGraduation(container, GRADUATION_FIXTURE);
    const rows = container.querySelectorAll("#req-modules tbody tr");
    expect(rows.length).toBe(5);
    expect(rows[0].textContent).toContain("必修课");
    expect(rows[0].textContent).toContain("90");
  });

  it("renders requirement sections for required/elective/practice/thesis", () => {
    const container = document.createElement("div");
    renderGraduation(container, GRADUATION_FIXTURE);
    const text = container.textContent;
    expect(text).toContain("必修要求");
    expect(text).toContain("选修要求");
    expect(text).toContain("实践要求");
    expect(text).toContain("毕业论文要求");
  });

  it("expands the module section on click and updates aria-expanded", () => {
    const container = document.createElement("div");
    const onToggle = vi.fn();
    renderRequirementSections(container, GRADUATION_FIXTURE, { onToggle });
    const toggle = container.querySelector(".requirement-toggle");
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    expect(container.querySelector("#req-modules").hidden).toBe(true);
    toggle.click();
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(toggle.getAttribute("aria-controls")).toBe("req-modules");
    expect(container.querySelector("#req-modules").hidden).toBe(false);
    expect(onToggle).toHaveBeenCalledWith("modules", true);
  });

  it("collapses a requirement section on second click", () => {
    const container = document.createElement("div");
    renderRequirementSections(container, GRADUATION_FIXTURE);
    const toggle = container.querySelectorAll(".requirement-toggle")[1];
    toggle.click();
    toggle.click();
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
  });

  it("shows requirement credits after expanding (必修要求：90 学分)", () => {
    const container = document.createElement("div");
    renderRequirementSections(container, GRADUATION_FIXTURE);
    const toggles = [...container.querySelectorAll(".requirement-toggle")];
    const requiredToggle = toggles.find((t) => t.textContent.includes("必修要求"));
    requiredToggle.click();
    expect(requiredToggle.parentElement.textContent).toContain("必修要求：90 学分");
  });

  it("renders 暂无结构化数据 for a missing requirement key", () => {
    const container = document.createElement("div");
    const data = {
      ...GRADUATION_FIXTURE,
      requirements: { required: { credits: 90.0 } }, // 缺少 elective/practice/thesis
    };
    renderRequirementSections(container, data);
    expect(container.textContent).toContain(MESSAGES.emptyStructure);
  });

  it("renderGraduationPage fetches and renders into the page shell", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: vi.fn().mockResolvedValue({ ok: true, data: GRADUATION_FIXTURE }),
    });
    await renderGraduationPage(container, {
      student: "e3b8bdfe1d68a13a",
      fetchWithTimeout: (fn) => fn({}),
    });
    expect(container.querySelector("h1").textContent).toContain("毕业要求");
    expect(container.textContent).toContain("总学分要求");
  });

  it("renderGraduationPage shows error + retry on failure", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 404,
      json: vi.fn().mockResolvedValue({ ok: false, error: { code: "STUDENT_NOT_FOUND" } }),
    });
    await renderGraduationPage(container, { student: "x", fetchWithTimeout: (fn) => fn({}) });
    expect(container.textContent).toContain("无法读取学业数据");
    expect(container.querySelector(".retry-btn")).not.toBeNull();
  });
});

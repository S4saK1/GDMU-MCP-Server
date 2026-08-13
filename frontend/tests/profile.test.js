// Profile（11 项）— Commit 30 Step 5 / Step 16
// 专业信息 + 培养模块表：全部来自 /api/profile（真实 Dataset 回声）。

import { beforeEach, describe, expect, it, vi } from "vitest";
import { MESSAGES } from "../src/l10n.js";
import { formatProfileValue, renderProfile, renderProfilePage } from "../src/pages/profile.js";
import { pageShell } from "../src/pages/common.js";

export const PROFILE_FIXTURE = {
  major: "英语",
  major_code: "050201",
  college: "外国语学院",
  degree: "文学学士",
  duration: 4,
  version: "2025",
  academic_year: "2025",
  total_credit: 124.0,
  course_count: 109,
  source_type: "official",
  source_note: "广东医科大学公开培养方案整理",
  modules: [
    { module: "必修课", name: "必修课", type: "MANDATORY", required_credits: 90.0, course_count: 34 },
    { module: "选修课", name: "选修课", type: "OPTIONAL", required_credits: 34.0, course_count: 32 },
    { module: "专业方向选修课", name: "专业方向选修课", type: "TRACK", required_credits: 0.0, course_count: 38 },
    { module: "实践课程", name: "实践课程", type: "PRACTICE", required_credits: 0.0, course_count: 5 },
    { module: "证书", name: "证书", type: "CERTIFICATE", required_credits: 0.0, course_count: 0 },
  ],
  requirements: {
    required: { credits: 90.0 },
    elective: { credits: 34.0 },
    practice: { credits: 0.0 },
    thesis: { credits: 0 },
  },
};

beforeEach(() => {
  document.body.innerHTML = "<main id='main'></main>";
});

describe("profile page", () => {
  it("renders the major name in the overview grid", () => {
    const container = document.createElement("div");
    renderProfile(container, PROFILE_FIXTURE);
    expect(container.textContent).toContain("英语");
  });

  it("renders major code, college, degree, duration, version, credits, course count", () => {
    const container = document.createElement("div");
    renderProfile(container, PROFILE_FIXTURE);
    const text = container.textContent;
    expect(text).toContain("050201");
    expect(text).toContain("外国语学院");
    expect(text).toContain("文学学士");
    expect(text).toContain("4 年");
    expect(text).toContain("2025");
    expect(text).toContain("124");
    expect(text).toContain("109");
  });

  it("renders all five modules as table rows (real dataset, no fabrication)", () => {
    const container = document.createElement("div");
    renderProfile(container, PROFILE_FIXTURE);
    const rows = container.querySelectorAll("table tbody tr");
    expect(rows.length).toBe(5);
    expect(rows[0].textContent).toContain("必修课");
  });

  it("maps module types to Chinese labels", () => {
    const container = document.createElement("div");
    renderProfile(container, PROFILE_FIXTURE);
    const text = container.textContent;
    expect(text).toContain("必修");
    expect(text).toContain("选修");
    expect(text).toContain("方向选修");
    expect(text).toContain("实践");
    expect(text).toContain("证书");
  });

  it("shows required credits and course counts per module", () => {
    const container = document.createElement("div");
    renderProfile(container, PROFILE_FIXTURE);
    const rows = container.querySelectorAll("table tbody tr");
    expect(rows[0].textContent).toContain("90");
    expect(rows[0].textContent).toContain("34");
    expect(rows[2].textContent).toContain("38");
  });

  it("shows the dataset source note", () => {
    const container = document.createElement("div");
    renderProfile(container, PROFILE_FIXTURE);
    expect(container.textContent).toContain("广东医科大学");
  });

  it("renders 暂无结构化数据 when the dataset has no modules", () => {
    const container = document.createElement("div");
    renderProfile(container, { ...PROFILE_FIXTURE, modules: [] });
    expect(container.textContent).toContain(MESSAGES.emptyStructure);
  });

  it("formatProfileValue falls back to 暂无数据 for missing fields", () => {
    expect(formatProfileValue(null)).toBe("暂无数据");
    expect(formatProfileValue(undefined)).toBe("暂无数据");
    expect(formatProfileValue("")).toBe("暂无数据");
    expect(formatProfileValue(124)).toBe(124);
  });

  it("renderProfilePage fetches and renders into the page shell", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: vi.fn().mockResolvedValue({ ok: true, data: PROFILE_FIXTURE }),
    });
    await renderProfilePage(container, {
      student: "e3b8bdfe1d68a13a",
      fetchWithTimeout: (fn) => fn({}),
    });
    expect(container.querySelector("h1").textContent).toContain("专业信息");
    expect(container.textContent).toContain("外国语学院");
  });

  it("renderProfilePage shows an error panel with retry on failure", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      json: vi.fn().mockResolvedValue({ ok: false, error: { code: "INTERNAL_ERROR" } }),
    });
    await renderProfilePage(container, { student: "x", fetchWithTimeout: (fn) => fn({}) });
    expect(container.textContent).toContain("无法读取学业数据");
    expect(container.querySelector(".retry-btn")).not.toBeNull();
  });

  it("pageShell builds a Chinese page header with HUD label", () => {
    const container = document.createElement("div");
    const body = pageShell(container, "专业信息", "ACADEMIC PROFILE");
    expect(container.querySelector("h1").textContent).toContain("专业信息");
    expect(container.querySelector("h1").textContent).toContain("ACADEMIC PROFILE");
    expect(body.classList.contains("page-body")).toBe(true);
  });
});

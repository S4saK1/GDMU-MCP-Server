// Courses（17 项）— Commit 30 Step 6 / Step 16
// 搜索 / 模块 / 类型 / 学期过滤（前端只做展示过滤）、课程详情。
// 数据全部来自 /api/courses；前端不重新计算课程属性、不写入。

import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  courseFacets,
  filterCourses,
  formatSemester,
  renderCourseDetail,
  renderCourseList,
  renderCoursesApp,
} from "../src/pages/courses.js";
import { MESSAGES } from "../src/l10n.js";

export const COURSES_FIXTURE = {
  major: "英语",
  major_code: "050201",
  version: "2025",
  count: 6,
  courses: [
    { id: "ENG001", name: "中国文化概要", credits: 2.0, semester: null, type: "required", module: "必修课" },
    { id: "ENG016", name: "综合英语（Ⅰ）", credits: 3.5, semester: 1, type: "required", module: "必修课" },
    { id: "ENG017", name: "综合英语（Ⅱ）", credits: 4.0, semester: 2, type: "required", module: "必修课" },
    { id: "ENG101", name: "英语演讲与辩论", credits: 1.5, semester: null, type: "elective", module: "选修课" },
    { id: "ENG202", name: "医学英语翻译", credits: 2.0, semester: 5, type: "track", module: "专业方向选修课" },
    { id: "ENG300", name: "毕业实习", credits: 12.0, semester: null, type: "practice", module: "实践课程" },
  ],
};

beforeEach(() => {
  document.body.innerHTML = "<main id='main'></main>";
});

describe("course facets", () => {
  it("extracts distinct modules sorted", () => {
    expect(courseFacets(COURSES_FIXTURE.courses).modules).toEqual([
      "专业方向选修课", "实践课程", "必修课", "选修课",
    ]);
  });

  it("extracts distinct types sorted", () => {
    expect(courseFacets(COURSES_FIXTURE.courses).types).toEqual([
      "elective", "practice", "required", "track",
    ]);
  });

  it("extracts distinct semesters excluding null", () => {
    expect(courseFacets(COURSES_FIXTURE.courses).semesters).toEqual([1, 2, 5]);
  });
});

describe("course filtering (display only)", () => {
  it("searches by course name", () => {
    const result = filterCourses(COURSES_FIXTURE.courses, { q: "综合英语" });
    expect(result.map((c) => c.id)).toEqual(["ENG016", "ENG017"]);
  });

  it("searches by course id", () => {
    const result = filterCourses(COURSES_FIXTURE.courses, { q: "eng101" });
    expect(result.map((c) => c.id)).toEqual(["ENG101"]);
  });

  it("filters by module", () => {
    const result = filterCourses(COURSES_FIXTURE.courses, { module: "必修课" });
    expect(result.every((c) => c.module === "必修课")).toBe(true);
    expect(result.length).toBe(3);
  });

  it("filters by type", () => {
    const result = filterCourses(COURSES_FIXTURE.courses, { type: "elective" });
    expect(result.map((c) => c.id)).toEqual(["ENG101"]);
  });

  it("filters by semester", () => {
    const result = filterCourses(COURSES_FIXTURE.courses, { semester: "1" });
    expect(result.map((c) => c.id)).toEqual(["ENG016"]);
  });

  it("combines search, module and type filters", () => {
    const result = filterCourses(COURSES_FIXTURE.courses, {
      q: "英语",
      module: "必修课",
      type: "required",
    });
    expect(result.map((c) => c.id)).toEqual(["ENG016", "ENG017"]);
  });

  it("empty query returns all courses", () => {
    expect(filterCourses(COURSES_FIXTURE.courses, { q: "" })).toHaveLength(6);
  });

  it("no match returns an empty list", () => {
    expect(filterCourses(COURSES_FIXTURE.courses, { q: "不存在的课程" })).toEqual([]);
  });

  it("does not mutate the source course data", () => {
    const snapshot = JSON.stringify(COURSES_FIXTURE.courses);
    filterCourses(COURSES_FIXTURE.courses, { q: "综合英语", module: "必修课" });
    expect(JSON.stringify(COURSES_FIXTURE.courses)).toBe(snapshot);
  });
});

describe("course rendering", () => {
  it("formats null semester as 暂无数据", () => {
    expect(formatSemester(null)).toBe("暂无数据");
    expect(formatSemester(1)).toBe("1");
  });

  it("renders course table rows with Chinese type labels", () => {
    const container = document.createElement("div");
    renderCourseList(container, COURSES_FIXTURE.courses, () => {});
    const rows = container.querySelectorAll("tbody tr");
    expect(rows.length).toBe(6);
    expect(rows[0].textContent).toContain("中国文化概要");
    expect(rows[0].textContent).toContain("必修");
    expect(rows[0].textContent).toContain("暂无数据");
  });

  it("renders empty state when no courses match", () => {
    const container = document.createElement("div");
    renderCourseList(container, [], () => {});
    expect(container.textContent).toContain(MESSAGES.emptyCourses);
  });

  it("course row button opens detail with the course payload", () => {
    const container = document.createElement("div");
    const onOpen = vi.fn();
    renderCourseList(container, [COURSES_FIXTURE.courses[0]], onOpen);
    container.querySelector(".course-open").click();
    expect(onOpen).toHaveBeenCalledWith(COURSES_FIXTURE.courses[0]);
  });

  it("renders course detail fields and 暂无数据 for missing semester", () => {
    const container = document.createElement("div");
    const onClose = vi.fn();
    renderCourseDetail(container, COURSES_FIXTURE.courses[0], onClose);
    const text = container.textContent;
    expect(text).toContain("课程详情");
    expect(text).toContain("中国文化概要");
    expect(text).toContain("ENG001");
    expect(text).toContain("2");
    expect(text).toContain("暂无数据");
    expect(text).toContain("必修课");
    container.querySelector(".detail-close").click();
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("renderCoursesApp wires search input to live filtering", () => {
    const container = document.createElement("div");
    renderCoursesApp(container, COURSES_FIXTURE);
    const input = container.querySelector("#course-search");
    input.value = "综合英语";
    input.dispatchEvent(new Event("input"));
    expect(container.querySelectorAll("tbody tr").length).toBe(2);
    expect(container.querySelector(".course-count").textContent).toBe("共 2 门课程");
  });

  it("renderCoursesApp wires module filter to live filtering", () => {
    const container = document.createElement("div");
    renderCoursesApp(container, COURSES_FIXTURE);
    const select = container.querySelector("#course-module");
    select.value = "选修课";
    select.dispatchEvent(new Event("change"));
    expect(container.querySelectorAll("tbody tr").length).toBe(1);
  });

  it("opening a detail from the list renders the detail panel", () => {
    const container = document.createElement("div");
    const onDetailOpen = vi.fn();
    renderCoursesApp(container, COURSES_FIXTURE, { onDetailOpen });
    container.querySelector(".course-open").click();
    expect(container.querySelector(".course-detail")).not.toBeNull();
    expect(container.querySelector(".course-detail").textContent).toContain("中国文化概要");
    expect(onDetailOpen).toHaveBeenCalledTimes(1);
  });

  it("closing the detail panel removes it", () => {
    const container = document.createElement("div");
    const onDetailClose = vi.fn();
    renderCoursesApp(container, COURSES_FIXTURE, { onDetailClose });
    container.querySelector(".course-open").click();
    container.querySelector(".detail-close").click();
    expect(container.querySelector(".course-detail")).toBeNull();
    expect(onDetailClose).toHaveBeenCalledTimes(1);
  });
});

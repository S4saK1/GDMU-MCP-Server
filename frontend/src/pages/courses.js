// ══════════════════════════════════════════════════════════════════
// 课程页（Commit 30 Step 6）—— 搜索 / 过滤 / 详情
// 数据全部来自 /api/courses（真实 Knowledge Dataset，109 门）；
// 前端**只做展示过滤**（搜索作用于已有字段，不修改数据、无写入）；
// 课程属性不重新计算；字段缺失 → 「暂无数据」，不猜测。
// ══════════════════════════════════════════════════════════════════

import { getCourses } from "../api.js";
import { COURSE_TYPE_LABELS, MESSAGES, courseTypeLabel } from "../l10n.js";
import {
  escapeHtml,
  pageShell,
  showPageError,
  showPageLoading,
} from "./common.js";

export const COURSE_FILTERS = { q: "", module: "all", type: "all", semester: "all" };

/** 课程列表 → 过滤 facet（模块 / 类型 / 学期，全部来自已有字段）。 */
export function courseFacets(courses) {
  const modules = new Set();
  const types = new Set();
  const semesters = new Set();
  for (const course of courses || []) {
    if (course.module) modules.add(course.module);
    if (course.type) types.add(course.type);
    if (course.semester !== null && course.semester !== undefined) {
      semesters.add(course.semester);
    }
  }
  return {
    modules: [...modules].sort(),
    types: [...types].sort(),
    semesters: [...semesters].sort((a, b) => a - b),
  };
}

/** 展示层过滤：搜索（名称/ID）+ 模块 + 类型 + 学期（不修改数据）。 */
export function filterCourses(courses, filters) {
  const q = String(filters.q || "").trim().toLowerCase();
  return (courses || []).filter((course) => {
    if (filters.module && filters.module !== "all" && course.module !== filters.module) {
      return false;
    }
    if (filters.type && filters.type !== "all" && course.type !== filters.type) {
      return false;
    }
    if (
      filters.semester !== undefined &&
      filters.semester !== null &&
      filters.semester !== "" &&
      filters.semester !== "all" &&
      String(course.semester ?? "") !== String(filters.semester)
    ) {
      return false;
    }
    if (q) {
      const haystack = `${course.name || ""} ${course.id || ""}`.toLowerCase();
      if (!haystack.includes(q)) return false;
    }
    return true;
  });
}

export function formatSemester(semester) {
  return semester === null || semester === undefined ? "暂无数据" : String(semester);
}

function option(value, label, selected) {
  const el = document.createElement("option");
  el.value = value;
  el.textContent = label;
  if (selected) el.selected = true;
  return el;
}

function selectElement(id, labelText) {
  const wrap = document.createElement("div");
  wrap.className = "filter-field";
  const label = document.createElement("label");
  label.htmlFor = id;
  label.textContent = labelText;
  const select = document.createElement("select");
  select.id = id;
  select.className = "demo-select";
  wrap.append(label, select);
  return { wrap, select };
}

/** 课程行（table 行 / mobile card 二合一，按钮语义 → 键盘可访问）。 */
function courseRow(course, onOpen) {
  const row = document.createElement("tr");
  row.className = "course-row";
  const cells = [
    course.name || "—",
    String(course.credits ?? "—"),
    formatSemester(course.semester),
    courseTypeLabel(course.type),
    course.module || "—",
  ];
  const buttonCell = document.createElement("td");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "course-open";
  button.textContent = course.name || course.id || "—";
  button.setAttribute("aria-label", `查看课程详情：${course.name || course.id}`);
  button.addEventListener("click", () => onOpen(course));
  buttonCell.appendChild(button);
  row.appendChild(buttonCell);
  for (const cell of cells.slice(1)) {
    const td = document.createElement("td");
    td.textContent = cell;
    row.appendChild(td);
  }
  return row;
}

/** 课程列表渲染（表 + 空态）。 */
export function renderCourseList(container, courses, onOpen) {
  container.replaceChildren();
  if (!courses.length) {
    const empty = document.createElement("p");
    empty.className = "empty-panel";
    empty.textContent = MESSAGES.emptyCourses;
    container.appendChild(empty);
    return;
  }
  const table = document.createElement("table");
  table.className = "data-table course-table";
  table.setAttribute("aria-label", "课程列表");
  const thead = document.createElement("thead");
  thead.innerHTML =
    "<tr><th scope='col'>课程名称</th><th scope='col'>学分</th>" +
    "<th scope='col'>学期</th><th scope='col'>类型</th><th scope='col'>模块</th></tr>";
  table.appendChild(thead);
  const tbody = document.createElement("tbody");
  for (const course of courses) tbody.appendChild(courseRow(course, onOpen));
  table.appendChild(tbody);
  container.appendChild(table);
}

/** 课程详情面板（字段缺失 → 暂无数据）。 */
export function renderCourseDetail(container, course, onClose) {
  container.replaceChildren();
  const panel = document.createElement("section");
  panel.className = "course-detail";
  panel.setAttribute("aria-label", "课程详情");
  const head = document.createElement("div");
  head.className = "panel-header";
  const title = document.createElement("span");
  title.className = "panel-title";
  title.textContent = "课程详情";
  const close = document.createElement("button");
  close.type = "button";
  close.className = "detail-close";
  close.textContent = "关闭 ×";
  close.setAttribute("aria-label", "关闭课程详情");
  close.addEventListener("click", onClose);
  head.append(title, close);
  panel.appendChild(head);

  const rows = [
    ["课程名称", course.name],
    ["课程 ID", course.id],
    ["学分", course.credits],
    ["学期", course.semester],
    ["课程类型", courseTypeLabel(course.type)],
    ["所属模块", course.module],
  ];
  const grid = document.createElement("div");
  grid.className = "kv-grid";
  for (const [key, value] of rows) {
    const item = document.createElement("div");
    item.className = "kv-item";
    const label = document.createElement("span");
    label.className = "kv-key";
    label.textContent = key;
    const valueEl = document.createElement("span");
    valueEl.className = "kv-value";
    valueEl.textContent =
      value === null || value === undefined || value === "" ? "暂无数据" : String(value);
    item.append(label, valueEl);
    grid.appendChild(item);
  }
  panel.appendChild(grid);
  container.appendChild(panel);
}

/** 课程页：fetch → 渲染 → 绑定搜索/过滤/详情交互。 */
export async function renderCoursesPage(container, ctx) {
  const body = pageShell(container, "课程", "COURSES");
  showPageLoading(body, MESSAGES.loadingCourses);
  let data;
  try {
    data = await ctx.fetchWithTimeout((signal) =>
      getCourses(ctx.student, { signal }),
    );
  } catch (error) {
    showPageError(body, error, () => renderCoursesPage(container, ctx));
    return;
  }
  renderCoursesApp(body, data, ctx);
}

/** 课程应用（过滤器 + 列表 + 详情；状态本地化，可单测）。 */
export function renderCoursesApp(container, data, ctx = {}) {
  const courses = data.courses || [];
  const facets = courseFacets(courses);
  const state = { ...COURSE_FILTERS };

  container.replaceChildren();
  const bar = document.createElement("div");
  bar.className = "course-toolbar";
  bar.innerHTML =
    `<label class="filter-field search-field" for="course-search">搜索课程</label>` +
    `<input id="course-search" class="course-search" type="search" ` +
    `placeholder="${escapeHtml(MESSAGES.searchPlaceholder)}" aria-label="搜索课程">`;
  const searchInput = bar.querySelector("#course-search");

  const moduleField = selectElement("course-module", "模块");
  moduleField.select.appendChild(option("all", `全部模块`, true));
  for (const m of facets.modules) moduleField.select.appendChild(option(m, m));
  bar.appendChild(moduleField.wrap);

  const typeField = selectElement("course-type", "类型");
  typeField.select.appendChild(option("all", "全部类型", true));
  for (const t of facets.types) {
    typeField.select.appendChild(
      option(t, COURSE_TYPE_LABELS[t] || t),
    );
  }
  bar.appendChild(typeField.wrap);

  const semesterField = selectElement("course-semester", "学期");
  semesterField.select.appendChild(option("all", "全部学期", true));
  for (const s of facets.semesters) {
    semesterField.select.appendChild(option(String(s), `第 ${s} 学期`));
  }
  bar.appendChild(semesterField.wrap);
  container.appendChild(bar);

  const count = document.createElement("p");
  count.className = "course-count mono";
  count.setAttribute("aria-live", "polite");
  container.appendChild(count);

  const listWrap = document.createElement("div");
  listWrap.className = "course-list-wrap";
  container.appendChild(listWrap);

  const detailWrap = document.createElement("div");
  detailWrap.className = "course-detail-wrap";
  container.appendChild(detailWrap);

  const apply = () => {
    const filtered = filterCourses(courses, state);
    count.textContent = `共 ${filtered.length} 门课程`;
    renderCourseList(listWrap, filtered, (course) => {
      renderCourseDetail(detailWrap, course, closeDetail);
      if (ctx.onDetailOpen) ctx.onDetailOpen(course);
    });
    if (ctx.onCountChange) ctx.onCountChange(filtered.length);
  };
  const closeDetail = () => {
    detailWrap.replaceChildren();
    if (ctx.onDetailClose) ctx.onDetailClose();
  };

  searchInput.addEventListener("input", (event) => {
    state.q = event.target.value;
    apply();
  });
  moduleField.select.addEventListener("change", (event) => {
    state.module = event.target.value;
    apply();
  });
  typeField.select.addEventListener("change", (event) => {
    state.type = event.target.value;
    apply();
  });
  semesterField.select.addEventListener("change", (event) => {
    state.semester = event.target.value;
    apply();
  });
  document.addEventListener("keydown", function onKey(event) {
    if (event.key === "Escape") {
      closeDetail();
      document.removeEventListener("keydown", onKey);
    }
  });

  apply();
  return { state, facets, apply, closeDetail };
}

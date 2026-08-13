// ══════════════════════════════════════════════════════════════════
// App 入口（Commit 30）
// AppShell：Header / Navigation / Page Container / Status Bar / Footer。
// Hash Router 驱动 5 个只读页面；演示模式加载 fixture 学生。
// Web UI 是 **presentation layer**：所有指标来自 /api/* 回声，
// 不含任何业务逻辑 / 计算。
// ══════════════════════════════════════════════════════════════════

import { getStudents } from "./api.js";
import { bindDemoSelect, bindPanelToggles } from "./interaction.js";
import { runEntrance } from "./motion.js";
import * as router from "./router.js";
import * as render from "./view/render.js";
import { renderCoursesPage } from "./pages/courses.js";
import { renderDashboardPage } from "./pages/dashboard.js";
import { renderGraduationPage } from "./pages/graduation.js";
import { renderProfilePage } from "./pages/profile.js";
import { renderSystemPage } from "./pages/system.js";

const REQUEST_TIMEOUT_MS = 15000;

/** 带超时的 fetch 包装（abort → api.js 映射为 DashboardError("TIMEOUT")）。 */
function withTimeout(fetcher) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  return fetcher(controller.signal).finally(() => window.clearTimeout(timer));
}

const PAGES = {
  dashboard: renderDashboardPage,
  profile: renderProfilePage,
  courses: renderCoursesPage,
  graduation: renderGraduationPage,
  system: renderSystemPage,
};

let currentStudent = "";
let activeRoute = router.DEFAULT_ROUTE;

function pageContext() {
  return { student: currentStudent, fetchWithTimeout: withTimeout };
}

async function renderRoute(route) {
  activeRoute = route;
  router.activatePage(route);
  router.syncNav(document.getElementById("main-nav"), route);
  const container = document.getElementById(`page-${route}`);
  const page = PAGES[route];
  if (page && container) {
    await page(container, pageContext());
  }
}

async function boot() {
  bindPanelToggles();

  // 演示模式：fixture 学生清单（仅 student_hash，无真实个人信息）
  let students = [];
  try {
    const payload = await withTimeout((signal) => getStudents(signal));
    students = payload.students || [];
    render.populateDemoSelect(document.getElementById("demo-select"), students);
  } catch (error) {
    render.showError(error, () => boot());
    return;
  }
  if (!students.length) {
    render.showEmpty();
    return;
  }

  currentStudent = students[0].student_hash;
  bindDemoSelect(document.getElementById("demo-select"), async (hash) => {
    currentStudent = hash;
    await renderRoute(activeRoute);
  });

  router.onRouteChange((route) => renderRoute(route));
  await renderRoute(router.currentRoute());
  runEntrance();
}

boot();

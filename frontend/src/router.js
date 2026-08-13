// ══════════════════════════════════════════════════════════════════
// Hash Router（Commit 30 Step 3）
// 原生 hash 路由：#/dashboard | #/profile | #/courses | #/graduation | #/system
// 无 React：Vanilla JS，与 Commit 29 视觉语言一致。
// ══════════════════════════════════════════════════════════════════

export const ROUTES = ["dashboard", "profile", "courses", "graduation", "system"];

export const DEFAULT_ROUTE = "dashboard";

/** location.hash → 路由名（未知/空 → dashboard）。 */
export function parseHash(hash) {
  const name = String(hash || "")
    .replace(/^#\/?/, "")
    .split("?")[0]
    .split("#")[0]
    .trim();
  return ROUTES.includes(name) ? name : DEFAULT_ROUTE;
}

/** 当前路由。 */
export function currentRoute() {
  return parseHash(window.location.hash);
}

/** 编程式导航（hash 相同则不触发 hashchange，直接返回当前路由）。 */
export function navigate(route) {
  const target = ROUTES.includes(route) ? route : DEFAULT_ROUTE;
  if (currentRoute() !== target) {
    window.location.hash = `/${target}`;
  }
  return target;
}

/** 订阅 hashchange（返回解绑函数）。 */
export function onRouteChange(handler) {
  const listener = () => handler(currentRoute());
  window.addEventListener("hashchange", listener);
  return () => window.removeEventListener("hashchange", listener);
}

/** 同步导航 active 状态（data-route 匹配当前路由）。 */
export function syncNav(nav, route) {
  if (!nav) return;
  nav.querySelectorAll("[data-route]").forEach((item) => {
    item.classList.toggle("is-active", item.dataset.route === route);
  });
}

/** 显示指定页面容器，隐藏其余（hidden 属性）。 */
export function activatePage(route) {
  document.querySelectorAll(".page").forEach((page) => {
    const isTarget = page.dataset.page === route;
    page.hidden = !isTarget;
  });
  window.scrollTo(0, 0);
}

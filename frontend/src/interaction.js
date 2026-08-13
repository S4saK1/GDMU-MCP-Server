// ══════════════════════════════════════════════════════════════════
// 交互（Commit 30）
// 面板展开/折叠（aria-expanded + Escape 关闭）、Demo 学生切换。
// 导航 active 状态由 router.js 统一管理（hash 路由驱动）。
// 键盘：原生 button/a 焦点 + Enter/Space；Escape 关闭展开面板 / 详情。
// ══════════════════════════════════════════════════════════════════

/** 面板展开/折叠：绑定 .panel-header--toggle；Escape 关闭全部。 */
export function bindPanelToggles(scope = document) {
  const open = new Set();
  const closeAll = () => {
    for (const panel of open) {
      const toggle = panel.querySelector(".panel-header--toggle");
      if (toggle) toggle.setAttribute("aria-expanded", "false");
      panel.classList.remove("is-open");
    }
    open.clear();
  };
  const toggles = scope.querySelectorAll(".panel-header--toggle");
  toggles.forEach((toggle) => {
    toggle.addEventListener("click", () => {
      const panel = toggle.closest(".panel");
      if (!panel) return;
      const isOpen = panel.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", String(isOpen));
      if (isOpen) {
        open.add(panel);
      } else {
        open.delete(panel);
      }
    });
  });
  const onKeyDown = (event) => {
    if (event.key === "Escape") closeAll();
  };
  document.addEventListener("keydown", onKeyDown);
  return { closeAll, open };
}

/** Demo 学生切换：select change → 回调（student_hash）。 */
export function bindDemoSelect(select, onChange) {
  if (!select) return () => {};
  const handler = () => {
    if (onChange) onChange(select.value);
  };
  select.addEventListener("change", handler);
  return handler;
}

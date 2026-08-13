// ══════════════════════════════════════════════════════════════════
// 入场编排（Commit 29 Step 7）
// background fade → system init → academic state（SVG 环绘制）
// → metrics reveal → panels settle；总时长 ~1.35s < 1.5s。
// 现代 Web 原则：不做 Flash intro、不阻塞操作、无大型循环动画。
// prefers-reduced-motion: reduce → 全部瞬间完成（CSS 兜底 + JS 分支）。
// ══════════════════════════════════════════════════════════════════

const RING_CIRCUMFERENCE = 175.93;

export function prefersReducedMotion() {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

/**
 * 运行入场编排（幂等：已 motion-done 则跳过）。
 * - 无 JS 环境：不添加 html.motion → 元素全部默认可见（渐进增强）。
 * - reduced-motion：直接标记完成，不播放任何阶段。
 */
export function runEntrance() {
  const root = document.documentElement;
  if (root.classList.contains("motion-done")) return;
  root.classList.add("motion");
  if (prefersReducedMotion()) {
    root.classList.add("motion-reduced", "motion-done");
    return;
  }
  const steps = [
    ["stage-bg", 0],
    ["stage-init", 140],
    ["stage-state", 360],
    ["stage-metrics", 640],
    ["stage-panels", 900],
  ];
  for (const [className, delay] of steps) {
    window.setTimeout(() => root.classList.add(className), delay);
  }
  window.setTimeout(() => root.classList.add("motion-done"), 1450);
}

/** 设置学分环的 arc（stroke-dashoffset = C × (1 - ratio)）。 */
export function setRingProgress(arc, ratio) {
  if (!arc) return;
  const clamped = Math.min(1, Math.max(0, Number(ratio) || 0));
  arc.style.strokeDashoffset = String(RING_CIRCUMFERENCE * (1 - clamped));
}

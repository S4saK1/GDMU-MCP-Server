// Loading / Empty / Error（6 项）— Commit 29 Step 13
// render.js 状态契约：加载中 / 空视图 / 错误（含重试）+ aria-live 状态行。

import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  removeErrorPanel,
  renderDashboard,
  setSystemOnline,
  showEmpty,
  showError,
  showLoading,
} from "../src/view/render.js";
import { demoData, mountShell } from "./helpers/dom.js";

beforeEach(() => {
  mountShell();
});

describe("loading / empty / error states", () => {
  it("showLoading writes an initializing message to the status line", () => {
    showLoading();
    expect(document.getElementById("status-line").textContent).toContain(
      "INITIALIZING",
    );
  });

  it("showLoading removes any previous error panel", () => {
    showError({ code: "STUDENT_NOT_FOUND", detail: "x" });
    showLoading();
    expect(document.getElementById("error-panel")).toBeNull();
  });

  it("showEmpty renders the NO DATA state", () => {
    showEmpty();
    expect(document.getElementById("status-line").textContent).toContain("NO DATA");
  });

  it("showError renders an alert panel with code and detail", () => {
    showError({ code: "STUDENT_NOT_FOUND", detail: "学生档案不存在" });
    const panel = document.getElementById("error-panel");
    expect(panel).not.toBeNull();
    expect(panel.getAttribute("role")).toBe("alert");
    expect(panel.textContent).toContain("STUDENT_NOT_FOUND");
    expect(panel.textContent).toContain("学生档案不存在");
    expect(document.getElementById("status-line").textContent).toContain("ERROR");
  });

  it("error panel retry button re-invokes the retry callback", () => {
    const retry = vi.fn();
    showError({ code: "NETWORK", detail: "failed" }, retry);
    document.querySelector(".retry-btn").click();
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("recovers from error: renderDashboard restores data and removeErrorPanel cleans up", () => {
    showError({ code: "TIMEOUT", detail: "请求超时" });
    removeErrorPanel();
    expect(document.getElementById("error-panel")).toBeNull();
    renderDashboard(demoData());
    expect(document.getElementById("gpa-value").textContent).toBe("2.75");
    setSystemOnline(true);
    expect(document.getElementById("system-status").textContent).toBe("SYSTEM // ONLINE");
    expect(document.getElementById("status-dot").classList.contains("is-online")).toBe(true);
  });
});

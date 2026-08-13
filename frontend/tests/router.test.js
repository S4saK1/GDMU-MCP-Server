// Router（12 项）— Commit 30 Step 3 / Step 16
// Hash 路由：#/dashboard | #/profile | #/courses | #/graduation | #/system。
// 未知 / 空 hash → dashboard；导航 active 状态由路由同步。

import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  DEFAULT_ROUTE,
  ROUTES,
  activatePage,
  currentRoute,
  navigate,
  onRouteChange,
  parseHash,
  syncNav,
} from "../src/router.js";

beforeEach(() => {
  window.location.hash = "";
  document.body.innerHTML = `
    <nav id="nav">
      <a href="#/dashboard" data-route="dashboard">概览</a>
      <a href="#/profile" data-route="profile">专业</a>
      <a href="#/courses" data-route="courses">课程</a>
      <a href="#/graduation" data-route="graduation">毕业</a>
      <a href="#/system" data-route="system">系统</a>
    </nav>
    <div class="page" data-page="dashboard" id="page-dashboard"></div>
    <div class="page" data-page="profile" id="page-profile"></div>
    <div class="page" data-page="courses" id="page-courses"></div>
    <div class="page" data-page="graduation" id="page-graduation"></div>
    <div class="page" data-page="system" id="page-system"></div>
  `;
});

describe("router", () => {
  it("exposes the five application routes", () => {
    expect(ROUTES).toEqual([
      "dashboard", "profile", "courses", "graduation", "system",
    ]);
    expect(DEFAULT_ROUTE).toBe("dashboard");
  });

  it("parses every valid hash to its route name", () => {
    expect(parseHash("#/dashboard")).toBe("dashboard");
    expect(parseHash("#/profile")).toBe("profile");
    expect(parseHash("#/courses")).toBe("courses");
    expect(parseHash("#/graduation")).toBe("graduation");
    expect(parseHash("#/system")).toBe("system");
  });

  it("parses empty / bare hashes to the default dashboard route", () => {
    expect(parseHash("")).toBe("dashboard");
    expect(parseHash("#")).toBe("dashboard");
    expect(parseHash("#/")).toBe("dashboard");
  });

  it("falls back to dashboard for unknown routes", () => {
    expect(parseHash("#/nope")).toBe("dashboard");
    expect(parseHash("#/settings")).toBe("dashboard");
  });

  it("strips query strings from hashes", () => {
    expect(parseHash("#/courses?q=英语")).toBe("courses");
  });

  it("currentRoute reflects the live location hash", () => {
    window.location.hash = "#/profile";
    expect(currentRoute()).toBe("profile");
    window.location.hash = "";
    expect(currentRoute()).toBe("dashboard");
  });

  it("navigate sets the location hash", () => {
    expect(navigate("profile")).toBe("profile");
    expect(window.location.hash).toBe("#/profile");
  });

  it("navigate falls back to dashboard for unknown routes", () => {
    window.location.hash = "#/profile";
    expect(navigate("secret")).toBe("dashboard");
    expect(window.location.hash).toBe("#/dashboard");
  });

  it("navigate to the current route is a no-op returning the route", () => {
    window.location.hash = "#/system";
    expect(navigate("system")).toBe("system");
    expect(window.location.hash).toBe("#/system");
  });

  it("onRouteChange fires with the parsed route and can be unsubscribed", () => {
    const handler = vi.fn();
    const unsubscribe = onRouteChange(handler);
    window.location.hash = "#/courses";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(handler).toHaveBeenCalledWith("courses");
    unsubscribe();
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("syncNav highlights the active route item and clears others", () => {
    const nav = document.getElementById("nav");
    syncNav(nav, "courses");
    expect(nav.querySelector('[data-route="courses"]').classList.contains("is-active")).toBe(true);
    expect(nav.querySelector('[data-route="dashboard"]').classList.contains("is-active")).toBe(false);
  });

  it("activatePage shows the target page and hides the rest", () => {
    activatePage("graduation");
    document.querySelectorAll(".page").forEach((page) => {
      expect(page.hidden).toBe(page.dataset.page !== "graduation");
    });
  });
});

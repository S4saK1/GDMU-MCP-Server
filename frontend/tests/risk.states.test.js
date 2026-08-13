// Risk States（6 项）— Commit 29 Step 13 / Step 5.4
// risk.js：API 风险等级（LOW/MEDIUM/HIGH）→ 确定性视觉映射。
// 风险等级本身来自 Academic Dashboard；本模块只做展示映射。

import { describe, expect, it } from "vitest";
import { RISK_ORDER, riskBadgeClass, riskMeta } from "../src/risk.js";

describe("risk states", () => {
  it("maps LOW to success tone, first segment, LOW label", () => {
    expect(riskMeta("LOW")).toEqual({
      tone: "success",
      label: "LOW",
      activeIndex: 0,
      segClass: "risk-seg--low",
    });
  });

  it("maps MEDIUM to warning tone and middle segment", () => {
    const meta = riskMeta("MEDIUM");
    expect(meta.tone).toBe("warning");
    expect(meta.activeIndex).toBe(1);
    expect(meta.label).toBe("MEDIUM");
  });

  it("maps HIGH to danger tone and last segment", () => {
    const meta = riskMeta("HIGH");
    expect(meta.tone).toBe("danger");
    expect(meta.activeIndex).toBe(2);
    expect(meta.label).toBe("HIGH");
  });

  it("falls back to neutral tone for unknown/empty levels", () => {
    expect(riskMeta("")).toEqual({
      tone: "neutral",
      label: "UNKNOWN",
      activeIndex: -1,
      segClass: "",
    });
    expect(riskMeta(undefined).tone).toBe("neutral");
    expect(riskMeta("??? ").tone).toBe("neutral");
  });

  it("normalizes lowercase api values", () => {
    expect(riskMeta("high").label).toBe("HIGH");
    expect(riskMeta("medium").tone).toBe("warning");
  });

  it("maps risk levels to badge classes and keeps stable order", () => {
    expect(riskBadgeClass("LOW")).toBe("badge--success");
    expect(riskBadgeClass("MEDIUM")).toBe("badge--warning");
    expect(riskBadgeClass("HIGH")).toBe("badge--danger");
    expect(riskBadgeClass("NOPE")).toBe("badge--neutral");
    expect(RISK_ORDER).toEqual(["LOW", "MEDIUM", "HIGH"]);
  });
});

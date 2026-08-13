// Localization（11 项）— Commit 30 Step 10
// 所有用户可见文字默认中文；HUD 英文仅作小型 secondary label。
// 展示映射不修改 backend canonical value。

import { describe, expect, it } from "vitest";
import {
  COURSE_TYPE_LABELS,
  GPA_CLASS_LABELS,
  MESSAGES,
  MODULE_TYPE_LABELS,
  REQUIREMENT_LABELS,
  RISK_LABELS,
  courseTypeLabel,
  gpaClassLabel,
  moduleTypeLabel,
  requirementLabel,
  riskLabel,
} from "../src/l10n.js";
import { readSource } from "./helpers/dom.js";

describe("risk localization", () => {
  it("maps LOW to 低风险", () => {
    expect(riskLabel("LOW")).toBe("低风险");
    expect(RISK_LABELS.LOW).toBe("低风险");
  });

  it("maps MEDIUM to 中风险 and HIGH to 高风险", () => {
    expect(riskLabel("MEDIUM")).toBe("中风险");
    expect(riskLabel("HIGH")).toBe("高风险");
  });

  it("falls back to 未知 for unknown risk levels", () => {
    expect(riskLabel("")).toBe("未知");
    expect(riskLabel(undefined)).toBe("未知");
  });
});

describe("GPA classification localization", () => {
  it("maps excellent/good/normal/risk to Chinese labels", () => {
    expect(GPA_CLASS_LABELS.excellent).toBe("优秀");
    expect(GPA_CLASS_LABELS.good).toBe("良好");
    expect(GPA_CLASS_LABELS.normal).toBe("正常");
    expect(GPA_CLASS_LABELS.risk).toBe("风险");
  });

  it("gpaClassLabel maps backend values and returns empty for unknown", () => {
    expect(gpaClassLabel("excellent")).toBe("优秀");
    expect(gpaClassLabel("good")).toBe("良好");
    expect(gpaClassLabel("normal")).toBe("正常");
    expect(gpaClassLabel("risk")).toBe("风险");
    expect(gpaClassLabel("")).toBe("");
  });
});

describe("course type localization", () => {
  it("maps required/elective to 必修/选修", () => {
    expect(courseTypeLabel("required")).toBe("必修");
    expect(courseTypeLabel("elective")).toBe("选修");
    expect(COURSE_TYPE_LABELS.required).toBe("必修");
  });

  it("maps track/practice/thesis/certificate", () => {
    expect(courseTypeLabel("track")).toBe("方向选修");
    expect(courseTypeLabel("practice")).toBe("实践");
    expect(courseTypeLabel("thesis")).toBe("毕业论文");
    expect(courseTypeLabel("certificate")).toBe("证书");
  });
});

describe("module type localization", () => {
  it("maps MANDATORY/OPTIONAL/TRACK/PRACTICE/CERTIFICATE", () => {
    expect(MODULE_TYPE_LABELS.MANDATORY).toBe("必修");
    expect(MODULE_TYPE_LABELS.OPTIONAL).toBe("选修");
    expect(MODULE_TYPE_LABELS.TRACK).toBe("方向选修");
    expect(MODULE_TYPE_LABELS.PRACTICE).toBe("实践");
    expect(MODULE_TYPE_LABELS.CERTIFICATE).toBe("证书");
    expect(moduleTypeLabel("MANDATORY")).toBe("必修");
  });
});

describe("requirement localization", () => {
  it("maps requirement keys to Chinese labels", () => {
    expect(REQUIREMENT_LABELS.required).toBe("必修要求");
    expect(REQUIREMENT_LABELS.elective).toBe("选修要求");
    expect(REQUIREMENT_LABELS.practice).toBe("实践要求");
    expect(REQUIREMENT_LABELS.thesis).toBe("毕业论文要求");
    expect(requirementLabel("required")).toBe("必修要求");
  });
});

describe("messages", () => {
  it("loading / empty / error / retry messages are Chinese", () => {
    expect(MESSAGES.loading).toContain("正在读取");
    expect(MESSAGES.error).toBe("无法读取学业数据");
    expect(MESSAGES.errorHint).toBe("请稍后重试");
    expect(MESSAGES.retry).toBe("重试");
    expect(MESSAGES.emptyCourses).toContain("课程");
  });
});

describe("index.html chinese-first", () => {
  it("navigation items are Chinese with HUD secondary labels", () => {
    const html = readSource("index.html");
    expect(html).toContain('data-nav="概览"');
    expect(html).toContain('data-nav="专业"');
    expect(html).toContain('data-nav="课程"');
    expect(html).toContain('data-nav="毕业"');
    expect(html).toContain('data-nav="系统"');
    expect(html).toContain('<span class="nav-hud">OVERVIEW</span>');
  });

  it("page titles and demo label are Chinese", () => {
    const html = readSource("index.html");
    expect(html).toContain("学业状态");
    expect(html).toContain("专业信息");
    expect(html).toContain("演示学生");
    expect(html).toContain("知识系统 KNOWLEDGE SYSTEM");
  });
});

describe("backend canonical values untouched", () => {
  it("l10n keeps raw backend keys as canonical mapping inputs", () => {
    // 映射键必须是后端原值（小写 type / 大写 RISK），不能是翻译文本
    expect(COURSE_TYPE_LABELS).toHaveProperty("required");
    expect(COURSE_TYPE_LABELS).not.toHaveProperty("必修");
    expect(MODULE_TYPE_LABELS).toHaveProperty("MANDATORY");
    expect(RISK_LABELS).toHaveProperty("HIGH");
  });
});

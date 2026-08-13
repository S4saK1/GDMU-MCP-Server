// 测试共用：渲染所需的最小 DOM fixture（id 与 index.html 契约一致）。
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cwd } from "node:process";

export function demoData(overrides = {}) {
  return {
    student_hash: "e3b8bdfe1d68a13a",
    version: "2025",
    major: "英语",
    major_code: "050201",
    college: "外国语学院",
    degree: "文学学士",
    course_count: 109,
    total_credit: 124.0,
    academic_status: "UNKNOWN",
    credits: {
      completed_credits: 87.5,
      required_credits: 124.0,
      remaining_credits: 36.5,
    },
    gpa: 2.748,
    gpa_level: "normal",
    completion_rate: 0.7056,
    risk_level: "HIGH",
    risk_summary: "学业风险等级 HIGH。共识别 2 项需关注。",
    plan_summary: "剩余学分 36.5；缺失核心课程 2 门；建议 3 条。",
    explanations: [
      {
        type: "CREDIT_GAP",
        title: "剩余学分超过风险阈值",
        description: "剩余学分 36.5 达到或超过风险阈值 20",
        evidence: { required_credit: 124.0, remaining_credit: 36.5 },
        rule: "explanation.rules:credit_gap",
      },
      {
        type: "CORE_COURSE_MISSING",
        title: "缺失核心课程",
        description: "有 2 门核心课程尚未修读通过",
        evidence: { missing_courses: ["英语语法", "综合英语(1)"] },
        rule: "explanation.rules:core_course_missing",
      },
    ],
    recommendations: [
      { type: "COMPLETE_CREDITS", text: "尚缺 36.5 学分，建议按培养方案补修" },
    ],
    dashboard_hash: "ab12cd34ef56",
    ...overrides,
  };
}

export function mountShell() {
  document.body.innerHTML = `
    <div class="status-line" id="status-line" role="status" aria-live="polite"></div>
    <div class="system-status">
      <span class="status-dot" id="status-dot"></span>
      <span class="status-text" id="system-status">SYSTEM // OFFLINE</span>
    </div>
    <div class="demo-strip"><select id="demo-select"></select><span id="demo-meta"></span></div>
    <main id="main">
      <section class="academic-state" id="academic-state">
        <div class="state-grid">
          <div class="state-cell state-cell--gpa">
            <span class="cell-value" id="gpa-value">--.--</span>
            <span class="cell-class" id="gpa-class"></span>
          </div>
          <div class="state-cell state-cell--risk">
            <span class="cell-value" id="risk-value">--</span>
            <div class="risk-meter" id="risk-meter" role="img" aria-label="风险等级：待定">
              <span class="risk-seg risk-seg--low"></span>
              <span class="risk-seg risk-seg--medium"></span>
              <span class="risk-seg risk-seg--high"></span>
            </div>
          </div>
          <div class="state-cell state-cell--credits">
            <span class="cell-value" id="credits-value">-- / --</span>
            <svg><circle id="credits-ring-arc" r="28"></circle></svg>
            <span id="credits-ring-pct">--</span>
            <div class="seg-bar" id="credits-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100"></div>
          </div>
        </div>
      </section>
      <section class="panel" id="identity">
        <span class="badge" id="identity-status"></span>
        <div id="identity-grid">
          <span id="id-major"></span><span id="id-code"></span><span id="id-college"></span>
          <span id="id-degree"></span><span id="id-courses"></span><span id="id-total"></span>
        </div>
      </section>
      <section class="panel" id="curriculum">
        <span id="cur-completed"></span><span id="cur-required"></span>
        <span id="cur-remaining"></span><span id="cur-pct"></span>
        <div class="seg-bar" id="cur-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100"></div>
      </section>
      <section class="panel" id="planning">
        <span id="plan-remaining"></span><span id="plan-action"></span><span id="plan-note"></span>
      </section>
      <section class="panel" id="core">
        <button class="panel-header panel-header--toggle" id="core-toggle" aria-expanded="false" aria-controls="core-body">
          <span class="badge badge--danger" id="core-count"></span>
        </button>
        <div class="panel-body panel-body--collapse" id="core-body"><div><ul class="course-list" id="core-list"></ul></div></div>
      </section>
      <section class="panel" id="explanation">
        <span id="explanation-summary"></span>
        <ol class="explanation-list" id="explanation-list"></ol>
      </section>
    </main>
    <footer class="site-footer">
      <span id="footer-version"></span><span id="footer-hash"></span>
    </footer>
  `;
  return document;
}

export function readSource(relativePath) {
  // vitest cwd = frontend/（npm --prefix frontend test）→ 相对项目根读取源文件
  return readFileSync(join(cwd(), relativePath), "utf-8");
}

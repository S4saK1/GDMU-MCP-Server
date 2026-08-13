// Security（6 项）— Commit 30 Step 17
// 前端源码禁止出现敏感令牌；API 客户端只允许访问白名单端点；
// 前端只能消费公开 View Model，无法触达 sqlite / registry / release / audit。

import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { cwd } from "node:process";
import { describe, expect, it } from "vitest";

const SRC_DIR = join(cwd(), "src");

function walk(dir) {
  const files = [];
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) files.push(...walk(full));
    else if (full.endsWith(".js")) files.push(full);
  }
  return files;
}

const SRC_FILES = walk(SRC_DIR);

const FORBIDDEN_TOKENS = [
  /\bAPI_KEY\b/i,
  /\bPASSWORD\b/i,
  /\bCOOKIE\b/i,
  /\bSTUDENT_ID\b/i,
  /\bID_CARD\b/i,
  /\bPHONE\b/i,
];

const ALLOWED_ENDPOINTS = new Set([
  "/api/health",
  "/api/students",
  "/api/dashboard",
  "/api/profile",
  "/api/courses",
  "/api/course",
  "/api/graduation",
  "/api/system",
]);

describe("frontend security", () => {
  it("src sources contain no API keys, passwords, cookies, or personal identifiers", () => {
    for (const file of SRC_FILES) {
      const source = readFileSync(file, "utf-8");
      for (const pattern of FORBIDDEN_TOKENS) {
        expect(source, `${file} matches ${pattern}`).not.toMatch(pattern);
      }
    }
  });

  it("index.html contains no secrets and no inline scripts", () => {
    const html = readFileSync(join(cwd(), "index.html"), "utf-8");
    expect(html).not.toMatch(/API_KEY|PASSWORD|COOKIE|ID_CARD|PHONE/i);
    expect(html).not.toMatch(/<script(?!\s+type="module")/);
  });

  it("api client only targets whitelisted /api endpoints", () => {
    const api = readFileSync(join(SRC_DIR, "api.js"), "utf-8");
    const urls = [...api.matchAll(/`?\/api\/[a-z-]+/g)].map((m) => m[0].replace("`", ""));
    for (const url of urls) {
      expect(ALLOWED_ENDPOINTS.has(url), `unexpected endpoint ${url}`).toBe(true);
    }
  });

  it("frontend never calls sqlite / registry / release / audit endpoints", () => {
    const all = SRC_FILES.map((f) => readFileSync(f, "utf-8")).join("\n");
    expect(all).not.toMatch(/\/api\/(registry|release|audit|gate|state)/);
    expect(all).not.toMatch(/sqlite/i);
  });

  it("api client performs read-only GET requests only", () => {
    const api = readFileSync(join(SRC_DIR, "api.js"), "utf-8");
    expect(api).not.toMatch(/fetch\([^)]*,\s*\{\s*method:\s*"(POST|PUT|DELETE|PATCH)"/);
    expect(api).toMatch(/fetch\(url, \{ signal \}\)/);
  });

  it("view models consumed by the frontend carry no personal identifiers", () => {
    // 演示数据契约：前端只接触 student_hash / major / credits 等公开字段
    const render = readFileSync(join(SRC_DIR, "view", "render.js"), "utf-8");
    expect(render).not.toMatch(/\.student_id\b/);
    expect(render).not.toMatch(/\.id_card\b|\.phone\b/);
  });
});

// API Mapping（8 项）— Commit 29 Step 13 / Step 8
// api.js 契约：GET /api/dashboard → 公开 View Model；
// {ok:false} / HTTP 错误 / 网络 / 超时 → DashboardError{code, detail}。

import { afterEach, describe, expect, it, vi } from "vitest";
import {
  fetchJSON,
  getCourse,
  getCourses,
  getDashboard,
  getGraduation,
  getProfile,
  getStudents,
  getSystem,
} from "../src/api.js";

afterEach(() => {
  vi.unstubAllGlobals();
});

function stubFetch(response) {
  const fn = vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fn);
  return fn;
}

function jsonResponse(payload, ok = true, status = 200) {
  return {
    ok,
    status,
    json: vi.fn().mockResolvedValue(payload),
  };
}

describe("api mapping", () => {
  it("returns data on {ok:true} responses", async () => {
    const payload = { ok: true, data: { gpa: 2.75 } };
    stubFetch(jsonResponse(payload));
    const data = await fetchJSON("/api/dashboard");
    expect(data.gpa).toBe(2.75);
  });

  it("maps {ok:false} error contract to DashboardError with code", async () => {
    stubFetch(
      jsonResponse(
        { ok: false, error: { code: "STUDENT_NOT_FOUND", detail: "x" } },
        false,
        404,
      ),
    );
    await expect(fetchJSON("/api/dashboard?student=nope")).rejects.toMatchObject({
      name: "DashboardError",
      code: "STUDENT_NOT_FOUND",
      httpStatus: 404,
    });
  });

  it("maps non-ok HTTP without payload to HTTP_ERROR", async () => {
    stubFetch({ ok: false, status: 500, json: vi.fn().mockResolvedValue(null) });
    await expect(fetchJSON("/api/dashboard")).rejects.toMatchObject({
      code: "HTTP_ERROR",
      httpStatus: 500,
    });
  });

  it("maps network failure to DashboardError NETWORK", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(fetchJSON("/api/dashboard")).rejects.toMatchObject({
      code: "NETWORK",
    });
  });

  it("maps aborted requests to DashboardError TIMEOUT", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(Object.assign(new Error("aborted"), { name: "AbortError" })),
    );
    await expect(fetchJSON("/api/dashboard")).rejects.toMatchObject({
      code: "TIMEOUT",
    });
  });

  it("builds /api/dashboard query with student and version", async () => {
    const fetchFn = stubFetch(jsonResponse({ ok: true, data: {} }));
    await getDashboard("e3b8bdfe1d68a13a", { version: "2025" });
    const [url] = fetchFn.mock.calls[0];
    expect(url).toBe("/api/dashboard?student=e3b8bdfe1d68a13a&version=2025");
  });

  it("omits version query param when not provided", async () => {
    const fetchFn = stubFetch(jsonResponse({ ok: true, data: {} }));
    await getDashboard("student_demo");
    const [url] = fetchFn.mock.calls[0];
    expect(url).toBe("/api/dashboard?student=student_demo");
  });

  it("maps /api/students payload to the fixture student list", async () => {
    stubFetch(
      jsonResponse({
        ok: true,
        data: {
          students: [
            { student_hash: "a1b2", major: "英语", major_code: "050201", label: "演示学生" },
          ],
        },
      }),
    );
    const data = await getStudents();
    expect(data.students).toHaveLength(1);
    expect(data.students[0].student_hash).toBe("a1b2");
  });
});

describe("web app endpoints", () => {
  it("getProfile builds /api/profile with student and version", async () => {
    const fn = stubFetch(jsonResponse({ ok: true, data: { major: "英语" } }));
    const data = await getProfile("e3b8bdfe1d68a13a", { version: "2025" });
    expect(data.major).toBe("英语");
    expect(fn.mock.calls[0][0]).toBe(
      "/api/profile?student=e3b8bdfe1d68a13a&version=2025",
    );
  });

  it("getCourses returns the full course list", async () => {
    stubFetch(
      jsonResponse({
        ok: true,
        data: { count: 109, courses: [{ id: "ENG001", name: "中国文化概要" }] },
      }),
    );
    const data = await getCourses("student_demo");
    expect(data.count).toBe(109);
    expect(data.courses[0].id).toBe("ENG001");
  });

  it("getCourse builds the detail query with id", async () => {
    const fn = stubFetch(
      jsonResponse({ ok: true, data: { course: { id: "ENG001" } } }),
    );
    const data = await getCourse("student_demo", "ENG001");
    expect(data.course.id).toBe("ENG001");
    expect(fn.mock.calls[0][0]).toBe("/api/course?student=student_demo&id=ENG001");
  });

  it("getGraduation returns requirements and student credits", async () => {
    stubFetch(
      jsonResponse({
        ok: true,
        data: {
          total_credit: 124,
          requirements: { required: { credits: 90 } },
          student: { completed_credits: 87.5 },
        },
      }),
    );
    const data = await getGraduation("e3b8bdfe1d68a13a");
    expect(data.total_credit).toBe(124);
    expect(data.requirements.required.credits).toBe(90);
  });

  it("getSystem returns read-only system metadata", async () => {
    stubFetch(
      jsonResponse({
        ok: true,
        data: { mode: "READ ONLY", agent: "DISABLED", majors: [] },
      }),
    );
    const data = await getSystem();
    expect(data.mode).toBe("READ ONLY");
    expect(data.agent).toBe("DISABLED");
  });
});

import { defineConfig } from "vite";

// Academic Copilot Web UI — Vite 配置（构建工具，非 UI 框架）。
// base "./"：产物可被 Python 静态服务器（webui/server.py）以任意前缀服务。
export default defineConfig({
  base: "./",
  build: {
    outDir: "dist",
    target: "es2020",
    assetsInlineLimit: 4096,
  },
  test: {
    environment: "happy-dom",
    include: ["tests/**/*.test.js"],
    globals: false,
  },
});

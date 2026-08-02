#!/usr/bin/env python3
"""浏览器辅助登录 — 处理 CAS MFA 多因子认证，提取教务系统 Cookie。

用法:
    python browser_login.py

流程:
    1. 自动打开 Chrome 浏览器，跳转到 CAS 统一认证页
    2. 你在浏览器中正常登录（含短信验证码/微信扫码等二次验证）
    3. 登录成功后，脚本自动提取所有 Cookie 保存到 jw_session.json
    4. 自动测试课表接口验证会话有效性

环境变量 (可选):
    GDMU_AUTH_BASE    CAS 认证服务器地址 (默认: https://authserver.gdmu.edu.cn)
    GDMU_JW_BASE      教务系统地址 (默认: https://jw.gdmu.edu.cn)
    GDMU_CAS_SERVICE  CAS service 参数 (默认: {JW_BASE}/sso/jziotlogin)
    GDMU_COOKIE_PATH  Cookie 保存路径 (默认: ./jw_session.json)
"""

import asyncio
import json
import os
import sys
from pathlib import Path

# —— 可配置项 ——
AUTH_BASE = os.getenv("GDMU_AUTH_BASE", "https://authserver.gdmu.edu.cn")
JW_BASE = os.getenv("GDMU_JW_BASE", "https://jw.gdmu.edu.cn")
CAS_SERVICE = os.getenv("GDMU_CAS_SERVICE", JW_BASE + "/sso/jziotlogin")
COOKIE_PATH = Path(
    os.getenv("GDMU_COOKIE_PATH", str(Path(__file__).resolve().parent / "jw_session.json"))
)


async def main() -> int:
    print("=" * 60)
    print("  GDmu MCP — Browser Login")
    print("=" * 60)
    print(f"  CAS Server : {AUTH_BASE}")
    print(f"  JW Server  : {JW_BASE}")
    print(f"  Cookie Path: {COOKIE_PATH}")
    print()

    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
            )
        )
        page = await context.new_page()

        # 打开 CAS 登录
        login_url = f"{AUTH_BASE}/authserver/login?service={CAS_SERVICE}"
        print(f"[*] Opening: {login_url}")
        await page.goto(login_url, wait_until="networkidle")

        print("[*] Please complete login in the browser (including MFA if required)...")
        print("[*] Waiting for教务 system page...")

        try:
            await page.wait_for_url(f"**{JW_BASE.replace('https://', '')}/xtgl/**", timeout=300000)
            print("[+] Login successful!教务 main page loaded.")
        except Exception:  # noqa: BLE001
            current_url = page.url
            if JW_BASE.replace("https://", "") in current_url:
                print(f"[+] Reached教务 system: {current_url[:100]}")
            else:
                print(f"[!] Did not reach教务 system. Current: {current_url[:100]}")
                print("[!] Trying to extract cookies anyway...")

        await page.wait_for_timeout(2000)

        # 提取 Cookie
        all_cookies = await context.cookies()
        print(f"\n[*] Extracted {len(all_cookies)} cookies:")

        saved = []
        jw_count = 0
        for c in all_cookies:
            is_jw = JW_BASE.replace("https://", "") in c.get("domain", "")
            if is_jw:
                jw_count += 1
            tag = " [JW]" if is_jw else ""
            print(f"    {c['name']}{tag} @ {c['domain']}")
            saved.append(
                {
                    "name": c["name"],
                    "value": c["value"],
                    "domain": c["domain"],
                    "path": c.get("path", "/"),
                    "secure": c.get("secure", False),
                    "httpOnly": c.get("httpOnly", False),
                    "expires": c.get("expires", -1),
                }
            )

        COOKIE_PATH.write_text(json.dumps(saved, ensure_ascii=False, indent=2), "utf-8")
        print(f"\n[+] Saved {len(saved)} cookies ({jw_count} from教务 system)")

        if jw_count == 0:
            print("[!] WARNING: No教务 system cookies found!")
            print("[!] MFA may not have completed. Try again.")
            await browser.close()
            return 1

        # 测试课表接口
        print("\n[*] Testing course schedule API...")
        try:
            kb_data = await page.evaluate(
                """
                async (jwBase) => {
                    const resp = await fetch(
                        jwBase + "/kbcx/xskbcx_cxXsgrkb.html",
                        {
                            method: "POST",
                            headers: {
                                "Content-Type": "application/x-www-form-urlencoded",
                                "X-Requested-With": "XMLHttpRequest",
                            },
                            body: "xnm=2026&xqm=3&kzlx=ck&xsdm=",
                        }
                    );
                    return {status: resp.status, body: await resp.text()};
                }
            """,
                JW_BASE,
            )

            if kb_data["status"] == 200:
                try:
                    data = json.loads(kb_data["body"])
                    items = data.get("items", data.get("kbList", []))
                    print(f"[+] API OK — {len(items)} courses found")
                except Exception:  # noqa: BLE001
                    print(f"[!] API returned non-JSON: {kb_data['body'][:200]}")
            else:
                print(f"[!] API status: {kb_data['status']}")
        except Exception as e:  # noqa: BLE001
            print(f"[!] API test failed: {e}")

        await browser.close()
        print("\n[+] Login complete. You can now start the MCP server.")
        return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

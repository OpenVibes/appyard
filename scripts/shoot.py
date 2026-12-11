#!/usr/bin/env python3
"""Screenshots of the web app against scripts/demo-server.sh, on a desktop and a phone, light and dark.
Needs playwright and Google Chrome. Usage: DEMO_PASSWORD=… scripts/shoot.py <outdir> [http://127.0.0.1:8851]"""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path(sys.argv[1])
base = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8851"
out.mkdir(parents=True, exist_ok=True)
fixtures = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
errors: list[str] = []
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    for name, w, h in (("desk", 1440, 900), ("phone", 390, 844)):
        for theme in ("light", "dark"):
            who = f"{name}-{theme}"
            c = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2, color_scheme=theme)
            pg = c.new_page()
            pg.on("pageerror", lambda e: errors.append(f"{who}: {e}"))
            pg.on("console", lambda m: errors.append(f"{who}: {m.text}") if m.type == "error" and "401" not in m.text else None)

            def shot(what: str) -> None:
                pg.wait_for_timeout(700)
                pg.screenshot(path=str(out / f"{who}-{what}.png"))
                if pg.evaluate("document.documentElement.scrollWidth > innerWidth"):
                    errors.append(f"{who}: {what} is wider than the screen")

            pg.goto(base + "/"); shot("landing")
            pg.goto(base + "/app/"); pg.wait_for_selector("input[name=email]"); shot("signin")
            pg.fill("input[name=email]", "demo@example.com"); pg.fill("input[name=password]", os.environ["DEMO_PASSWORD"])
            pg.click("button[type=submit]"); pg.wait_for_selector(".row-app"); shot("home")
            for page in ("charts", "categories", "category/Tools", "dev/Sam Rivers", "search/notes"):
                pg.goto(f"{base}/app/#/{page}"); pg.wait_for_selector(".row-app, .cat, .big"); shot(page.split("/")[0])
            pg.goto(base + "/app/#/app/com.example.alpha"); pg.wait_for_selector(".version"); shot("app")
            pg.click(".acts >> text=QR code"); pg.wait_for_selector(".qr img"); shot("qr"); pg.keyboard.press("Escape")
            pg.click(".acts >> text=Edit"); pg.wait_for_selector("dialog textarea"); shot("edit"); pg.keyboard.press("Escape")
            pg.goto(base + "/app/#/upload"); pg.wait_for_selector(".drop")
            pg.set_input_files("input[type=file]", [str(fixtures / "alpha-3-keyB.apk"), str(fixtures / "beta-1.apk")])
            pg.wait_for_timeout(2500); shot("upload")
            pg.goto(base + "/app/#/activity"); pg.wait_for_selector(".log li"); shot("activity")
            pg.goto(base + "/app/#/admin"); pg.wait_for_selector(".bars li"); shot("admin")
            pg.goto(base + "/app/#/account"); pg.wait_for_selector(".rows li"); shot("account")
            c.close()
    b.close()
print("\n".join(errors) or "no page errors")

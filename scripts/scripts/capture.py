"""Drive the Warmline UI with a real browser and capture screenshots.

Usage: python3 scripts/capture.py [outdir]
"""
import os
import sys
from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8080")
OUT = sys.argv[1] if len(sys.argv) > 1 else "/downloads/shots"
os.makedirs(OUT, exist_ok=True)

URGENT = {
    "heating": "none", "room_temp_c": "6", "temp_source": "measured",
    "answered_by": "resident", "food_today": "no", "meds_taken": "no",
    "mobility": "bedbound", "last_seen_days": "0", "power_hours_off": "9", "alone": "yes",
}
THIN = {
    "heating": "electric", "room_temp_c": "", "temp_source": "reported",
    "answered_by": "neighbour", "food_today": "yes", "meds_taken": "not_prescribed",
    "mobility": "independent", "last_seen_days": "2", "power_hours_off": "0", "alone": "yes",
}

def fill(page, answers):
    for k, v in answers.items():
        sel = f"[data-testid='{k}']"
        el = page.locator(sel)
        tag = el.evaluate("e => e.tagName")
        if tag == "SELECT":
            el.select_option(v)
        else:
            el.fill(v)

with sync_playwright() as p:
    browser = p.chromium.launch(args=["--no-sandbox"])
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.goto(BASE, wait_until="networkidle")
    page.wait_for_timeout(600)
    page.screenshot(path=f"{OUT}/01-home.png")

    page.select_option("[data-testid='household']", "HH-001")
    fill(page, URGENT)
    page.click("[data-testid='submit']")
    page.wait_for_timeout(1200)
    page.screenshot(path=f"{OUT}/02-urgent.png")
    print("urgent result:", page.locator("#result .decision").inner_text())

    page.select_option("[data-testid='household']", "HH-005")
    fill(page, THIN)
    page.click("[data-testid='submit']")
    page.wait_for_timeout(1200)
    page.screenshot(path=f"{OUT}/03-clear.png")
    print("thin result:", page.locator("#result .decision").inner_text())

    page.click("[data-testid='sweep']")
    page.wait_for_timeout(1500)
    page.screenshot(path=f"{OUT}/04-sweep.png")
    print("sweep note:", page.locator("#sweep-note").inner_text())

    page.mouse.wheel(0, 900)
    page.wait_for_timeout(600)
    page.screenshot(path=f"{OUT}/05-aws.png")
    browser.close()
print("done")

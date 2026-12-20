"""Record the Warmline demo video with a real browser.

The captions are drawn inside the page (so the type matches the app) and the
numbers in them are read back from the result card, so the video can never
claim a score the app did not produce.
"""
import os
import shutil
from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8099")
OUT_DIR = os.environ.get("VIDEO_DIR", "/downloads/video")
shutil.rmtree(OUT_DIR, ignore_errors=True)
os.makedirs(OUT_DIR, exist_ok=True)

OVERLAY = """
() => {
  document.body.style.paddingBottom = '84px';
  const cap = document.createElement('div');
  cap.id = 'vcap';
  cap.style.cssText = `position:fixed;left:0;right:0;bottom:0;height:84px;z-index:9998;
    background:rgba(8,15,30,.94);color:#fff;display:flex;align-items:center;padding:0 34px;
    font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Inter,sans-serif;font-size:19px;line-height:1.35;
    letter-spacing:-.005em;border-top:1px solid rgba(255,255,255,.08)`;
  cap.innerHTML = '<span id="vcap-text"></span>';
  document.body.appendChild(cap);
  const cur = document.createElement('div');
  cur.id = 'vcur';
  cur.style.cssText = `position:fixed;width:16px;height:16px;border-radius:50%;z-index:9999;pointer-events:none;
    background:rgba(29,78,216,.85);box-shadow:0 0 0 4px rgba(29,78,216,.18),0 2px 6px rgba(0,0,0,.3);
    transform:translate(-50%,-50%);transition:transform .08s ease`;
  document.body.appendChild(cur);
  document.addEventListener('mousemove', (e) => { cur.style.left = e.clientX + 'px'; cur.style.top = e.clientY + 'px'; });
  document.addEventListener('mousedown', () => { cur.style.transform = 'translate(-50%,-50%) scale(.7)'; });
  document.addEventListener('mouseup', () => { cur.style.transform = 'translate(-50%,-50%) scale(1)'; });
}
"""

TITLE = """
() => {
  const t = document.createElement('div');
  t.id = 'vtitle';
  t.style.cssText = `position:fixed;inset:0;z-index:10000;display:flex;flex-direction:column;
    justify-content:center;padding:0 90px;color:#fff;
    background:radial-gradient(900px 500px at 20% 0%, #1e3a8a 0%, #0b1220 60%, #060a14 100%);
    font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Inter,sans-serif`;
  t.innerHTML = `
    <div style="font-size:14px;letter-spacing:.16em;text-transform:uppercase;color:#93c5fd;margin-bottom:18px">AWS Winter Hacks 2026 &middot; Bharat Builds Tour</div>
    <div style="font-size:62px;font-weight:700;letter-spacing:-.03em;line-height:1.02">Warmline</div>
    <div style="font-size:23px;color:#c7d7f5;margin-top:16px;max-width:820px;line-height:1.4">
      Winter welfare checks that know when they do not know enough.
    </div>
    <div style="font-size:14px;color:#7f9cc9;margin-top:32px">Mahesh Thakur &middot; IIT Patna &middot; Amazon DynamoDB, Lambda and EventBridge</div>`;
  document.body.appendChild(t);
}
"""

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


def caption(page, text):
    page.evaluate("(t) => { const el = document.getElementById('vcap-text'); if (el) el.innerHTML = t; }", text)


def move_click(page, selector):
    box = page.locator(selector).bounding_box()
    if box:
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=12)
        page.wait_for_timeout(160)
    page.click(selector)


def fill_field(page, key, value):
    sel = f"[data-testid='{key}']"
    box = page.locator(sel).bounding_box()
    if box:
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=8)
    page.wait_for_timeout(90)
    el = page.locator(sel)
    if el.evaluate("e => e.tagName") == "SELECT":
        el.select_option(value)
    else:
        el.fill(value)
    page.wait_for_timeout(230)


def result_numbers(page):
    risk = page.locator("#result .meter").nth(0).inner_text().split("\n")[-1].strip()
    conf = page.locator("#result .meter").nth(1).inner_text().split("\n")[-1].strip()
    decision = page.locator("#result .decision").inner_text().strip()
    band = page.locator("#result .chip").inner_text().strip()
    return {"risk": risk, "conf": conf, "decision": decision, "band": band}


with sync_playwright() as p:
    browser = p.chromium.launch(args=["--no-sandbox"])
    ctx = browser.new_context(
        viewport={"width": 1280, "height": 720},
        record_video_dir=OUT_DIR,
        record_video_size={"width": 1280, "height": 720},
    )
    page = ctx.new_page()
    page.goto(BASE, wait_until="networkidle")
    page.evaluate(OVERLAY)
    page.evaluate(TITLE)
    page.wait_for_timeout(8000)

    page.evaluate("() => { const t = document.getElementById('vtitle'); if (t) t.remove(); }")
    caption(page, "A street team in Patna checks on six older neighbours every evening. Tonight it is 7&deg;C and the fog is in.")
    page.mouse.move(640, 320, steps=16)
    page.wait_for_timeout(5500)

    caption(page, "First visit: Savitri Devi, 78, lives alone on the first floor, and there is no heating in the house.")
    page.wait_for_timeout(4200)
    page.select_option("[data-testid='household']", "HH-001")
    page.wait_for_timeout(700)

    caption(page, "Sixty seconds at the door: no heater, 6&deg;C on the thermometer, no food today, medicines not taken.")
    for k, v in URGENT.items():
        fill_field(page, k, v)
    page.wait_for_timeout(400)

    caption(page, "The check-in is written to DynamoDB first. Then the decision comes back.")
    move_click(page, "[data-testid='submit']")
    page.wait_for_timeout(2200)
    r1 = result_numbers(page)
    print("URGENT RESULT", r1)
    caption(page, f"Risk {r1['risk']} at confidence {r1['conf']}: <b>{r1['decision'].lower()}</b>. The escalation is a DynamoDB item as well.")
    page.wait_for_timeout(6500)

    caption(page, "Second visit. Nobody in the family answered; a neighbour did the talking.")
    page.select_option("[data-testid='household']", "HH-005")
    page.wait_for_timeout(600)
    for k, v in THIN.items():
        fill_field(page, k, v)
    page.wait_for_timeout(300)
    caption(page, "Same street, low risk on paper, but the answers are second-hand.")
    move_click(page, "[data-testid='submit']")
    page.wait_for_timeout(2200)
    r2 = result_numbers(page)
    print("THIN RESULT", r2)
    caption(page, f"Risk {r2['risk']}, confidence {r2['conf']}: <b>{r2['decision'].lower()}</b>. Warmline will not clear a household on thin data, and says what to ask.")
    page.wait_for_timeout(7000)

    caption(page, "21:30. The nightly sweep runs as a Lambda on an EventBridge schedule.")
    page.mouse.move(620, 520, steps=10)
    move_click(page, "[data-testid='sweep']")
    page.wait_for_timeout(2200)
    note = page.locator("#sweep-note").inner_text()
    print("SWEEP", note)
    caption(page, "Mohan Lal Yadav has not been seen for four days. Silence is a signal, so the sweep re-opens him.")
    page.wait_for_timeout(6500)

    page.mouse.wheel(0, 640)
    page.wait_for_timeout(800)
    caption(page, "Every check-in, decision and escalation is an item in Amazon DynamoDB, read back live here.")
    page.wait_for_timeout(7000)

    caption(page, "Lambda, API Gateway, DynamoDB, SNS and EventBridge are wired in template.yaml. This demo runs the same code against DynamoDB Local.")
    page.mouse.wheel(0, 300)
    page.wait_for_timeout(7500)

    caption(page, "<b>Warmline</b> &middot; built for AWS Winter Hacks, December 2026 &middot; github.com/ursthakurmahesh/warmline")
    page.wait_for_timeout(4500)

    ctx.close()
    browser.close()

files = [os.path.join(OUT_DIR, f) for f in os.listdir(OUT_DIR) if f.endswith(".webm")]
print("videos:", files)

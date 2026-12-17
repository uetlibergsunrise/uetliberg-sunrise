"""
Wartet bis Sonnenaufgang (+ Offset) in Zürich, macht einen Screenshot der
Uetliberg-Roundshot-Webcam, legt ihn im Repo ab und postet ihn in einen Teams-Kanal.
"""
import datetime as dt
import os
import subprocess
import time
import urllib.request
import json
from zoneinfo import ZoneInfo

from astral import LocationInfo
from astral.sun import sun
from playwright.sync_api import sync_playwright

TZ = ZoneInfo("Europe/Zurich")
ZURICH = LocationInfo("Zürich", "Switzerland", "Europe/Zurich", 47.3769, 8.5417)
WEBCAM_URL = os.getenv("WEBCAM_URL", "https://uetliberg.roundshot.com/")
OFFSET_MIN = int(os.getenv("OFFSET_MIN", "10"))  # Roundshot macht ca. alle 10 min ein Bild
WEBHOOK = os.environ["TEAMS_WEBHOOK_URL"]
REPO = os.environ["GITHUB_REPOSITORY"]
BRANCH = os.getenv("GITHUB_REF_NAME", "main")
NO_WAIT = os.getenv("NO_WAIT") == "1"

today = dt.datetime.now(TZ).date()
sunrise = sun(ZURICH.observer, date=today, tzinfo=TZ)["sunrise"]
target = sunrise + dt.timedelta(minutes=OFFSET_MIN)

wait = (target - dt.datetime.now(TZ)).total_seconds()
print(f"Sonnenaufgang heute: {sunrise:%H:%M}, Screenshot um {target:%H:%M}")
if wait > 0 and not NO_WAIT:
    print(f"Warte {wait / 60:.0f} Minuten …")
    time.sleep(wait)

# --- Screenshot ------------------------------------------------------------
os.makedirs("shots", exist_ok=True)
path = f"shots/{today.isoformat()}.jpg"
with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1920, "height": 1080})
    page.goto(WEBCAM_URL, wait_until="networkidle", timeout=90_000)
    # Cookie-Banner wegklicken, falls vorhanden
    for label in ("Akzeptieren", "Accept", "OK", "Alle akzeptieren"):
        btn = page.get_by_role("button", name=label)
        if btn.count():
            btn.first.click()
            break
    page.wait_for_timeout(8_000)  # Panorama fertig laden lassen
    page.screenshot(path=path, type="jpeg", quality=85)
    browser.close()

# --- Ins Repo pushen, damit Teams eine öffentliche Bild-URL hat --------------
subprocess.run(["git", "config", "user.name", "sunrise-bot"], check=True)
subprocess.run(["git", "config", "user.email", "sunrise-bot@users.noreply.github.com"], check=True)
subprocess.run(["git", "add", path], check=True)
subprocess.run(["git", "commit", "-m", f"Sonnenaufgang {today}"], check=True)
subprocess.run(["git", "push"], check=True)
time.sleep(15)

img_url = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/{path}"

# --- In Teams posten -----------------------------------------------------------
card = {
    "type": "message",
    "attachments": [{
        "contentType": "application/vnd.microsoft.card.adaptive",
        "content": {
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "type": "AdaptiveCard",
            "version": "1.4",
            "body": [
                {"type": "TextBlock", "size": "Medium", "weight": "Bolder",
                 "text": f"🌅 Sonnenaufgang Uetliberg – {today:%d.%m.%Y}"},
                {"type": "TextBlock", "isSubtle": True, "spacing": "None",
                 "text": f"Sonnenaufgang {sunrise:%H:%M} · Aufnahme {dt.datetime.now(TZ):%H:%M}"},
                {"type": "Image", "url": img_url, "size": "Stretch",
                 "selectAction": {"type": "Action.OpenUrl", "url": WEBCAM_URL}},
            ],
            "actions": [{"type": "Action.OpenUrl", "title": "Live-Webcam öffnen", "url": WEBCAM_URL}],
        },
    }],
}
req = urllib.request.Request(WEBHOOK, data=json.dumps(card).encode(),
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req) as r:
    print("Teams:", r.status)

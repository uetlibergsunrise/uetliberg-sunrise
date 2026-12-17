"""
Wartet bis Sonnenaufgang in Zürich, holt das 360°-Panorama der Uetliberg-Roundshot-Webcam,
legt es im Repo ab und postet es in einen Teams-Kanal.
"""
import datetime as dt
import json
import os
import subprocess
import time
import urllib.request
from zoneinfo import ZoneInfo

from astral import LocationInfo
from astral.sun import sun

TZ = ZoneInfo("Europe/Zurich")
ZURICH = LocationInfo("Zürich", "Switzerland", "Europe/Zurich", 47.3769, 8.5417)
CAM = "https://uetliberg.roundshot.com"
SIZE = os.getenv("SIZE", "half")  # quarter = 2169 px, half = 4338 px, full = 8676 px breit
OFFSET_MIN = int(os.getenv("OFFSET_MIN", "0"))  # Minuten nach Sonnenaufgang
WEBHOOK = os.environ["TEAMS_WEBHOOK_URL"]
REPO = os.environ["GITHUB_REPOSITORY"]
BRANCH = os.getenv("GITHUB_REF_NAME", "main")
NO_WAIT = os.getenv("NO_WAIT") == "1"


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


today = dt.datetime.now(TZ).date()
sunrise = sun(ZURICH.observer, date=today, tzinfo=TZ)["sunrise"]
target = sunrise + dt.timedelta(minutes=OFFSET_MIN)
print(f"Sonnenaufgang heute: {sunrise:%H:%M}")

# --- Bis 9:00 Uhr warten (das Sonnenaufgangsbild ist dann längst fertig) --------
POST_AT = dt.time(9, 0)
if not NO_WAIT:
    # Es gibt zwei Cron-Einträge (Sommer-/Winterzeit). Nur der passende läuft weiter.
    cron = os.getenv("CRON", "")
    winter = dt.datetime.now(TZ).utcoffset() == dt.timedelta(hours=1)
    if cron and cron != ("55 7 * * *" if winter else "55 6 * * *"):
        print("Anderer Cron für Sommer-/Winterzeit – heute nichts zu tun")
        raise SystemExit(0)
    wait = (dt.datetime.combine(today, POST_AT, TZ) - dt.datetime.now(TZ)).total_seconds()
    if wait > 0:
        print(f"Warte {wait / 60:.0f} Minuten bis 9:00 …")
        time.sleep(wait)

image = None
for attempt in range(40):  # max. ~40 min nachfassen
    images = [i for i in get_json(f"{CAM}/structure.json")["images"] if i.get("status") == "finished"]
    if NO_WAIT:
        image = max(images, key=lambda i: i["datetime"])
        break
    after = [i for i in images if i["datetime"] >= target.timestamp()]
    if after:
        image = min(after, key=lambda i: i["datetime"])
        break
    time.sleep(60)
if image is None:
    raise SystemExit("Keine Aufnahme nach Sonnenaufgang gefunden")

taken = dt.datetime.fromtimestamp(image["datetime"], TZ)
img_src = image["structure"][SIZE]["url_full"]
full_src = image["structure"]["full"]["url_full"]
print(f"Aufnahme {taken:%H:%M}: {img_src}")

# --- Panorama herunterladen und ins Repo pushen -----------------------------------
os.makedirs("shots", exist_ok=True)
path = f"shots/{today.isoformat()}.jpg"
req = urllib.request.Request(img_src, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
    f.write(r.read())

subprocess.run(["git", "config", "user.name", "sunrise-bot"], check=True)
subprocess.run(["git", "config", "user.email", "sunrise-bot@users.noreply.github.com"], check=True)
subprocess.run(["git", "add", path], check=True)
subprocess.run(["git", "commit", "-m", f"Sonnenaufgang {today}"])  # kein Fehler, falls Bild schon da
subprocess.run(["git", "push"], check=True)
time.sleep(15)

img_url = full_src  # volle Auflösung direkt von Roundshot (8676 px)

# --- In Teams posten -------------------------------------------------------------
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
                 "text": f"Sonnenaufgang {sunrise:%H:%M} · Aufnahme {taken:%H:%M} · 360°"},
                {"type": "Image", "url": img_url, "size": "Stretch",
                 "selectAction": {"type": "Action.OpenUrl", "url": full_src}},
            ],
            "actions": [
                {"type": "Action.OpenUrl", "title": "Panorama in voller Auflösung", "url": full_src},
                {"type": "Action.OpenUrl", "title": "Live-Webcam", "url": CAM},
            ],
        },
    }],
}
req = urllib.request.Request(WEBHOOK, data=json.dumps(card).encode(),
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req) as r:
    print("Teams:", r.status)

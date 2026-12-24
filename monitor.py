#!/usr/bin/env python3
import json
import os
import re
import time
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

URL = "https://www.fairfaxeggbank.com/donor-search/"
STATE_FILE = Path("seen_donors.json")
PUSHOVER_USER = os.environ["PUSHOVER_USER"]
PUSHOVER_TOKEN = os.environ["PUSHOVER_TOKEN"]


def load_seen():
    if STATE_FILE.exists():
        return set(json.loads(STATE_FILE.read_text()))
    return set()


def save_seen(ids):
    STATE_FILE.write_text(json.dumps(sorted(ids), indent=2))


def send_pushover(new_ids):
    message = (
        f"NEW egg donor(s) added!\n\n"
        f"IDs: {', '.join(sorted(new_ids))}\n\n"
        f"https://www.fairfaxeggbank.com/donor-search/"
    )
    data = {
        "token": PUSHOVER_TOKEN,
        "user": PUSHOVER_USER,
        "title": "NEW EGG DONOR ALERT",
        "message": message,
        "priority": 2,
        "retry": 30,
        "expire": 3600,
        "sound": "pushover",
    }
    r = requests.post("https://api.pushover.net/1/messages.json", data=data, timeout=30)
    r.raise_for_status()
    print("Pushover critical alert sent:", r.json())


def scrape_donor_ids():
    ids = set()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 900},
        )
        page = context.new_page()
        page.goto(URL, wait_until="networkidle", timeout=60000)
        time.sleep(8)
        page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2)")
        time.sleep(3)
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        time.sleep(3)
        content = page.content()
        matches = re.findall(r"(?:Donor ID\s*#|#)\s*([0-9A-Z\-]+)", content, re.IGNORECASE)
        for m in matches:
            clean = m.strip().upper()
            if clean and len(clean) >= 4:
                ids.add(clean)
        elements = page.query_selector_all("text=/Donor ID|#\\d+/i")
        for el in elements:
            text = el.inner_text()
            found = re.findall(r"#?\s*([0-9A-Z\-]+)", text, re.IGNORECASE)
            for f in found:
                clean = f.strip().upper()
                if clean and len(clean) >= 4:
                    ids.add(clean)
        browser.close()
    return ids


def main():
    print("Starting donor check...")
    seen = load_seen()
    current = scrape_donor_ids()
    print(f"Found {len(current)} current donor IDs")
    print("Sample:", list(current)[:10] if current else "none")

    if not current:
        print("WARNING: zero donors found – page structure may have changed or bot block. Not updating state.")
        return

    # First time the notebook is empty: memorize, do NOT yell
    if not seen:
        print("First run (notebook empty). Saving current donors WITHOUT alerting.")
        save_seen(current)
        print("State updated. Phone stays quiet this time.")
        return

    print(f"Already knew: {len(seen)}")
    new_ids = current - seen
    if new_ids:
        print("NEW donors:", new_ids)
        send_pushover(new_ids)
    else:
        print("No new donors.")

    save_seen(current)
    print("State updated.")


if __name__ == "__main__":
    main()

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
    message = f"NEW egg donor(s) added!\n\nIDs: {', '.join(sorted(new_ids))}\n\nhttps://www.fairfaxeggbank.com/donor-search/"
    data = {
        "token": PUSHOVER_TOKEN,
        "user": PUSHOVER_USER,
        "title": "NEW EGG DONOR ALERT",
        "message": message,
        "priority": 1,       # Gentle single alert (no continuous looping)
        "sound": "intermission", # Gentle theater chime sound
    }
    r = requests.post("https://api.pushover.net/1/messages.json", data=data, timeout=30)
    r.raise_for_status()
    print("Pushover gentle alert sent:", r.json())

def is_valid_donor_id(val):
    # Matches: 200068, 35213C, 5005ID, 24015CID, and hyphenated like 0425-02ID
    # Rejects: AST-APPLY-COUPON, LIVDAP-POPUP, INFO-GENPANEL
    return bool(re.match(r"^\d{3,6}(?:\-\d{1,4})?(?:[A-Z]{1,3})?$", val))

def scrape_donor_ids():
    ids = set()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 900},
        )
        page = context.new_page()

        # Block advertising and tracking pixels to load 300% faster
        def block_trackers(route):
            url = route.request.url.lower()
            resource_type = route.request.resource_type
            if resource_type in ["image", "media", "font"] or any(x in url for x in ["google", "facebook", "doubleclick", "analytics", "pixel", "hotjar"]):
                route.abort()
            else:
                route.continue_()

        page.route("**/*", block_trackers)

        try:
            # "domcontentloaded" guarantees the body exists before we load content
            page.goto(URL, wait_until="domcontentloaded", timeout=45000)
            time.sleep(12)  # Allow donor cards to finish rendering

            # Scroll down safely to trigger lazy loading
            page.evaluate("if(document.body) { window.scrollTo(0, document.body.scrollHeight / 2); }")
            time.sleep(2)
            page.evaluate("if(document.body) { window.scrollTo(0, document.body.scrollHeight); }")
            time.sleep(2)

            content = page.content()
            text = page.inner_text("body") if page.query_selector("body") else ""

            # Pattern 1: URL profile links (e.g. /donor/35213C or /donor/5005ID)
            url_matches = re.findall(r"/donor[a-zA-Z0-9_\-]*\/([a-zA-Z0-9\-]+)", content, re.IGNORECASE)
            for m in url_matches:
                clean = m.strip().upper()
                if is_valid_donor_id(clean):
                    ids.add(clean)

            # Pattern 2: Standalone numbers and letter combinations in text (e.g. 200068, 54145C, 0425-02ID)
            if text:
                text_matches = re.findall(r"\b(\d{3,6}(?:\-\d{1,4})?[A-Z]{0,3})\b", text)
                for item in text_matches:
                    clean = item.strip().upper()
                    if is_valid_donor_id(clean):
                        ids.add(clean)

            # Pattern 3: Explicit Donor ID # labels
            card_matches = re.findall(r"(?:Donor ID\s*#|#)\s*([0-9A-Z\-]+)", content, re.IGNORECASE)
            for m in card_matches:
                clean = m.strip().upper()
                if is_valid_donor_id(clean):
                    ids.add(clean)

        except Exception as e:
            print(f"Error during scrape: {e}")
        finally:
            browser.close()
    return ids

def main():
    print("🚀 Starting 24/7 continuous donor monitor on Railway (90s loop)...")
    while True:
        try:
            seen = load_seen()
            current = scrape_donor_ids()
            print(f"[{time.strftime('%X')}] Scanned site: Found {len(current)} valid donor IDs.")

            if current:
                new_ids = current - seen
                if new_ids:
                    print(f"🚨 NEW DONORS FOUND: {new_ids}")
                    send_pushover(new_ids)
                else:
                    print("No new donors.")
                save_seen(current)
            else:
                print("Warning: 0 donors found (possible site lag). Retrying next cycle.")

        except Exception as e:
            print(f"Loop cycle error: {e}")

        print("Sleeping 90 seconds until next check...\n")
        time.sleep(90)

if __name__ == "__main__":
    main()

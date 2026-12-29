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
        "priority": 1,       # High Priority: dings once, no manual acknowledgement needed
        "sound": "incoming", # Gentle, pleasant chime sound
    }
    r = requests.post("https://api.pushover.net/1/messages.json", data=data, timeout=30)
    r.raise_for_status()
    print("Pushover gentle alert sent:", r.json())

def scrape_donor_ids():
    ids = set()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 900},
        )
        page = context.new_page()

        # Block heavy advertising, tracking, and pixel scripts to load 300% faster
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
            time.sleep(12)  # Give the page 12 seconds to completely load the donor cards

            # Safely scroll only if document.body is fully created
            page.evaluate("if(document.body) { window.scrollTo(0, document.body.scrollHeight / 2); }")
            time.sleep(2)
            page.evaluate("if(document.body) { window.scrollTo(0, document.body.scrollHeight); }")
            time.sleep(2)

            content = page.content()
            text = page.inner_text("body") if page.query_selector("body") else ""

            # Pattern 1: Search URLs for any donor ID strings (e.g. /donor/200068 or /donor-profile/200068)
            url_matches = re.findall(r"/donor[a-zA-Z0-9_\-]*\/([a-zA-Z0-9\-]+)", content, re.IGNORECASE)
            for m in url_matches:
                clean = m.strip().upper()
                if clean and len(clean) >= 4 and clean.isdigit():
                    ids.add(clean)

            # Pattern 2: Pull ANY standalone 5 or 6 digit number directly from the page text (like 200068 or 35213)
            if text:
                standalone_numbers = re.findall(r"\b(\d{5,6})\b", text)
                for num in standalone_numbers:
                    ids.add(num)

            # Pattern 3: Legacy selector matches
            matches = re.findall(r"(?:Donor ID\s*#|#)\s*([0-9A-Z\-]+)", content, re.IGNORECASE)
            for m in matches:
                clean = m.strip().upper()
                if clean and len(clean) >= 4:
                    ids.add(clean)

        except Exception as e:
            print(f"Error during scrape: {e}")
        finally:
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

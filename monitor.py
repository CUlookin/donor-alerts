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

PUSHOVER_USER = os.environ.get("PUSHOVER_USER", "")
PUSHOVER_TOKEN = os.environ.get("PUSHOVER_TOKEN", "")

def load_seen():
    if STATE_FILE.exists():
        try:
            return set(json.loads(STATE_FILE.read_text()))
        except Exception:
            return set()
    return set()

def save_seen(ids):
    try:
        STATE_FILE.write_text(json.dumps(sorted(ids), indent=2))
    except Exception as e:
        print(f"Error saving state: {e}")

def send_pushover(new_ids):
    message = f"NEW egg donor(s) added!\n\nIDs: {', '.join(sorted(new_ids))}\n\nhttps://www.fairfaxeggbank.com/donor-search/"
    data = {
        "token": PUSHOVER_TOKEN,
        "user": PUSHOVER_USER,
        "title": "NEW EGG DONOR ALERT",
        "message": message,
        "priority": 1,           # High Priority: single pleasant chime
        "sound": "intermission",     # Elegant theater chime
    }
    try:
        r = requests.post("https://api.pushover.net/1/messages.json", data=data, timeout=30)
        r.raise_for_status()
        print("Pushover gentle alert sent:", r.json())
    except Exception as e:
        print(f"Failed to send Pushover alert: {e}")

def is_valid_donor_id(val):
    # Matches: 3, 4, 5, 6 digits, optional hyphen, optional suffix (C, ID, CID)
    # Examples: 350, 703C, 8664C, 200068, 35180IDC, 0425-02ID, 0124-18
    # Rejects: Words like AST-APPLY-COUPON, LIVDAP-POPUP, pure letters
    return bool(re.match(r"^\d{3,6}(?:\-\d{1,4})?(?:[A-Z]{1,3})?$", val))

def scrape_donor_ids():
    ids = set()
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"]
        )
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 900},
        )
        page = context.new_page()

        # Block heavy marketing trackers to make slow pages load 3x faster
        def block_trackers(route):
            url = route.request.url.lower()
            resource_type = route.request.resource_type
            if resource_type in ["image", "media", "font"] or any(x in url for x in ["google", "facebook", "doubleclick", "analytics", "pixel", "hotjar"]):
                route.abort()
            else:
                route.continue_()

        page.route("**/*", block_trackers)

        try:
            # Generous 60s timeout for Fairfax's slow servers
            page.goto(URL, wait_until="domcontentloaded", timeout=60000)
            time.sleep(6)

            # Smart progressive scroll (8 cycles with dynamic height check)
            last_height = 0
            for _ in range(8):
                current_height = page.evaluate("document.body.scrollHeight")
                if current_height == last_height:
                    break  # Bottom reached, stop early to save time
                last_height = current_height
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                time.sleep(2.5)  # Generous pause for slow lazy-loading

            content = page.content()
            text = page.inner_text("body") if page.query_selector("body") else ""

            # Pattern 1: URL profile links (/donor/350/, /donor/35180IDC/)
            url_matches = re.findall(r"/donor[a-zA-Z0-9_\-]*\/([a-zA-Z0-9\-]+)", content, re.IGNORECASE)
            for m in url_matches:
                clean = m.strip().upper()
                if is_valid_donor_id(clean):
                    ids.add(clean)

            # Pattern 2: Explicit "Donor ID" or "Donor #" labels (catches 3-6 digit IDs)
            labeled_matches = re.findall(r"(?:Donor\s*ID\s*#?|Donor\s*#?|#)\s*([0-9A-Z\-]+)", text, re.IGNORECASE)
            for m in labeled_matches:
                clean = m.strip().upper()
                if is_valid_donor_id(clean):
                    ids.add(clean)

            # Pattern 3: Standalone numbers and hyphenated IDs in page text
            if text:
                text_matches = re.findall(r"\b(\d{3,6}(?:\-\d{1,4})?[A-Z]{0,3})\b", text)
                for item in text_matches:
                    clean = item.strip().upper()
                    if is_valid_donor_id(clean):
                        ids.add(clean)

        except Exception as e:
            print(f"Network/Scrape notice: {e}")
        finally:
            try:
                browser.close()
            except Exception:
                pass
    return ids

def main():
    print("🚀 Starting 24/7 continuous donor monitor on Railway (90s loop)...")
    while True:
        try:
            seen = load_seen()
            current = scrape_donor_ids()
            print(f"[{time.strftime('%X')}] Scanned site: Found {len(current)} valid donor IDs.")

            if len(current) > 10:  # Safety threshold: ensure page actually loaded
                new_ids = current - seen
                if new_ids:
                    print(f"🚨 NEW DONORS FOUND: {new_ids}")
                    send_pushover(new_ids)
                else:
                    print("No new donors.")
                save_seen(current)
            else:
                print("Warning: Insufficient donors found (site lag or timeout). Skipping state save to prevent false alarms.")

        except Exception as e:
            print(f"Loop cycle error: {e}")

        print("Sleeping 90 seconds until next check...\n")
        time.sleep(90)

if __name__ == "__main__":
    main()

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

JUNK = (
    "LIVDAP",
    "POPUP",
    "FILTER",
    "SCROLL",
    "HEADER",
    "HELIX",
    "FEATURED",
    "MATCH",
    "DONOR-SEARCH",
    "VIEW",
    "RESERVE",
    "FAVORITE",
    "NOTES",
    "LOGIN",
    "ETHNICITY",
    "AST-",
    "INFO-",
)

RE_FEATURED = (
    r"(?:Featured Donor|ID donor|Donor(?: ID)?)"
    r"\s*(?:100%\s*Match\s*)?[\s:]*"
    r"([0-9][0-9A-Za-z\-]{3,15})"
)
RE_HASH = r"(?:Donor ID\s*#|#)\s*([0-9A-Z\-]{4,16})"
RE_DASH = r"\b([0-9]{3,5}-[0-9]{2})\b"
RE_CHUNK = r"[0-9A-Za-z\-]{4,16}"


def load_seen():
    if STATE_FILE.exists():
        try:
            return set(json.loads(STATE_FILE.read_text()))
        except Exception:
            return set()
    return set()


def save_seen(ids):
    STATE_FILE.write_text(json.dumps(sorted(ids), indent=2))


def is_junk(s):
    u = s.strip().upper()
    if any(j in u for j in JUNK):
        return True
    if u in {"DONOR", "ID", "IDC", "YES", "NO", "NOW", "DETAILS"}:
        return True
    return False


def looks_like_donor_id(s):
    """
    Keep Fairfax card IDs only:
    41244, 51494C, 8693IDC, 200091IDC, 0124-18, 4AC2BE
    Drop 2829, 678241, 10000, LIVDAP-...
    """
    s = s.strip().upper()
    if is_junk(s):
        return False
    if re.fullmatch(r"[0-9]{3,5}-[0-9]{2}", s):
        return True
    if re.fullmatch(r"[0-9]{4,6}IDC", s):
        return True
    if re.fullmatch(r"[0-9]{4,6}[A-Z]", s):
        return True
    if re.fullmatch(r"[0-9]{5}", s):
        return True
    if re.fullmatch(r"[0-9A-Z]{5,8}", s):
        if re.search(r"[0-9]", s) and re.search(r"[A-Z]", s):
            return True
    return False


def add_id(ids, raw):
    clean = re.sub(r"[^0-9A-Za-z\-]", "", str(raw)).upper()
    if looks_like_donor_id(clean):
        ids.add(clean)


def send_pushover(new_ids):
    ids_sorted = sorted(new_ids)
    shown = ids_sorted[:40]
    extra = ""
    if len(ids_sorted) > 40:
        extra = "\n(+" + str(len(ids_sorted) - 40) + " more)"
    message = (
        "NEW egg donor(s) on the public list: "
        + str(len(ids_sorted))
        + "\n\nIDs: "
        + ", ".join(shown)
        + extra
        + "\n\nhttps://www.fairfaxeggbank.com/donor-search/"
    )
    data = {
        "token": PUSHOVER_TOKEN,
        "user": PUSHOVER_USER,
        "title": "NEW EGG DONOR ALERT",
        "message": message,
        "priority": 0,
        "sound": "pushover",
    }
    r = requests.post(
        "https://api.pushover.net/1/messages.json",
        data=data,
        timeout=30,
    )
    r.raise_for_status()
    print("Pushover alert sent:", r.json())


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
            viewport={"width": 1400, "height": 1800},
        )
        page = context.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
        time.sleep(6)

        for _ in range(8):
            page.evaluate("window.scrollBy(0, 900)")
            time.sleep(1.2)
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        time.sleep(3)

        content = page.content()

        for m in re.finditer(RE_FEATURED, content, re.IGNORECASE):
            add_id(ids, m.group(1))
        for m in re.finditer(RE_HASH, content, re.IGNORECASE):
            add_id(ids, m.group(1))
        for m in re.finditer(RE_DASH, content):
            add_id(ids, m.group(1))

        try:
            js = (
                "() => Array.from(document.querySelectorAll('body *'))"
                ".filter(el => el.children.length === 0)"
                ".map(el => (el.innerText || '').trim())"
                ".filter(t => t && t.length < 40)"
            )
            texts = page.evaluate(js)
            for t in texts or []:
                add_id(ids, t)
                for part in re.findall(RE_CHUNK, t):
                    add_id(ids, part)
        except Exception as e:
            print("text scrape warning:", e)

        browser.close()
    return ids


def main():
    print("Starting donor check...")
    seen = load_seen()
    current = scrape_donor_ids()
    print("Found", len(current), "current donor IDs")
    print("Sample:", sorted(current)[:25] if current else "none")

    if not current:
        print("WARNING: zero donors found – not updating state.")
        return

    if not seen:
        print("First run (notebook empty). Saving WITHOUT alerting.")
        save_seen(current)
        print("State updated. Phone stays quiet this time.")
        return

    print("Already knew:", len(seen))
    new_ids = current - seen
    if not new_ids:
        print("No new donors.")
        save_seen(current)
        print("State updated.")
        return

    print("NEW donors (" + str(len(new_ids)) + "):", sorted(new_ids)[:80])
    if len(new_ids) > 20:
        print("Too many new IDs - likely scraper noise. NOT alerting.")
        save_seen(current)
        print("State updated without Pushover.")
        return

    send_pushover(new_ids)
    save_seen(current)
    print("State updated.")


if __name__ == "__main__":
    main()

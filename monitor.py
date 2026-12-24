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

# Log-only so you can Search logs for these IDs. Alerts are for ANY new real ID.
WATCH_LIST = [
    "41244",
    "41244C",
    "41244IDC",
    "51494C",
    "8693IDC",
    "80275IDC",
    "200091IDC",
]

JUNK_SUBSTRINGS = (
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
    if any(j in u for j in JUNK_SUBSTRINGS):
        return True
    if u in {"DONOR", "ID", "IDC", "YES", "NO", "NOW", "DETAILS"}:
        return True
    return False


def looks_like_donor_id(s):
    """41244, 51494C, 8693IDC, 0221-06, 4AC2BE, 200091IDC"""
    s = s.strip().upper()
    if len(s) < 4 or len(s) > 16:
        return False
    if is_junk(s):
        return False
    if not re.fullmatch(r"[0-9A-Z\-]+", s):
        return False
    if not re.search(r"\d", s):
        return False
    return True


def send_pushover(new_ids):
    ids_sorted = sorted(new_ids)
    shown = ids_sorted[:40]
    extra = ""
    if len(ids_sorted) > 40:
        extra = f"\n(+{len(ids_sorted) - 40} more)"
    message = (
        f"NEW egg donor(s) on the public list: {len(ids_sorted)}\n\n"
        f"IDs: {', '.join(shown)}{extra}\n\n"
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


def add_id(ids, raw):
    clean = re.sub(r"[^0-9A-Za-z\-]", "", str(raw)).upper()
    if looks_like_donor_id(clean):
        ids.add(clean)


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

        for m in re.finditer(
            r"(?:Featured Donor|ID donor|Donor(?: ID)?)\s*(?:100%\s*Match\s*)?[\s:]*([0-9][0-9A-Za-z\-]{3,15})",
            content,
            re.IGNORECASE,
        ):
            add_id(ids, m.group(1))

        for m in re.finditer(r"(?:Donor ID\s*#|#)\s*([0-9A-Z\-]{4,16})", content, re.IGNORECASE):
            add_id(ids, m.group(1))

        for m in re.finditer(r"\b([0-9]{4,8}(?:I

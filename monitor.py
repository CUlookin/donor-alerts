import json
import os
import re
import requests
from playwright.sync_api import sync_playwright

URL = "https://www.fairfaxeggbank.com/donor-search/"
STATE_FILE = "seen_donors.json"
PUSHOVER_USER = os.getenv("PUSHOVER_USER")
PUSHOVER_TOKEN = os.getenv("PUSHOVER_TOKEN")


def send_pushover(title, message, emergency=True):
    payload = {
        "token": PUSHOVER_TOKEN,
        "user": PUSHOVER_USER,
        "title": title,
        "message": message,
        "url": URL,
        "url_title": "Open Fairfax Donor Search",
    }
    if emergency:
        payload.update({
            "priority": 2,      # Bypasses iPhone Silent / DND
            "retry": 60,        # Rings every 60 seconds
            "expire": 3600,     # Stops after 1 hour if unacknowledged
            "sound": "siren",
        })
    requests.post("https://api.pushover.net/1/messages.json", data=payload, timeout=15)


def fetch_donor_ids():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
        page.goto(URL, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(4000)  # Allow donor cards to finish rendering

        html = page.content()
        text = page.inner_text("body")
        browser.close()

    # Extract donor profile links or 4-5 digit donor IDs (e.g., "Donor 1234" or "/donor/1234")
    ids = set(re.findall(r"/donor[s]?/([A-Za-z0-9_-]+)", html, re.IGNORECASE))
    ids.update(re.findall(r"Donor\s*#?\s*(\d{3,6})", text, re.IGNORECASE))
    return sorted(ids)


def main():
    current_ids = fetch_donor_ids()
    print(f"Found {len(current_ids)} donor IDs: {current_ids[:10]}")

    if not current_ids:
        print("Warning: 0 donor IDs found (page may require login or different selector).")
        return

    if not os.path.exists(STATE_FILE):
        with open(STATE_FILE, "w") as f:
            json.dump(current_ids, f, indent=2)
        print("Baseline saved. Future runs will alert on new donors.")
        return

    with open(STATE_FILE, "r") as f:
        seen_ids = set(json.load(f))

    new_ids = [d for d in current_ids if d not in seen_ids]
    if new_ids:
        id_list = ", ".join(new_ids[:10])
        send_pushover(
            "🚨 NEW FAIRFAX EGG DONOR!",
            f"{len(new_ids)} new donor(s) just appeared: {id_list}",
            emergency=True,
        )
        print(f"ALARM SENT for new donors: {id_list}")

    # Save the combined history
    with open(STATE_FILE, "w") as f:
        json.dump(current_ids, f, indent=2)


if __name__ == "__main__":
    main()

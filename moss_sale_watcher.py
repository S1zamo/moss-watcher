#!/usr/bin/env python3
"""
Moss sale page watcher.

Loads the sale page in a real headless browser, collects every product link,
and sends a phone notification (via ntfy.sh) when a new one appears.

Setup (once):
    pip install playwright requests
    playwright install chromium

Run:
    python moss_sale_watcher.py

Then install the free "ntfy" app on your phone and subscribe to the topic
set in NTFY_TOPIC below.
"""

import json
import os
import re
import time
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

# ---------------- CONFIG ----------------
URL = "https://www.moss.co.uk/sale/shoes"
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "change-me-to-something-unique-12345")  # make this long and random
CHECK_EVERY_MINUTES = 10
PRODUCT_LINK_PATTERN = r"-\d{9}$"  # Moss product URLs end in a 9-digit code
STATE_FILE = Path(__file__).with_name("moss_seen.json")
# ----------------------------------------


def fetch_items():
    """Return {url: title} for every product link on the page."""
    items = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
            )
        )
        page.goto(URL, wait_until="networkidle", timeout=60000)

        # Dismiss cookie banner if present (best effort).
        for label in ("Accept All", "Accept all", "Accept"):
            try:
                page.get_by_role("button", name=label).first.click(timeout=2000)
                break
            except Exception:
                pass

        # Scroll to the bottom repeatedly to trigger lazy loading.
        last_height = 0
        for _ in range(30):
            page.mouse.wheel(0, 4000)
            page.wait_for_timeout(800)
            height = page.evaluate("document.body.scrollHeight")
            if height == last_height:
                break
            last_height = height

        anchors = page.eval_on_selector_all(
            "a[href]",
            "els => els.map(e => ({href: e.href, text: e.innerText}))",
        )
        browser.close()

    for a in anchors:
        href = a["href"].split("?")[0].split("#")[0]
        if re.search(PRODUCT_LINK_PATTERN, href):
            title = " ".join((a["text"] or "").split()) or href
            # Keep the longest title seen for a URL (image-only links are empty).
            if href not in items or len(title) > len(items[href]):
                items[href] = title
    return items


def load_seen():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return None


def save_seen(urls):
    STATE_FILE.write_text(json.dumps(sorted(urls), indent=2))


def notify(title, message, click_url):
    requests.post(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=message.encode("utf-8"),
        headers={"Title": title, "Click": click_url, "Tags": "shoe"},
        timeout=15,
    )


def check():
    items = fetch_items()
    if not items:
        print("No products found - the page may have blocked the request "
              "or PRODUCT_LINK_PATTERN needs adjusting.")
        return

    seen = load_seen()
    if seen is None:
        save_seen(items.keys())
        print(f"First run: recorded {len(items)} existing items as baseline.")
        return

    new_urls = [u for u in items if u not in set(seen)]
    for url in new_urls:
        print(f"NEW: {items[url]} -> {url}")
        notify("New Moss sale shoes", items[url], url)

    if new_urls:
        save_seen(set(seen) | set(items.keys()))
    else:
        print(f"No new items ({len(items)} on page).")


if __name__ == "__main__":
    if os.environ.get("RUN_ONCE"):
        check()
        raise SystemExit
    while True:
        try:
            check()
        except Exception as e:
            print(f"Check failed: {e}")
        time.sleep(CHECK_EVERY_MINUTES * 60)

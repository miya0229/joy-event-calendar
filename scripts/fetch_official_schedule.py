import json
import re
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "https://nearly-equal-joy.jp"
SCHEDULE = BASE + "/schedule/"
DATE_RE = re.compile(r"(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日")
CATEGORY_MAP = [
    ("握手会", "お話し会"),
    ("ライブ/イベント", "ライブ・コンサート"),
    ("リリース", "リリースイベント"),
    ("メディア", "その他"),
    ("誕生日", "その他"),
]

def clean(value):
    return re.sub(r"\s+", " ", value or "").strip()

def category_for(title):
    for prefix, category in CATEGORY_MAP:
        if title.startswith(prefix):
            return category, clean(title[len(prefix):])
    return "その他", title

def main():
    results = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(locale="ja-JP")
        page.goto(SCHEDULE, wait_until="networkidle", timeout=90000)
        page.wait_for_timeout(2500)
        links = page.locator('a[href*="/schedule/detail/"]').evaluate_all(
            """els => els.map(a => ({
                href: a.href,
                title: (a.innerText || a.textContent || "").trim()
            }))"""
        )
        seen_urls = set()
        for item in links:
            url = item["href"].split("#")[0]
            if url in seen_urls:
                continue
            seen_urls.add(url)
            title_text = clean(item["title"])
            if not title_text:
                continue
            detail = browser.new_page(locale="ja-JP")
            try:
                detail.goto(url, wait_until="domcontentloaded", timeout=45000)
                detail.wait_for_timeout(500)
                body = clean(detail.locator("body").inner_text(timeout=15000))
                page_title = clean(detail.title())
            except Exception:
                body, page_title = "", ""
            finally:
                detail.close()

            dates = sorted(set(
                f"{int(y):04d}-{int(m):02d}-{int(d):02d}"
                for y, m, d in DATE_RE.findall(body)
            ))
            category, short_title = category_for(title_text)
            if not short_title:
                short_title = page_title.split("｜")[0].strip()
            if not dates:
                continue

            for date in dates:
                key = f"{date}|{short_title}"
                results[key] = {
                    "id": "official-" + re.sub(r"[^a-zA-Z0-9]", "", date + short_title)[:60],
                    "date": date,
                    "name": short_title,
                    "category": category,
                    "place": "",
                    "memo": "公式スケジュール掲載",
                    "source": "official",
                    "url": url
                }
        browser.close()

    output = sorted(results.values(), key=lambda x: (x["date"], x["name"]))
    Path("official-events.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8"
    )
    print(f"Collected {len(output)} dated official event entries from {len(seen_urls)} schedule links.")

if __name__ == "__main__":
    main()

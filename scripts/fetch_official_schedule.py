import json
import re
from datetime import date
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "https://nearly-equal-joy.jp"
SCHEDULE = BASE + "/schedule/"
DATE_RE = re.compile(r"(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日")
CATEGORY_MAP = [
    ("握手会", "お話し会"),
    ("ライブ/イベント", "ライブ・コンサート"),
    ("メディア", "その他"),
    ("リリース", "リリースイベント"),
    ("誕生日", "その他"),
]

def clean(value):
    return re.sub(r"\s+", " ", value or "").strip()

def normalize(value):
    return re.sub(r"[\s　・「」『』【】（）()！!？?.,，。ー‐－]", "", clean(value)).lower()

def category_for(title):
    if "オンライン" in title and ("お話し会" in title or "サイン会" in title):
        return "オンラインお話し会", title
    if "ツーショット" in title or "撮影会" in title:
        return "特典会", title
    for prefix, category in CATEGORY_MAP:
        if title.startswith(prefix):
            return category, clean(title[len(prefix):])
    return "その他", title

def main():
    results = {}
    seen_urls = set()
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

            for event_date in dates:
                key = (event_date, normalize(short_title))
                results[key] = {
                    "id": "official-" + re.sub(r"[^a-zA-Z0-9]", "", event_date + short_title)[:60],
                    "date": event_date,
                    "name": short_title,
                    "category": category,
                    "place": "",
                    "memo": "公式スケジュール掲載",
                    "source": "official",
                    "url": url
                }
        browser.close()

    # Keep richer details already collected from official event pages, and keep
    # future official entries not yet visible in the current calendar month.
    output_path = Path("official-events.json")
    if output_path.exists():
        try:
            existing = json.loads(output_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            existing = []
    else:
        existing = []

    today = date.today().isoformat()
    for old in existing if isinstance(existing, list) else []:
        if not isinstance(old, dict) or not old.get("date") or not old.get("name"):
            continue
        key = (old["date"], normalize(old["name"]))
        if key in results:
            results[key] = {**results[key], **old, "source": "official"}
        elif old["date"] >= today:
            results[key] = {**old, "source": "official"}

    output = sorted(results.values(), key=lambda x: (x["date"], x["name"]))
    output_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8"
    )
    print(f"Collected {len(output)} official entries ({len(seen_urls)} schedule detail links checked).")

if __name__ == "__main__":
    main()

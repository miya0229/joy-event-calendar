import json
import re
from datetime import date
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE = "https://nearly-equal-joy.jp"
SCHEDULE_URL = BASE + "/schedule/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; JoyEventCalendar/1.0)"}

def get_soup(url):
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")

def dates_from(text):
    # Prefer the event date shown in the detail-page heading, not application dates.
    header_dates = set()
    for m, d, y in re.findall(r"(\d{1,2})\.(\d{1,2})\s+[A-Z]{3}\.\s*(20\d{2})", text):
        header_dates.add(f"{int(y):04d}-{int(m):02d}-{int(d):02d}")
    if header_dates:
        return sorted(header_dates)

    found = set()
    for y, m, d in re.findall(r"(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日", text):
        found.add(f"{int(y):04d}-{int(m):02d}-{int(d):02d}")
    return sorted(found)

def category_for(title, body):
    text = title + " " + body
    if "オンライン" in text and "お話し会" in text:
        return "オンラインお話し会"
    if "リリースイベント" in text or "スペシャルリリース" in text:
        return "リリースイベント"
    if "お話し会" in text and "オンライン" not in text:
        return "お話し会"
    if any(word in text for word in ("握手会", "撮影会", "サイン会", "特典会")):
        return "特典会"
    if "ライブ/イベント" in text or "ライブ・イベント" in text or "全国ツアー" in text or "コンサート" in text:
        return "ライブ・コンサート"
    return None

def main():
    soup = get_soup(SCHEDULE_URL)
    links = {}
    for a in soup.select('a[href*="/schedule/detail/"]'):
        href = urljoin(BASE, a.get("href", ""))
        title = " ".join(a.get_text(" ", strip=True).split())
        if href and title:
            links[href] = title

    if not links:
        raise RuntimeError("公式スケジュール内の詳細リンクを取得できませんでした。既存データは変更しません。")

    today = date.today().isoformat()
    events = []
    for url, calendar_title in links.items():
        try:
            detail = get_soup(url)
            body = " ".join(detail.get_text(" ", strip=True).split())
            title = detail.title.get_text(" ", strip=True) if detail.title else calendar_title
            title = re.sub(r"\s*[｜|].*$", "", title).strip()
            category = category_for(calendar_title + " " + title, body)
            if not category:
                continue
            event_dates = dates_from(body)
            if not event_dates:
                event_dates = dates_from(calendar_title)
            place_match = re.search(r"(?:会場|開催場所)\s*[：:]\s*([^。]+)", body)
            place = place_match.group(1).strip() if place_match else ""
            for event_date in event_dates:
                if event_date < today:
                    continue
                events.append({
                    "id": "official-" + re.sub(r"[^0-9]", "", url) + "-" + event_date,
                    "name": title,
                    "date": event_date,
                    "time": "",
                    "category": category,
                    "place": place,
                    "memo": "公式サイトから自動取得",
                    "source": "official",
                    "url": url,
                })

        except requests.RequestException as exc:
            print(f"取得失敗: {url}: {exc}")

    # Separate schedule links can point to the same event/date.
    unique = {}
    for item in events:
        unique.setdefault((item["date"], item["name"]), item)
    result = sorted(unique.values(), key=lambda item: (item["date"], item["name"]))
    if not result:
        raise RuntimeError("日付付きの対象イベントを抽出できませんでした。安全のため空データで上書きしません。")

    with open("official-events.json", "w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(f"{len(result)}件の公式イベントを保存しました。")

if __name__ == "__main__":
    main()

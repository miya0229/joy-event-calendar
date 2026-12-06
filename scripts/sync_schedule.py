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
    # Prefer date heading format where available; fallback to explicit Japanese dates.
    header_dates = set()
    for m, d, y in re.findall(r"(\d{1,2})\.(\d{1,2})\s+[A-Z]{3}\.\s*(20\d{2})", text):
        header_dates.add(f"{int(y):04d}-{int(m):02d}-{int(d):02d}")
    if header_dates:
        return sorted(header_dates)
    found = set()
    for y, m, d in re.findall(r"(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日", text):
        found.add(f"{int(y):04d}-{int(m):02d}-{int(d):02d}")
    return sorted(found)

def event_dates_from_news(body):
    # Only collect dates near labels that identify actual event dates.
    found = set()
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        if re.search(r"開催日|開催日時|開催日程|日程|日時", line):
            window = " ".join(lines[i:i+5])
            for y, m, d in re.findall(r"(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日", window):
                found.add(f"{int(y):04d}-{int(m):02d}-{int(d):02d}")
    return sorted(found)

def deadline_from(text):
    # Find application rounds (e.g. 第10次応募受付) and keep the latest
    # still-open closing date, rather than an obsolete first-round deadline.
    today = date.today()
    candidates = []
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        if not re.search(r"応募受付|受付期間|申込期間|応募期間|受付締切|申込締切|応募締切", line):
            continue
        window = " ".join(lines[i:i + 3])
        dates = re.findall(r"(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日", window)
        parsed = []
        for y, m, d in dates:
            try:
                parsed.append(date(int(y), int(m), int(d)))
            except ValueError:
                continue
        if parsed:
            closing = parsed[-1]
            if closing >= today:
                candidates.append(closing)
    if candidates:
        closing = max(candidates)
        return f"{closing.year}年{closing.month}月{closing.day}日まで"
    # Fallback for older article layouts with a single labelled deadline.
    direct_match = re.search(
        r"(?:受付締切|申込締切|応募締切|締切)[：:： ]{0,3}(20\d{2}年\s*\d{1,2}月\s*\d{1,2}日(?:[^\n。]{0,12})?)",
        text,
    )
    if direct_match:
        return re.sub(r"\s*[a-zA-Z]+\s*$", "", " ".join(direct_match.group(1).split())).strip()
    return ""

def clean_place(text):
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip()]
    for i, line in enumerate(lines):
        if re.search(r"(?:会場|開催場所|会場名)", line):
            value = re.split(r"(?:会場|開催場所|会場名)\s*[：:]?\s*", line, maxsplit=1)[-1]
            value = re.sub(r"^20\d{2}年\s*\d{1,2}月\s*\d{1,2}日(?:[（(][^）)]*[）)])?\s*[：:]?\s*", "", value)
            value = re.split(r"開場|開演|開始|受付|販売|配信|出演|日時|備考|詳細|▼", value)[0]
            value = value.strip(" 　：:・】〗[]【〖")
            if value and len(value) < 100 and not re.search(r"JavaScript|オフィシャルサイト|サービス", value):
                return value
            for candidate in lines[i + 1:i + 4]:
                candidate = candidate.strip(" 　：:・")
                if re.search(r"(?:ホール|アリーナ|メッセ|会館|展示場|パシフィコ|TOYOTA ARENA)", candidate, re.I):
                    return candidate[:80]
    for line in lines:
        match = re.search(r"(?:会場|開催場所|会場名)[^：:]{0,20}[：:]\s*(.+)", line)
        if match:
            value = re.sub(r"^20\d{2}年\s*\d{1,2}月\s*\d{1,2}日(?:[（(][^）)]*[）)])?\s*", "", match.group(1))
            value = value.strip(" 　：:・】〗[]【〖")
            if re.search(r"(?:ホール|アリーナ|メッセ|会館|展示場|パシフィコ|TOYOTA ARENA)", value, re.I):
                return value[:80]
    return ""

def place_from_title(title):
    # Some schedule cards include the venue in their title.
    match = re.search(r"(東京都|千葉県|神奈川県|埼玉県|大阪府|愛知県|福岡県|北海道)[・･、 ]+(.+?)(?:$|[｜|])", title)
    return (match.group(1) + "・" + match.group(2)).strip()[:80] if match else ""

def clean_time(text):
    # Prefer the actual start time, not reception/check-in opening time.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in lines:
        if "受付開始" in line or "受付時間" in line:
            continue
        match = re.search(
            r"(?:開始時間|開始時刻|開始|開演|スタート)\s*[：:/]?\s*(\d{1,2})[：:](\d{2})",
            line,
        )
        if match:
            hour, minute = map(int, match.groups())
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                return f"{hour:02d}:{minute:02d}"
    return ""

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

    # Scan a wider range of official NEWS archive pages for older announcements with future event dates.
    news_links = {}
    for page_no in range(1, 21):
        news_url = BASE + "/news/" if page_no == 1 else BASE + f"/news/{page_no}/"
        try:
            news_soup = get_soup(news_url)
        except requests.RequestException as exc:
            print(f"NEWS一覧取得失敗: {news_url}: {exc}")
            continue
        for a in news_soup.select('a[href*="/news/detail/"]'):
            href = urljoin(BASE, a.get("href", ""))
            label = " ".join(a.get_text(" ", strip=True).split())
            if href and label:
                news_links[href] = label

    today = date.today().isoformat()
    events = []
    for url, calendar_title in links.items():
        try:
            detail = get_soup(url)
            body = "\n".join(line.strip() for line in detail.stripped_strings)
            title = detail.title.get_text(" ", strip=True) if detail.title else calendar_title
            title = re.sub(r"\s*[｜|].*$", "", title).strip()
            category = category_for(calendar_title + " " + title, body)
            if not category:
                continue
            event_dates = dates_from(body)
            if not event_dates:
                event_dates = dates_from(calendar_title)
            place = clean_place(body) or place_from_title(title) or ("オンライン" if "オンライン" in category else "")
            event_time = clean_time(body)
            deadline = deadline_from(body)
            for event_date in event_dates:
                if event_date < today:
                    continue
                events.append({
                    "id": "official-" + re.sub(r"[^0-9]", "", url) + "-" + event_date,
                    "name": title,
                    "date": event_date,
                    "time": event_time,
                    "category": category,
                    "place": place,
                    "deadline": deadline,
                    "memo": "公式サイトから自動取得",
                    "source": "official",
                    "url": url,
                })

        except requests.RequestException as exc:
            print(f"取得失敗: {url}: {exc}")

    for url, news_label in news_links.items():
        try:
            detail = get_soup(url)
            body = "\n".join(line.strip() for line in detail.stripped_strings)
            title = detail.title.get_text(" ", strip=True) if detail.title else news_label
            title = re.sub(r"\s*[｜|].*$", "", title).strip()
            category = category_for(news_label + " " + title, body)
            if not category:
                continue
            deadline = deadline_from(body)
            place = clean_place(body) or place_from_title(title)
            event_time = clean_time(body)
            for event_date in event_dates_from_news(body):
                if event_date < today:
                    continue
                events.append({
                    "id": "news-" + re.sub(r"[^0-9]", "", url) + "-" + event_date,
                    "name": title,
                    "date": event_date,
                    "time": event_time,
                    "category": category,
                    "place": place,
                    "deadline": deadline,
                    "memo": "公式NEWSから自動取得。詳細は公式ページで確認",
                    "source": "official",
                    "url": url,
                })
        except requests.RequestException as exc:
            print(f"NEWS詳細取得失敗: {url}: {exc}")

    # Preserve verified details when the current scrape returns empty or malformed fields.
    existing = []
    try:
        with open("official-events.json", encoding="utf-8") as file:
            existing = json.load(file)
    except (OSError, json.JSONDecodeError):
        existing = []
    old_by_key = {(item.get("url"), item.get("date")): item for item in existing}
    for item in events:
        old = old_by_key.get((item.get("url"), item.get("date")), {})
        for field in ("time", "place", "deadline"):
            current = (item.get(field) or "").strip()
            previous = (old.get(field) or "").strip()
            malformed_place = field == "place" and (
                len(current) < 2 or re.search(r"20\d{2}年|オフィシャルサイト|JavaScript|^】+$", current)
            )
            if previous and (not current or malformed_place):
                item[field] = previous

    # Keep future official items already known locally if an announcement is temporarily absent from the archive.
    scraped_keys = {(item.get("url"), item.get("date")) for item in events}
    for old in existing:
        old_key = (old.get("url"), old.get("date"))
        if old.get("date", "") >= today and old_key not in scraped_keys:
            events.append(old)

    # Separate schedule links can point to the same event/date.
    unique = {}
    for item in events:
        key = (item["date"], item["name"])
        if key not in unique:
            unique[key] = item
        else:
            for field in ("time", "place", "deadline"):
                if not unique[key].get(field) and item.get(field):
                    unique[key][field] = item[field]
    result = sorted(unique.values(), key=lambda item: (item["date"], item["name"]))
    if not result:
        raise RuntimeError("日付付きの対象イベントを抽出できませんでした。安全のため空データで上書きしません。")

    with open("official-events.json", "w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
        file.write("\n")
    print(f"{len(result)}件の公式イベントを保存しました。")

if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
크레마 사운드용 무전원(GitHub Pages) 대시보드 생성기 v3
- 왼쪽: 서울/제천/울산 오늘 날씨 + 달력 + 내일 날씨 + 디데이(D-Day)
- 오른쪽: 속보 + 주요 이슈 + 환율·증시·금·코인 (2x3 요약)
- Firefox 68 전체화면 유지(softRefresh) + 한국 시간(UTC+9) 실시간 시계
"""

import calendar
import datetime
import html as html_mod
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("[ERROR] Pillow가 필요합니다. pip install pillow")
    sys.exit(1)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REFRESH_SECONDS = 900  # 15분마다 자동 갱신

CITIES = [
    {"name": "서울", "lat": 37.5665, "lon": 126.9780},
    {"name": "제천", "lat": 37.1326, "lon": 128.1909},
    {"name": "울산", "lat": 35.5384, "lon": 129.3114},
]

# 원하는 디데이(D-Day)를 아래에 자유롭게 추가·수정하세요! (지나간 날은 자동으로 숨겨집니다)
DDAYS = [
    ("크리스마스", "2026-12-25"),
    ("새해 첫날", "2027-01-01"),
    ("설날", "2027-02-07"),
    ("내 생일", "2027-02-25"),
    ("추석", "2027-09-15"),
]

MARKET_SYMBOLS = [
    ("달러/원", "KRW=X", "fx1"),
    ("100엔/원", "JPYKRW=X", "jpy100"),
    ("코스피", "^KS11", "idx"),
    ("나스닥", "^IXIC", "idx"),
    ("금 (oz)", "GC=F", "usd"),
    ("비트코인", "BTC-USD", "usd0"),
]

RSS_FEEDS = [
    ("속보", "https://www.yna.co.kr/rss/news.xml"),
    ("주요 이슈", "https://news.google.com/rss?hl=ko&gl=KR&ceid=KR:ko"),
]

WMO_CODE_MAP = {
    0: "맑음",
    1: "대체로 맑음",
    2: "구름 조금",
    3: "흐림",
    45: "안개",
    48: "짙은 안개",
    51: "이슬비",
    53: "이슬비",
    55: "강한 이슬비",
    56: "어는 이슬비",
    57: "강한 어는비",
    61: "약한 비",
    63: "비",
    65: "강한 비",
    66: "어는 비",
    67: "강한 어는비",
    71: "약한 눈",
    73: "눈",
    75: "강한 눈",
    77: "싸락눈",
    80: "소나기",
    81: "소나기",
    82: "강한 소나기",
    85: "눈보라",
    86: "강한 눈보라",
    95: "뇌우",
    96: "우박 뇌우",
    99: "강한 뇌우",
}

WEEKDAY_KO = ["월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일"]
KST = datetime.timezone(datetime.timedelta(hours=9))


def find_fonts():
    regular_candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf",
        "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
        r"C:\Windows\Fonts\malgun.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    ]
    bold_candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.ttf",
        "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
        r"C:\Windows\Fonts\malgunbd.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    ]
    reg = next((p for p in regular_candidates if os.path.exists(p)), None)
    bold = next((p for p in bold_candidates if os.path.exists(p)), reg)
    return reg, bold


FONT_REG_PATH, FONT_BOLD_PATH = find_fonts()


def load_font(size, bold=False):
    path = FONT_BOLD_PATH if bold else FONT_REG_PATH
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def fetch_url(url, timeout=12):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (CremaDashboard/GH-v3)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def get_weather(city):
    params = urllib.parse.urlencode(
        {
            "latitude": city["lat"],
            "longitude": city["lon"],
            "current": "temperature_2m,relative_humidity_2m,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "Asia/Seoul",
            "forecast_days": 2,
        }
    )
    url = "https://api.open-meteo.com/v1/forecast?" + params
    try:
        raw = fetch_url(url, timeout=12)
        data = json.loads(raw.decode("utf-8"))
        cur = data.get("current", {})
        daily = data.get("daily", {})
        code = int(cur.get("weather_code", -1))
        tmr_code = int(daily.get("weather_code", [0, -1])[1])
        return {
            "name": city["name"],
            "ok": True,
            "temp": round(float(cur.get("temperature_2m", 0))),
            "humidity": int(cur.get("relative_humidity_2m", 0)),
            "desc": WMO_CODE_MAP.get(code, "알 수 없음"),
            "min_t": round(float(daily.get("temperature_2m_min", [0, 0])[0])),
            "max_t": round(float(daily.get("temperature_2m_max", [0, 0])[0])),
            "pop": int(daily.get("precipitation_probability_max", [0, 0])[0] or 0),
            "tmr_desc": WMO_CODE_MAP.get(tmr_code, "알 수 없음"),
            "tmr_min": round(float(daily.get("temperature_2m_min", [0, 0])[1])),
            "tmr_max": round(float(daily.get("temperature_2m_max", [0, 0])[1])),
            "tmr_pop": int(daily.get("precipitation_probability_max", [0, 0])[1] or 0),
        }
    except Exception:
        return {"name": city["name"], "ok": False}


def get_markets():
    results = []
    for label, sym, fmt in MARKET_SYMBOLS:
        try:
            url = (
                "https://query1.finance.yahoo.com/v8/finance/chart/"
                + urllib.parse.quote(sym)
                + "?interval=1d&range=2d"
            )
            raw = fetch_url(url, timeout=10)
            data = json.loads(raw.decode("utf-8"))
            meta = data["chart"]["result"][0]["meta"]
            price = meta.get("regularMarketPrice")
            prev = meta.get("chartPreviousClose") or meta.get("previousClose")
            if price is None:
                raise ValueError("no price")
            pct = ((price - prev) / prev * 100.0) if prev else 0.0
            if fmt == "jpy100":
                val_str = f"{price * 100:,.1f}원"
            elif fmt == "fx1":
                val_str = f"{price:,.1f}원"
            elif fmt == "idx":
                val_str = f"{price:,.1f}"
            elif fmt == "usd":
                val_str = f"${price:,.1f}"
            else:
                val_str = f"${price:,.0f}"
            arrow = "▲" if pct > 0.01 else ("▼" if pct < -0.01 else "-")
            pct_str = f"{arrow}{abs(pct):.2f}%"
            results.append({"label": label, "value": val_str, "pct": pct_str, "ok": True})
        except Exception:
            results.append({"label": label, "value": "--", "pct": "", "ok": False})
    return results


def get_upcoming_ddays(now, limit=3):
    today = now.date()
    items = []
    for label, date_str in DDAYS:
        try:
            target = datetime.date.fromisoformat(date_str)
            diff = (target - today).days
            if diff < 0:
                continue
            badge = "D-DAY" if diff == 0 else f"D-{diff}"
            items.append({"label": label, "date": target.strftime("%m.%d"), "badge": badge, "diff": diff})
        except Exception:
            continue
    items.sort(key=lambda x: x["diff"])
    return items[:limit]


def clean_title(title):
    return re.sub(r"\s+", " ", (title or "").strip())


def parse_pubdate(pub_str):
    if not pub_str:
        return ""
    try:
        dt = parsedate_to_datetime(pub_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(KST).strftime("%H:%M")
    except Exception:
        return ""


def get_news(limit_per_feed=3):
    sections = []
    for label, url in RSS_FEEDS:
        items = []
        try:
            raw = fetch_url(url, timeout=12)
            root = ET.fromstring(raw)
            for item in root.findall(".//item"):
                title = clean_title(item.findtext("title"))
                pub = parse_pubdate(item.findtext("pubDate"))
                source = ""
                if label == "주요 이슈" and " - " in title:
                    parts = title.rsplit(" - ", 1)
                    title = parts[0].strip()
                    source = parts[1].strip()
                if not title:
                    continue
                items.append({"title": title, "pub": pub, "source": source})
                if len(items) >= limit_per_feed:
                    break
        except Exception:
            items.append({"title": "뉴스를 불러오지 못했습니다.", "pub": "", "source": ""})
        sections.append({"label": label, "items": items})
    return sections


def wrap_text(draw, text, font, max_width, max_lines=2):
    lines = []
    current = ""
    for ch in text:
        test = current + ch
        if draw.textbbox((0, 0), test, font=font)[2] <= max_width:
            current = test
        else:
            lines.append(current)
            current = ch
            if len(lines) >= max_lines - 1:
                break
    if current:
        if len(lines) == max_lines - 1 and draw.textbbox((0, 0), current, font=font)[2] > max_width:
            while current and draw.textbbox((0, 0), current + "…", font=font)[2] > max_width:
                current = current[:-1]
            lines.append(current + "…")
        else:
            lines.append(current)
    joined_len = sum(len(l.rstrip("…")) for l in lines)
    if joined_len < len(text) and lines and not lines[-1].endswith("…"):
        last = lines[-1]
        while last and draw.textbbox((0, 0), last + "…", font=font)[2] > max_width:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines[:max_lines]


def render_dashboard_image(now, weathers, news_sections, markets, ddays):
    W, H = 680, 600
    img = Image.new("RGB", (W, H), "#FFFFFF")
    draw = ImageDraw.Draw(img)

    f_date_big = load_font(28, bold=True)
    f_upd = load_font(12, bold=False)
    f_city = load_font(15, bold=True)
    f_temp = load_font(30, bold=True)
    f_wdesc = load_font(12, bold=True)
    f_wmeta = load_font(10, bold=False)
    f_cal_title = load_font(14, bold=True)
    f_cal_th = load_font(11, bold=True)
    f_cal_td = load_font(13, bold=False)
    f_cal_today = load_font(13, bold=True)
    f_sec = load_font(13, bold=True)
    f_news = load_font(12, bold=False)
    f_nmeta = load_font(10, bold=False)
    f_mkt_lbl = load_font(11, bold=False)
    f_mkt_val = load_font(15, bold=True)
    f_mkt_pct = load_font(10, bold=False)

    # 헤더
    date_str = f"{now.year}.{now.month:02d}.{now.day:02d} {WEEKDAY_KO[now.weekday()]}"
    draw.text((16, 10), date_str, fill="#000000", font=f_date_big)
    draw.text((18, 44), f"갱신 {now.strftime('%H:%M')}", fill="#555555", font=f_upd)
    draw.line((14, 66, W - 14, 66), fill="#000000", width=3)

    # 왼쪽: 오늘 날씨
    lx, ly, lw = 14, 78, 306
    wh = 136
    draw.rectangle((lx, ly, lx + lw, ly + wh), outline="#000000", width=2)
    col_w = lw // 3
    for i, w in enumerate(weathers[:3]):
        cx = lx + i * col_w
        if i > 0:
            draw.line((cx, ly, cx, ly + wh), fill="#000000", width=1)
        center_x = cx + col_w // 2

        def dc(y, text, font, fill="#000000"):
            tw = draw.textbbox((0, 0), text, font=font)[2]
            draw.text((center_x - tw // 2, y), text, fill=fill, font=font)

        dc(ly + 8, w["name"], f_city)
        if w.get("ok"):
            dc(ly + 30, f"{w['temp']}°", f_temp)
            dc(ly + 72, w["desc"], f_wdesc)
            dc(ly + 92, f"{w['min_t']}°/{w['max_t']}°", f_wmeta)
            dc(ly + 109, f"강수 {w['pop']}% · {w['humidity']}%", f_wmeta)
        else:
            dc(ly + 36, "--°", f_temp)

    # 왼쪽: 달력
    cy = ly + wh + 10
    ch = 200
    draw.rectangle((lx, cy, lx + lw, cy + ch), outline="#000000", width=2)
    ctitle = f"{now.year}년 {now.month}월"
    ctw = draw.textbbox((0, 0), ctitle, font=f_cal_title)[2]
    draw.text((lx + (lw - ctw) // 2, cy + 7), ctitle, fill="#000000", font=f_cal_title)
    draw.line((lx + 8, cy + 28, lx + lw - 8, cy + 28), fill="#000000", width=1)
    days_hdr = ["일", "월", "화", "수", "목", "금", "토"]
    gx, gw = lx + 10, lw - 20
    cw = gw / 7.0
    for idx, d in enumerate(days_hdr):
        dw = draw.textbbox((0, 0), d, font=f_cal_th)[2]
        draw.text((gx + idx * cw + cw / 2 - dw / 2, cy + 33), d, fill="#000000", font=f_cal_th)
    draw.line((lx + 8, cy + 50, lx + lw - 8, cy + 50), fill="#000000", width=1)
    weeks = calendar.Calendar(firstweekday=6).monthdayscalendar(now.year, now.month)
    rs = cy + 54
    rh = (cy + ch - rs - 6) / float(len(weeks))
    for r_idx, week in enumerate(weeks):
        ry = rs + r_idx * rh
        for c_idx, day in enumerate(week):
            if day == 0:
                continue
            cx_c = gx + c_idx * cw + cw / 2
            ds = str(day)
            if day == now.day:
                draw.rectangle((cx_c - 13, ry + rh / 2 - 11, cx_c + 13, ry + rh / 2 + 11), fill="#000000")
                bb = draw.textbbox((0, 0), ds, font=f_cal_today)
                draw.text((cx_c - (bb[2] - bb[0]) / 2, ry + rh / 2 - (bb[3] - bb[1]) / 2 - 1), ds, fill="#FFFFFF", font=f_cal_today)
            else:
                fu = f_cal_today if c_idx in (0, 6) else f_cal_td
                bb = draw.textbbox((0, 0), ds, font=fu)
                draw.text((cx_c - (bb[2] - bb[0]) / 2, ry + rh / 2 - (bb[3] - bb[1]) / 2 - 1), ds, fill="#000000", font=fu)

    # 왼쪽: 내일 날씨
    ty = cy + ch + 10
    draw.rectangle((lx, ty, lx + lw, ty + 22), fill="#000000")
    draw.text((lx + 8, ty + 3), "내일 날씨", fill="#FFFFFF", font=f_sec)
    ty_box = ty + 22
    th_box = 56
    draw.rectangle((lx, ty_box, lx + lw, ty_box + th_box), outline="#000000", width=2)
    for i, w in enumerate(weathers[:3]):
        cx = lx + i * col_w
        if i > 0:
            draw.line((cx, ty_box, cx, ty_box + th_box), fill="#000000", width=1)
        center_x = cx + col_w // 2

        def dtc(y, text, font):
            tw = draw.textbbox((0, 0), text, font=font)[2]
            draw.text((center_x - tw // 2, y), text, fill="#000000", font=font)

        if w.get("ok"):
            dtc(ty_box + 5, f"{w['name']} · {w['tmr_desc']}", f_wdesc)
            dtc(ty_box + 26, f"{w['tmr_min']}° / {w['tmr_max']}° · 강수 {w['tmr_pop']}%", f_wmeta)

    # 왼쪽: 디데이
    dy = ty_box + th_box + 10
    draw.rectangle((lx, dy, lx + lw, dy + 22), fill="#000000")
    draw.text((lx + 8, dy + 3), "디데이 (D-Day)", fill="#FFFFFF", font=f_sec)
    dy_box = dy + 22
    draw.rectangle((lx, dy_box, lx + lw, H - 12), outline="#000000", width=2)
    if ddays:
        step = (H - 12 - dy_box) / float(len(ddays))
        for idx, it in enumerate(ddays):
            ry = dy_box + idx * step
            if idx > 0:
                draw.line((lx + 8, ry, lx + lw - 8, ry), fill="#AAAAAA", width=1)
            draw.text((lx + 10, ry + step / 2 - 8), f"{it['label']} ({it['date']})", fill="#000000", font=f_wdesc)
            bw = draw.textbbox((0, 0), it["badge"], font=f_wdesc)[2]
            draw.text((lx + lw - 12 - bw, ry + step / 2 - 8), it["badge"], fill="#000000", font=f_wdesc)

    # 구분선
    draw.line((332, 78, 332, H - 12), fill="#000000", width=2)

    # 오른쪽: 속보 / 주요 이슈
    rx, ry, rw = 344, 78, 322
    cur_y = ry
    for sec in news_sections:
        draw.rectangle((rx, cur_y, rx + rw, cur_y + 22), fill="#000000")
        draw.text((rx + 8, cur_y + 3), sec["label"], fill="#FFFFFF", font=f_sec)
        cur_y += 26
        for idx, it in enumerate(sec["items"], 1):
            lines = wrap_text(draw, f"{idx}. {it['title']}", f_news, rw - 6, max_lines=2)
            for line in lines:
                draw.text((rx + 2, cur_y), line, fill="#000000", font=f_news)
                cur_y += 16
            mp = [p for p in [it.get("source"), it.get("pub")] if p]
            if mp:
                draw.text((rx + 14, cur_y), " · ".join(mp), fill="#444444", font=f_nmeta)
                cur_y += 14
            draw.line((rx + 2, cur_y, rx + rw - 2, cur_y), fill="#BBBBBB", width=1)
            cur_y += 5
        cur_y += 4

    # 오른쪽 하단: 환율 · 증시 · 금 · 코인 (2x3)
    my = max(cur_y + 2, 412)
    draw.rectangle((rx, my, rx + rw, my + 22), fill="#000000")
    draw.text((rx + 8, my + 3), "환율 · 증시 · 금 · 코인", fill="#FFFFFF", font=f_sec)
    mb_y = my + 22
    mb_h = H - 12 - mb_y
    draw.rectangle((rx, mb_y, rx + rw, mb_y + mb_h), outline="#000000", width=2)
    cell_w = rw / 3.0
    cell_h = mb_h / 2.0
    for i in range(1, 3):
        draw.line((rx + i * cell_w, mb_y, rx + i * cell_w, mb_y + mb_h), fill="#000000", width=1)
    draw.line((rx, mb_y + cell_h, rx + rw, mb_y + cell_h), fill="#000000", width=1)
    for idx, m in enumerate(markets[:6]):
        r, c = idx // 3, idx % 3
        cx = rx + c * cell_w + cell_w / 2
        cy_m = mb_y + r * cell_h
        for off_y, txt, fnt in [
            (8, m["label"], f_mkt_lbl),
            (25, m["value"], f_mkt_val),
            (46, m["pct"], f_mkt_pct),
        ]:
            tw = draw.textbbox((0, 0), txt, font=fnt)[2]
            draw.text((cx - tw / 2, cy_m + off_y), txt, fill="#000000", font=fnt)

    return img


def write_wrapper_html(filename, img_name, ts, title="크레마 대시보드"):
    doc = f"""<!DOCTYPE html>
<html lang="ko" style="margin:0;padding:0;height:100%;overflow:hidden;">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<meta http-equiv="refresh" content="{REFRESH_SECONDS}">
<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
<meta http-equiv="Pragma" content="no-cache">
<title>{title}</title>
</head>
<body style="margin:0;padding:0;background-color:#FFFFFF;text-align:center;overflow:hidden;height:100%;">
<img src="{img_name}?t={ts}" alt="dashboard" style="width:100%;height:auto;max-height:100%;display:block;border:0;margin:0 auto;">
</body>
</html>
"""
    with open(os.path.join(BASE_DIR, filename), "w", encoding="utf-8") as f:
        f.write(doc)


def write_live_clock_html(now, weathers, news_sections, markets, ddays):
    # 오늘 날씨
    w_cols = []
    for i, w in enumerate(weathers[:3]):
        cls = "w-cell w-last" if i == 2 else "w-cell"
        if w.get("ok"):
            w_cols.append(
                f'<div class="{cls}">'
                f'<div class="w-city">{html_mod.escape(w["name"])}</div>'
                f'<div class="w-temp">{w["temp"]}&deg;</div>'
                f'<div class="w-desc">{html_mod.escape(w["desc"])}</div>'
                f'<div class="w-meta">{w["min_t"]}&deg;/{w["max_t"]}&deg; &middot; {w["pop"]}%</div>'
                f'</div>'
            )
        else:
            w_cols.append(f'<div class="{cls}"><div class="w-city">{html_mod.escape(w["name"])}</div><div class="w-temp">--&deg;</div></div>')
    weather_html = "".join(w_cols)

    # 내일 날씨
    tmr_cols = []
    for i, w in enumerate(weathers[:3]):
        cls = "tmr-cell w-last" if i == 2 else "tmr-cell"
        if w.get("ok"):
            tmr_cols.append(
                f'<div class="{cls}">'
                f'<div class="tmr-top"><b>{html_mod.escape(w["name"])}</b> {html_mod.escape(w["tmr_desc"])}</div>'
                f'<div class="tmr-sub">{w["tmr_min"]}&deg; / {w["tmr_max"]}&deg; &middot; 강수 {w["tmr_pop"]}%</div>'
                f'</div>'
            )
        else:
            tmr_cols.append(f'<div class="{cls}"><b>{html_mod.escape(w["name"])}</b> --</div>')
    tmr_html = "".join(tmr_cols)

    # 디데이
    dday_rows = "".join(
        f'<div class="dday-row"><span>{html_mod.escape(d["label"])} <small>({d["date"]})</small></span><b>{d["badge"]}</b></div>'
        for d in ddays
    )

    # 달력
    weeks = calendar.Calendar(firstweekday=6).monthdayscalendar(now.year, now.month)
    cal_rows = ['<tr>' + ''.join(f'<th>{d}</th>' for d in ["일","월","화","수","목","금","토"]) + '</tr>']
    for week in weeks:
        cells = []
        for idx, day in enumerate(week):
            if day == 0:
                cells.append('<td>&nbsp;</td>')
            elif day == now.day:
                cells.append(f'<td class="today">{day}</td>')
            elif idx == 0 or idx == 6:
                cells.append(f'<td class="wkend">{day}</td>')
            else:
                cells.append(f'<td>{day}</td>')
        cal_rows.append('<tr>' + ''.join(cells) + '</tr>')
    cal_html = f'<div class="cal-title">{now.year}년 {now.month}월</div><table class="cal-table">' + ''.join(cal_rows) + '</table>'

    # 뉴스
    news_blocks = []
    for sec in news_sections:
        items_html = []
        for idx, it in enumerate(sec["items"], 1):
            mp = []
            if it.get("source"):
                mp.append(html_mod.escape(it["source"]))
            if it.get("pub"):
                mp.append(html_mod.escape(it["pub"]))
            meta_str = " &middot; ".join(mp)
            items_html.append(
                f'<div class="news-item"><b>{idx}.</b> {html_mod.escape(it["title"])}'
                + (f'<div class="news-meta">{meta_str}</div>' if meta_str else '')
                + '</div>'
            )
        news_blocks.append(f'<div class="sec-title">{html_mod.escape(sec["label"])}</div>' + ''.join(items_html))
    news_html = ''.join(news_blocks)

    # 환율·증시·금·코인
    mkt_cells = "".join(
        f'<div class="mkt-cell">'
        f'<div class="mkt-lbl">{html_mod.escape(m["label"])}</div>'
        f'<div class="mkt-val">{html_mod.escape(m["value"])}</div>'
        f'<div class="mkt-pct">{html_mod.escape(m["pct"])}</div>'
        f'</div>'
        for m in markets[:6]
    )

    time_str = now.strftime("%H:%M")
    date_str = f"{now.year}.{now.month:02d}.{now.day:02d} {WEEKDAY_KO[now.weekday()]}"

    doc = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<meta name="mobile-web-app-capable" content="yes">
<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
<title>크레마 실시간 대시보드</title>
<style>
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0; padding: 0; width: 100%; height: 100%;
  background: #fff; color: #000;
  font-family: sans-serif;
  overflow: hidden;
}}
#stage {{
  background: #fff;
  padding: 8px 12px;
  transform-origin: 0 0;
  display: flex;
  flex-direction: column;
}}
.header {{
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  border-bottom: 3px solid #000;
  padding-bottom: 5px;
  margin-bottom: 7px;
  flex-shrink: 0;
}}
.clock {{ font-size: 42px; font-weight: bold; line-height: 1; letter-spacing: -1px; }}
.date-wrap {{ margin-left: 12px; }}
.date {{ font-size: 17px; font-weight: bold; line-height: 1.15; }}
.upd {{ font-size: 10px; color: #555; }}
.btns a {{
  display: inline-block;
  border: 1px solid #000;
  color: #000;
  text-decoration: none;
  font-size: 11px;
  font-weight: bold;
  padding: 2px 6px;
  margin-left: 3px;
}}
.btns a.active {{ background: #000; color: #fff; }}
.main {{
  display: flex;
  flex: 1;
  min-height: 0;
}}
.left {{
  width: 46%;
  padding-right: 9px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}}
.right {{
  width: 54%;
  border-left: 2px solid #000;
  padding-left: 9px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  overflow: hidden;
}}
.w-box {{
  display: flex;
  border: 2px solid #000;
  margin-bottom: 6px;
}}
.w-cell {{
  flex: 1;
  text-align: center;
  padding: 6px 2px;
  border-right: 1px solid #000;
}}
.w-last {{ border-right: none; }}
.w-city {{ font-size: 13px; font-weight: bold; }}
.w-temp {{ font-size: 26px; font-weight: bold; line-height: 1.1; margin: 1px 0; }}
.w-desc {{ font-size: 11px; font-weight: bold; }}
.w-meta {{ font-size: 10px; margin-top: 1px; }}
.cal-box {{
  border: 2px solid #000;
  padding: 4px 6px;
  margin-bottom: 6px;
}}
.cal-title {{
  text-align: center; font-size: 13px; font-weight: bold;
  border-bottom: 1px solid #000; padding-bottom: 2px; margin-bottom: 2px;
}}
.cal-table {{ width: 100%; border-collapse: collapse; text-align: center; }}
.cal-table th {{ font-size: 11px; border-bottom: 1px solid #000; padding: 2px 0; }}
.cal-table td {{ font-size: 12px; padding: 3.5px 0; }}
.cal-table td.wkend {{ font-weight: bold; }}
.cal-table td.today {{ background: #000; color: #fff; font-weight: bold; }}
.sec-title {{
  background: #000; color: #fff; font-size: 12px; font-weight: bold;
  padding: 2px 6px; margin-bottom: 0;
}}
.tmr-box {{
  display: flex;
  border: 2px solid #000;
  border-top: none;
  margin-bottom: 6px;
}}
.tmr-cell {{
  flex: 1;
  text-align: center;
  padding: 5px 2px;
  border-right: 1px solid #000;
}}
.tmr-top {{ font-size: 11px; }}
.tmr-sub {{ font-size: 10px; margin-top: 2px; }}
.dday-box {{
  border: 2px solid #000;
  border-top: none;
  padding: 2px 8px;
}}
.dday-row {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 12px;
  padding: 4px 0;
  border-bottom: 1px dotted #888;
}}
.dday-row:last-child {{ border-bottom: none; }}
.dday-row small {{ color: #444; font-size: 10px; }}
.news-wrap {{
  flex: 1;
  overflow: hidden;
}}
.news-item {{
  font-size: 12px; line-height: 1.28; padding: 3.5px 1px;
  border-bottom: 1px dotted #777;
}}
.news-meta {{ font-size: 9.5px; color: #444; margin-top: 1px; padding-left: 13px; }}
.mkt-wrap {{
  flex-shrink: 0;
  margin-top: 4px;
}}
.mkt-grid {{
  display: grid;
  grid-template-columns: 1fr 1fr 1fr;
  border: 2px solid #000;
  border-top: none;
}}
.mkt-cell {{
  text-align: center;
  padding: 6px 2px;
  border-right: 1px solid #000;
  border-bottom: 1px solid #000;
}}
.mkt-cell:nth-child(3n) {{ border-right: none; }}
.mkt-cell:nth-child(n+4) {{ border-bottom: none; }}
.mkt-lbl {{ font-size: 10px; color: #333; }}
.mkt-val {{ font-size: 14px; font-weight: bold; margin: 1px 0; }}
.mkt-pct {{ font-size: 10px; }}
</style>
</head>
<body>
<div id="stage">
  <div class="header">
    <div style="display:flex;align-items:flex-end;">
      <div class="clock" id="live-clock">{time_str}</div>
      <div class="date-wrap">
        <div class="upd">갱신 {time_str} &middot; 15분마다</div>
        <div class="date" id="live-date">{date_str}</div>
      </div>
    </div>
    <div class="btns">
      <a href="#cw" id="b-cw">가로R</a>
      <a href="#ccw" id="b-ccw">가로L</a>
      <a href="#port" id="b-port">세로</a>
      <a href="javascript:void(0);" id="b-full">전체</a>
    </div>
  </div>
  <div class="main">
    <div class="left">
      <div>
        <div class="w-box">{weather_html}</div>
        <div class="cal-box">{cal_html}</div>
      </div>
      <div>
        <div class="sec-title">내일 날씨</div>
        <div class="tmr-box">{tmr_html}</div>
        <div class="sec-title">디데이 (D-Day)</div>
        <div class="dday-box">{dday_rows}</div>
      </div>
    </div>
    <div class="right">
      <div class="news-wrap">{news_html}</div>
      <div class="mkt-wrap">
        <div class="sec-title">환율 &middot; 증시 &middot; 금 &middot; 코인</div>
        <div class="mkt-grid">{mkt_cells}</div>
      </div>
    </div>
  </div>
</div>
<script>
(function () {{
  var days = ['일요일','월요일','화요일','수요일','목요일','금요일','토요일'];
  function pad(n) {{ return n < 10 ? '0' + n : '' + n; }}
  function tick() {{
    var d = new Date(Date.now() + 9 * 3600 * 1000);
    var c = document.getElementById('live-clock');
    var dt = document.getElementById('live-date');
    if (c) c.textContent = pad(d.getUTCHours()) + ':' + pad(d.getUTCMinutes());
    if (dt) dt.textContent = d.getUTCFullYear() + '.' + pad(d.getUTCMonth() + 1) + '.' + pad(d.getUTCDate()) + ' ' + days[d.getUTCDay()];
  }}
  function toggleFull() {{
    var el = document.documentElement;
    var isFull = document.fullscreenElement || document.mozFullScreenElement || document.webkitFullscreenElement;
    if (!isFull) {{
      var req = el.requestFullscreen || el.mozRequestFullScreen || el.webkitRequestFullscreen;
      if (req) req.call(el);
    }} else {{
      var exit = document.exitFullscreen || document.mozCancelFullScreen || document.webkitExitFullscreen;
      if (exit) exit.call(document);
    }}
  }}
  function softRefresh() {{
    var xhr = new XMLHttpRequest();
    xhr.open('GET', 'live.html?t=' + Date.now(), true);
    xhr.onreadystatechange = function () {{
      if (xhr.readyState === 4 && xhr.status === 200) {{
        var doc = new DOMParser().parseFromString(xhr.responseText, 'text/html');
        var newMain = doc.querySelector('.main');
        var curMain = document.querySelector('.main');
        var newUpd = doc.querySelector('.upd');
        var curUpd = document.querySelector('.upd');
        if (newMain && curMain) curMain.innerHTML = newMain.innerHTML;
        if (newUpd && curUpd) curUpd.innerHTML = newUpd.innerHTML;
        tick();
      }}
    }};
    xhr.send();
  }}
  function layout() {{
    var mode = (location.hash || '#cw').replace('#','');
    if (mode !== 'ccw' && mode !== 'port') mode = 'cw';
    var s = document.getElementById('stage');
    var w = window.innerWidth, h = window.innerHeight;
    if (mode === 'port') {{
      s.style.width = w + 'px';
      s.style.height = h + 'px';
      s.style.transform = 'none';
    }} else if (mode === 'ccw') {{
      s.style.width = h + 'px';
      s.style.height = w + 'px';
      s.style.transform = 'translate(0,' + h + 'px) rotate(-90deg)';
    }} else {{
      s.style.width = h + 'px';
      s.style.height = w + 'px';
      s.style.transform = 'translate(' + w + 'px,0) rotate(90deg)';
    }}
    ['cw','ccw','port'].forEach(function(k) {{
      var el = document.getElementById('b-' + k);
      if (el) el.className = (k === mode) ? 'active' : '';
    }});
  }}
  var bf = document.getElementById('b-full');
  if (bf) bf.addEventListener('click', toggleFull);
  tick();
  layout();
  setInterval(tick, 15000);
  setInterval(softRefresh, 900000);
  window.addEventListener('hashchange', layout);
  window.addEventListener('resize', layout);
  document.addEventListener('fullscreenchange', layout);
  document.addEventListener('mozfullscreenchange', layout);
}})();
</script>
</body>
</html>
"""
    with open(os.path.join(BASE_DIR, "live.html"), "w", encoding="utf-8") as f:
        f.write(doc)


def build_all():
    now = datetime.datetime.now(KST)
    weathers = [get_weather(c) for c in CITIES]
    news_sections = get_news(limit_per_feed=3)
    markets = get_markets()
    ddays = get_upcoming_ddays(now, limit=3)

    img_land = render_dashboard_image(now, weathers, news_sections, markets, ddays)
    img_cw = img_land.rotate(-90, expand=True)
    img_ccw = img_land.rotate(90, expand=True)

    img_land.save(os.path.join(BASE_DIR, "dashboard_land.png"), "PNG")
    img_cw.save(os.path.join(BASE_DIR, "dashboard_cw.png"), "PNG")
    img_ccw.save(os.path.join(BASE_DIR, "dashboard_ccw.png"), "PNG")

    ts = int(time.time())
    write_wrapper_html("index.html", "dashboard_cw.png", ts, "크레마 가로 대시보드")
    write_wrapper_html("left.html", "dashboard_ccw.png", ts, "크레마 가로 대시보드(왼쪽)")
    write_wrapper_html("pc.html", "dashboard_land.png", ts, "크레마 대시보드(PC용)")
    write_live_clock_html(now, weathers, news_sections, markets, ddays)
    print("생성 완료:", now.strftime("%Y-%m-%d %H:%M:%S"))


if __name__ == "__main__":
    build_all()

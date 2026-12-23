#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
크레마 사운드용 무전원(GitHub Pages) 가로 회전 대시보드 생성기
- 시계 없음 (PC 끄고 24시간 운영에 최적화)
- 서울 / 제천 / 울산 실시간 날씨 (Open-Meteo, API 키 불필요)
- 한국 속보(연합뉴스 RSS) / 주요 이슈(구글뉴스 RSS)
- 이번 달 달력 (오늘 날짜 강조)
- 결과: index.html (기본 오른쪽 가로), left.html (왼쪽 가로), pc.html (PC용)
"""

import calendar
import datetime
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
REFRESH_SECONDS = 900  # 15분마다 자동 새로고침

CITIES = [
    {"name": "서울", "lat": 37.5665, "lon": 126.9780},
    {"name": "제천", "lat": 37.1326, "lon": 128.1909},
    {"name": "울산", "lat": 35.5384, "lon": 129.3114},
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
        headers={"User-Agent": "Mozilla/5.0 (CremaDashboard/GH)"},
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
            "forecast_days": 1,
        }
    )
    url = "https://api.open-meteo.com/v1/forecast?" + params
    try:
        raw = fetch_url(url, timeout=12)
        data = json.loads(raw.decode("utf-8"))
        cur = data.get("current", {})
        daily = data.get("daily", {})
        code = int(cur.get("weather_code", -1))
        return {
            "name": city["name"],
            "ok": True,
            "temp": round(float(cur.get("temperature_2m", 0))),
            "humidity": int(cur.get("relative_humidity_2m", 0)),
            "desc": WMO_CODE_MAP.get(code, "알 수 없음"),
            "min_t": round(float(daily.get("temperature_2m_min", [0])[0])),
            "max_t": round(float(daily.get("temperature_2m_max", [0])[0])),
            "pop": int(daily.get("precipitation_probability_max", [0])[0] or 0),
        }
    except Exception:
        return {"name": city["name"], "ok": False}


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


def render_dashboard_image(now, weathers, news_sections):
    W, H = 680, 600
    img = Image.new("RGB", (W, H), "#FFFFFF")
    draw = ImageDraw.Draw(img)

    f_date_big = load_font(32, bold=True)
    f_upd = load_font(13, bold=False)

    f_city = load_font(17, bold=True)
    f_temp = load_font(36, bold=True)
    f_wdesc = load_font(14, bold=True)
    f_wmeta = load_font(11, bold=False)

    f_cal_title = load_font(17, bold=True)
    f_cal_th = load_font(13, bold=True)
    f_cal_td = load_font(16, bold=False)
    f_cal_today = load_font(16, bold=True)

    f_sec = load_font(14, bold=True)
    f_news = load_font(14, bold=False)
    f_nmeta = load_font(11, bold=False)

    # ---- 상단 헤더 (시계 없이 큰 날짜 + 오른쪽 위 빈 여백) ----
    date_str = f"{now.year}.{now.month:02d}.{now.day:02d} {WEEKDAY_KO[now.weekday()]}"
    draw.text((16, 12), date_str, fill="#000000", font=f_date_big)
    upd_str = f"날씨·뉴스 갱신 {now.strftime('%H:%M')}"
    draw.text((18, 52), upd_str, fill="#555555", font=f_upd)
    draw.line((14, 78, W - 14, 78), fill="#000000", width=3)

    # ---- 왼쪽: 서울 / 제천 / 울산 날씨 ----
    lx, ly, lw = 14, 92, 306
    wh = 172
    draw.rectangle((lx, ly, lx + lw, ly + wh), outline="#000000", width=2)
    col_w = lw // 3
    for i, w in enumerate(weathers[:3]):
        cx = lx + i * col_w
        if i > 0:
            draw.line((cx, ly, cx, ly + wh), fill="#000000", width=1)
        center_x = cx + col_w // 2

        def draw_center(y, text, font, fill="#000000"):
            bbox = draw.textbbox((0, 0), text, font=font)
            tw = bbox[2] - bbox[0]
            draw.text((center_x - tw // 2, y), text, fill=fill, font=font)

        draw_center(ly + 12, w["name"], f_city)
        if w.get("ok"):
            draw_center(ly + 40, f"{w['temp']}°", f_temp)
            draw_center(ly + 94, w["desc"], f_wdesc)
            draw_center(ly + 118, f"{w['min_t']}° / {w['max_t']}°", f_wmeta)
            draw_center(ly + 138, f"강수 {w['pop']}% · {w['humidity']}%", f_wmeta)
        else:
            draw_center(ly + 46, "--°", f_temp)
            draw_center(ly + 100, "조회 실패", f_wdesc)

    # ---- 왼쪽 하단: 이번 달 달력 ----
    cy = ly + wh + 14
    ch = H - cy - 16
    draw.rectangle((lx, cy, lx + lw, cy + ch), outline="#000000", width=2)

    cal_title = f"{now.year}년 {now.month}월"
    ctw = draw.textbbox((0, 0), cal_title, font=f_cal_title)[2]
    draw.text((lx + (lw - ctw) // 2, cy + 12), cal_title, fill="#000000", font=f_cal_title)
    draw.line((lx + 8, cy + 38, lx + lw - 8, cy + 38), fill="#000000", width=1)

    header_days = ["일", "월", "화", "수", "목", "금", "토"]
    grid_x = lx + 10
    grid_w = lw - 20
    cell_w = grid_w / 7.0
    th_y = cy + 46
    for idx, d in enumerate(header_days):
        cx_center = grid_x + idx * cell_w + cell_w / 2
        dw = draw.textbbox((0, 0), d, font=f_cal_th)[2]
        draw.text((cx_center - dw / 2, th_y), d, fill="#000000", font=f_cal_th)
    draw.line((lx + 8, th_y + 22, lx + lw - 8, th_y + 22), fill="#000000", width=1)

    cal = calendar.Calendar(firstweekday=6)
    weeks = cal.monthdayscalendar(now.year, now.month)
    row_start = th_y + 30
    row_h = (cy + ch - row_start - 10) / float(len(weeks))

    for r_idx, week in enumerate(weeks):
        ry = row_start + r_idx * row_h
        for c_idx, day in enumerate(week):
            if day == 0:
                continue
            cx_center = grid_x + c_idx * cell_w + cell_w / 2
            day_str = str(day)
            if day == now.day:
                box_w, box_h = 32, 27
                bx0 = cx_center - box_w / 2
                by0 = ry + (row_h - box_h) / 2 - 2
                draw.rectangle((bx0, by0, bx0 + box_w, by0 + box_h), fill="#000000")
                bbox = draw.textbbox((0, 0), day_str, font=f_cal_today)
                tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
                draw.text((cx_center - tw / 2, by0 + (box_h - th) / 2 - 2), day_str, fill="#FFFFFF", font=f_cal_today)
            else:
                f_use = f_cal_today if (c_idx == 0 or c_idx == 6) else f_cal_td
                bbox = draw.textbbox((0, 0), day_str, font=f_use)
                tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
                draw.text((cx_center - tw / 2, ry + (row_h - th) / 2 - 3), day_str, fill="#000000", font=f_use)

    # ---- 중앙 세로 구분선 ----
    draw.line((332, 92, 332, H - 16), fill="#000000", width=2)

    # ---- 오른쪽: 속보 / 주요 이슈 ----
    rx, ry, rw = 344, 92, 322
    cur_y = ry
    for sec in news_sections:
        draw.rectangle((rx, cur_y, rx + rw, cur_y + 26), fill="#000000")
        draw.text((rx + 8, cur_y + 4), sec["label"], fill="#FFFFFF", font=f_sec)
        cur_y += 32

        for idx, it in enumerate(sec["items"], 1):
            lines = wrap_text(draw, f"{idx}. {it['title']}", f_news, rw - 6, max_lines=2)
            for line in lines:
                draw.text((rx + 2, cur_y), line, fill="#000000", font=f_news)
                cur_y += 20
            meta_parts = []
            if it.get("source"):
                meta_parts.append(it["source"])
            if it.get("pub"):
                meta_parts.append(it["pub"])
            if meta_parts:
                draw.text((rx + 16, cur_y), " · ".join(meta_parts), fill="#444444", font=f_nmeta)
                cur_y += 17
            else:
                cur_y += 5
            draw.line((rx + 2, cur_y, rx + rw - 2, cur_y), fill="#888888", width=1)
            cur_y += 8

        cur_y += 12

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
    path = os.path.join(BASE_DIR, filename)
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    return path


def write_live_clock_html(now, weathers, news_sections):
    """Firefox 68용 실시간 시계 HTML (날씨·뉴스·달력은 깃허브가 15분마다 갱신, 시계는 클라이언트에서 실시간)"""
    import html as html_mod

    w_cols = []
    for i, w in enumerate(weathers[:3]):
        cls = "w-cell w-last" if i == 2 else "w-cell"
        if w.get("ok"):
            w_cols.append(
                f'<div class="{cls}">'
                f'<div class="w-city">{html_mod.escape(w["name"])}</div>'
                f'<div class="w-temp">{w["temp"]}&deg;</div>'
                f'<div class="w-desc">{html_mod.escape(w["desc"])}</div>'
                f'<div class="w-meta">{w["min_t"]}&deg; / {w["max_t"]}&deg;<br>강수 {w["pop"]}% &middot; {w["humidity"]}%</div>'
                f'</div>'
            )
        else:
            w_cols.append(
                f'<div class="{cls}">'
                f'<div class="w-city">{html_mod.escape(w["name"])}</div>'
                f'<div class="w-temp">--&deg;</div>'
                f'<div class="w-desc">조회 실패</div>'
                f'</div>'
            )
    weather_html = "".join(w_cols)

    cal = calendar.Calendar(firstweekday=6)
    weeks = cal.monthdayscalendar(now.year, now.month)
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

    news_blocks = []
    for sec in news_sections:
        items_html = []
        for idx, it in enumerate(sec["items"], 1):
            meta_parts = []
            if it.get("source"):
                meta_parts.append(html_mod.escape(it["source"]))
            if it.get("pub"):
                meta_parts.append(html_mod.escape(it["pub"]))
            meta_str = " &middot; ".join(meta_parts)
            items_html.append(
                f'<div class="news-item"><b>{idx}.</b> {html_mod.escape(it["title"])}'
                + (f'<div class="news-meta">{meta_str}</div>' if meta_str else '')
                + '</div>'
            )
        news_blocks.append(f'<div class="sec-title">{html_mod.escape(sec["label"])}</div>' + ''.join(items_html))
    news_html = ''.join(news_blocks)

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
  padding: 10px 14px;
  transform-origin: 0 0;
  display: flex;
  flex-direction: column;
}}
.header {{
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  border-bottom: 3px solid #000;
  padding-bottom: 6px;
  margin-bottom: 8px;
}}
.clock {{ font-size: 46px; font-weight: bold; line-height: 1; letter-spacing: -1px; }}
.date-wrap {{ margin-left: 14px; }}
.date {{ font-size: 18px; font-weight: bold; line-height: 1.2; }}
.upd {{ font-size: 11px; color: #555; }}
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
  width: 47%;
  padding-right: 10px;
  display: flex;
  flex-direction: column;
}}
.right {{
  width: 53%;
  border-left: 2px solid #000;
  padding-left: 10px;
  overflow: hidden;
}}
.w-box {{
  display: flex;
  border: 2px solid #000;
  margin-bottom: 8px;
}}
.w-cell {{
  flex: 1;
  text-align: center;
  padding: 8px 2px;
  border-right: 1px solid #000;
}}
.w-last {{ border-right: none; }}
.w-city {{ font-size: 14px; font-weight: bold; }}
.w-temp {{ font-size: 28px; font-weight: bold; line-height: 1.15; margin: 2px 0; }}
.w-desc {{ font-size: 12px; font-weight: bold; }}
.w-meta {{ font-size: 10px; margin-top: 2px; line-height: 1.25; }}
.cal-box {{
  border: 2px solid #000;
  padding: 6px 8px;
  flex: 1;
}}
.cal-title {{
  text-align: center; font-size: 14px; font-weight: bold;
  border-bottom: 1px solid #000; padding-bottom: 3px; margin-bottom: 4px;
}}
.cal-table {{ width: 100%; border-collapse: collapse; text-align: center; }}
.cal-table th {{ font-size: 12px; border-bottom: 1px solid #000; padding: 3px 0; }}
.cal-table td {{ font-size: 14px; padding: 6px 0; }}
.cal-table td.wkend {{ font-weight: bold; }}
.cal-table td.today {{ background: #000; color: #fff; font-weight: bold; }}
.sec-title {{
  background: #000; color: #fff; font-size: 13px; font-weight: bold;
  padding: 3px 7px; margin-bottom: 4px; margin-top: 4px;
}}
.sec-title:first-child {{ margin-top: 0; }}
.news-item {{
  font-size: 13px; line-height: 1.3; padding: 4px 1px;
  border-bottom: 1px dotted #777;
}}
.news-meta {{ font-size: 10px; color: #444; margin-top: 1px; padding-left: 14px; }}
</style>
</head>
<body>
<div id="stage">
  <div class="header">
    <div style="display:flex;align-items:flex-end;">
      <div class="clock" id="live-clock">{time_str}</div>
      <div class="date-wrap">
        <div class="upd">날씨·뉴스 갱신 {time_str}</div>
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
      <div class="w-box">{weather_html}</div>
      <div class="cal-box">{cal_html}</div>
    </div>
    <div class="right">{news_html}</div>
  </div>
</div>
<script>
(function () {{
  var days = ['일요일','월요일','화요일','수요일','목요일','금요일','토요일'];
  function pad(n) {{ return n < 10 ? '0' + n : '' + n; }}
  function tick() {{
    // Android 4.2.2 구버전 타임존 오차 방지를 위해 UTC+9(한국 시간) 직접 계산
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
    // 전체화면이 풀리지 않도록 날씨·뉴스·달력만 백그라운드로 교체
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
    path = os.path.join(BASE_DIR, "live.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    return path


def build_all():
    now = datetime.datetime.now(KST)
    weathers = [get_weather(c) for c in CITIES]
    news_sections = get_news(limit_per_feed=3)

    img_land = render_dashboard_image(now, weathers, news_sections)
    img_cw = img_land.rotate(-90, expand=True)
    img_ccw = img_land.rotate(90, expand=True)

    img_land.save(os.path.join(BASE_DIR, "dashboard_land.png"), "PNG")
    img_cw.save(os.path.join(BASE_DIR, "dashboard_cw.png"), "PNG")
    img_ccw.save(os.path.join(BASE_DIR, "dashboard_ccw.png"), "PNG")

    ts = int(time.time())
    write_wrapper_html("index.html", "dashboard_cw.png", ts, "크레마 가로 대시보드")
    write_wrapper_html("left.html", "dashboard_ccw.png", ts, "크레마 가로 대시보드(왼쪽)")
    write_wrapper_html("pc.html", "dashboard_land.png", ts, "크레마 대시보드(PC용)")
    write_live_clock_html(now, weathers, news_sections)
    print("생성 완료:", now.strftime("%Y-%m-%d %H:%M:%S"))


if __name__ == "__main__":
    build_all()

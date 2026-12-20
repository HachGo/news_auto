"""每日快照抓取：每个来源返回 [{title, rank, url, traffic?, text?}]；失败抛异常，由 build 记录并跳过。

缓存规则与观测台一致：维基与零售序列写在 history/demand/（不放 data/，Hugo 会解析 data/ 下的 CSV），
每天最多抓一次；失败沿用缓存。
"""

from __future__ import annotations

import html
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from .catalog import SOURCES, WIKI_START

UA = {"User-Agent": "news_auto demand tracker (github.com/HachGo/news_auto)"}
HT = "{https://trends.google.com/trending/rss}"


def _get(url, **kw):
    response = requests.get(url, headers=UA, timeout=30, **kw)
    response.raise_for_status()
    return response


def baidu():
    cards = _get(SOURCES["baidu"]["url"]).json()["data"]["cards"]
    rows = cards[0]["content"]
    rows = rows[0]["content"] if rows and "content" in rows[0] else rows
    out = []
    for item in rows:
        if item.get("isTop"):          # 置顶条目是编辑推荐，不是搜索热度
            continue
        word = (item.get("word") or item.get("query") or "").strip()
        if word:
            out.append({"title": word, "rank": len(out) + 1, "url": item.get("url") or item.get("appUrl"),
                        "text": (item.get("desc") or "")[:200]})
    return out[:SOURCES["baidu"]["limit"]]


def _traffic(text):
    """'2,000+' / '10K+' / '1M+' → 整数。"""
    m = re.match(r"([\d,.]+)\s*([KM]?)", (text or "").replace(" ", ""))
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    return int(n * {"K": 1e3, "M": 1e6}.get(m.group(2), 1))


def gtrends():
    root = ET.fromstring(_get(SOURCES["gtrends"]["url"]).content)
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        news = [n.findtext(f"{HT}news_item_title") or "" for n in item.findall(f"{HT}news_item")]
        if title:
            out.append({"title": title, "rank": len(out) + 1, "traffic": _traffic(item.findtext(f"{HT}approx_traffic")),
                        "url": f"https://trends.google.com/trends/explore?geo=US&q={quote(title)}",
                        "text": html.unescape(" / ".join(n for n in news[:2] if n))[:300]})
    out.sort(key=lambda x: -(x["traffic"] or 0))
    for i, x in enumerate(out):
        x["rank"] = i + 1
    return out[:SOURCES["gtrends"]["limit"]]


def askhn(now=None):
    """近 3 天得分 ≥ 10 的 Ask HN，按得分排序。"""
    now = now or datetime.now(timezone.utc)
    since = int(now.timestamp()) - 3 * 86400
    body = _get(SOURCES["askhn"]["url"], params={"tags": "ask_hn", "hitsPerPage": 100,
                                                 "numericFilters": f"created_at_i>{since},points>=10"}).json()
    hits = sorted(body.get("hits", []), key=lambda h: -(h.get("points") or 0))
    out = []
    for h in hits:
        title = re.sub(r"^Ask HN:\s*", "", h.get("title") or "").strip()
        if title:
            out.append({"title": title, "rank": len(out) + 1, "traffic": h.get("points"),
                        "url": f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                        "text": re.sub(r"<[^>]+>", " ", html.unescape(h.get("story_text") or ""))[:300]})
    return out[:SOURCES["askhn"]["limit"]]


def apps(key):
    results = _get(SOURCES[key]["url"]).json()["feed"]["results"]
    return [{"title": r["name"], "rank": i + 1, "url": r.get("url"), "id": r.get("id"),
             "text": r.get("artistName") or ""} for i, r in enumerate(results)]


FETCHERS = {"baidu": baidu, "gtrends": gtrends, "askhn": askhn,
            "app_cn": lambda: apps("app_cn"), "app_us": lambda: apps("app_us"),
            "app_cn_paid": lambda: apps("app_cn_paid"), "app_us_paid": lambda: apps("app_us_paid")}


WIKI_TOTAL = "__total__"


def wiki(article, end, start=None, pause=1.0, tries=3):
    """英文维基每日浏览量（仅人类用户）[{date, value}]；end/start 为 YYYYMMDD。
    article = WIKI_TOTAL 时取全站合计（用来剔除维基整体流量的趋势）。遇到 429 退避重试。"""
    start = start or WIKI_START
    base = "https://wikimedia.org/api/rest_v1/metrics/pageviews"
    url = (f"{base}/aggregate/en.wikipedia/all-access/user/daily/{start}/{end}" if article == WIKI_TOTAL else
           f"{base}/per-article/en.wikipedia/all-access/user/{quote(article, safe='')}/daily/{start}/{end}")
    for attempt in range(tries):
        time.sleep(pause * (attempt + 1) ** 2)
        response = requests.get(url, headers=UA, timeout=30)
        if response.status_code == 429 and attempt < tries - 1:
            continue
        response.raise_for_status()
        items = response.json().get("items", [])
        return [{"date": f"{x['timestamp'][:4]}-{x['timestamp'][4:6]}-{x['timestamp'][6:8]}", "value": x["views"]} for x in items]
    return []

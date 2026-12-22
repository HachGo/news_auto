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
# 国内平台对非浏览器 UA 常直接拒绝；只读公开的热榜接口，用普通浏览器 UA
BROWSER = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
           "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6"}
HT = "{https://trends.google.com/trending/rss}"


def _get(url, headers=None, **kw):
    response = requests.get(url, headers=headers or UA, timeout=30, **kw)
    response.raise_for_status()
    return response


def _ranked(key, rows):
    """[(title, url, text, traffic)] → 统一条目，去重、截断、重排名次。"""
    out, seen = [], set()
    for title, url, text, traffic in rows:
        title = html.unescape(re.sub(r"\s+", " ", str(title or ""))).strip()
        if not title or title in seen:
            continue
        seen.add(title)
        out.append({"title": title, "rank": len(out) + 1, "url": url, "traffic": traffic, "text": html.unescape(str(text or ""))[:300]})
    return out[:SOURCES[key]["limit"]]


def baidu(key="baidu"):
    cards = _get(SOURCES[key]["url"], headers=BROWSER).json()["data"]["cards"]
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
    return out[:SOURCES[key]["limit"]]


def weibo():
    """微博热搜：去掉广告（is_ad）与置顶的政务条目（hotgov 不在 realtime 里）。"""
    rows = _get(SOURCES["weibo"]["url"], headers={**BROWSER, "Referer": "https://weibo.com/", "X-Requested-With": "XMLHttpRequest"}).json()["data"]["realtime"]
    return _ranked("weibo", [(r.get("word") or r.get("note"), f"https://s.weibo.com/weibo?q={quote('#' + (r.get('word') or '') + '#')}", "", r.get("num"))
                             for r in rows if not r.get("is_ad")])


def zhihu():
    rows = _get(SOURCES["zhihu"]["url"], headers=BROWSER).json()["data"]
    out = []
    for r in rows:
        t = r.get("target") or {}
        out.append((t.get("title"), f"https://www.zhihu.com/question/{t.get('id')}", (t.get("excerpt") or "")[:200], r.get("detail_text")))
    return _ranked("zhihu", out)


def douyin():
    rows = _get(SOURCES["douyin"]["url"], headers=BROWSER).json()["word_list"]
    return _ranked("douyin", [(r.get("word"), f"https://www.douyin.com/search/{quote(r.get('word') or '')}", "", r.get("hot_value")) for r in rows])


def bili():
    rows = _get(SOURCES["bili"]["url"], headers=BROWSER).json()["data"]["list"]
    return _ranked("bili", [(r.get("show_name") or r.get("keyword"), f"https://search.bilibili.com/all?keyword={quote(r.get('keyword') or '')}", "", None)
                            for r in rows if str(r.get("is_commercial", "0")) == "0"])


def toutiao():
    rows = _get(SOURCES["toutiao"]["url"], headers=BROWSER).json()["data"]
    return _ranked("toutiao", [(r.get("Title"), (r.get("Url") or "").split("?")[0], " ".join(r.get("InterestCategory") or []), r.get("HotValue")) for r in rows])


def tieba():
    rows = _get(SOURCES["tieba"]["url"], headers=BROWSER).json()["data"]["bang_topic"]["topic_list"]
    return _ranked("tieba", [(r.get("topic_name"), html.unescape(r.get("topic_url") or ""), r.get("topic_desc"), r.get("discuss_num")) for r in rows])


def douban():
    """豆瓣小组精选（首页“小组讨论精选”）：HTML，按喜欢数排序。"""
    page = _get(SOURCES["douban"]["url"], headers=BROWSER).text
    rows = []
    for block in page.split('class="channel-item"')[1:]:
        m = re.search(r'<h3><a href="([^"]+)"[^>]*>(.*?)</a></h3>', block, re.S)
        if not m:
            continue
        likes = re.search(r'class="likes">(\d+)', block)
        text = re.search(r"<p>(.*?)(?:</p>|</div>)", block, re.S)
        group = re.search(r'class="from">来自<a[^>]*>(.*?)</a>', block)
        rows.append((re.sub(r"<[^>]+>", "", m.group(2)), m.group(1).split("?")[0],
                     ((group.group(1) + "：") if group else "") + re.sub(r"<[^>]+>|\s+", " ", text.group(1) if text else "")[:160],
                     int(likes.group(1)) if likes else 0))
    rows.sort(key=lambda r: -r[3])
    return _ranked("douban", rows)


def hatena():
    """はてなブックマーク·暮らし 人気エントリー（RSS 1.0），按收藏数排序。"""
    root = ET.fromstring(_get(SOURCES["hatena"]["url"]).content)
    ns = {"r": "http://purl.org/rss/1.0/", "h": "http://www.hatena.ne.jp/info/xmlns#"}
    rows = [(i.findtext("r:title", namespaces=ns), i.findtext("r:link", namespaces=ns), i.findtext("r:description", namespaces=ns),
             int(i.findtext("h:bookmarkcount", "0", ns) or 0)) for i in root.findall("r:item", ns)]
    rows.sort(key=lambda r: -r[3])
    return _ranked("hatena", rows)


def nate():
    """Nate 实时搜索词（韩国门户），JS 文件里是 [[名次, 词, …, 词组], …]，cp949 编码。"""
    import json
    rows = json.loads(_get(SOURCES["nate"]["url"], headers=BROWSER).content.decode("cp949", "replace"))
    return _ranked("nate", [(r[1], f"https://search.daum.net/nate?q={quote(r[1])}", r[4] if len(r) > 4 else "", None) for r in rows])


def _traffic(text):
    """'2,000+' / '10K+' / '1M+' → 整数。"""
    m = re.match(r"([\d,.]+)\s*([KM]?)", (text or "").replace(" ", ""))
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    return int(n * {"K": 1e3, "M": 1e6}.get(m.group(2), 1))


def gtrends(key="gtrends"):
    geo = SOURCES[key].get("geo", "US")
    root = ET.fromstring(_get(SOURCES[key]["url"]).content)
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        news = [n.findtext(f"{HT}news_item_title") or "" for n in item.findall(f"{HT}news_item")]
        if title:
            out.append({"title": title, "rank": len(out) + 1, "traffic": _traffic(item.findtext(f"{HT}approx_traffic")),
                        "url": f"https://trends.google.com/trends/explore?geo={geo}&q={quote(title)}",
                        "text": html.unescape(" / ".join(n for n in news[:2] if n))[:300]})
    out.sort(key=lambda x: -(x["traffic"] or 0))
    for i, x in enumerate(out):
        x["rank"] = i + 1
    return out[:SOURCES[key]["limit"]]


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


SPECIAL = {"baidu": baidu, "baidu_life": lambda: baidu("baidu_life"), "weibo": weibo, "zhihu": zhihu, "douyin": douyin,
           "bili": bili, "toutiao": toutiao, "tieba": tieba, "douban": douban, "askhn": askhn, "hatena": hatena, "nate": nate}


def _fetcher(key):
    if key in SPECIAL:
        return SPECIAL[key]
    if "geo" in SOURCES[key]:
        return lambda: gtrends(key)
    return lambda: apps(key)


FETCHERS = {key: _fetcher(key) for key in SOURCES}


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

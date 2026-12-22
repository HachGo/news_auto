"""需求追踪：抓各地区快照 → 标注需求 → 按来源算占比与变化 → 每个地区归纳主要需求 → 跨地区对比 → data/radar/demand.json。

产物与存储：
- data/demand/snapshots/YYYY-MM-DD.json  每天各来源的原始条目（保留 KEEP_DAYS 天），变化都从这里算
- data/demand/labels.json                条目 → 需求类别 + 具体需求短语（模型标注一次，之后复用）
- history/demand/*.csv                   维基浏览量与零售序列缓存
- data/radar/demand.json                 页面数据

计算口径（页面“方法”一节原样展示）：
- 每个来源每天：某类需求的占比 = 该类条目权重之和 / 全部条目权重之和；榜单按名次加权（第 1 名 = 1，末名 ≈ 1/N）
- 最近 = 最近 7 天占比的平均；对照 = 再往前 28 天的平均；对照期有数据的天数少于 7 天时只显示占比
- 相对变化 = (最近 − 对照) / max(对照, 2%)，截断到 [−100%, +200%]
- 地区热度 = 先在每一层（搜 / 说 / 装）内对来源取平均，再对层取平均：中国热榜多，不能让“搜”一层压过“装”
- 动量 = 该地区各来源相对变化（美国另加维基同比）的平均；|相对变化| ≥ 20% 记为该来源“上升 / 下降”
- 可信转变 = 同一地区至少两个不同层次（搜 / 说 / 装 / 长期关注）同向
模型只做两件事：给条目标注需求类别与短语、把统计结果写成几句话；数字全部由代码计算。没有 API Key 时按关键词分类，结论用规则生成。
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import catalog, sources
from .catalog import ALL_KEYS, NEED_KEYS, NEEDS, NOISE, REGIONS, SOURCES

LABEL_BATCH = 80
LABEL_WORKERS = 4
SYNTH_WORKERS = 5
REL_FLOOR = 0.02
REL_CLIP = (-1.0, 2.0)
MOVE = 0.2

LABEL_PROMPT = """你在为“需求追踪”页面标注条目：判断每条热搜 / 应用 / 提问 / 帖子反映了人们的哪类需求。条目来自多个国家，可能是中、英、日、韩、德、法、葡、西、印尼、越南语。
need 只能取：{keys}
- event = 纯时事、体育赛果、明星八卦、政治外交新闻、天气灾害通报等，看不出普通人的需求时用它
- 应用按它满足的需求归类（短剧 App → fun，打车 → mobility，AI 助手 → ai，银行 / 支付 → money，二手交易 → cost）
- 体育比赛、球员、明星名字、政治人物 → event；但“某国电费上涨”“签证新规”“流感”这类与普通人生活相关的新闻要归到对应需求
phrase_zh：8 字内的具体需求，写“人们想要什么”，如“碎片化追短剧”“AI 帮忙办公”“二手变现”“冬季取暖”；event 时留空
phrase_en：同义英文短语，4 个词内；event 时留空
只返回 JSON：{{"labels": [{{"index": 0, "need": "...", "phrase_zh": "...", "phrase_en": "..."}}]}}

条目（来源 | 标题 | 补充）：
{lines}
"""

REGION_PROMPT = """你是需求研究员，读者是要据此做决策的人。下面是代码算好的【{region}】统计（JSON），数据来自当地平台：{note}。
- needs：12 类需求。heat_pct = 当地各层（搜 / 说 / 装）里该类条目占的注意力份额；momentum_pct = 各来源变化的平均（正 = 升温）；
  up_layers / down_layers = 哪几层在同向变化（search 搜、say 说、use 装、attention 长期关注）；sources 里是每个来源的本周占比与相对对照期的变化
- phrases：近 7 天条目背后的具体需求短语，附权重、来源
- history_days：每日快照的天数；不足 14 天时还没有对照期，“变化”无从谈起

任务一：把 phrases 归并成 4–8 个“主要需求”（同一件事的不同说法合并，例如“AI 帮忙办公”“AI 工具辅助”→“用 AI 帮自己干活”），
每个给一句话说明当地人想要什么，members 只能写 phrases 里原样出现的短语。
任务二：写 2–4 条结论，说清“什么需求、变强还是变弱（或只是当前最热）、证据来自哪几层、哪个平台”，
用人话，每条最多 2 个数字；层次用中文（搜 / 说 / 装 / 长期关注）；“相对对照期变化”是最近 7 天比之前 28 天，不是同比；
数据不够时直说“还在积累”；不编造统计之外的事；不给投资建议。

只返回 JSON：{{"main_needs": [{{"name_zh": "12 字内", "name_en": "under 6 words", "desc_zh": "30 字内", "desc_en": "under 18 words", "need": "类别 key", "members": ["短语"]}}],
"findings": [{{"title_zh": "20 字内", "title_en": "under 12 words", "body_zh": "70 字内", "body_en": "under 45 words", "needs": ["类别 key"]}}]}}

统计：
{stats}
"""

GLOBAL_PROMPT = """你是需求研究员，读者是要据此做决策的人。下面是代码算好的各地区需求统计（JSON）：
- matrix：每类需求在各地区的热度（%，当地注意力份额）与动量（%，正 = 升温，null = 数据不够）；avg = 各地区平均
- regions：每个地区当前最主要的具体需求（已由当地平台数据归纳）及其权重
- history_days：每日快照天数，不足 14 天时没有“变化”可言

写 4–6 条跨地区结论，覆盖三类（kind）：
- common：多数地区都强的共同需求，说清在哪些地区、具体是什么
- distinct：某地区明显高于其他地区的需求（热度比平均高很多），说清是哪里、为什么可能如此（只用数据能支持的说法）
- shift：在一个以上地区同向升温或降温的需求；数据不够就不写这一类，改写一条“还在积累”
用人话，每条最多 2 个数字；不编造统计之外的事；不给投资建议。

只返回 JSON：{{"findings": [{{"kind": "common|distinct|shift", "title_zh": "20 字内", "title_en": "under 12 words", "body_zh": "80 字内", "body_en": "under 50 words",
"needs": ["类别 key"], "regions": ["地区 key"]}}]}}

统计：
{stats}
"""


# ---------- 工具 ----------

def _read(path, default=None):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _write(path, data):
    from common import atomic_write_text
    atomic_write_text(Path(path), json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def _norm(title):
    return re.sub(r"\s+", " ", (title or "").strip().lower())


def _r(x, d=1):
    return None if x is None else round(x, d) + 0.0


_WORD = {}


def _hit(word, text, lower):
    if word.isascii():
        pattern = _WORD.get(word) or _WORD.setdefault(word, re.compile(rf"(?<![A-Za-z0-9]){re.escape(word.lower())}(?![A-Za-z0-9])"))
        return bool(pattern.search(lower))
    return word in text


def keyword_needs(text):
    """文本命中的需求类别（可多个），按命中数排序。"""
    lower = text.lower()
    scores = []
    for need in NEEDS:
        n = sum(1 for w in need["zh"] + need["en"] if _hit(w, text, lower))
        if n:
            scores.append((n, need["key"]))
    return [k for _, k in sorted(scores, key=lambda x: -x[0])]


# ---------- 快照 ----------

def snapshot(root, today, fetchers=None):
    """当天快照：已有的来源不重抓，失败的来源下次运行再试。"""
    fetchers = fetchers or sources.FETCHERS
    path = Path(root) / "data" / "demand" / "snapshots" / f"{today}.json"
    snap = _read(path, {"date": today, "sources": {}})
    failed = []
    for key, fetch in fetchers.items():
        if snap["sources"].get(key, {}).get("items"):
            continue
        try:
            items = fetch()
            if not items:
                raise ValueError("empty")
            snap["sources"][key] = {"fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": items}
        except Exception as exc:
            failed.append(key)
            print(f"[warn] 需求追踪 {key} 抓取失败: {exc}", file=sys.stderr)
    snap["failed"] = failed
    if snap["sources"]:
        _write(path, snap)
    return snap


def load_snapshots(root, today, days):
    folder = Path(root) / "data" / "demand" / "snapshots"
    end = date.fromisoformat(today)
    out = {}
    for offset in range(days):
        day = (end - timedelta(days=offset)).isoformat()
        snap = _read(folder / f"{day}.json")
        if snap:
            out[day] = snap
    return out


def prune(root, today):
    cutoff = (date.fromisoformat(today) - timedelta(days=catalog.KEEP_DAYS)).isoformat()
    for path in (Path(root) / "data" / "demand" / "snapshots").glob("*.json"):
        if path.stem < cutoff:
            path.unlink()


# ---------- 标注 ----------

def _parse_labels(content, size):
    try:
        rows = json.loads(content).get("labels")
    except (json.JSONDecodeError, AttributeError):
        return None
    if not isinstance(rows, list):
        return None
    out = {}
    for row in rows:
        i = row.get("index")
        if isinstance(i, int) and 0 <= i < size and row.get("need") in ALL_KEYS:
            event = row["need"] == NOISE["key"]
            out[i] = {"need": row["need"], "by": "llm",
                      "phrase": None if event or not row.get("phrase_zh") else
                      {"zh": str(row["phrase_zh"])[:16], "en": str(row.get("phrase_en") or row["phrase_zh"])[:40]}}
    return out


def label_items(root, items, client=None):
    """给 [(source, item)] 补标注；已标注的复用。模型失败或没有 Key 时按关键词。返回 labels 字典。"""
    path = Path(root) / "data" / "demand" / "labels.json"
    labels = _read(path, {})
    todo, seen = [], set()
    for source, item in items:
        key = _norm(item["title"])
        if key in seen or (key in labels and labels[key].get("by") == "llm") or (key in labels and client is None):
            continue
        seen.add(key)
        todo.append((key, source, item))
    if client is not None:
        from concurrent.futures import ThreadPoolExecutor
        from common import _llm_call
        region_name = {r["key"]: r["name"]["zh"] for r in REGIONS}
        def run_batch(batch):
            lines = "\n".join(f"{i}. {region_name.get(SOURCES[s]['region'], '')}·{SOURCES[s]['name']['zh']} | {it['title']} | {(it.get('text') or '')[:120]}"
                              for i, (_, s, it) in enumerate(batch))
            return _llm_call(client, LABEL_PROMPT.format(keys="|".join(ALL_KEYS), lines=lines), 16000, 1, timeout=300,
                             parse=lambda c, n=len(batch): _parse_labels(c, n)) or {}
        batches = [todo[i:i + LABEL_BATCH] for i in range(0, len(todo), LABEL_BATCH)]
        with ThreadPoolExecutor(max_workers=LABEL_WORKERS) as pool:
            for batch, got in zip(batches, pool.map(run_batch, batches)):
                for i, (key, _, _) in enumerate(batch):
                    if i in got:
                        labels[key] = got[i]
    for key, source, item in todo:
        if key not in labels:
            needs = keyword_needs(f"{item['title']} {item.get('text') or ''}")
            labels[key] = {"need": needs[0] if needs else NOISE["key"], "phrase": None, "by": "keywords"}
    if todo:
        _write(path, labels)
    return labels


# ---------- 统计 ----------

def _weight(item, size):
    return (size + 1 - item["rank"]) / size if item.get("rank") else 1.0


def daily_shares(snaps, labels):
    """{source: {day: {need: 占比}}}，以及近 7 天的条目明细（例子与短语用）。"""
    shares, recent_items = defaultdict(dict), []
    days = sorted(snaps)
    recent_days = set(days[-catalog.RECENT_DAYS:]) if days else set()
    for day in days:
        for key, block in snaps[day]["sources"].items():
            items = block.get("items") or []
            if not items or key not in SOURCES:
                continue
            total, per = 0.0, defaultdict(float)
            for item in items:
                w = _weight(item, len(items))
                label = labels.get(_norm(item["title"])) or {"need": NOISE["key"], "phrase": None}
                per[label["need"]] += w
                total += w
                if day in recent_days:
                    recent_items.append({"day": day, "source": key, "title": item["title"], "url": item.get("url"),
                                         "rank": item.get("rank"), "w": w, "need": label["need"], "phrase": label.get("phrase")})
            shares[key][day] = {k: per[k] / total for k in ALL_KEYS} if total else {}
    return shares, recent_items


def window(series, today):
    """series {day: {need: share}} → {need: (recent, base, base_days, recent_days)}。"""
    end = date.fromisoformat(today)
    recent_from = (end - timedelta(days=catalog.RECENT_DAYS - 1)).isoformat()
    base_from = (end - timedelta(days=catalog.RECENT_DAYS + catalog.BASE_DAYS - 1)).isoformat()
    recent = [v for d, v in series.items() if d >= recent_from and v]
    base = [v for d, v in series.items() if base_from <= d < recent_from and v]
    out = {}
    for k in NEED_KEYS:
        r = sum(x.get(k, 0) for x in recent) / len(recent) if recent else None
        b = sum(x.get(k, 0) for x in base) / len(base) if base else None
        out[k] = (r, b, len(base), len(recent))
    return out


def relative(recent, base, base_days):
    if recent is None or base is None or base_days < catalog.MIN_BASE_DAYS:
        return None
    return min(max((recent - base) / max(base, REL_FLOOR), REL_CLIP[0]), REL_CLIP[1])


# ---------- 维基与零售 ----------

def _csv_rows(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return [{"date": r["date"], "value": float(r["value"])} for r in csv.DictReader(f) if r.get("value")]


def _save_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "value"])
        for r in rows:
            writer.writerow([r["date"], r["value"]])


RETAIL_EVERY_DAYS = 7   # 零售是月度数据：成功后一周内不再抓，减少对 FRED 的请求（同一次运行里观测台已请求几十次）
FRED_PAUSE = 2.0


def _fred(series_id, tries=3):
    """FRED 公开 CSV；被限流（403 / 429）时退避重试。"""
    import time
    from revolution.sources import fetch_fred
    for attempt in range(tries):
        time.sleep(FRED_PAUSE * (1 + 4 * attempt))
        try:
            return fetch_fred(series_id)
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status not in (403, 429) or attempt == tries - 1:
                raise


def refresh_cache(root, today, wiki_fetch=None, fred_fetch=None):
    """维基与零售序列：每天最多抓一次，失败沿用缓存。返回失败的序列名。"""
    folder = Path(root) / "history" / "demand"
    meta_path = folder / "_meta.json"
    meta = _read(meta_path, {"fetched": {}})
    wiki_fetch = wiki_fetch or sources.wiki
    fred_fetch = fred_fetch or _fred
    def wiki_job(article):
        """增量：从缓存最后一天往前 7 天开始抓（维基会补数），与缓存合并。"""
        path = folder / f"wiki_{article}.csv"
        cached = {r["date"]: r["value"] for r in _csv_rows(path)}
        start = (date.fromisoformat(max(cached)) - timedelta(days=7)).strftime("%Y%m%d") if cached else None
        fresh = wiki_fetch(article, today.replace("-", ""), start) if start else wiki_fetch(article, today.replace("-", ""))
        cached.update({r["date"]: r["value"] for r in fresh})
        return [{"date": d, "value": cached[d]} for d in sorted(cached)]
    articles = [sources.WIKI_TOTAL] + [a for arts in catalog.WIKI.values() for a in arts]
    jobs = [(f"wiki_{a}", lambda a=a: wiki_job(a)) for a in articles]
    jobs += [(sid, lambda sid=sid: fred_fetch(sid)) for sid, _, _ in catalog.RETAIL] + [(catalog.RETAIL_TOTAL, lambda: fred_fetch(catalog.RETAIL_TOTAL))]
    retail_names = {sid for sid, _, _ in catalog.RETAIL} | {catalog.RETAIL_TOTAL}
    failed = []
    for name, job in jobs:
        last = meta["fetched"].get(name)
        if last == today:
            continue
        if name in retail_names and last and (date.fromisoformat(today) - date.fromisoformat(last)).days < RETAIL_EVERY_DAYS:
            continue
        try:
            rows = job()
            if not rows:
                raise ValueError("empty")
            _save_csv(folder / f"{name}.csv", rows)
            meta["fetched"][name] = today
        except Exception as exc:
            failed.append(name)
            print(f"[warn] 需求追踪 {name} 抓取失败，沿用缓存: {exc}", file=sys.stderr)
    meta["failed"] = failed
    folder.mkdir(parents=True, exist_ok=True)
    _write(meta_path, meta)
    return failed


def _spark(values, width=120, height=28):
    if len(values) < 2:
        return None
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1
    step = width / (len(values) - 1)
    return " ".join(f"{i * step:.1f},{height - (v - lo) / span * height:.1f}" for i, v in enumerate(values))


def _mean(values, end, n=28):
    xs = [values.get((end - timedelta(days=i)).isoformat()) for i in range(n)]
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def wiki_total(root):
    """维基全站同比（%），页面说明“相对全站”时用。"""
    total = {r["date"]: r["value"] for r in _csv_rows(Path(root) / "history" / "demand" / f"wiki_{sources.WIKI_TOTAL}.csv")}
    if len(total) < 400:
        return None
    last = date.fromisoformat(max(total))
    now, ago = _mean(total, last), _mean(total, last - timedelta(days=364))
    return _r((now / ago - 1) * 100) if now and ago else None


def wiki_stats(root):
    """每篇：近 28 天日均、去年同期日均、同比，以及相对全站的同比（剔除维基整体流量下滑）；近两年周度走势。"""
    folder = Path(root) / "history" / "demand"
    total = {r["date"]: r["value"] for r in _csv_rows(folder / f"wiki_{sources.WIKI_TOTAL}.csv")}
    out = []
    for need, arts in catalog.WIKI.items():
        for article in arts:
            rows = _csv_rows(folder / f"wiki_{article}.csv")
            if len(rows) < 400:
                continue
            last = date.fromisoformat(rows[-1]["date"])
            values = {r["date"]: r["value"] for r in rows}
            now, year_ago = _mean(values, last), _mean(values, last - timedelta(days=364))
            t_now, t_ago = _mean(total, last), _mean(total, last - timedelta(days=364))
            yoy = (now / year_ago - 1) * 100 if now and year_ago else None
            rel = ((now / year_ago) / (t_now / t_ago) - 1) * 100 if now and year_ago and t_now and t_ago else None
            weeks = [sum(values.get((last - timedelta(days=w * 7 + i)).isoformat(), 0) for i in range(7)) for w in range(103, -1, -1)]
            out.append({"need": need, "article": article, "title": article.replace("_", " "), "as_of": rows[-1]["date"],
                        "daily": _r(now, 0), "year_ago": _r(year_ago, 0),
                        "yoy": _r(yoy), "rel_yoy": _r(rel),
                        "spark": _spark(weeks), "url": f"https://en.wikipedia.org/wiki/{article}"})
    return out


def retail_stats(root):
    folder = Path(root) / "history" / "demand"
    total = {r["date"]: r["value"] for r in _csv_rows(folder / f"{catalog.RETAIL_TOTAL}.csv")}
    rows = []
    for sid, need, name in catalog.RETAIL:
        series = _csv_rows(folder / f"{sid}.csv")
        if len(series) < 40:
            continue
        values = {r["date"]: r["value"] for r in series}
        last = series[-1]["date"]
        y1, y3 = f"{int(last[:4]) - 1}{last[4:]}", f"{int(last[:4]) - 3}{last[4:]}"
        share = lambda d: values[d] / total[d] * 100 if d in values and total.get(d) else None
        s_now, s_3 = share(last), share(y3)
        rows.append({"id": sid, "need": need, "name": name, "as_of": last[:7], "value": _r(values[last] / 1000, 1),
                     "yoy": _r((values[last] / values[y1] - 1) * 100) if y1 in values else None,
                     "share": _r(s_now, 2), "share_3y": _r(s_now - s_3, 2) if s_now is not None and s_3 is not None else None,
                     "spark": _spark([r["value"] for r in series[-60:]])})
    rows.sort(key=lambda x: -(x["yoy"] if x["yoy"] is not None else -999))
    return {"as_of": rows[0]["as_of"] if rows else None, "rows": rows}


# ---------- 汇总 ----------

def phrases(recent_items):
    """具体需求短语：近 7 天按权重汇总，附来源与例子。"""
    agg = {}
    for it in recent_items:
        if not it["phrase"] or it["need"] == NOISE["key"]:
            continue
        key = it["phrase"]["zh"]
        row = agg.setdefault(key, {"phrase": it["phrase"], "need": it["need"], "weight": 0.0, "sources": set(), "examples": {}})
        row["weight"] += it["w"]
        row["sources"].add(it["source"])
        row["examples"].setdefault(it["title"], {"title": it["title"], "url": it["url"], "source": it["source"]})
    out = sorted(agg.values(), key=lambda x: -x["weight"])
    return [{**x, "weight": _r(x["weight"], 2), "sources": sorted(x["sources"]), "examples": list(x["examples"].values())[:3]} for x in out]


def _region_name(key, lang="zh"):
    return next((r["name"][lang] for r in REGIONS if r["key"] == key), key)


def rule_findings(needs, phrase_rows, history_days, region=None):
    """没有模型时的结论：当前最热的 3 类需求 + 变化最大的 2 类（有对照数据时）。"""
    out = []
    for n in sorted([n for n in needs if n["heat"] is not None], key=lambda x: -x["heat"])[:3]:
        top = [p for p in phrase_rows if p["need"] == n["key"]][:3]
        out.append({"title_zh": f"{n['name']['zh']}：当前热度 {n['heat']:.1f}%", "title_en": f"{n['name']['en']}: {n['heat']:.1f}% of attention",
                    "body_zh": ("具体在：" + "、".join(p["phrase"]["zh"] for p in top) + "。") if top else "暂无细分短语。",
                    "body_en": ("Specifically: " + ", ".join(p["phrase"]["en"] for p in top) + ".") if top else "No finer phrases yet.",
                    "needs": [n["key"]]})
    moving = [n for n in needs if n["momentum"] is not None and abs(n["momentum"]) >= MOVE
              and n["agree"]["up" if n["momentum"] > 0 else "down"] >= 2]
    for n in sorted(moving, key=lambda x: -abs(x["momentum"]))[:2]:
        up = n["momentum"] > 0
        out.append({"title_zh": f"{n['name']['zh']}{'在升温' if up else '在降温'}（{n['momentum'] * 100:+.0f}%）",
                    "title_en": f"{n['name']['en']} is {'rising' if up else 'cooling'} ({n['momentum'] * 100:+.0f}%)",
                    "body_zh": f"{n['agree']['up' if up else 'down']} 个来源同向，涉及层次：" + "、".join(catalog.LAYERS[l]["zh"] for l in n["layers"]["up" if up else "down"]) + "。",
                    "body_en": f"{n['agree']['up' if up else 'down']} sources agree, across: " + ", ".join(catalog.LAYERS[l]["en"] for l in n["layers"]["up" if up else "down"]) + ".",
                    "needs": [n["key"]]})
    if history_days < catalog.RECENT_DAYS + catalog.MIN_BASE_DAYS:
        out.append({"title_zh": "数据积累中", "title_en": "Still collecting",
                    "body_zh": f"每日快照已有 {history_days} 天；满 14 天后才能比较最近一周与之前四周，现在只能看当前热度。",
                    "body_en": f"{history_days} days of daily snapshots so far; week-on-month changes start after 14 days. For now only current heat is shown.",
                    "needs": []})
    return out


def _parse_synthesis(content):
    try:
        body = json.loads(content)
    except json.JSONDecodeError:
        return None
    findings = [r for r in body.get("findings") or [] if isinstance(r, dict) and r.get("title_zh") and r.get("body_zh")]
    for r in findings:
        r["needs"] = [k for k in r.get("needs") or [] if k in NEED_KEYS]
        r.setdefault("title_en", r["title_zh"]), r.setdefault("body_en", r["body_zh"])
    clusters = [c for c in body.get("main_needs") or [] if isinstance(c, dict) and c.get("name_zh") and c.get("members")]
    return (findings[:5], clusters[:10]) if findings else None


def _parse_global(content):
    try:
        rows = json.loads(content).get("findings")
    except (json.JSONDecodeError, AttributeError):
        return None
    out = []
    for r in rows or []:
        if isinstance(r, dict) and r.get("title_zh") and r.get("body_zh"):
            out.append({"kind": r.get("kind") if r.get("kind") in ("common", "distinct", "shift") else "common",
                        "title_zh": r["title_zh"], "title_en": r.get("title_en") or r["title_zh"],
                        "body_zh": r["body_zh"], "body_en": r.get("body_en") or r["body_zh"],
                        "needs": [k for k in r.get("needs") or [] if k in NEED_KEYS],
                        "regions": [k for k in r.get("regions") or [] if k in catalog.REGION_KEYS]})
    return out[:6] or None


def main_needs(clusters, phrase_rows):
    """模型给的归并 → 用代码重新算权重、来源与例子；成员必须是真实出现过的短语。"""
    by_phrase = {p["phrase"]["zh"]: p for p in phrase_rows}
    out = []
    for c in clusters:
        members = [by_phrase[m] for m in dict.fromkeys(c["members"]) if m in by_phrase]
        if not members:
            continue
        need = c.get("need") if c.get("need") in NEED_KEYS else members[0]["need"]
        examples, seen = [], set()
        for m in sorted(members, key=lambda x: -x["weight"]):
            for e in m["examples"]:
                if e["title"] not in seen:
                    seen.add(e["title"])
                    examples.append(e)
        out.append({"name": {"zh": c["name_zh"][:16], "en": str(c.get("name_en") or c["name_zh"])[:48]},
                    "desc": {"zh": str(c.get("desc_zh") or "")[:60], "en": str(c.get("desc_en") or "")[:140]},
                    "need": need, "weight": _r(sum(m["weight"] for m in members), 2),
                    "sources": sorted({s for m in members for s in m["sources"]}),
                    "members": [m["phrase"] for m in members], "examples": examples[:4]})
    return sorted(out, key=lambda x: -x["weight"])


def rule_main_needs(phrase_rows, limit=8):
    """没有模型时：每类需求下权重最高的短语各成一组。"""
    out, used = [], set()
    for p in phrase_rows:
        if p["need"] in used:
            continue
        used.add(p["need"])
        out.append({"name": p["phrase"], "desc": {"zh": "", "en": ""}, "need": p["need"], "weight": p["weight"],
                    "sources": p["sources"], "members": [p["phrase"]], "examples": p["examples"]})
    return out[:limit]


def need_rows(keys, windows, recent_items, wiki_by_need=None, retail_by_need=None):
    """一组来源（一个地区）→ 12 类需求的热度、动量、各来源明细。热度按层平衡：先层内平均，再跨层平均。"""
    wiki_by_need, retail_by_need = wiki_by_need or {}, retail_by_need or {}
    items = [it for it in recent_items if it["source"] in keys]
    phrase_rows = phrases(items)
    needs = []
    for need in NEEDS:
        k = need["key"]
        by_source, votes, by_layer = {}, [], defaultdict(list)
        up, down = [], []
        for src in keys:
            if src not in windows:
                continue
            r, b, bd, rd = windows[src][k]
            if r is None:
                continue
            rel = relative(r, b, bd)
            by_source[src] = {"recent": _r(r * 100), "base": _r(b * 100) if b is not None and bd >= catalog.MIN_BASE_DAYS else None,
                              "rel": _r(rel * 100, 0) if rel is not None else None}
            by_layer[SOURCES[src]["layer"]].append(r * 100)
            if rel is not None:
                votes.append(rel)
                (up if rel >= MOVE else down if rel <= -MOVE else []).append(SOURCES[src]["layer"])
        for w in wiki_by_need.get(k, []):
            if w["rel_yoy"] is not None:
                rel = min(max(w["rel_yoy"] / 100, REL_CLIP[0]), REL_CLIP[1])
                votes.append(rel)
                (up if rel >= MOVE else down if rel <= -MOVE else []).append("attention")
        layer_means = [sum(v) / len(v) for v in by_layer.values()]
        momentum = sum(votes) / len(votes) if votes else None
        layers = {"up": sorted(set(up)), "down": sorted(set(down))}
        uniq, seen = [], set()
        for it in sorted((it for it in items if it["need"] == k), key=lambda x: (-x["w"], x["day"])):
            if it["title"] not in seen:
                seen.add(it["title"])
                uniq.append({"title": it["title"], "url": it["url"], "source": it["source"]})
        needs.append({"key": k, "name": need["name"], "heat": _r(sum(layer_means) / len(layer_means)) if layer_means else None,
                      "momentum": _r(momentum, 3), "agree": {"up": len(up), "down": len(down)}, "layers": layers,
                      "shift": "up" if len(layers["up"]) >= 2 and momentum and momentum > 0 else
                               "down" if len(layers["down"]) >= 2 and momentum and momentum < 0 else None,
                      "by_source": by_source, "wiki": wiki_by_need.get(k, []), "retail": retail_by_need.get(k, []),
                      "phrases": [p for p in phrase_rows if p["need"] == k][:5], "examples": uniq[:6]})
    needs.sort(key=lambda x: -(x["heat"] or 0))
    return needs, phrase_rows


def _region_stats(region, needs, phrase_rows, history_days):
    names = {k: v["name"]["zh"] for k, v in SOURCES.items()}
    return {"history_days": history_days,
            "phrases": [{"phrase": p["phrase"]["zh"], "need": p["need"], "weight": p["weight"], "sources": [names[x] for x in p["sources"]]} for p in phrase_rows[:50]],
            "needs": [{"key": n["key"], "name": n["name"]["zh"], "heat_pct": n["heat"], "momentum_pct": None if n["momentum"] is None else round(n["momentum"] * 100),
                       "up_layers": n["layers"]["up"], "down_layers": n["layers"]["down"],
                       "sources": {names[s]: {"本周占比%": v["recent"], "相对对照期变化%": v["rel"]} for s, v in n["by_source"].items()},
                       **({"维基同比（已剔除维基整体流量变化）%": {w["title"]: w["rel_yoy"] for w in n["wiki"]}} if n["wiki"] else {}),
                       **({"美国零售同比%": {r["name"]["zh"]: r["yoy"] for r in n["retail"]}} if n["retail"] else {}),
                       "phrases": [p["phrase"]["zh"] for p in n["phrases"]], "examples": [e["title"] for e in n["examples"][:3]]}
                      for n in needs if n["heat"] or n["momentum"] is not None]}


def matrix(regions):
    """需求 × 地区：热度与动量；avg = 有数据地区的平均；spread = 最高 − 最低。"""
    rows = []
    for need in NEEDS:
        cells = {}
        for reg in regions:
            n = next((x for x in reg["needs"] if x["key"] == need["key"]), None)
            if n and n["heat"] is not None:
                cells[reg["key"]] = {"heat": n["heat"], "momentum": n["momentum"], "shift": n["shift"]}
        heats = [c["heat"] for c in cells.values()]
        rows.append({"key": need["key"], "name": need["name"], "cells": cells,
                     "avg": _r(sum(heats) / len(heats)) if heats else None,
                     "spread": _r(max(heats) - min(heats)) if heats else None,
                     "top": max(cells, key=lambda r: cells[r]["heat"]) if cells else None})
    rows.sort(key=lambda x: -(x["avg"] or 0))
    return rows


def rule_global(rows, regions, history_days):
    """没有模型时的跨地区结论：平均最热的 2 类（共同）+ 每个地区相对平均最突出的一类（各取前 3 个差距最大的地区）。"""
    out = []
    for row in rows[:2]:
        strong = [r for r, c in row["cells"].items() if row["avg"] and c["heat"] >= row["avg"]]
        out.append({"kind": "common", "title_zh": f"{row['name']['zh']}是共同的大需求", "title_en": f"{row['name']['en']} matters everywhere",
                    "body_zh": f"各地区平均热度 {row['avg']:.1f}%，高于平均的有：" + "、".join(_region_name(r) for r in strong) + "。",
                    "body_en": f"Average heat {row['avg']:.1f}% across regions; above average in: " + ", ".join(_region_name(r, "en") for r in strong) + ".",
                    "needs": [row["key"]], "regions": strong})
    gaps = []
    for reg in regions:
        for row in rows:
            c = row["cells"].get(reg["key"])
            if c and row["avg"]:
                gaps.append((c["heat"] - row["avg"], reg["key"], row, c))
    used = set()
    for gap, reg, row, c in sorted(gaps, key=lambda x: -x[0]):
        if reg in used or gap < 3 or len(used) >= 3:
            continue
        used.add(reg)
        out.append({"kind": "distinct", "title_zh": f"{_region_name(reg)}更看重{row['name']['zh']}", "title_en": f"{_region_name(reg, 'en')} leans to {row['name']['en'].lower()}",
                    "body_zh": f"热度 {c['heat']:.1f}%，各地区平均 {row['avg']:.1f}%。", "body_en": f"Heat {c['heat']:.1f}% vs a {row['avg']:.1f}% average.",
                    "needs": [row["key"]], "regions": [reg]})
    if history_days < catalog.RECENT_DAYS + catalog.MIN_BASE_DAYS:
        out.append({"kind": "shift", "title_zh": "变化还在积累", "title_en": "Changes: still collecting",
                    "body_zh": f"每日快照已有 {history_days} 天；满 14 天后才能看出哪些需求在升温、降温。",
                    "body_en": f"{history_days} days of snapshots so far; rising and cooling needs show up after 14 days.", "needs": [], "regions": []})
    return out


def _parallel(jobs, workers=SYNTH_WORKERS):
    """[(key, fn)] → {key: 结果}；单个失败记为 None。"""
    from concurrent.futures import ThreadPoolExecutor
    def safe(fn):
        try:
            return fn()
        except Exception as exc:
            print(f"[warn] 需求追踪归纳失败: {exc}", file=sys.stderr)
            return None
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {key: pool.submit(safe, fn) for key, fn in jobs}
        return {key: f.result() for key, f in futures.items()}


def analyse(root, today, snaps, labels, wiki, retail, client=None):
    shares, recent_items = daily_shares(snaps, labels)
    windows = {key: window(series, today) for key, series in shares.items()}
    wiki_by_need, retail_by_need = defaultdict(list), defaultdict(list)
    for w in wiki:
        wiki_by_need[w["need"]].append(w)
    for row in retail["rows"]:
        retail_by_need[row["need"]].append(row)
    history_days = len(snaps)
    regions = []
    for reg in REGIONS:
        keys = [k for k, v in SOURCES.items() if v["region"] == reg["key"]]
        us = reg["key"] == "us"            # 英文维基与美国零售挂在美国
        needs, phrase_rows = need_rows(keys, windows, recent_items, wiki_by_need if us else None, retail_by_need if us else None)
        regions.append({"key": reg["key"], "name": reg["name"], "note": reg["note"], "sources": keys,
                        "needs": needs, "phrase_rows": phrase_rows,
                        "has_data": any(n["heat"] is not None for n in needs)})
    got = {}
    if client is not None:
        from common import _llm_call
        jobs = [(reg["key"], lambda reg=reg: _llm_call(
                    client, REGION_PROMPT.format(region=reg["name"]["zh"], note=reg["note"]["zh"],
                                                 stats=json.dumps(_region_stats(reg, reg["needs"], reg["phrase_rows"], history_days), ensure_ascii=False)),
                    16000, 1, parse=_parse_synthesis, timeout=300)) for reg in regions if reg["has_data"]]
        got = _parallel(jobs)
    for reg in regions:
        findings, clusters = got.get(reg["key"]) or (None, None)
        reg["findings_by"] = "llm" if findings else "rules"
        reg["findings"] = findings or rule_findings(reg["needs"], reg["phrase_rows"], history_days)
        reg["main_needs"] = (main_needs(clusters, reg["phrase_rows"]) if clusters else []) or rule_main_needs(reg["phrase_rows"])
        reg["phrases"] = reg.pop("phrase_rows")[:20]
    live = [r for r in regions if r["has_data"]]
    rows = matrix(live)
    global_findings, global_by = None, "rules"
    if client is not None and live:
        from common import _llm_call
        stats = {"history_days": history_days,
                 "matrix": [{"need": r["key"], "name": r["name"]["zh"], "avg": r["avg"],
                             "by_region": {_region_name(k): {"heat": c["heat"], "momentum": None if c["momentum"] is None else round(c["momentum"] * 100)}
                                           for k, c in r["cells"].items()}} for r in rows],
                 "regions": {f"{r['name']['zh']}（{r['key']}）": [{"need": m["name"]["zh"], "weight": m["weight"]} for m in r["main_needs"][:6]] for r in live}}
        global_findings = _llm_call(client, GLOBAL_PROMPT.format(stats=json.dumps(stats, ensure_ascii=False)), 16000, 1,
                                    parse=_parse_global, timeout=300)
        global_by = "llm" if global_findings else "rules"
    noise = [w[NOISE["key"]] for s in shares.values() for w in s.values() if w]
    return {"regions": regions, "matrix": rows, "global_findings": global_findings or rule_global(rows, live, history_days),
            "global_by": global_by, "history_days": history_days,
            "noise_share": _r(sum(noise) / len(noise) * 100) if noise else None}


def run(root, today, client=None, fetchers=None):
    root = Path(root)
    snap = snapshot(root, today, fetchers)
    failed_cache = refresh_cache(root, today)
    snaps = load_snapshots(root, today, catalog.RECENT_DAYS + catalog.BASE_DAYS)
    recent_pairs = [(k, it) for s in snaps.values() for k, b in s["sources"].items() if k in SOURCES for it in b.get("items") or []]
    labels = label_items(root, recent_pairs, client)
    wiki, retail = wiki_stats(root), retail_stats(root)
    result = analyse(root, today, snaps, labels, wiki, retail, client)
    today_sources = snap["sources"]
    def top(k):
        return [{"title": it["title"], "url": it.get("url"),
                 "need": (labels.get(_norm(it["title"])) or {}).get("need", NOISE["key"]),
                 "phrase": (labels.get(_norm(it["title"])) or {}).get("phrase")}
                for it in (today_sources.get(k, {}).get("items") or [])[:10]]
    for reg in result["regions"]:
        reg["today_top"] = {k: top(k) for k in reg["sources"] if today_sources.get(k, {}).get("items")}
    payload = {"as_of": today, **result,
               "sources": [{"key": k, "name": v["name"], "short": v["short"], "layer": v["layer"], "region": v["region"],
                            "today": len(today_sources.get(k, {}).get("items") or []),
                            "days": sum(1 for s in snaps.values() if s["sources"].get(k, {}).get("items")),
                            "failed": k in snap.get("failed", [])} for k, v in SOURCES.items()],
               "wiki": wiki, "wiki_total_yoy": wiki_total(root), "retail": retail, "cache_failed": failed_cache,
               "layers": catalog.LAYERS, "need_names": {**{n["key"]: n["name"] for n in NEEDS}, NOISE["key"]: {"zh": "时事", "en": "news"}},
               "source_names": {k: v["name"] for k, v in SOURCES.items()},
               "region_names": {r["key"]: r["name"] for r in REGIONS}}
    prune(root, today)
    _write(root / "data" / "radar" / "demand.json", payload)
    return payload

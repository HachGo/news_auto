"""原始数据抓取与缓存（history/usmacro/{RAW}.csv；不放 data/，Hugo 会解析 data/ 下的 CSV）。

与观测台相同的规则：每个序列每天最多抓取一次；失败或为空时沿用缓存，元数据记录失败，页面据此标注「数据过期」。
所有来源无需 API Key。
"""

from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

import requests

from revolution.sources import _num, fetch_fred

from .catalog import FISCAL_AUCTIONS, RAW

# 10 年期国债：新发为 "10-Year"，续发为 "9-Year 10-Month" / "9-Year 11-Month" 等
AUCTION_TERMS = ("10-Year", "9-Year")


def parse_auctions(records):
    """财政部拍卖记录 → [{date, value=认购倍数}]。没有认购倍数的（尚未举行）丢弃。"""
    out = {}
    for item in records:
        term = str(item.get("security_term") or "").strip()
        if item.get("security_type") != "Note" or not term.startswith(AUCTION_TERMS):
            continue
        if term.startswith("9-Year") and "Month" not in term:
            continue
        day = str(item.get("auction_date") or item.get("record_date") or "")[:10]
        value = _num(item.get("bid_to_cover_ratio"))
        if len(day) == 10 and value and value > 0:
            out[day] = value
    return [{"date": d, "value": out[d]} for d in sorted(out)]


def fetch_auctions(start="2010-01-01"):
    records, page = [], 1
    while True:
        response = requests.get(FISCAL_AUCTIONS, params={
            "filter": f"security_type:eq:Note,record_date:gte:{start}",
            "sort": "record_date", "page[size]": 1000, "page[number]": page}, timeout=60)
        response.raise_for_status()
        body = response.json()
        records += body.get("data", [])
        total = (body.get("meta") or {}).get("total-pages") or 1
        if page >= total or page >= 20:
            break
        page += 1
    return parse_auctions(records)


def fetch_raw(key, root):
    spec = RAW[key]
    kind = spec["fetch"]
    if kind == "fred":
        return fetch_fred(spec["id"])
    if kind == "yahoo":
        from revolution.sources import fetch_yahoo
        return fetch_yahoo(spec["symbol"])
    if kind == "auctions":
        return fetch_auctions()
    if kind == "local":
        from outlook.history import read_cache
        return [{"date": row["date"], "value": row["close"]} for row in read_cache(Path(root) / "history" / f"{spec['key']}.csv")]
    raise ValueError(kind)


def read_cache(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as stream:
        return [{"date": row["date"], "value": float(row["value"])} for row in csv.DictReader(stream)]


def write_cache(path, rows):
    from common import atomic_write_text
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["date", "value"])
    for row in rows:
        writer.writerow([row["date"], f"{row['value']:.10g}"])
    text = buffer.getvalue()
    path = Path(path)
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        atomic_write_text(path, text)


def load_all(root, today, fetcher=None, keys=None):
    """刷新并读取全部原始序列。返回 (data, meta)：meta[key] = {fetched_on, ok, error}。"""
    fetcher = fetcher or (lambda key, folder: fetch_raw(key, folder))  # 调用时解析，便于测试替换
    from common import atomic_write_text
    root = Path(root)
    folder = root / "history" / "usmacro"
    meta_path = folder / "_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    data = {}
    for key in keys or RAW:
        path = folder / f"{key}.csv"
        cached = read_cache(path)
        info = meta.get(key, {})
        local = RAW[key]["fetch"] == "local"
        fresh_today = info.get("fetched_on") == today and info.get("ok") and cached
        if local or not fresh_today:
            try:
                rows = [{"date": r["date"], "value": float(r["value"])} for r in fetcher(key, root) if _num(r.get("value")) is not None]
                if not rows:
                    raise ValueError("empty response")
                if not local:
                    write_cache(path, rows)
                cached = rows
                info = {"fetched_on": today, "ok": True}
            except Exception as exc:  # 单个来源失败不影响其他来源，沿用缓存
                print(f"[warn] usmacro {key}: {exc}", file=sys.stderr)
                info = {"fetched_on": info.get("fetched_on"), "ok": False, "error": str(exc)[:200], "tried_on": today}
        meta[key] = info
        data[key] = cached
    text = json.dumps(meta, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if not meta_path.exists() or meta_path.read_text(encoding="utf-8") != text:
        atomic_write_text(meta_path, text)
    return data, meta

"""美债与美股风险面板数据构建。

产物：
- data/radar/usmacro.json   Hugo 服务端渲染用：变量表（最新值、一年前、历史分位、三年走势小图）、预警清单、读数
- history/usmacro/*.csv     原始序列缓存（见 sources.py）

只描述现状，不做预测；唯一的模型读数是收益率曲线衰退概率，页面标注为模型。
"""

from __future__ import annotations

import json
import math
from bisect import bisect_right
from datetime import date, timedelta
from pathlib import Path

from . import sources
from .catalog import CHECKS, GROUP_ORDER, GROUPS, OPS, PENDING, READINGS, VARIABLES

SCHEMA = 1
METHOD_VERSION = "usmacro-v1"
# Estrella–Mishkin 概率模型（纽约联储公开的系数）：P = Φ(α + β × 月均 10 年 − 3 个月利差)
PROBIT_ALPHA, PROBIT_BETA = -0.5333, -0.6330
SPARK_YEARS, SPARK_W, SPARK_H = 3, 120, 28
MIN_PCT_YEARS = 10           # 历史不足 10 年的变量不算分位
# 观测日超过这些天数仍无新数据，页面标注「数据过期」
MAX_AGE = {"daily": 10, "weekly": 21, "monthly": 75, "quarterly": 200, "auction": 120}
FREQ = {"SAHM": "monthly", "UNRATE": "monthly", "RECESSION_PROB": "monthly", "BUFFETT": "quarterly",
        "CLAIMS_4W": "weekly", "AUCTION_10Y": "auction"}


def r(value, digits=3):
    return None if value is None else round(value, digits) + 0.0


def _rows(raw, key):
    return sorted((row["date"], float(row["value"])) for row in raw.get(key, []) if row.get("value") is not None)


def _days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _shift(day, days):
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


# ---------- 派生序列 ----------

def as_of(rows, day):
    """rows 中日期 ≤ day 的最后一个值；没有则 None。"""
    dates = [d for d, _ in rows]
    i = bisect_right(dates, day) - 1
    return rows[i][1] if i >= 0 else None


def drawdown(rows):
    out, peak = [], None
    for d, v in rows:
        peak = v if peak is None else max(peak, v)
        out.append((d, (v / peak - 1) * 100))
    return out


def vs_average(rows, window=200):
    out, total = [], 0.0
    for i, (d, v) in enumerate(rows):
        total += v
        if i >= window:
            total -= rows[i - window][1]
        if i >= window - 1:
            out.append((d, (v / (total / window) - 1) * 100))
    return out


def rolling_mean(rows, window):
    out, total = [], 0.0
    for i, (d, v) in enumerate(rows):
        total += v
        if i >= window:
            total -= rows[i - window][1]
        if i >= window - 1:
            out.append((d, total / window))
    return out


def relative_52w(a_rows, b_rows, lag=252):
    """两条价格序列比值的 52 周（252 个共同交易日）变化，%。"""
    b = dict(b_rows)
    ratio = [(d, v / b[d]) for d, v in a_rows if d in b and b[d] > 0]
    return [(ratio[i][0], (ratio[i][1] / ratio[i - lag][1] - 1) * 100) for i in range(lag, len(ratio))]


def recession_probability(spread_rows):
    """月均利差 → 12 个月后处于衰退的概率（%），日期为当月首日。"""
    months = {}
    for d, v in spread_rows:
        months.setdefault(d[:7], []).append(v)
    return [(f"{m}-01", phi(PROBIT_ALPHA + PROBIT_BETA * sum(vs) / len(vs)) * 100) for m, vs in sorted(months.items())]


def ratio_to_gdp(equity_rows, gdp_rows):
    """股权市值（百万美元）/ 名义 GDP（十亿美元，季调年化），%。按季度首日匹配。"""
    gdp = dict(gdp_rows)
    return [(d, v / 1000 / gdp[d] * 100) for d, v in equity_rows if d in gdp and gdp[d] > 0]


def spread_vs_policy(y2_rows, fed_rows):
    if not fed_rows:
        return []
    start = fed_rows[0][0]
    return [(d, v - as_of(fed_rows, d)) for d, v in y2_rows if d >= start]


def derived(raw):
    """全部展示序列：{名称: [(date, value)]}。"""
    out = {key: _rows(raw, key) for key in ("DGS10", "DGS2", "T10Y3M", "T10Y2Y", "DFII10", "T10YIE", "TERM_PREMIUM",
                                           "BAA10Y", "HY", "FED_UPPER", "SAHM", "UNRATE", "VIX", "AUCTION_10Y")}
    spx = _rows(raw, "SPX")
    out["SPX_DRAWDOWN"] = drawdown(spx)
    out["SPX_VS_200D"] = vs_average(spx)
    out["BUFFETT"] = ratio_to_gdp(_rows(raw, "CORP_EQUITY"), _rows(raw, "GDP"))
    out["RSP_SPY_52W"] = relative_52w(_rows(raw, "RSP"), _rows(raw, "SPY"))
    out["CLAIMS_4W"] = [(d, v / 1000) for d, v in rolling_mean(_rows(raw, "CLAIMS"), 4)]
    out["RECESSION_PROB"] = recession_probability(out["T10Y3M"])
    out["Y2_MINUS_FED"] = spread_vs_policy(out["DGS2"], out["FED_UPPER"])
    return out


# ---------- 读数 ----------

def percentile(rows, value):
    """value 在序列全历史中的分位（≤ value 的占比，%）。历史不足 MIN_PCT_YEARS 年时为 None。"""
    if not rows or _days(rows[0][0], rows[-1][0]) < MIN_PCT_YEARS * 365:
        return None
    return sum(1 for _, v in rows if v <= value) / len(rows) * 100


def sparkline(rows, end):
    """最近 SPARK_YEARS 年按周取末值，换算成 SVG polyline 坐标（服务端直接渲染，不需要 JS）。"""
    start = _shift(end, -365 * SPARK_YEARS)
    weekly = {}
    for d, v in rows:
        if d >= start:
            year, week, _ = date.fromisoformat(d).isocalendar()
            weekly[(year, week)] = (d, v)
    pts = [weekly[k] for k in sorted(weekly)]
    if len(pts) < 2:
        return None
    lo, hi = min(v for _, v in pts), max(v for _, v in pts)
    span_v, span_t = (hi - lo) or 1.0, max(_days(start, end), 1)
    coords = [f"{_days(start, d) / span_t * SPARK_W:.1f},{SPARK_H - (v - lo) / span_v * (SPARK_H - 2) - 1:.1f}" for d, v in pts]
    zero = SPARK_H - (0 - lo) / span_v * (SPARK_H - 2) - 1 if lo < 0 < hi else None
    return {"points": " ".join(coords), "min": r(lo, 2), "max": r(hi, 2), "zero": r(zero, 1)}


def freq_of(name):
    return FREQ.get(name, "daily")


def variable_rows(series, meta, today):
    out = []
    for var in VARIABLES:
        rows = series.get(var["series"], [])
        item = {k: var[k] for k in ("id", "group", "kind", "unit", "name", "source", "note")}
        if not rows:
            out.append({**item, "value": None, "missing": True})
            continue
        last_d, last_v = rows[-1]
        year_ago = as_of(rows, _shift(last_d, -365))
        digits = var["digits"]
        pct = percentile(rows, last_v) if var["series"] not in ("HY",) else None
        stale = _days(last_d, today) > MAX_AGE[freq_of(var["series"])]
        out.append({**item, "value": r(last_v, digits), "date": last_d, "display": f"{last_v:.{digits}f}",
                    "year_ago": r(year_ago, digits), "change": r(last_v - year_ago, digits) if year_ago is not None else None,
                    "percentile": r(pct, 0), "since": rows[0][0], "stale": stale, "missing": False,
                    "spark": sparkline(rows, last_d)})
    return out


def metrics(series):
    """预警清单读数：{metric: (数值, 观测日期)}；缺数据的不出现。"""
    out = {}

    def latest(name, key):
        rows = series.get(name, [])
        if rows:
            out[key] = (rows[-1][1], rows[-1][0])
        return rows

    curve = latest("T10Y3M", "curve_10y3m")
    if curve:
        last_d, last_v = curve[-1]
        window = [v for d, v in curve if d >= _shift(last_d, -730)]
        out["resteepen_24m"] = (int(last_v > 0 and min(window) < 0), last_d)
    latest("RECESSION_PROB", "recession_prob")
    hy = series.get("HY", [])
    if hy:
        last_d, last_v = hy[-1]
        out["hy_widening"] = (last_v - min(v for d, v in hy if d >= _shift(last_d, -365)), last_d)
    for name, key in (("BAA10Y", "baa_spread"), ("DGS10", "y10"), ("DFII10", "real10"), ("Y2_MINUS_FED", "fed_path"),
                      ("SPX_VS_200D", "spx_vs_200d"), ("SPX_DRAWDOWN", "spx_drawdown"), ("RSP_SPY_52W", "breadth"),
                      ("VIX", "vix"), ("SAHM", "sahm")):
        latest(name, key)
    auctions = series.get("AUCTION_10Y", [])
    if len(auctions) >= 3:
        out["auction_btc_avg3"] = (sum(v for _, v in auctions[-3:]) / 3, auctions[-1][0])
    buffett = series.get("BUFFETT", [])
    if buffett:
        pct = percentile(buffett, buffett[-1][1])
        if pct is not None:
            out["buffett_pct"] = (pct, buffett[-1][0])
    claims = series.get("CLAIMS_4W", [])
    if claims:
        last_d, last_v = claims[-1]
        low = min(v for d, v in claims if d >= _shift(last_d, -364))
        out["claims_vs_low"] = ((last_v / low - 1) * 100 if low > 0 else None, last_d)
    return out


DISPLAY_DIGITS = {"buffett_pct": 0, "recession_prob": 0, "claims_vs_low": 0, "spx_vs_200d": 1, "spx_drawdown": 1,
                  "breadth": 1, "vix": 1}
SIGNED = {"hy_widening", "spx_vs_200d", "breadth", "claims_vs_low"}


def _display(check, value):
    if check["metric"] == "resteepen_24m":
        return None
    digits = DISPLAY_DIGITS.get(check["metric"], 2)
    sign = "+" if value > 0 and check["metric"] in SIGNED else ""
    unit = {"pp": " pp", "pt": "", "x": "×"}.get(check["unit"], check["unit"])
    return f"{sign}{value:.{digits}f}{unit}"


def checklist(series):
    readings = metrics(series)
    rows = []
    for check in CHECKS:
        reading = readings.get(check["metric"])
        value = None if reading is None else reading[0]
        triggered = None if value is None else bool(OPS[check["op"]](value, check["threshold"]))
        rows.append({"key": check["key"], "group": check["group"], "name": check["name"], "history": check["history"],
                     "op": check["op"], "threshold": check["threshold"], "unit": check["unit"],
                     "value": r(value, 2), "display": None if value is None else _display(check, value),
                     "as_of": None if reading is None else reading[1], "triggered": triggered})
    groups = {}
    for g in GROUP_ORDER:
        items = [x for x in rows if x["group"] == g]
        groups[g] = {"name": GROUPS[g], "triggered": sum(1 for x in items if x["triggered"]), "total": len(items),
                     "missing": sum(1 for x in items if x["triggered"] is None)}
    triggered = sum(1 for x in rows if x["triggered"])
    reading = next(x for x in READINGS if triggered <= x["max_total"])
    return {"items": rows, "groups": groups, "triggered": triggered, "total": len(rows),
            "missing": sum(1 for x in rows if x["triggered"] is None),
            "reading": {"key": reading["key"], "text": reading["text"],
                        "real_confirmed": groups["real"]["triggered"] > 0}}


def build(root, today, fetcher=None):
    raw, meta = sources.load_all(root, today, fetcher=fetcher)
    series = derived(raw)
    failed = sorted(k for k, v in meta.items() if not v.get("ok"))
    return {"as_of": today, "schema": SCHEMA, "method_version": METHOD_VERSION,
            "groups": {g: GROUPS[g] for g in GROUP_ORDER}, "group_order": GROUP_ORDER,
            "variables": variable_rows(series, meta, today), "checks": checklist(series),
            "pending": PENDING, "fetch_failed": failed,
            "spark": {"w": SPARK_W, "h": SPARK_H, "years": SPARK_YEARS}}


def run(root, today, fetcher=None):
    from common import atomic_write_text
    root = Path(root)
    page = build(root, today, fetcher=fetcher)
    text = json.dumps(page, ensure_ascii=False, separators=(",", ":")) + "\n"
    path = root / "data" / "radar" / "usmacro.json"
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        atomic_write_text(path, text)
    return page

"""观测台「历史对照」分页（/revolution/history/）的数据。

每张图把当下的一条真实序列与前几次技术革命同一阶段的走势放在同一坐标里；
转折点检查清单的阈值写在 CHECKS 里，页面显示的阈值就是这里判定用的阈值。

产物：
- static/data/revolution/v1/history.json  图表序列（浏览器加载）
- data/radar/revolution.json 的 history 键  检查清单、情景概率、判断题、革命时间轴（Hugo 服务端渲染）

图只说明“像不像”，不说明“会不会”：对齐点（峰值、起点）是事后选的。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from . import series

# ---------- 前五次技术革命（Perez 2002 的划分，证据类别：历史研究示意） ----------
# start = 起点（“大爆炸”），turn = 转折点起止，end = 展开期结束；None 表示仍在进行
ERAS = [
    {"key": "1", "start": 1771, "turn": [1793, 1797], "end": 1829,
     "name": {"zh": "工业革命（机械化）", "en": "Industrial Revolution (mechanisation)"},
     "detail": {"zh": "1771 阿克莱特水力纺纱厂 · 1793–97 运河恐慌", "en": "1771 Arkwright's mill · 1793–97 canal panic"}},
    {"key": "2", "start": 1829, "turn": [1847, 1850], "end": 1873,
     "name": {"zh": "蒸汽与铁路", "en": "Steam and railways"},
     "detail": {"zh": "1829 “火箭号” · 1847 铁路狂热破裂", "en": "1829 Rocket locomotive · 1847 railway-mania crash"}},
    {"key": "3", "start": 1875, "turn": [1890, 1895], "end": 1918,
     "name": {"zh": "钢铁、电力、重工业", "en": "Steel, electricity, heavy engineering"},
     "detail": {"zh": "1875 卡内基贝塞麦钢厂 · 1890–95 危机", "en": "1875 Carnegie Bessemer plant · 1890–95 crises"}},
    {"key": "4", "start": 1908, "turn": [1929, 1943], "end": 1974,
     "name": {"zh": "石油、汽车、大规模生产", "en": "Oil, cars, mass production"},
     "detail": {"zh": "1908 福特 T 型车 · 1929 大萧条", "en": "1908 Ford Model T · 1929 Great Depression"}},
    {"key": "5", "start": 1971, "turn": [2000, 2008], "end": None,
     "name": {"zh": "信息与通信", "en": "Information and telecoms"},
     "detail": {"zh": "1971 英特尔微处理器 · 2000 / 2008", "en": "1971 Intel microprocessor · 2000 / 2008"}},
]
AI_START = {"start": 2017, "alt_start": 2022,
            "name": {"zh": "AI？", "en": "AI?"},
            "detail": {"zh": "2017 Transformer / 2022 ChatGPT", "en": "2017 Transformer / 2022 ChatGPT"}}
TIMELINE_YEARS = 70

# ---------- 泡沫对照 ----------
ANALOG_WINDOW = ("1995-01-01", "2004-12-31")   # 纳斯达克 2000 年峰值所在区间
BUBBLE_BEFORE, BUBBLE_AFTER, BUBBLE_STEP = 750, 650, 5

# ---------- 转折点检查清单 ----------
# 每条：读数 metric 与阈值比较。history = 1847 / 2000 年转折点上的对应情形（历史研究示意）
CHECKS = [
    {"key": "price", "group": "price", "metric": "sox_drawdown", "op": "<=", "threshold": -30, "unit": "%",
     "name": {"zh": "龙头板块从高点回撤 ≥ 30%", "en": "Leading sector ≥ 30% off its peak"},
     "history": {"zh": "铁路股 1845–48 年跌去约一半；纳指 2000–02 年跌 78%", "en": "Railway shares lost about half in 1845–48; the Nasdaq fell 78% in 2000–02"}},
    {"key": "jobs", "group": "price", "metric": "csd_from_peak", "op": "<=", "threshold": -3, "unit": "%",
     "name": {"zh": "核心行业就业较峰值下降 ≥ 3%", "en": "Core-industry jobs ≥ 3% below peak"},
     "history": {"zh": "2001–03 年美国 IT 行业就业持续下降", "en": "US IT employment fell through 2001–03"}},
    {"key": "labor", "group": "price", "metric": "labor_share_low", "op": "==", "threshold": 1, "unit": "",
     "name": {"zh": "劳动份额创有数据以来新低", "en": "Labor share at a record low"},
     "history": {"zh": "恩格斯停顿：英国约 1790–1840 年产出上升、实际工资停滞", "en": "Engels' pause: in Britain c. 1790–1840 output rose while real wages stalled"}},
    {"key": "capex", "group": "capital", "metric": "capex_yoy", "op": "<", "threshold": 0, "unit": "%",
     "name": {"zh": "四大云厂商资本开支同比转负", "en": "Hyperscaler capex falls year on year"},
     "history": {"zh": "铁路投资 1847 年见顶（晚于股价 2 年）；电信资本开支 2001 年下滑", "en": "Railway investment peaked in 1847, two years after shares; telecom capex fell in 2001"}},
    {"key": "nfci", "group": "capital", "metric": "nfci", "op": ">", "threshold": 0, "unit": "",
     "name": {"zh": "金融状况转紧（NFCI > 0）", "en": "Financial conditions tighten (NFCI > 0)"},
     "history": {"zh": "2001 年 NFCI 短暂转正；2008 年大幅转正", "en": "NFCI briefly turned positive in 2001 and surged in 2008"}},
    {"key": "credit", "group": "capital", "metric": "hy", "op": ">", "threshold": 6, "unit": "%",
     "name": {"zh": "高收益债利差 > 6%", "en": "High-yield spread > 6%"},
     "history": {"zh": "2001–02 年利差明显走阔，2008 年更甚", "en": "Spreads widened sharply in 2001–02 and far more in 2008"}},
    {"key": "productivity", "group": "real", "metric": "productivity_5y", "op": ">=", "threshold": 2.5, "unit": "%",
     "name": {"zh": "生产率加速（5 年年化 ≥ 2.5%）", "en": "Productivity accelerates (5-year rate ≥ 2.5%)"},
     "history": {"zh": "IT：1995–2004 年加速，晚于投资高峰；电力：1920 年代", "en": "IT: accelerated in 1995–2004, after the investment peak; electricity: the 1920s"}},
    {"key": "law", "group": "real", "metric": "ledger_law", "op": "==", "threshold": 1, "unit": "",
     "name": {"zh": "出台专门针对 AI 裁员的立法", "en": "A law aimed at AI-driven layoffs"},
     "history": {"zh": "制度重建在破裂之后：1833《工厂法》、1880–90 年代铁路监管、新政", "en": "Institutions follow the bust: 1833 Factory Act, 1880s–90s railway regulation, the New Deal"}},
]
CHANGE_METRICS = {"sox_drawdown", "csd_from_peak", "capex_yoy"}  # 显示正号的变化率
LAW_QUESTION = "judg-2026-12-05-10-ai-layoff-law-2027"
OPS = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
       "==": lambda a, b: a == b}

# 图与判断题的关联（题号 = 题目 id 中的序号）
CHART_QUESTIONS = {"bubble": [4, 5], "intensity": [1, 2, 3], "productivity": [9], "labor": [8, 10], "diffusion": [7]}
CHARTS = [
    {"id": "bubble", "kind": "observed", "source": [("Yahoo ^SOX", "https://finance.yahoo.com/quote/%5ESOX/"),
                                                    ("FRED NASDAQCOM", "https://fred.stlouisfed.org/series/NASDAQCOM")]},
    {"id": "intensity", "kind": "observed", "source": [("BEA via FRED", "https://fred.stlouisfed.org/series/Y033RC1Q027SBEA"),
                                                       ("SEC EDGAR", "https://www.sec.gov/edgar/search/")]},
    {"id": "productivity", "kind": "observed", "source": [("BLS via FRED OPHNFB", "https://fred.stlouisfed.org/series/OPHNFB")]},
    {"id": "labor", "kind": "observed", "source": [("BLS via FRED PRS85006173", "https://fred.stlouisfed.org/series/PRS85006173")]},
    {"id": "diffusion", "kind": "observed", "source": [("Census BTOS", "https://www.census.gov/hfp/btos")]},
]


def r(value, digits=2):
    return None if value is None else round(value, digits) + 0.0


def _rows(raw, key):
    return [(row["date"], float(row["value"])) for row in raw.get(key, []) if row.get("value") is not None]


# ---------- 图表序列 ----------

def bubble(raw):
    """当下（SOX 历史最高点）与类比（纳斯达克 2000 年峰值）都以峰值为 100，横轴为距峰值的交易日。"""
    def aligned(rows, window=None):
        if window:
            rows = [x for x in rows if window[0] <= x[0] <= window[1]]
        if not rows:
            return None
        k = max(range(len(rows)), key=lambda i: rows[i][1])
        peak = rows[k][1]
        offsets = list(range(-BUBBLE_BEFORE, BUBBLE_AFTER + 1, BUBBLE_STEP))
        last = len(rows) - 1 - k
        if last < BUBBLE_AFTER and last not in offsets:
            offsets.append(last)
        points = [[i, r(rows[k + i][1] / peak * 100, 1), rows[k + i][0]] for i in sorted(offsets) if 0 <= k + i < len(rows)]
        after = [v for _, v in rows[k:k + BUBBLE_AFTER + 1]]
        return {"peak_date": rows[k][0], "peak": r(peak), "points": points, "days_after": last,
                "latest": r(rows[-1][1] / peak * 100, 1), "trough_after": r(min(after) / peak * 100, 1)}
    return {"current": aligned(_rows(raw, "SOX")), "analog": aligned(_rows(raw, "NASDAQ"), ANALOG_WINDOW)}


def intensity(raw):
    """信息处理设备投资 / GDP（1990–），四大云厂商资本开支年化 / GDP（2010–）。单位 %。"""
    gdp = dict(_rows(raw, "GDP"))
    info = [[d, r(v / gdp[d] * 100)] for d, v in _rows(raw, "INFO_EQUIP") if d in gdp and d >= "1990-01-01"]
    capex = [[row["date"], r(row["value"] * 4 / 1e9 / gdp[row["date"]] * 100)]
             for row in series.capex_total(raw) if row["date"] in gdp and row["date"] >= "2010-01-01"]
    return {"info_equip": info, "capex": capex}


def productivity_5y(raw):
    """非农劳动生产率 5 年年化增速（%），季度。"""
    values = dict(_rows(raw, "PRODUCTIVITY"))
    out = []
    for d, v in sorted(values.items()):
        back = f"{int(d[:4]) - 5}{d[4:]}"
        if back in values and values[back] > 0:
            out.append([d, r(((v / values[back]) ** 0.2 - 1) * 100)])
    return out


def chart_payload(raw, today):
    return {"as_of": today,
            "bubble": bubble(raw), "intensity": intensity(raw), "productivity": productivity_5y(raw),
            "labor": [[d, r(v, 1)] for d, v in _rows(raw, "LABOR_SHARE")],
            "diffusion": {"current": [[row["date"], row["value"], row.get("se")] for row in raw.get("BTOS_AI", [])],
                          "old": [[row["date"], row["value"], row.get("se")] for row in raw.get("BTOS_AI_OLD", [])]},
            "charts": [{"id": c["id"], "kind": c["kind"], "questions": CHART_QUESTIONS.get(c["id"], [])} for c in CHARTS]}


# ---------- 检查清单 ----------

def metrics(raw, charts, resolutions):
    """各项读数：(数值, 观测日期)。缺数据时为 (None, None)。"""
    out = {}
    sox = _rows(raw, "SOX")
    if sox:
        peak = max(v for _, v in sox)
        out["sox_drawdown"] = ((sox[-1][1] / peak - 1) * 100, sox[-1][0])
    csd = _rows(raw, "CSD_EMP")
    if csd:
        out["csd_from_peak"] = ((csd[-1][1] / max(v for _, v in csd) - 1) * 100, csd[-1][0])
    labor = _rows(raw, "LABOR_SHARE")
    if len(labor) > 1:
        out["labor_share_low"] = (int(labor[-1][1] <= min(v for _, v in labor[:-1])), labor[-1][0], labor[-1][1])
    capex = series.capex_total(raw)
    if capex:
        values = {row["date"]: row["value"] for row in capex}
        last = capex[-1]["date"]
        back = f"{int(last[:4]) - 1}{last[4:]}"
        if back in values:
            out["capex_yoy"] = ((values[last] / values[back] - 1) * 100, last)
    for metric, key in (("nfci", "NFCI"), ("hy", "HY")):
        rows = _rows(raw, key)
        if rows:
            out[metric] = (rows[-1][1], rows[-1][0])
    prod = charts["productivity"]
    if prod:
        out["productivity_5y"] = (prod[-1][1], prod[-1][0])
    law = next((x for x in resolutions if x["id"] == LAW_QUESTION), None)
    out["ledger_law"] = (law["outcome"] if law else 0, law["resolved_on"] if law else None)
    return out


def _display(check, reading):
    value = reading[0]
    if check["metric"] == "labor_share_low":
        return f"{reading[2]:.1f}"
    if check["metric"] == "ledger_law":
        return None
    sign = "+" if check["metric"] in CHANGE_METRICS and value > 0 else ""
    digits = 2 if check["metric"] in ("nfci", "hy") else 1
    return f"{sign}{value:.{digits}f}{check['unit']}"


def checklist(raw, charts, resolutions):
    readings = metrics(raw, charts, resolutions)
    rows = []
    for check in CHECKS:
        reading = readings.get(check["metric"])
        triggered = None if reading is None or reading[0] is None else bool(OPS[check["op"]](reading[0], check["threshold"]))
        rows.append({"key": check["key"], "group": check["group"], "name": check["name"], "history": check["history"],
                     "op": check["op"], "threshold": check["threshold"], "unit": check["unit"],
                     "value": None if reading is None else r(reading[0]), "display": None if reading is None else _display(check, reading),
                     "as_of": None if reading is None else reading[1], "triggered": triggered})
    return {"items": rows, "triggered": sum(1 for x in rows if x["triggered"]), "total": len(rows),
            "missing": sum(1 for x in rows if x["triggered"] is None)}


# ---------- 判断题与情景 ----------

def due_date(rule):
    """题目最早可能结算的日期（展示用）。"""
    kind = rule["kind"]
    if kind in ("value_at", "yoy"):
        return rule["date"]
    if kind in ("hit", "yoy_hit"):
        return rule["end"]
    if kind in ("annual_growth", "last_in_period"):
        return f"{rule['year']}-12-31"
    return None


def judgments(root):
    from ledger import resolve
    resolutions = {x["id"]: x for x in resolve.load_resolutions(root)}
    rows = []
    for q in resolve.load_questions(root):
        if q.get("issued_by") != "judgment":
            continue
        res = resolutions.get(q["id"])
        number = int(q["id"].split("-")[4])
        rows.append({"id": q["id"], "n": number, "created": q["created"], "statement": q["statement"], "p": q["p"],
                     "words": q["words"], "axis": q["axis"], "due": due_date(q["resolution"]),
                     "manual": q["resolution"]["kind"] == "manual",
                     "charts": [c for c, ns in CHART_QUESTIONS.items() if number in ns],
                     "status": "resolved" if res else "open",
                     "outcome": res["outcome"] if res else None, "brier": res["brier"] if res else None})
    return rows, list(resolutions.values())


def scenarios(root):
    """最新一份情景概率（data/ledger/scenarios/*.json）；判断，不计分。"""
    files = sorted((Path(root) / "data" / "ledger" / "scenarios").glob("*.json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def timeline(today):
    """五次革命 + AI，按距起点年数对齐（百分比宽度供服务端渲染）。"""
    year = int(today[:4])
    pct = lambda x: r(min(max(x, 0), TIMELINE_YEARS) / TIMELINE_YEARS * 100, 2)
    rows = []
    for era in ERAS:
        end = era["end"] if era["end"] is not None else year
        t0, t1 = era["turn"][0] - era["start"], era["turn"][1] - era["start"]
        rows.append({**era, "install_w": pct(t0), "turn_l": pct(t0), "turn_w": pct(t1 - t0), "deploy_l": pct(t1),
                     "deploy_w": pct(end - era["start"] - t1), "ongoing": era["end"] is None})
    age, alt = year - AI_START["start"], year - AI_START["alt_start"]
    rows.append({"key": "ai", "name": AI_START["name"], "detail": AI_START["detail"], "start": AI_START["start"],
                 "install_w": pct(age), "here_l": pct(age), "alt_l": pct(alt), "age": age, "alt_age": alt, "here": True})
    turns = [era["turn"][0] - era["start"] for era in ERAS]
    return {"rows": rows, "years": TIMELINE_YEARS, "turn_min": min(turns), "turn_max": max(turns), "ai_age": [alt, age]}


def build(raw, root, today):
    """返回 (图表 JSON, 服务端摘要)。"""
    charts = chart_payload(raw, today)
    questions, resolutions = judgments(root)
    summary = {"as_of": today, "checks": checklist(raw, charts, resolutions), "scenarios": scenarios(root),
               "questions": questions, "timeline": timeline(today), "charts": charts["charts"],
               "bubble": {k: {x: v[x] for x in ("peak_date", "days_after", "latest", "trough_after")} if v else None
                          for k, v in charts["bubble"].items()},
               "sources": {c["id"]: [{"name": n, "url": u} for n, u in c["source"]] for c in CHARTS}}
    return charts, summary

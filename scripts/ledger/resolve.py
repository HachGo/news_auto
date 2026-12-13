"""预测台账的到期结算。

题目：data/ledger/questions/YYYY-MM-DD.json（{"date", "questions": [...]}），登记后不改不删。
结算：data/ledger/resolutions/YYYY-MM-DD.json（{"date", "resolutions": [...]}），每题只结算一次，
之后的数据修订不改写结果。

结算规则（question["resolution"]["kind"]）读取 history/revolution/{series}.csv 缓存（观测台每日刷新）：
- value_at：某日的值（取该日或之前最近一期；直到出现该日或之后的观测才结算）与阈值比较
- hit：区间 (start, end] 内任一观测满足条件即“是”；数据覆盖到 end 仍未满足即“否”
- yoy：某期同比（%）与阈值比较
- yoy_hit：区间内任一期同比满足条件即“是”；最后一期公布后仍未满足即“否”
- annual_growth：某年合计 / 均值相对上一年的增速（%）与阈值比较，两年各需 4 个季度
- last_in_period：某年最后一期观测与阈值比较；出现下一年观测后结算
- manual：人工结算，往 resolutions 追加记录（见 docs）
虚拟序列 CAPEX_TOTAL = 四家云厂商资本开支之和（四家都有数据的季度）；
PRODUCTIVITY_5Y = 非农劳动生产率 5 年年化增速（%）。观测台目录里没有的序列，再到 history/usmacro/ 找（如 SAHM）。
"""

from __future__ import annotations

import csv
import json
import operator
from datetime import date, timedelta
from pathlib import Path

OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
CAPEX_PARTS = ("CAPEX_MSFT", "CAPEX_GOOGL", "CAPEX_AMZN", "CAPEX_META")
GRACE_DAYS = 10  # 区间截止后超过这么多天仍无更晚观测，按已有数据结算（休市、发布延迟）
P_MIN, P_MAX = 3, 97

# 概率用语（与规则页“概率用语”一致）：上界不含，最后一档到 100
WORDS = [
    (10, "极不可能", "very unlikely"), (34, "不太可能", "unlikely"), (45, "略不利", "leaning no"),
    (55, "五五开", "toss-up"), (66, "略偏向", "leaning yes"), (90, "很可能", "likely"), (101, "极可能", "very likely"),
]


def words(p):
    """概率 → 固定用语。边界：p ≤ 10 极不可能，p ≥ 90 极可能，其余按左闭右开。"""
    if p <= 10:
        return {"zh": WORDS[0][1], "en": WORDS[0][2]}
    for upper, zh, en in WORDS[1:]:
        if p < upper:
            return {"zh": zh, "en": en}
    raise ValueError(p)


def due_date(rule):
    """题目最早可能结算的日期（展示用）；人工结算题返回 None。"""
    kind = rule["kind"]
    if kind in ("value_at", "yoy"):
        return rule["date"]
    if kind in ("hit", "yoy_hit"):
        return rule["end"]
    if kind in ("annual_growth", "last_in_period"):
        return f"{rule['year']}-12-31"
    return None


def read_series(folder, name):
    """[(date, value)] 按日期升序；CAPEX_TOTAL 为四家合计。"""
    folder = Path(folder)
    if name == "CAPEX_TOTAL":
        parts = [dict(read_series(folder, part)) for part in CAPEX_PARTS]
        dates = sorted(set.intersection(*(set(p) for p in parts))) if all(parts) else []
        return [(d, sum(p[d] for p in parts)) for d in dates]
    if name == "PRODUCTIVITY_5Y":
        level = dict(read_series(folder, "PRODUCTIVITY"))
        return [(d, ((v / level[_back(d, 5)]) ** 0.2 - 1) * 100) for d, v in sorted(level.items())
                if level.get(_back(d, 5), 0) > 0]
    path = folder / f"{name}.csv"
    if not path.exists():
        path = folder.parent / "usmacro" / f"{name}.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as stream:
        return sorted((row["date"], float(row["value"])) for row in csv.DictReader(stream) if row.get("value") not in (None, ""))


def _back(day, years):
    return f"{int(day[:4]) - years}{day[4:]}"


def _year_back(day):
    return _back(day, 1)


def _yoy(series, day):
    values = dict(series)
    if day not in values or _year_back(day) not in values or values[_year_back(day)] == 0:
        return None
    return (values[day] / values[_year_back(day)] - 1) * 100


def _past(day, today, grace=GRACE_DAYS):
    return date.fromisoformat(today) > date.fromisoformat(day) + timedelta(days=grace)


def evaluate(rule, series, today):
    """返回 None（未到结算条件）或 {"outcome": 0/1, "observed": 数值, "observed_on": 日期}。"""
    kind, test = rule["kind"], OPS.get(rule.get("op"))
    if not series:
        return None
    last_day = series[-1][0]
    if kind == "value_at":
        if last_day < rule["date"] and not _past(rule["date"], today):
            return None
        known = [(d, v) for d, v in series if d <= rule["date"]]
        if not known:
            return None
        d, v = known[-1]
        return {"outcome": int(test(v, rule["threshold"])), "observed": round(v, 4), "observed_on": d}
    if kind == "hit":
        window = [(d, v) for d, v in series if rule["start"] < d <= rule["end"]]
        for d, v in window:
            if test(v, rule["threshold"]):
                return {"outcome": 1, "observed": round(v, 4), "observed_on": d}
        if last_day >= rule["end"] or _past(rule["end"], today):
            if not window:
                return None
            extreme = (min if rule["op"] in ("<", "<=") else max)(window, key=lambda x: x[1])
            return {"outcome": 0, "observed": round(extreme[1], 4), "observed_on": extreme[0]}
        return None
    if kind == "yoy":
        value = _yoy(series, rule["date"])
        if value is None:
            return None
        return {"outcome": int(test(value, rule["threshold"])), "observed": round(value, 3), "observed_on": rule["date"]}
    if kind == "yoy_hit":
        periods = [d for d, _ in series if rule["start"] <= d <= rule["end"]]
        for d in periods:
            value = _yoy(series, d)
            if value is not None and test(value, rule["threshold"]):
                return {"outcome": 1, "observed": round(value, 3), "observed_on": d}
        if rule["end"] in periods:
            return {"outcome": 0, "observed": None, "observed_on": rule["end"]}
        return None
    if kind == "annual_growth":
        agg = sum if rule.get("agg", "sum") == "sum" else (lambda xs: sum(xs) / len(xs))
        years = {}
        for d, v in series:
            years.setdefault(d[:4], []).append(v)
        year, prior = str(rule["year"]), str(rule["year"] - 1)
        if len(years.get(year, [])) < 4 or len(years.get(prior, [])) < 4:
            return None
        value = (agg(years[year][:4]) / agg(years[prior][:4]) - 1) * 100
        return {"outcome": int(test(value, rule["threshold"])), "observed": round(value, 3), "observed_on": f"{year}"}
    if kind == "last_in_period":
        end = f"{rule['year']}-12-31"
        if last_day <= end and not _past(end, today, grace=rule.get("grace_days", 60)):
            return None
        inside = [(d, v) for d, v in series if d.startswith(str(rule["year"]))]
        if not inside:
            return None
        d, v = inside[-1]
        return {"outcome": int(test(v, rule["threshold"])), "observed": round(v, 4), "observed_on": d}
    if kind == "manual":
        return None
    raise ValueError(f"unknown resolution kind: {kind}")


def _load(folder, key):
    out = []
    for path in sorted(Path(folder).glob("*.json")):
        out.extend(json.loads(path.read_text(encoding="utf-8")).get(key, []))
    return out


def load_questions(root):
    return _load(Path(root) / "data" / "ledger" / "questions", "questions")


def load_resolutions(root):
    return _load(Path(root) / "data" / "ledger" / "resolutions", "resolutions")


def validate(question):
    """登记前的格式检查：概率范围、用语一致、结算规则可识别。"""
    p = question["p"]
    assert P_MIN <= p <= P_MAX, f"{question['id']}: p={p} 超出 [{P_MIN}, {P_MAX}]"
    assert question["words"] == words(p), f"{question['id']}: 用语与概率不一致"
    rule = question["resolution"]
    assert rule["kind"] == "manual" or rule["kind"] in {"value_at", "hit", "yoy", "yoy_hit", "annual_growth", "last_in_period"}
    if rule["kind"] != "manual":
        assert rule.get("series") and rule.get("op") in OPS


def run(root, today):
    """结算所有到期且尚未结算的题目，追加写入当天的结算文件。返回新结算列表。"""
    from common import atomic_write_text
    root = Path(root)
    done = {r["id"] for r in load_resolutions(root)}
    folder = root / "history" / "revolution"
    cache, found = {}, []
    for question in load_questions(root):
        if question["id"] in done:
            continue
        rule = question["resolution"]
        if rule["kind"] == "manual":
            continue
        if rule["series"] not in cache:
            cache[rule["series"]] = read_series(folder, rule["series"])
        result = evaluate(rule, cache[rule["series"]], today)
        if result is None:
            continue
        p = question["p"] / 100
        found.append({"id": question["id"], "status": "resolved", "resolved_on": today, **result,
                      "brier": round((p - result["outcome"]) ** 2, 4),
                      "baseline_brier": round((question["baselines"]["coin"] / 100 - result["outcome"]) ** 2, 4)})
    if found:
        path = root / "data" / "ledger" / "resolutions" / f"{today}.json"
        existing = json.loads(path.read_text(encoding="utf-8"))["resolutions"] if path.exists() else []
        atomic_write_text(path, json.dumps({"date": today, "resolutions": existing + found}, ensure_ascii=False, indent=1) + "\n")
    return found

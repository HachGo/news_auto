"""预测宪章与台账战绩：网站上显性展示的预测规则，以及按这些规则算出的成绩。

规则页「预测原则」一节（method.py）与 /track-record/ 页（data/radar/track_record.json）都从这里读，
其中的数值（概率上下限、用语分档、基准、样本门槛）直接取自结算代码 resolve.py，页面不会与执行脱节。

页面同时汇总站上其他预测（只读，不改写它们的记录）：
- markets：趋势与预测页的指数概率预测（data/radar/outlook.json），一个月与一个季度后的上涨概率与 80% 区间
- past：行情概率题（data/trends/market_*，经 data/radar/forecasts.json）与旧版方向判断的历史成绩
- conclusion：从观测台历史对照（data/radar/revolution.json）、情景、题目与成绩自动生成的几句结论
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from ledger import resolve

COIN = 50            # 抛硬币基准（%）
MIN_SAMPLE = 30      # 已结算题数低于此值时，成绩标注“样本不足”
CALIBRATION_BINS = [(0, 20), (20, 40), (40, 60), (60, 80), (80, 101)]


def _pair(zh, en):
    return {"zh": zh, "en": en}


def principles():
    """C1–C10：每条 = 原则 + 在本站的可执行含义。"""
    lo, hi = resolve.P_MIN, resolve.P_MAX
    return [
        {"key": "C1", "name": _pair("未来只能用概率描述", "The future is stated in probabilities"),
         "rule": _pair(f"每条预测都有概率 p，截断在 {lo}%–{hi}%，从不给 0% 或 100%；不说“必然”“肯定”。",
                       f"Every forecast carries a probability p, capped to {lo}%–{hi}%, never 0% or 100%; no “certainly” or “bound to”.")},
        {"key": "C2", "name": _pair("先登记，后结算，不改不删", "Register first, resolve later, never edit"),
         "rule": _pair("题目在结果可知之前写入台账，git 提交时间即登记时间；之后只追加结算记录，错了的预测与对的同样展示。",
                       "Questions enter the ledger before the outcome is knowable; the git commit time is the registration time. Afterwards only resolutions are appended, and wrong calls are shown like right ones.")},
        {"key": "C3", "name": _pair("每个预测都有对照", "Every forecast has a baseline"),
         "rule": _pair(f"同时记录抛硬币基准（{COIN}%）的得分；技能分 = 1 − Brier_预测 / Brier_基准，大于 0 才算比瞎猜好。",
                       f"The coin-flip baseline ({COIN}%) is scored alongside; skill = 1 − Brier_forecast / Brier_baseline, and only above 0 beats guessing.")},
        {"key": "C4", "name": _pair("校准优先于命中率", "Calibration over hit rate"),
         "rule": _pair("主指标是 Brier 分与校准（说 70% 的事约 70% 发生）；命中率只作参考。",
                       "The main measures are the Brier score and calibration (things called 70% happen about 70% of the time); hit rate is secondary.")},
        {"key": "C5", "name": _pair("回测与实盘分开", "Backtests and live results are kept apart"),
         "rule": _pair(f"回测数字永远标注“回测”；实盘成绩单列，已结算少于 {MIN_SAMPLE} 题时标注“样本不足”。",
                       f"Backtest numbers are always labelled as such; live results are shown separately and marked “too few” below {MIN_SAMPLE} resolved questions.")},
        {"key": "C6", "name": _pair("模型要赢了才上场；判断要标明", "Models must earn their place; judgments are labelled"),
         "rule": _pair("信号模型在回测中跑赢基准才替代基准；没有回测的判断预测一律标注“判断，未经回测”。",
                       "A signal model replaces the baseline only after beating it in backtests; judgment forecasts without a backtest are always labelled “judgment, not backtested”.")},
        {"key": "C7", "name": _pair("写明会让它失效的条件", "State what would prove it wrong"),
         "rule": _pair("每条预测附依据与“什么情况下这个判断会被推翻”。",
                       "Every forecast carries its reasoning and what would overturn it.")},
        {"key": "C8", "name": _pair("关注社会级变革", "Focus on change that reshapes society"),
         "rule": _pair("重点是科技、生产力与生产关系的变革；股市与指数用来练习和检验校准。",
                       "The focus is change in technology, productivity and the relations of production; stocks and indices are practice for checking calibration.")},
        {"key": "C9", "name": _pair("不是投资建议", "Not investment advice"),
         "rule": _pair("预测用于检验方法与校准，不构成任何买卖建议，本站不做自动交易。",
                       "Forecasts test method and calibration; they are not advice to buy or sell, and the site does no trading.")},
        {"key": "C10", "name": _pair("概率用词固定", "Fixed probability words"),
         "rule": _pair("文字表述与概率区间一一对应（见下表），“可能”在全站含义相同。",
                       "Each phrase maps to one probability band (table below), so a word means the same everywhere on the site.")},
    ]


def word_bands():
    """概率用语分档，来自 resolve.WORDS（左闭右开；≤10 与 ≥90 两端闭）。"""
    bands, lower = [], 0
    for upper, zh, en in resolve.WORDS:
        if lower == 0:
            label = f"≤ {upper}%"
        elif upper > 100:
            label = f"≥ {lower}%"
        else:
            label = f"{lower}–{upper}%"
        bands.append({"range": label, "zh": zh, "en": en})
        lower = upper
    return bands


def _brier(items, key):
    return round(sum(r[key] for r in items) / len(items), 4) if items else None


def _number(qid):
    """judg-2026-12-05-07-slug → 7；其他形式返回 None。"""
    parts = qid.split("-")
    return int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else None


COIN_BRIER = 0.25    # 永远报 50% 的 Brier 分
MARKET_HORIZONS = ("month", "quarter")


def _read(path):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _deadline(question):
    """展示用截止日：自动结算题取结算日；人工题取 resolution.deadline，或题面里的“YYYY-MM-DD 前”。"""
    due = resolve.due_date(question["resolution"]) or question["resolution"].get("deadline")
    if due:
        return due
    found = re.search(r"(\d{4}-\d{2}-\d{2}) 前", question["statement"]["zh"])
    return found.group(1) if found else None


def _clamp(p):
    return min(max(int(round(p)), resolve.P_MIN), resolve.P_MAX)


def markets(root):
    """各指数一个月 / 一个季度后的上涨概率与 80% 区间（取自趋势与预测页，同一个数）。"""
    data = _read(Path(root) / "data" / "radar" / "outlook.json")
    if not data:
        return None
    by_key = {a["key"]: a for a in data.get("assets", [])}
    groups = []
    for group in data.get("groups", []):
        rows = []
        for key in group["assets"]:
            asset = by_key.get(key)
            if not asset:
                continue
            row = {"key": key, "name": asset["name"], "close": asset["close"], "as_of": asset["as_of"],
                   "change_1w": asset.get("change_1w")}
            for h in MARKET_HORIZONS:
                f = asset["horizons"].get(h)
                if not f:
                    continue
                p = _clamp(f["p_up"])
                lo, mid, hi = f["price_q"]
                row[h] = {"p": p, "words": resolve.words(p), "target_date": f["target_date"], "source": f["source"],
                          "lo": lo, "mid": mid, "hi": hi, "mid_pct": round((mid / asset["close"] - 1) * 100, 1),
                          "lo_pct": f["q"][0], "hi_pct": f["q"][2]}
            rows.append(row)
        if rows:
            groups.append({"key": group["key"], "name": group["name"], "assets": rows})
    return {"as_of": data.get("as_of"), "model_version": data.get("model_version"), "groups": groups}


def past(root):
    """站上其他预测的历史成绩：行情概率题（Brier）与旧版方向判断（命中率，无概率）。"""
    data = _read(Path(root) / "data" / "radar" / "forecasts.json") or {}
    out = {}
    record = (data.get("questions") or {}).get("record") or {}
    if record.get("resolved"):
        brier, base = record["brier"], record["baseline_brier"]
        out["market"] = {"resolved": record["resolved"], "open": record.get("open"), "brier": brier,
                         "baseline_brier": base, "coin_brier": COIN_BRIER,
                         "skill_coin": round(1 - brier / COIN_BRIER, 3),
                         "skill_base": round(1 - brier / base, 3) if base else None,
                         "calibration": [c for c in (data["questions"].get("calibration") or []) if c.get("n")],
                         "enough": record["resolved"] >= MIN_SAMPLE}
    legacy = data.get("record") or {}
    if legacy.get("resolved"):
        out["legacy"] = {"resolved": legacy["resolved"], "correct": legacy["correct"], "rate": legacy["rate"],
                         "by_horizon": legacy.get("by_horizon", [])}
    return out


def future(rows):
    """未结算的题按截止年份分组，组内按日期排序。"""
    years = {}
    for row in rows:
        if row["status"] == "open" and row["deadline"]:
            years.setdefault(row["deadline"][:4], []).append(row)
    return [{"year": y, "items": sorted(items, key=lambda r: (r["deadline"], r["n"] or 0))} for y, items in sorted(years.items())]


def _pct(x):
    return f"{x:+.0f}%"


def conclusion(root, rows, market, record):
    """几句话的结论，每句都只用页面上能查到的数字。返回 [{key, zh, en}]。"""
    out = []
    history = (_read(Path(root) / "data" / "radar" / "revolution.json") or {}).get("history") or {}
    checks, timeline, bubble = history.get("checks"), history.get("timeline"), (history.get("bubble") or {}).get("current")
    if checks and timeline:
        lit = [c for c in checks["items"] if c["triggered"]]
        a0, a1 = timeline["ai_age"]
        names_zh = "、".join(c["name"]["zh"] for c in lit) or "无"
        names_en = "; ".join(c["name"]["en"][0].lower() + c["name"]["en"][1:] for c in lit) or "none"
        zh = (f"AI 从起步算只有 {a0}–{a1} 年，前五次技术革命在起步后 {timeline['turn_min']}–{timeline['turn_max']} 年才到转折点；"
              f"但转折信号已经亮了 {checks['triggered']}/{checks['total']} 个：{names_zh}。")
        en = (f"AI is only {a0}–{a1} years old, while the last five revolutions reached their turning point {timeline['turn_min']}–{timeline['turn_max']} years in; "
              f"yet {checks['triggered']} of {checks['total']} turning-point signals are already on: {names_en}.")
        if bubble:
            zh += f"龙头板块（费城半导体）见顶 {bubble['days_after']} 个交易日后在高点的 {bubble['latest']:.0f}%；作为对照，纳斯达克 2000 年见顶后用了约 2.5 年跌到高点的 22%。"
            en += f" The leading sector (Philadelphia semiconductors) stands at {bubble['latest']:.0f}% of its peak {bubble['days_after']} trading days after it; for comparison, the Nasdaq took about 2.5 years after its 2000 peak to fall to 22% of it."
        out.append({"key": "past", "zh": zh, "en": en})
    sc = history.get("scenarios")
    if sc and sc.get("items"):
        items = sorted(sc["items"], key=lambda x: -x["p"])
        top = items[0]
        zh = f"「{top['name']['zh']}」（{top['p']}%）：{top['desc']['zh']}。其余：" + "，".join(f"{x['name']['zh']} {x['p']}%" for x in items[1:]) + "。"
        en = f"“{top['name']['en']}” ({top['p']}%): {top['desc']['en'].lower()}. The rest: " + ", ".join(f"{x['name']['en']} {x['p']}%" for x in items[1:]) + "."
        out.append({"key": "scenario", "zh": zh, "en": en})
    open_rows = [r for r in rows if r["status"] == "open" and r["deadline"]]
    if open_rows:
        sure = sorted(open_rows, key=lambda r: (-abs(r["p"] - 50), r["deadline"]))[:3]
        zh = "；".join(f"{r['words']['zh']} {r['p']}%——{r['statement']['zh']}" for r in sure) + "。"
        en = "; ".join(f"{r['words']['en'].capitalize() if i == 0 else r['words']['en']} at {r['p']}%: {r['statement']['en'][0].lower() + r['statement']['en'][1:]}" for i, r in enumerate(sure)) + "."
        out.append({"key": "firm", "zh": zh, "en": en})
    if market:
        flat = [a for g in market["groups"] for a in g["assets"] if "month" in a and a["key"] != "vix"]
        if flat:
            hi, lo = max(flat, key=lambda a: a["month"]["p"]), min(flat, key=lambda a: a["month"]["p"])
            date = hi["month"]["target_date"]
            zh = (f"到 {date}，上涨概率最高的是{hi['name']['zh']} {hi['month']['p']}%（中位数 {_pct(hi['month']['mid_pct'])}），"
                  f"最低的是{lo['name']['zh']} {lo['month']['p']}%（中位数 {_pct(lo['month']['mid_pct'])}）。概率多数来自基准模型，信号模型要在回测中赢过它才会替代它。")
            en = (f"By {date}, the highest chance of rising is {hi['name']['en']} at {hi['month']['p']}% (median {_pct(hi['month']['mid_pct'])}), "
                  f"the lowest {lo['name']['en']} at {lo['month']['p']}% (median {_pct(lo['month']['mid_pct'])}). Most probabilities come from the baseline; a signal model replaces it only after beating it in backtests.")
            out.append({"key": "market", "zh": zh, "en": en})
    m = record.get("market")
    if m:
        better = m["skill_base"] is not None and m["skill_base"] > 0
        zh = (f"{m['resolved']} 道行情概率题已结算，Brier {m['brier']:.3f}，比一直报 50%（{COIN_BRIER:.3f}）好 {m['skill_coin'] * 100:.0f}%，"
              + (f"也比“近 20 日上涨天数”基准（{m['baseline_brier']:.3f}）好。" if better else
                 f"但比“近 20 日上涨天数”基准（{m['baseline_brier']:.3f}）差——还没有证明比简单规则更会预测。"))
        en = (f"{m['resolved']} market questions resolved, Brier {m['brier']:.3f}, {m['skill_coin'] * 100:.0f}% better than always saying 50% ({COIN_BRIER:.3f}), "
              + (f"and better than the recent up-days baseline ({m['baseline_brier']:.3f})." if better else
                 f"but worse than the recent up-days baseline ({m['baseline_brier']:.3f}): not yet shown to beat a simple rule."))
        out.append({"key": "record", "zh": zh, "en": en})
    return out


def report(root, today):
    """台账战绩：所有已登记题目 + 结算结果 + 汇总成绩 + 校准分箱。"""
    root = Path(root)
    resolutions = {r["id"]: r for r in resolve.load_resolutions(root)}
    rows = []
    for q in resolve.load_questions(root):
        r = resolutions.get(q["id"])
        rule = q["resolution"]
        due = resolve.due_date(rule)
        row = {"id": q["id"], "n": _number(q["id"]), "created": q["created"], "type": q.get("type"),
               "axis": q.get("axis"), "statement": q["statement"], "p": q["p"], "words": q["words"],
               "rationale": q.get("rationale"), "invalidation": q.get("invalidation"),
               "issued_by": q.get("issued_by"), "backtested": bool(q.get("backtested")),
               "manual": rule["kind"] == "manual", "due": due, "deadline": _deadline(q), "source": rule.get("source"),
               "scenario": q.get("scenario"),
               "status": "resolved" if r else "open"}
        if r:
            row.update(outcome=r["outcome"], resolved_on=r["resolved_on"], brier=r["brier"],
                       baseline_brier=r.get("baseline_brier"), observed=r.get("value"))
        rows.append(row)
    rows.sort(key=lambda x: (x["status"] != "open", x["due"] or "9999", x["id"]))
    done = [r for r in rows if r["status"] == "resolved"]
    brier, base = _brier(done, "brier"), _brier(done, "baseline_brier")
    calibration = []
    for lo, hi in CALIBRATION_BINS:
        group = [r for r in done if lo <= r["p"] < hi]
        if group:
            calibration.append({"bin": f"{lo}–{min(hi, 100)}%", "n": len(group),
                                "said": round(sum(r["p"] for r in group) / len(group), 1),
                                "happened": round(100 * sum(r["outcome"] for r in group) / len(group), 1)})
    upcoming = next((r for r in rows if r["status"] == "open" and r["due"]), None)
    market, record = markets(root), past(root)
    return {
        "as_of": today,
        "summary": {"registered": len(rows), "open": len(rows) - len(done), "resolved": len(done),
                    "brier": brier, "baseline_brier": base,
                    "skill": round(1 - brier / base, 3) if done and base else None,
                    "hits": sum(1 for r in done if (r["p"] >= 50) == bool(r["outcome"])),
                    "enough": len(done) >= MIN_SAMPLE, "min_sample": MIN_SAMPLE, "coin": COIN,
                    "next": {"id": upcoming["id"], "n": upcoming["n"], "due": upcoming["due"]} if upcoming else None},
        "calibration": calibration,
        "questions": rows,
        "future": future(rows),
        "markets": market,
        "past": record,
        "conclusion": conclusion(root, rows, market, record),
        "bands": word_bands(),
        "principles": principles(),
    }


def write_report(root, today, path=None):
    """内容（除日期外）不变时保留文件，避免同日重跑产生提交。"""
    from common import atomic_write_text
    root = Path(root)
    path = Path(path or root / "data" / "radar" / "track_record.json")
    data = report(root, today)
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        if {**old, "as_of": None} == {**data, "as_of": None}:
            return data
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    return data

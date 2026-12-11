"""预测宪章与台账战绩：网站上显性展示的预测规则，以及按这些规则算出的成绩。

规则页「预测原则」一节（method.py）与 /track-record/ 页（data/radar/track_record.json）都从这里读，
其中的数值（概率上下限、用语分档、基准、样本门槛）直接取自结算代码 resolve.py，页面不会与执行脱节。
"""

from __future__ import annotations

import json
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
               "manual": rule["kind"] == "manual", "due": due, "source": rule.get("source"),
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

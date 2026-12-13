import re
import shutil
import subprocess
from pathlib import Path

import pytest

from revolution import catalog, history

ROOT = Path(__file__).resolve().parent.parent


def rows(pairs):
    return [{"date": d, "value": v} for d, v in pairs]


def quarters(start, end, value):
    return [(f"{y}-{m:02d}-01", value(y, m)) for y in range(start, end + 1) for m in (1, 4, 7, 10)]


def daily(n, value, start_ordinal=730120):
    from datetime import date
    return [(date.fromordinal(start_ordinal + i).isoformat(), value(i)) for i in range(n)]


def synthetic_raw():
    raw = {
        "SOX": rows(daily(1200, lambda i: 100 + i if i <= 1000 else 1100 - 3 * (i - 1000))),        # 峰值 1100，最新 503（−54.3%）
        "NASDAQ": rows(daily(1200, lambda i: 50 + i if i < 900 else 950 - (i - 900), start_ordinal=729025)),  # 1997 年起
        "CSD_EMP": rows([("2023-03-01", 100.0), ("2026-11-01", 98.0)]),                               # −2%：未触发
        "LABOR_SHARE": rows([("1947-01-01", 110.0), ("2026-04-01", 95.0), ("2026-07-01", 94.0)]),   # 新低：触发
        "NFCI": rows([("2026-11-27", -0.4)]),
        "HY": rows([("2026-12-03", 6.5)]),                                                          # > 6：触发
        "GDP": rows(quarters(2009, 2026, lambda y, m: 1000.0)),
        "INFO_EQUIP": rows(quarters(2009, 2026, lambda y, m: 60.0)),
        "PRODUCTIVITY": rows(quarters(2015, 2026, lambda y, m: 100 * 1.03 ** (y - 2015))),         # 5 年年化 3%
        "BTOS_AI": [{"date": "2026-11-29", "value": 24.6, "se": 0.3}],
        "BTOS_AI_OLD": [{"date": "2025-10-05", "value": 10.0, "se": 0.2}],
    }
    for i, (key, _) in enumerate(catalog.CAPEX_COMPANIES):
        raw[key] = rows(quarters(2024, 2026, lambda y, m, i=i: (10 + i) * 1e9 * (0.9 if y == 2026 else 1.0)))  # 同比 −10%
    return raw


def test_new_series_registered_for_fetch():
    assert catalog.RAW["NASDAQ"] == {"fetch": "fred", "id": "NASDAQCOM"}
    assert catalog.RAW["LABOR_SHARE"] == {"fetch": "fred", "id": "PRS85006173"}


def test_bubble_aligns_both_series_at_their_peak():
    out = history.bubble(synthetic_raw())
    cur = out["current"]
    zero = [p for p in cur["points"] if p[0] == 0]
    assert zero and zero[0][1] == 100.0
    assert cur["latest"] == round(503 / 1100 * 100, 1) and cur["days_after"] == 199
    assert cur["points"][-1][0] == 199                       # 最新一点总在图上
    assert out["analog"]["peak_date"] < "2004-12-31"         # 类比只在 1995–2004 窗口里找峰值


def test_productivity_5y_is_annualised():
    out = history.productivity_5y(synthetic_raw())
    assert out[0][0] == "2020-01-01" and out[-1][1] == pytest.approx(3.0, abs=0.01)


def test_intensity_shares_of_gdp():
    out = history.intensity(synthetic_raw())
    assert out["info_equip"][-1] == ["2026-10-01", 6.0]
    total = sum(10 + i for i in range(4)) * 0.9 * 4           # 十亿美元，年化
    assert out["capex"][-1][1] == pytest.approx(total / 1000 * 100, abs=0.01)


def test_checklist_uses_declared_thresholds():
    raw = synthetic_raw()
    charts = history.chart_payload(raw, "2026-12-05")
    out = history.checklist(raw, charts, [])
    state = {c["key"]: c["triggered"] for c in out["items"]}
    assert state == {"price": True, "jobs": False, "labor": True, "capex": True, "nfci": False, "credit": True,
                     "productivity": True, "law": False}
    assert out["triggered"] == 5 and out["total"] == len(history.CHECKS) == 8 and out["missing"] == 0
    by_key = {c["key"]: c for c in out["items"]}
    assert by_key["price"]["display"] == "-54.3%" and by_key["credit"]["display"] == "6.50%"
    assert by_key["capex"]["display"] == "-10.0%" and by_key["labor"]["display"] == "94.0"


def test_checklist_marks_missing_data_instead_of_guessing():
    raw = synthetic_raw()
    del raw["HY"], raw["SOX"]
    out = history.checklist(raw, history.chart_payload(raw, "2026-12-05"), [])
    state = {c["key"]: c["triggered"] for c in out["items"]}
    assert state["credit"] is None and state["price"] is None and out["missing"] == 2


def test_law_check_follows_ledger_resolution():
    raw = synthetic_raw()
    charts = history.chart_payload(raw, "2026-12-05")
    res = [{"id": history.LAW_QUESTION, "outcome": 1, "resolved_on": "2027-09-01"}]
    law = next(c for c in history.checklist(raw, charts, res)["items"] if c["key"] == "law")
    assert law["triggered"] is True and law["as_of"] == "2027-09-01"


def test_timeline_alignment():
    out = history.timeline("2026-12-05")
    assert (out["turn_min"], out["turn_max"]) == (15, 29) and out["ai_age"] == [4, 9]
    ai = out["rows"][-1]
    assert ai["here"] and ai["here_l"] == round(9 / 70 * 100, 2)
    railways = out["rows"][1]
    assert railways["install_w"] == round(18 / 70 * 100, 2) and railways["turn_w"] == round(3 / 70 * 100, 2)


def test_judgments_read_registered_ledger():
    questions, _ = history.judgments(ROOT)
    by_n = {q["n"]: q for q in questions}
    assert sorted(by_n) == list(range(1, 21))                   # 2026-12-05 十题 + 2026-12-13 十题
    assert by_n[6]["due"] == "2027-02-26" and by_n[4]["due"] == "2027-12-31" and by_n[10]["due"] is None
    assert by_n[10]["manual"] and by_n[4]["charts"] == ["bubble"]
    linked = {n for ns in history.CHART_QUESTIONS.values() for n in ns}
    assert linked <= set(by_n)


def test_scenarios_sum_to_100():
    sc = history.scenarios(ROOT)
    assert sum(item["p"] for item in sc["items"]) == 100 and sc["scored"] is False


# ---------- 页面（需要 hugo） ----------

HUGO = shutil.which("hugo")
needs_hugo = pytest.mark.skipif(HUGO is None or not (ROOT / "themes" / "PaperMod" / "layouts").exists(), reason="需要 hugo 与 PaperMod 主题")


@needs_hugo
def test_history_page_builds_bilingual_with_tabs(tmp_path):
    out = tmp_path / "public"
    subprocess.run([HUGO, "--quiet", "--destination", str(out), "--baseURL", "https://example.com/news_auto/"],
                   cwd=ROOT, check=True, capture_output=True)
    for lang_dir, title in (("", "工业革命进程"), ("en/", "Where the Revolution Stands")):
        page = (out / lang_dir / "revolution" / "history" / "index.html").read_text(encoding="utf-8")
        assert title in page and "revolution-history-config" in page
        assert "echarts-5.6.0.min" in page and "revolution-history" in page
        assert re.search(r'aria-current="?page"?', page)                          # 当前分页高亮（HTML 已压缩）
        observatory = (out / lang_dir / "revolution" / "index.html").read_text(encoding="utf-8")
        assert f'/news_auto/{lang_dir}revolution/history/' in observatory      # 观测台有分页入口
        home = (out / lang_dir / "index.html").read_text(encoding="utf-8")
        nav = re.search(r'<ul id="?menu"?[^>]*>(.*?)</ul>', home, re.S)
        assert nav and f"/news_auto/{lang_dir}revolution/" in nav.group(1)     # 观测台在主导航

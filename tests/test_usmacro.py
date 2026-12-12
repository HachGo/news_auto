import json
import math
import re
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from usmacro import build, catalog, sources

ROOT = Path(__file__).resolve().parent.parent


def daily(start, days, value):
    d0 = date.fromisoformat(start)
    out = []
    for i in range(days):
        d = d0 + timedelta(days=i)
        if d.weekday() < 5:
            out.append({"date": d.isoformat(), "value": value(i)})
    return out


def quarterly(y0, y1, value):
    return [{"date": f"{y}-{m:02d}-01", "value": value(y, m)} for y in range(y0, y1 + 1) for m in (1, 4, 7, 10)]


def monthly(y0, y1, value):
    return [{"date": f"{y}-{m:02d}-01", "value": value(y, m)} for y in range(y0, y1 + 1) for m in range(1, 13)]


N = 365 * 16


def synthetic():
    """2010-01-01 起约 16 年的序列，构造成若干预警已亮、若干未亮。"""
    return {
        "DGS10": daily("2010-01-01", N, lambda i: 4.2),
        "DGS2": daily("2010-01-01", N, lambda i: 3.0),
        "DGS3MO": daily("2010-01-01", N, lambda i: 3.8),
        "T10Y2Y": daily("2010-01-01", N, lambda i: 1.2),
        # 最近 24 个月内倒挂过，最新转正：触发「倒挂后转正」
        "T10Y3M": daily("2010-01-01", N, lambda i: -0.6 if N - 500 < i < N - 120 else 0.4),
        "DFII10": daily("2010-01-01", N, lambda i: 1.9),
        "T10YIE": daily("2010-01-01", N, lambda i: 2.3),
        "TERM_PREMIUM": daily("2010-01-01", N, lambda i: 0.8),
        "BAA10Y": daily("2010-01-01", N, lambda i: 1.8),
        # 一年内从 2.6 走阔到 4.4：+1.8，触发
        "HY": daily("2023-12-15", 1090, lambda i: 2.6 if i < 900 else 4.4),
        "FED_UPPER": daily("2010-01-01", N, lambda i: 4.0),   # 2 年 3.0 − 4.0 = −1.0：触发
        "SAHM": monthly(2010, 2026, lambda y, m: 0.3),
        "UNRATE": monthly(2010, 2026, lambda y, m: 4.4),
        "CLAIMS": [{"date": (date(2010, 1, 2) + timedelta(weeks=i)).isoformat(), "value": 220000} for i in range(830)],
        "CORP_EQUITY": quarterly(1952, 2026, lambda y, m: (y - 1940) ** 2 * 1000),    # 估值单调上升：最新为 100% 分位
        "GDP": quarterly(1952, 2026, lambda y, m: (y - 1940) * 1000.0),
        "SPX": daily("2010-01-01", N, lambda i: 100 + i if i < N - 60 else 100 + (N - 60) - 3 * (i - (N - 60))),
        "VIX": daily("2010-01-01", N, lambda i: 18.0),
        "RSP": daily("2010-01-01", N, lambda i: 100.0),
        "SPY": daily("2010-01-01", N, lambda i: 100 * 1.0004 ** i),   # 等权每年落后约 10%：触发
        "AUCTION_10Y": [{"date": f"20{y}-{m:02d}-10", "value": 2.5} for y in range(15, 27) for m in range(1, 13)],
    }


def fake_fetcher(data):
    return lambda key, root: data[key]


def test_every_raw_has_a_fetcher_kind_and_every_variable_a_series():
    assert {spec["fetch"] for spec in catalog.RAW.values()} <= {"fred", "yahoo", "local", "auctions"}
    series = build.derived({k: v for k, v in synthetic().items()})
    for var in catalog.VARIABLES:
        assert series.get(var["series"]), var["id"]
    assert len({v["id"] for v in catalog.VARIABLES}) == len(catalog.VARIABLES)
    assert len({c["key"] for c in catalog.CHECKS}) == len(catalog.CHECKS)


def test_every_check_has_a_reading_with_full_data():
    readings = build.metrics(build.derived(synthetic()))
    for check in catalog.CHECKS:
        assert check["metric"] in readings, check["key"]
        assert check["group"] in catalog.GROUPS


def test_recession_probability_matches_published_probit():
    # 利差为 0 时 P = Φ(−0.5333) ≈ 29.7%；利差 −1 时 Φ(0.0997) ≈ 54.0%
    rows = build.recession_probability([("2026-01-05", 0.0), ("2026-01-06", 0.0), ("2026-02-02", -1.0)])
    assert rows[0][0] == "2026-01-01" and rows[0][1] == pytest.approx(29.69, abs=0.05)
    assert rows[1][1] == pytest.approx(53.97, abs=0.05)


def test_drawdown_and_200_day_average():
    rows = [(f"2026-01-{i + 1:02d}", v) for i, v in enumerate([100, 120, 90])]
    assert [round(v, 1) for _, v in build.drawdown(rows)] == [0.0, 0.0, -25.0]
    flat = [(str(i), 50.0) for i in range(250)]
    assert build.vs_average(flat)[-1][1] == pytest.approx(0.0)
    assert len(build.vs_average(flat)) == 51


def test_buffett_ratio_uses_millions_over_billions():
    out = build.ratio_to_gdp([("2026-07-01", 60_000_000.0)], [("2026-07-01", 30_000.0)])
    assert out == [("2026-07-01", pytest.approx(200.0))]


def test_policy_spread_uses_rate_in_force_on_each_day():
    fed = [("2026-01-01", 4.0), ("2026-03-01", 3.5)]
    y2 = [("2025-12-31", 3.9), ("2026-02-15", 3.6), ("2026-03-02", 3.6)]
    assert build.spread_vs_policy(y2, fed) == [("2026-02-15", pytest.approx(-0.4)), ("2026-03-02", pytest.approx(0.1))]


def test_checklist_triggers_and_reading():
    checks = build.checklist(build.derived(synthetic()))
    state = {x["key"]: x["triggered"] for x in checks["items"]}
    assert state["curve_resteepen"] is True and state["curve_inverted"] is False
    assert state["credit_widening"] is True
    assert state["cuts_priced"] is True
    assert state["valuation_extreme"] is True
    assert state["below_200d"] is True and state["bear"] is False
    assert state["narrow"] is True
    assert state["sahm"] is False and state["claims_rising"] is False
    assert checks["triggered"] == sum(1 for v in state.values() if v)
    assert checks["groups"]["real"]["triggered"] == 0 and checks["reading"]["real_confirmed"] is False
    assert checks["reading"]["key"] == "warning"


def test_missing_data_is_marked_not_counted():
    checks = build.checklist(build.derived({}))
    assert checks["triggered"] == 0 and checks["missing"] == checks["total"]


def test_short_history_gets_no_percentile():
    page_vars = build.variable_rows(build.derived(synthetic()), {}, "2026-12-12")
    by_id = {v["id"]: v for v in page_vars}
    assert by_id["hy_spread"]["percentile"] is None
    assert by_id["buffett"]["percentile"] == 100.0
    assert by_id["y10"]["spark"]["points"].count(",") > 100


def test_parse_auctions_keeps_ten_year_notes_and_reopenings():
    records = [
        {"record_date": "2026-11-12", "security_type": "Note", "security_term": "10-Year", "bid_to_cover_ratio": "2.41"},
        {"record_date": "2026-12-10", "security_type": "Note", "security_term": "9-Year 11-Month", "bid_to_cover_ratio": "2.55"},
        {"record_date": "2026-12-11", "security_type": "Note", "security_term": "2-Year", "bid_to_cover_ratio": "2.7"},
        {"record_date": "2026-12-12", "security_type": "Bond", "security_term": "10-Year", "bid_to_cover_ratio": "2.9"},
        {"record_date": "2026-12-20", "security_type": "Note", "security_term": "10-Year", "bid_to_cover_ratio": "null"},
    ]
    assert sources.parse_auctions(records) == [{"date": "2026-11-12", "value": 2.41}, {"date": "2026-12-10", "value": 2.55}]


def test_run_writes_page_and_caches(tmp_path):
    page = build.run(tmp_path, "2026-12-12", fetcher=fake_fetcher(synthetic()))
    saved = json.loads((tmp_path / "data" / "radar" / "usmacro.json").read_text(encoding="utf-8"))
    assert saved["checks"]["total"] == len(catalog.CHECKS) == page["checks"]["total"]
    assert (tmp_path / "history" / "usmacro" / "DGS10.csv").exists()
    assert not (tmp_path / "history" / "usmacro" / "SPX.csv").exists()   # 本地缓存不重复保存
    assert saved["fetch_failed"] == []


def test_failed_fetch_keeps_cache_and_is_reported(tmp_path):
    data = synthetic()
    build.run(tmp_path, "2026-12-11", fetcher=fake_fetcher(data))

    def flaky(key, root):
        if key == "DGS10":
            raise RuntimeError("boom")
        return data[key]
    page = build.run(tmp_path, "2026-12-12", fetcher=flaky)
    assert page["fetch_failed"] == ["DGS10"]
    assert next(v for v in page["variables"] if v["id"] == "y10")["value"] == 4.2


def test_template_keys_exist_in_both_languages():
    template = (ROOT / "layouts" / "revolution" / "revolution-usmacro.html").read_text(encoding="utf-8")
    keys = set(re.findall(r'i18n "([a-z_]+)"', template)) | {"rev_tab_usmacro"}
    keys |= {f"rev_kind_{k}" for k in ("observed", "proxy", "model")}
    for lang in ("zh-cn", "en"):
        ids = {x["id"] for x in yaml.safe_load((ROOT / "i18n" / f"{lang}.yaml").read_text(encoding="utf-8"))}
        assert keys <= ids, (lang, keys - ids)


def test_page_is_registered_in_both_languages():
    for name in ("us-macro.md", "us-macro.en.md"):
        text = (ROOT / "content" / "revolution" / name).read_text(encoding="utf-8")
        assert 'layout: "revolution-usmacro"' in text
    assert "revolution/us-macro/" in (ROOT / "layouts" / "_partials" / "revolution_tabs.html").read_text(encoding="utf-8")

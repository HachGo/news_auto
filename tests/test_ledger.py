import json

import pytest

from ledger import resolve


def write_csv(folder, name, rows):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.csv").write_text("date,value\n" + "".join(f"{d},{v}\n" for d, v in rows), encoding="utf-8")


def quarters(start_year, end, value):
    return [(f"{y}-{m:02d}-01", value(y, m)) for y in range(start_year, 2030) for m in (1, 4, 7, 10) if f"{y}-{m:02d}-01" <= end]


@pytest.mark.parametrize("p,zh", [(3, "极不可能"), (10, "极不可能"), (11, "不太可能"), (34, "略不利"), (45, "五五开"),
                                  (50, "五五开"), (55, "略偏向"), (66, "很可能"), (89, "很可能"), (90, "极可能"), (97, "极可能")])
def test_words_bands(p, zh):
    assert resolve.words(p)["zh"] == zh


def test_value_at_waits_for_date_then_uses_last_on_or_before():
    rule = {"kind": "value_at", "date": "2027-02-26", "op": ">", "threshold": 0}
    series = [("2027-02-19", -0.3)]
    assert resolve.evaluate(rule, series, "2027-02-24") is None
    series.append(("2027-02-26", 0.1))
    assert resolve.evaluate(rule, series, "2027-03-02")["outcome"] == 1


def test_hit_yes_on_first_touch_no_only_after_window_covered():
    rule = {"kind": "hit", "start": "2026-12-04", "end": "2027-06-30", "op": "<", "threshold": 50}
    series = [("2026-12-04", 40), ("2027-01-05", 60), ("2027-03-01", 55)]
    assert resolve.evaluate(rule, series, "2027-03-02") is None  # 起点当天不算，窗口未结束
    assert resolve.evaluate(rule, series + [("2027-06-30", 51)], "2027-07-01")["outcome"] == 0
    hit = resolve.evaluate(rule, series + [("2027-04-01", 49)], "2027-04-02")
    assert hit == {"outcome": 1, "observed": 49, "observed_on": "2027-04-01"}


def test_yoy_and_yoy_hit():
    series = [("2026-07-01", 100.0), ("2027-07-01", 150.0), ("2027-10-01", 90.0), ("2026-10-01", 100.0)]
    series.sort()
    assert resolve.evaluate({"kind": "yoy", "date": "2027-07-01", "op": "<", "threshold": 107.588}, series, "x")["outcome"] == 1
    rule = {"kind": "yoy_hit", "start": "2027-07-01", "end": "2028-10-01", "op": "<", "threshold": 0}
    assert resolve.evaluate(rule, series, "x")["observed_on"] == "2027-10-01"
    assert resolve.evaluate({**rule, "start": "2027-07-01", "end": "2027-07-01"}, series, "x")["outcome"] == 0


def test_annual_growth_needs_four_quarters_each_year():
    rule = {"kind": "annual_growth", "year": 2027, "agg": "mean", "op": ">=", "threshold": 3.0}
    series = quarters(2026, "2027-07-01", lambda y, m: 100 if y == 2026 else 104)
    assert resolve.evaluate(rule, series, "x") is None
    series = quarters(2026, "2027-10-01", lambda y, m: 100 if y == 2026 else 104)
    assert resolve.evaluate(rule, series, "x")["outcome"] == 1


def test_last_in_period_resolves_after_next_year_reading():
    rule = {"kind": "last_in_period", "year": 2027, "op": ">=", "threshold": 30}
    series = [("2027-12-12", 31.0)]
    assert resolve.evaluate(rule, series, "2028-01-02") is None
    assert resolve.evaluate(rule, series + [("2028-01-09", 29.0)], "2028-01-12")["outcome"] == 1


def test_capex_total_sums_only_common_quarters(tmp_path):
    folder = tmp_path / "history" / "revolution"
    for i, name in enumerate(resolve.CAPEX_PARTS):
        rows = [("2026-04-01", 1.0), ("2026-07-01", 2.0)] + ([("2026-10-01", 3.0)] if i else [])
        write_csv(folder, name, rows)
    assert resolve.read_series(folder, "CAPEX_TOTAL") == [("2026-04-01", 4.0), ("2026-07-01", 8.0)]


def test_run_appends_once_and_skips_manual(tmp_path):
    write_csv(tmp_path / "history" / "revolution", "NFCI", [("2027-02-19", -0.4), ("2027-02-26", -0.3)])
    qdir = tmp_path / "data" / "ledger" / "questions"
    qdir.mkdir(parents=True)
    base = {"p": 3, "words": resolve.words(3), "baselines": {"coin": 50}}
    questions = [{**base, "id": "a", "resolution": {"kind": "value_at", "series": "NFCI", "date": "2027-02-26", "op": ">", "threshold": 0}},
                 {**base, "id": "b", "resolution": {"kind": "manual"}}]
    (qdir / "2026-12-05.json").write_text(json.dumps({"questions": questions}), encoding="utf-8")
    first = resolve.run(tmp_path, "2027-03-01")
    assert [r["id"] for r in first] == ["a"] and first[0]["outcome"] == 0 and first[0]["brier"] == 0.0009
    assert resolve.run(tmp_path, "2027-03-02") == []


def test_registered_questions_are_valid_and_frozen():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    questions = resolve.load_questions(root)
    ids = [q["id"] for q in questions]
    assert len(ids) == len(set(ids))
    for question in questions:
        resolve.validate(question)
    first = {q["id"]: q["p"] for q in questions if q["created"] == "2026-12-05"}
    assert len(first) == 10 and first["judg-2026-12-05-01-capex-yoy-q3-2027"] == 92

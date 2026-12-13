import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import method
from ledger import charter, resolve

ROOT = Path(__file__).resolve().parent.parent


def _ledger(tmp_path, questions, resolutions=()):
    (tmp_path / "data" / "ledger" / "questions").mkdir(parents=True)
    (tmp_path / "data" / "ledger" / "questions" / "2026-12-05.json").write_text(
        json.dumps({"date": "2026-12-05", "questions": questions}), encoding="utf-8")
    if resolutions:
        (tmp_path / "data" / "ledger" / "resolutions").mkdir(parents=True)
        (tmp_path / "data" / "ledger" / "resolutions" / "2027-03-01.json").write_text(
            json.dumps({"date": "2027-03-01", "resolutions": list(resolutions)}), encoding="utf-8")
    return tmp_path


def _q(n, p, due="2027-02-26"):
    return {"id": f"judg-2026-12-05-{n:02d}-x", "type": "event", "axis": "market", "created": "2026-12-05",
            "statement": {"zh": f"题{n}", "en": f"Q{n}"}, "p": p, "words": resolve.words(p), "baselines": {"coin": 50},
            "resolution": {"kind": "value_at", "series": "NFCI", "date": due, "op": ">", "threshold": 0},
            "issued_by": "judgment", "backtested": False}


def _r(n, p, outcome):
    return {"id": f"judg-2026-12-05-{n:02d}-x", "status": "resolved", "resolved_on": "2027-03-01", "outcome": outcome,
            "brier": round((p / 100 - outcome) ** 2, 4), "baseline_brier": 0.25}


# ---------- 宪章：页面显示的参数 = 代码使用的参数 ----------

def test_charter_has_ten_principles_in_order():
    keys = [p["key"] for p in charter.principles()]
    assert keys == [f"C{i}" for i in range(1, 11)]
    assert all(p["name"]["zh"] and p["name"]["en"] and p["rule"]["zh"] and p["rule"]["en"] for p in charter.principles())


def test_charter_numbers_come_from_the_resolver():
    c1 = charter.principles()[0]["rule"]["zh"]
    assert f"{resolve.P_MIN}%–{resolve.P_MAX}%" in c1
    assert str(charter.MIN_SAMPLE) in charter.principles()[4]["rule"]["zh"]


def test_word_bands_match_words_function():
    bands = charter.word_bands()
    assert [b["zh"] for b in bands] == [w[1] for w in resolve.WORDS]
    assert bands[0]["range"] == "≤ 10%" and bands[-1]["range"] == "≥ 90%"
    for p in (3, 10, 25, 40, 50, 60, 75, 90, 97):          # 每个概率的用语都落在它所在的那一档
        word = resolve.words(p)["zh"]
        band = next(b for b in bands if b["zh"] == word)
        nums = [int(x) for x in re.findall(r"\d+", band["range"])]
        assert (p <= nums[0]) if band["range"].startswith("≤") else (p >= nums[0]) if band["range"].startswith("≥") else nums[0] <= p < nums[1]


def test_rules_page_shows_the_charter():
    rules = method.build_rules(method.load_config(method.FEEDS_FILE))
    forecast = next(s for s in rules["sections"] if s["key"] == "forecast")
    principles = forecast["groups"][0]["rows"]
    assert [r["value"]["zh"] for r in principles] == [f"C{i}" for i in range(1, 11)]
    words = forecast["groups"][1]["rows"][0]["chips"]
    assert [w["desc"]["zh"] for w in words] == [w[1] for w in resolve.WORDS]
    scoring = {r["label"]["zh"]: r for r in forecast["groups"][2]["rows"]}
    assert scoring["概率范围"]["value"]["zh"] == f"{resolve.P_MIN}%–{resolve.P_MAX}%"


# ---------- 台账战绩 ----------

def test_report_with_nothing_resolved_points_to_the_next_due(tmp_path):
    root = _ledger(tmp_path, [_q(1, 92, "2027-07-01"), _q(6, 3, "2027-02-26")])
    out = charter.report(root, "2026-12-11")
    s = out["summary"]
    assert (s["registered"], s["open"], s["resolved"]) == (2, 2, 0)
    assert s["brier"] is None and s["skill"] is None and not s["enough"]
    assert s["next"] == {"id": "judg-2026-12-05-06-x", "n": 6, "due": "2027-02-26"}
    assert [q["n"] for q in out["questions"]] == [6, 1]          # 按截止日排


def test_report_scores_and_keeps_wrong_calls(tmp_path):
    qs = [_q(1, 90), _q(2, 80), _q(3, 30)]
    root = _ledger(tmp_path, qs, [_r(1, 90, 1), _r(2, 80, 0), _r(3, 30, 0)])
    out = charter.report(root, "2027-03-02")
    s = out["summary"]
    assert s["resolved"] == 3 and s["open"] == 0
    assert s["brier"] == pytest.approx((0.01 + 0.64 + 0.09) / 3, abs=1e-4)
    assert s["skill"] == pytest.approx(1 - s["brier"] / 0.25, abs=1e-3)
    assert s["hits"] == 2                                         # 第 2 题说 80% 却没发生：错，但照样列出
    assert {q["n"] for q in out["questions"]} == {1, 2, 3}
    cal = {c["bin"]: c for c in out["calibration"]}
    assert cal["80–100%"]["n"] == 2 and cal["80–100%"]["happened"] == 50.0


def test_report_on_the_real_ledger():
    out = charter.report(ROOT, "2026-12-11")
    assert out["summary"]["registered"] >= 10
    manual = [q for q in out["questions"] if q["manual"]]
    assert manual and all(q["due"] is None for q in manual)
    assert all(q["rationale"] and q["invalidation"] for q in out["questions"])     # C7：每题都写明失效条件


def test_write_report_skips_unchanged_content(tmp_path):
    root = _ledger(tmp_path, [_q(1, 60)])
    path = tmp_path / "out.json"
    charter.write_report(root, "2026-12-11", path)
    first = path.read_text(encoding="utf-8")
    charter.write_report(root, "2026-12-12", path)                # 只有日期变：不重写，避免每天一次空提交
    assert path.read_text(encoding="utf-8") == first


# ---------- 未来时间表、指数、过去成绩、结论 ----------

def test_future_groups_open_questions_by_deadline_year(tmp_path):
    manual = {**_q(10, 20), "resolution": {"kind": "manual"}, "statement": {"zh": "2027-12-31 前，某法律颁布", "en": "x"}}
    later = {**_q(20, 45), "resolution": {"kind": "manual", "deadline": "2030-12-31"}}
    root = _ledger(tmp_path, [_q(1, 92, "2027-07-01"), _q(6, 3, "2027-02-26"), manual, later])
    out = charter.report(root, "2026-12-13")
    years = {y["year"]: [q["n"] for q in y["items"]] for y in out["future"]}
    assert years == {"2027": [6, 1, 10], "2030": [20]}             # 人工题用 deadline 或题面里的“YYYY-MM-DD 前”
    assert all(q["due"] is None for q in out["questions"] if q["manual"])


def _radar(tmp_path, name, data):
    folder = tmp_path / "data" / "radar"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _asset(key, p_month, close=100.0):
    h = {"p_up": p_month, "target_date": "2027-01-11", "source": "baseline", "q": [-5.0, 2.0, 7.0], "price_q": [95.0, 102.0, 107.0]}
    return {"key": key, "name": {"zh": key, "en": key}, "close": close, "as_of": "2026-12-11", "change_1w": -1.0,
            "horizons": {"month": h, "quarter": {**h, "p_up": 99.4}}}


def test_markets_and_conclusion_use_the_same_numbers(tmp_path):
    root = _ledger(tmp_path, [_q(1, 92, "2027-07-01")])
    _radar(tmp_path, "outlook.json", {"as_of": "2026-12-13", "groups": [{"key": "us", "name": {"zh": "美股", "en": "US"}, "assets": ["spx", "ixic", "gone"]}],
                                      "assets": [_asset("spx", 68), _asset("ixic", 45)]})
    _radar(tmp_path, "forecasts.json", {"record": {"resolved": 249, "correct": 84, "rate": 34, "by_horizon": []},
                                        "questions": {"record": {"resolved": 128, "open": 33, "brier": 0.245, "baseline_brier": 0.241},
                                                      "calibration": [{"label": "60–80", "n": 25, "predicted": 64, "observed": 48}, {"label": "80–100", "n": 0}]}})
    out = charter.report(root, "2026-12-13")
    group = out["markets"]["groups"][0]
    assert [a["key"] for a in group["assets"]] == ["spx", "ixic"]   # 没数据的资产跳过
    spx = group["assets"][0]
    assert spx["month"]["p"] == 68 and spx["month"]["words"] == resolve.words(68) and spx["month"]["mid_pct"] == 2.0
    assert spx["quarter"]["p"] == resolve.P_MAX                      # C1：截断到 97%
    m = out["past"]["market"]
    assert m["skill_coin"] == pytest.approx(0.02) and m["skill_base"] < 0 and len(m["calibration"]) == 1
    assert out["past"]["legacy"]["rate"] == 34
    text = {c["key"]: c["zh"] for c in out["conclusion"]}
    assert "68%" in text["market"] and "45%" in text["market"]
    assert "0.245" in text["record"] and "差" in text["record"]      # 不如简单规则时如实说


def test_report_without_other_forecasts(tmp_path):
    out = charter.report(_ledger(tmp_path, [_q(1, 60)]), "2026-12-13")
    assert out["markets"] is None and out["past"] == {} and [c["key"] for c in out["conclusion"]] == ["firm"]


def test_second_batch_is_registered_with_scenarios():
    questions = [q for q in resolve.load_questions(ROOT) if q["created"] == "2026-12-13"]
    assert [charter._number(q["id"]) for q in questions] == list(range(11, 21))
    keys = {x["key"] for x in json.loads((ROOT / "data/ledger/scenarios/2026-12-05.json").read_text(encoding="utf-8"))["items"]}
    assert all(q["scenario"] and set(q["scenario"]) <= keys for q in questions)
    for q in questions:
        rule = q["resolution"]
        if rule["kind"] != "manual":                                  # 每道自动结算题的序列都读得到
            assert resolve.read_series(ROOT / "history" / "revolution", rule["series"]), q["id"]


def test_virtual_and_fallback_series(tmp_path):
    rev, macro = tmp_path / "history" / "revolution", tmp_path / "history" / "usmacro"
    rev.mkdir(parents=True), macro.mkdir(parents=True)
    (rev / "PRODUCTIVITY.csv").write_text("date,value\n2020-01-01,100\n2025-01-01,110\n2025-04-01,111\n", encoding="utf-8")
    (macro / "SAHM.csv").write_text("date,value\n2026-11-01,-0.03\n", encoding="utf-8")
    five = resolve.read_series(rev, "PRODUCTIVITY_5Y")
    assert len(five) == 1 and five[0][0] == "2025-01-01" and five[0][1] == pytest.approx((1.1 ** 0.2 - 1) * 100)
    assert resolve.read_series(rev, "SAHM") == [("2026-11-01", -0.03)]


# ---------- 页面（需要 hugo） ----------

HUGO = shutil.which("hugo")
needs_hugo = pytest.mark.skipif(HUGO is None or not (ROOT / "themes" / "PaperMod" / "layouts").exists(), reason="需要 hugo 与 PaperMod 主题")


@needs_hugo
def test_track_record_page_and_nav(tmp_path):
    data = ROOT / "data" / "radar" / "track_record.json"
    created = not data.exists()
    if created:
        charter.write_report(ROOT, "2026-12-11", data)
    try:
        out = tmp_path / "public"
        subprocess.run([HUGO, "--quiet", "--destination", str(out), "--baseURL", "https://example.com/news_auto/"],
                       cwd=ROOT, check=True, capture_output=True)
    finally:
        if created:
            data.unlink()
    for lang_dir, title, word in (("", "预测与验证", "极可能"), ("en/", "Forecasts & Results", "very likely")):
        page = (out / lang_dir / "track-record" / "index.html").read_text(encoding="utf-8")
        assert title in page and word in page
        for section in ("conclusion", "future", "markets", "score", "questions"):    # 结论、时间表、指数、成绩、全部题目
            assert f'id="{section}"' in page or f"id={section} " in page or f"id={section}>" in page, section
        assert page.count("<tr id=") >= 10                                         # 每题一行
        assert f"/news_auto/{lang_dir}rules/#forecast" in page                    # 链到规则页的预测原则
        home = (out / lang_dir / "index.html").read_text(encoding="utf-8")
        nav = re.search(r'<ul id="?menu"?[^>]*>(.*?)</ul>', home, re.S).group(1)
        assert f"/news_auto/{lang_dir}track-record/" in nav and f"/news_auto/{lang_dir}revolution/" in nav
        rules = (out / lang_dir / "rules" / "index.html").read_text(encoding="utf-8")
        assert 'id="forecast"' in rules or "id=forecast" in rules

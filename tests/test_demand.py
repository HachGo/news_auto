import csv
import json
import re
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from demand import build, catalog, sources

ROOT = Path(__file__).resolve().parent.parent
REAL_FRED = build._fred          # conftest 会把它换成离线版本；收集测试时先留一份


# ---------- 口径 ----------

def test_catalog_is_consistent():
    keys = [n["key"] for n in catalog.NEEDS]
    assert len(keys) == len(set(keys)) == 12 and catalog.NOISE["key"] not in keys
    assert set(catalog.WIKI) == set(keys)                                   # 每类需求都有维基篮子
    assert {need for _, need, _ in catalog.RETAIL} <= set(keys)
    assert {s["layer"] for s in catalog.SOURCES.values()} <= set(catalog.LAYERS)
    assert all(s["name"]["zh"] and s["short"]["en"] for s in catalog.SOURCES.values())
    assert {s["region"] for s in catalog.SOURCES.values()} == set(catalog.REGION_KEYS)        # 每个地区都有来源
    assert all(callable(sources._fetcher(k)) for k in catalog.SOURCES)   # FETCHERS 在测试里被清空，直接查工厂


def test_each_region_uses_its_own_platforms():
    by_region = lambda r: {k for k, v in catalog.SOURCES.items() if v["region"] == r}
    cn = by_region("cn")
    assert {"baidu", "weibo", "douyin", "bili", "toutiao", "zhihu", "tieba", "douban", "app_cn"} <= cn   # 中国用国内平台
    assert {catalog.SOURCES[k]["layer"] for k in cn} == {"search", "say", "use"}
    assert not any("geo" in catalog.SOURCES[k] for k in cn)                                    # 不用 Google 看中国
    for region in catalog.REGION_KEYS:
        assert len(by_region(region)) >= 2 and any(catalog.SOURCES[k]["layer"] == "use" for k in by_region(region)), region
    assert "hatena" in by_region("jp") and "nate" in by_region("kr")
    assert {catalog.SOURCES[k]["geo"] for k in by_region("eu") if "geo" in catalog.SOURCES[k]} == {"GB", "DE", "FR"}


def test_keywords_use_word_boundaries_for_ascii():
    assert build.keyword_needs("千问 - 阿里AI助手")[0] == "ai"
    assert "ai" not in build.keyword_needs("Gmail: email by Google")       # “ai” 不能在 Gmail 里命中
    assert build.keyword_needs("Fed cuts interest rate, mortgage costs fall")[:2] in (["money", "housing"], ["housing", "money"])
    assert build.keyword_needs("广东室友第一次见到大雪") == []


# ---------- 快照 ----------

def test_snapshot_keeps_good_sources_and_retries_failed(tmp_path):
    calls = []

    def ok():
        calls.append("ok")
        return [{"title": "豆包", "rank": 1}]

    def bad():
        raise RuntimeError("down")
    snap = build.snapshot(tmp_path, "2026-12-20", {"app_cn": ok, "baidu": bad})
    assert snap["failed"] == ["baidu"] and snap["sources"]["app_cn"]["items"][0]["title"] == "豆包"
    snap = build.snapshot(tmp_path, "2026-12-20", {"app_cn": ok, "baidu": lambda: [{"title": "取暖", "rank": 1}]})
    assert calls == ["ok"] and snap["failed"] == [] and set(snap["sources"]) == {"app_cn", "baidu"}


def test_baidu_and_trends_parsers(monkeypatch):
    class R:
        def __init__(self, body=None, content=b""):
            self.body, self.content = body, content
        def json(self):
            return self.body
    baidu = {"data": {"cards": [{"content": [{"content": [{"isTop": True, "word": "置顶"}, {"word": "冬季取暖"}, {"word": "流感"}]}]}]}}
    monkeypatch.setattr(sources, "_get", lambda url, **kw: R(baidu))
    assert [x["title"] for x in sources.baidu()] == ["冬季取暖", "流感"]
    rss = b'''<rss xmlns:ht="https://trends.google.com/trending/rss"><channel>
      <item><title>a</title><ht:approx_traffic>500+</ht:approx_traffic></item>
      <item><title>b</title><ht:approx_traffic>10K+</ht:approx_traffic><ht:news_item><ht:news_item_title>B news</ht:news_item_title></ht:news_item></item>
    </channel></rss>'''
    monkeypatch.setattr(sources, "_get", lambda url, **kw: R(content=rss))
    rows = sources.gtrends()
    assert [(x["title"], x["rank"], x["traffic"]) for x in rows] == [("b", 1, 10000), ("a", 2, 500)] and rows[0]["text"] == "B news"
    assert "geo=JP" in sources.gtrends("gt_jp")[0]["url"]


def test_chinese_and_local_platform_parsers(monkeypatch):
    class R:
        def __init__(self, body=None, content=b"", text=""):
            self.body, self.content, self.text = body, content, text
        def json(self):
            return self.body
    seen = {}
    def fake(body=None, content=b"", text=""):
        def get(url, headers=None, **kw):
            seen["headers"] = headers or {}
            return R(body, content, text)
        return get
    monkeypatch.setattr(sources, "_get", fake({"data": {"realtime": [{"word": "甲流后掉头发", "num": 9}, {"word": "某品牌广告", "is_ad": 1}, {"word": "冬至饺子"}]}}))
    assert [x["title"] for x in sources.weibo()] == ["甲流后掉头发", "冬至饺子"] and seen["headers"]["Referer"] == "https://weibo.com/"
    monkeypatch.setattr(sources, "_get", fake({"data": [{"target": {"id": 7, "title": "年轻人为什么不想买房？", "excerpt": "e"}, "detail_text": "100 万热度"}]}))
    assert sources.zhihu()[0] == {"title": "年轻人为什么不想买房？", "rank": 1, "url": "https://www.zhihu.com/question/7", "traffic": "100 万热度", "text": "e"}
    page = """<div class="channel-item"><div class="likes">5<br>喜欢</div><h3><a href="https://www.douban.com/group/topic/1/?x=1">少的</a></h3><p>正文</p>
      <span class="from">来自<a href="g">省钱小组</a></span></div>
      <div class="channel-item"><div class="likes">300<br>喜欢</div><h3><a href="https://www.douban.com/group/topic/2/">攒钱出国</a></h3><p>考研太累</p></div>"""
    monkeypatch.setattr(sources, "_get", fake(text=page))
    rows = sources.douban()
    assert [x["title"] for x in rows] == ["攒钱出国", "少的"] and rows[1]["url"] == "https://www.douban.com/group/topic/1/" and rows[1]["text"].startswith("省钱小组：")
    monkeypatch.setattr(sources, "_get", fake(content='[["1", "전기요금 인상", "s", "0", "전기요금 인상"]]'.encode("cp949")))
    assert sources.nate()[0]["title"] == "전기요금 인상"
    rss = b"""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:hatena="http://www.hatena.ne.jp/info/xmlns#">
      <item><title>a</title><link>u1</link><hatena:bookmarkcount>3</hatena:bookmarkcount></item>
      <item><title>b</title><link>u2</link><hatena:bookmarkcount>90</hatena:bookmarkcount></item></rdf:RDF>"""
    monkeypatch.setattr(sources, "_get", fake(content=rss))
    assert [(x["title"], x["traffic"]) for x in sources.hatena()] == [("b", 90), ("a", 3)]


# ---------- 标注 ----------

class FakeClient:
    """按 _llm_call 的调用方式返回固定 JSON。"""
    def __init__(self, content):
        self.content, self.prompts = content, []
        self.chat = self
        self.completions = self

    def create(self, **kw):
        self.prompts.append(kw["messages"][-1]["content"])
        msg = type("M", (), {"content": self.content})
        return type("R", (), {"choices": [type("C", (), {"message": msg, "finish_reason": "stop"})]})


def test_labels_from_model_are_cached_and_keywords_are_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda s: None)
    items = [("app_cn", {"title": "红果短剧", "rank": 1}), ("baidu", {"title": "某明星官宣", "rank": 2})]
    client = FakeClient(json.dumps({"labels": [{"index": 0, "need": "fun", "phrase_zh": "碎片化追短剧", "phrase_en": "binge short dramas"},
                                               {"index": 1, "need": "event"}, {"index": 5, "need": "fun"}]}))
    labels = build.label_items(tmp_path, items, client)
    assert labels["红果短剧"] == {"need": "fun", "by": "llm", "phrase": {"zh": "碎片化追短剧", "en": "binge short dramas"}}
    assert labels["某明星官宣"]["need"] == "event" and labels["某明星官宣"]["phrase"] is None
    build.label_items(tmp_path, items, client)
    assert len(client.prompts) == 1                                          # 标过的不再调用模型
    no_model = build.label_items(tmp_path, [("app_us", {"title": "ChatGPT", "rank": 1})], None)
    assert no_model["chatgpt"] == {"need": "ai", "phrase": None, "by": "keywords"}


# ---------- 统计 ----------

def _snap(tmp_path, day, rows_by_source):
    folder = tmp_path / "data" / "demand" / "snapshots"
    folder.mkdir(parents=True, exist_ok=True)
    srcs = {k: {"items": [{"title": t, "rank": i + 1} for i, t in enumerate(v)]} for k, v in rows_by_source.items()}
    (folder / f"{day}.json").write_text(json.dumps({"date": day, "sources": srcs}, ensure_ascii=False), encoding="utf-8")


def test_shift_needs_two_layers(tmp_path):
    today = date(2026, 12, 20)
    labels = {"短剧": {"need": "fun", "phrase": {"zh": "追短剧", "en": "short dramas"}}, "新闻": {"need": "event", "phrase": None},
              "ai 助手": {"need": "ai", "phrase": {"zh": "AI 帮忙", "en": "AI help"}}}
    for offset in range(35):
        day = (today - timedelta(days=offset)).isoformat()
        hot = offset < 7                                                     # 最近 7 天短剧冲上来
        _snap(tmp_path, day, {"app_cn": ["短剧", "新闻"] if hot else ["新闻", "短剧"],
                              "baidu": ["短剧", "新闻"] if hot else ["新闻", "AI 助手"]})
    snaps = build.load_snapshots(tmp_path, today.isoformat(), 35)
    out = build.analyse(tmp_path, today.isoformat(), snaps, labels, [], {"rows": []})
    cn = out["regions"][0]
    assert cn["key"] == "cn" and cn["has_data"] and not any(r["has_data"] for r in out["regions"][1:])
    fun = next(n for n in cn["needs"] if n["key"] == "fun")
    assert fun["by_source"]["app_cn"]["recent"] == pytest.approx(66.7, abs=0.1)
    assert fun["by_source"]["app_cn"]["base"] == pytest.approx(33.3, abs=0.1) and fun["by_source"]["app_cn"]["rel"] == 100
    assert fun["layers"]["up"] == ["search", "use"] and fun["shift"] == "up"
    ai = next(n for n in cn["needs"] if n["key"] == "ai")
    assert ai["layers"]["down"] == ["search"] and ai["shift"] is None       # 只有一层在降：不算转变
    assert cn["main_needs"][0]["name"]["zh"] == "追短剧" and cn["findings_by"] == "rules" and out["global_by"] == "rules"
    assert out["matrix"][0]["key"] == "fun" and out["matrix"][0]["cells"]["cn"]["shift"] == "up"


def test_no_change_without_enough_baseline(tmp_path):
    _snap(tmp_path, "2026-12-20", {"app_cn": ["短剧"]})
    snaps = build.load_snapshots(tmp_path, "2026-12-20", 35)
    out = build.analyse(tmp_path, "2026-12-20", snaps, {"短剧": {"need": "fun", "phrase": None}}, [], {"rows": []})
    fun = next(n for n in out["regions"][0]["needs"] if n["key"] == "fun")
    assert fun["by_source"]["app_cn"] == {"recent": 100.0, "base": None, "rel": None} and fun["momentum"] is None
    assert any(f["title_zh"] == "数据积累中" for f in out["regions"][0]["findings"])
    assert any(f["kind"] == "shift" and f["title_zh"] == "变化还在积累" for f in out["global_findings"])


def test_heat_balances_layers_and_matrix_compares_regions(tmp_path):
    labels = {"新闻": {"need": "event", "phrase": None}, "省钱": {"need": "cost", "phrase": {"zh": "省钱", "en": "save"}},
              "ai": {"need": "ai", "phrase": {"zh": "AI 帮忙", "en": "AI help"}}}
    # 中国：五个“搜”来源全是时事，一个“装”来源全是省钱 → 层平衡后省钱热度 50%，而不是 1/6
    _snap(tmp_path, "2026-12-20", {**{k: ["新闻"] for k in ("baidu", "douyin", "bili", "toutiao", "baidu_life")}, "app_cn": ["省钱"],
                                   "gtrends": ["新闻"], "app_us": ["AI"]})
    out = build.analyse(tmp_path, "2026-12-20", build.load_snapshots(tmp_path, "2026-12-20", 35), labels, [], {"rows": []})
    cn, us = out["regions"][0], out["regions"][1]
    assert next(n for n in cn["needs"] if n["key"] == "cost")["heat"] == 50.0
    assert next(n for n in us["needs"] if n["key"] == "ai")["heat"] == 50.0
    rows = {r["key"]: r for r in out["matrix"]}
    assert rows["cost"]["top"] == "cn" and rows["cost"]["avg"] == 25.0 and rows["ai"]["top"] == "us"
    distinct = {f["regions"][0]: f["needs"][0] for f in out["global_findings"] if f["kind"] == "distinct"}
    assert distinct == {"cn": "cost", "us": "ai"}


def test_global_synthesis_keeps_only_known_regions_and_needs():
    got = build._parse_global(json.dumps({"findings": [
        {"kind": "distinct", "title_zh": "中国更看重省钱", "body_zh": "b", "needs": ["cost", "nope"], "regions": ["cn", "mars"]},
        {"kind": "weird", "title_zh": "t", "body_zh": "b"}, {"title_zh": "缺正文"}]}))
    assert got[0]["needs"] == ["cost"] and got[0]["regions"] == ["cn"] and got[1]["kind"] == "common" and len(got) == 2


def test_main_needs_keep_only_real_phrases():
    phrases = [{"phrase": {"zh": "AI 帮忙办公", "en": "a"}, "need": "ai", "weight": 2.0, "sources": ["app_cn"], "examples": [{"title": "豆包", "url": None, "source": "app_cn"}]},
               {"phrase": {"zh": "AI 工具辅助", "en": "b"}, "need": "ai", "weight": 1.0, "sources": ["app_us"], "examples": [{"title": "ChatGPT", "url": None, "source": "app_us"}]}]
    got = build.main_needs([{"name_zh": "用 AI 帮自己干活", "need": "ai", "members": ["AI 帮忙办公", "AI 工具辅助", "编造的短语"]},
                            {"name_zh": "全是编的", "members": ["不存在"]}], phrases)
    assert len(got) == 1 and got[0]["weight"] == 3.0 and got[0]["sources"] == ["app_cn", "app_us"]
    assert [m["zh"] for m in got[0]["members"]] == ["AI 帮忙办公", "AI 工具辅助"]


def _csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "value"])
        w.writerows(rows)


def test_wiki_is_measured_against_all_of_wikipedia(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog, "WIKI", {"ai": ["Artificial_intelligence"]})
    start, folder = date(2025, 1, 1), tmp_path / "history" / "demand"
    days = [start + timedelta(days=i) for i in range(720)]
    split = days[-1] - timedelta(days=200)
    _csv(folder / "wiki_Artificial_intelligence.csv", [(d.isoformat(), 100 if d < split else 120) for d in days])
    _csv(folder / f"wiki_{sources.WIKI_TOTAL}.csv", [(d.isoformat(), 1000 if d < split else 800) for d in days])
    row = build.wiki_stats(tmp_path)[0]
    assert row["yoy"] == pytest.approx(20) and row["rel_yoy"] == pytest.approx(50)   # 全站跌 20%，它涨 20% → 相对 +50%
    assert build.wiki_total(tmp_path) == pytest.approx(-20)


def test_retail_yoy_and_share(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog, "RETAIL", [("RSNSR", "cost", {"zh": "网购", "en": "Online"})])
    folder = tmp_path / "history" / "demand"
    months = [f"{2020 + i // 12}-{i % 12 + 1:02d}-01" for i in range(60)]
    _csv(folder / "RSNSR.csv", [(m, 100 + i) for i, m in enumerate(months)])
    _csv(folder / "RSAFS.csv", [(m, 1000) for m in months])
    out = build.retail_stats(tmp_path)
    row = out["rows"][0]
    assert out["as_of"] == "2024-12" and row["yoy"] == pytest.approx((159 / 147 - 1) * 100, abs=0.1)
    assert row["share"] == pytest.approx(15.9) and row["share_3y"] == pytest.approx(3.6)


def test_refresh_cache_only_once_a_day_and_keeps_cache_on_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog, "WIKI", {"ai": ["A"]})
    monkeypatch.setattr(catalog, "RETAIL", [])
    calls = []
    def wiki(article, end, start=None):
        calls.append((article, start))
        return [{"date": "2026-12-19", "value": 5}]
    fred = lambda sid: [{"date": "2026-11-01", "value": 1.0}]
    assert build.refresh_cache(tmp_path, "2026-12-20", wiki, fred) == []
    assert build.refresh_cache(tmp_path, "2026-12-20", wiki, fred) == [] and len(calls) == 2   # 全站 + A，同一天不重抓
    def broken(*a, **k):
        raise RuntimeError("429")
    assert sorted(build.refresh_cache(tmp_path, "2026-12-21", broken, fred)) == ["wiki_A", f"wiki_{sources.WIKI_TOTAL}"]
    assert (tmp_path / "history" / "demand" / "wiki_A.csv").read_text().strip().endswith("5")   # 缓存还在


def test_retail_is_fetched_weekly_and_retries_throttling(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog, "WIKI", {})
    monkeypatch.setattr(catalog, "RETAIL", [])
    monkeypatch.setattr("time.sleep", lambda s: None)
    calls = []
    fred = lambda sid: calls.append(sid) or [{"date": "2026-11-01", "value": 1.0}]
    wiki = lambda *a, **k: [{"date": "2026-12-19", "value": 5}]
    build.refresh_cache(tmp_path, "2026-12-20", wiki, fred)
    build.refresh_cache(tmp_path, "2026-12-25", wiki, fred)          # 不到 7 天：不重抓零售
    build.refresh_cache(tmp_path, "2026-12-27", wiki, fred)
    assert calls == ["RSAFS", "RSAFS"]
    import requests
    from revolution import sources as rs
    attempts = []
    def throttled(sid):
        attempts.append(sid)
        if len(attempts) < 3:
            err = requests.HTTPError("403")
            err.response = type("R", (), {"status_code": 403})()
            raise err
        return [{"date": "2026-11-01", "value": 2.0}]
    monkeypatch.setattr(rs, "fetch_fred", throttled)
    assert REAL_FRED("RSNSR") == [{"date": "2026-11-01", "value": 2.0}] and len(attempts) == 3


def test_run_end_to_end_offline(tmp_path):
    payload = build.run(tmp_path, "2026-12-20", fetchers={"app_cn": lambda: [{"title": "千问 - 阿里AI助手", "rank": 1}]})
    assert payload["sources"][0]["key"] == "baidu" and next(s for s in payload["sources"] if s["key"] == "app_cn")["today"] == 1
    cn = payload["regions"][0]
    assert next(n for n in cn["needs"] if n["key"] == "ai")["heat"] == 100.0 and cn["today_top"]["app_cn"][0]["need"] == "ai"
    assert payload["region_names"]["cn"]["zh"] == "中国" and payload["matrix"][0]["top"] == "cn"
    assert (tmp_path / "data" / "radar" / "demand.json").exists()


def test_workflow_commits_demand_data():
    text = (ROOT / ".github" / "workflows" / "daily.yml").read_text(encoding="utf-8")
    assert re.search(r"git add .*data/demand", text)


# ---------- 页面（需要 hugo） ----------

HUGO = shutil.which("hugo")


@pytest.mark.skipif(HUGO is None or not (ROOT / "themes" / "PaperMod" / "layouts").exists(), reason="需要 hugo 与 PaperMod 主题")
def test_demand_page_and_nav(tmp_path):
    data = ROOT / "data" / "radar" / "demand.json"
    assert data.exists(), "data/radar/demand.json 应随仓库提交"
    out = tmp_path / "public"
    subprocess.run([HUGO, "--quiet", "--destination", str(out), "--baseURL", "https://example.com/news_auto/"], cwd=ROOT, check=True, capture_output=True)
    for lang_dir, title in (("", "需求追踪"), ("en/", "Demand Tracker")):
        page = (out / lang_dir / "demand" / "index.html").read_text(encoding="utf-8")
        assert title in page
        for section in ("overview", "matrix", "region-cn", "region-jp", "method"):
            assert re.search(rf'id="?{section}"?[ >]', page), section
        home = (out / lang_dir / "index.html").read_text(encoding="utf-8")
        nav = re.search(r'<ul id="?menu"?[^>]*>(.*?)</ul>', home, re.S).group(1)
        assert f"/news_auto/{lang_dir}demand/" in nav


def test_fred_uses_official_api_when_key_is_set(monkeypatch):
    from revolution import sources as rs
    seen = {}
    class R:
        def raise_for_status(self):
            pass
        def json(self):
            return {"observations": [{"date": "2026-11-01", "value": "12.5"}, {"date": "2026-12-01", "value": "."}]}
        text = "observation_date,X\n2026-11-01,1\n"
    def get(url, **kw):
        seen["url"], seen["headers"] = url, kw.get("headers")
        return R()
    monkeypatch.setattr(rs.requests, "get", get)
    monkeypatch.setenv("FRED_API_KEY", "k")
    assert rs.fetch_fred("RSNSR") == [{"date": "2026-11-01", "value": 12.5}] and "api.stlouisfed.org" in seen["url"]
    monkeypatch.delenv("FRED_API_KEY")
    assert rs.fetch_fred("RSNSR") == [{"date": "2026-11-01", "value": 1.0}]
    assert "fredgraph.csv" in seen["url"] and "news_auto" in seen["headers"]["User-Agent"]

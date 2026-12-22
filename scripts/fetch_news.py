#!/usr/bin/env python3
"""每日资讯抓取主入口。

编排四版面生成（ai/world/market/deep，中英文各一份）+ 创意抓取与评分 + 趋势快照 +
资产走势预测 + 今日简报数据（首页）+ 雷达页面数据 + 实验室跟踪器 + 网站规则，更新 seen.json。任一版面异常被捕获，不阻塞其他版面。
"""

import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from common import load_config, load_seen, save_seen, build_llm_client, link_hash
from generators import ai, world, market, deep
import ideas
import lab
from brief import build_brief, load_brief, write_brief
from method import write_rules
from radar import write_radar
from trends import market_forecast, pipeline as trend_pipeline
from outlook import build as outlook_build
from revolution import build as revolution_build
from usmacro import build as usmacro_build
from demand import build as demand_build
from ledger import charter as ledger_charter, resolve as ledger_resolve

ROOT = Path(__file__).resolve().parent.parent
FEEDS_FILE = Path(__file__).resolve().parent / "feeds.yaml"
SEEN_FILE = ROOT / "data" / "seen.json"
CONTENT_DIR = ROOT / "content"
CST = timezone(timedelta(hours=8))

SECTION_NAMES = {
    "ai": "AI与科技",
    "world": "国际资讯",
    "market": "金融市场与股市",
    "deep": "深度阅读与学习",
}


def main(force_refresh=None):
    if force_refresh is None:
        force_refresh = os.getenv("NEWS_FORCE_REFRESH", "").strip().lower() in {
            "1", "true", "yes", "on",
        }
    config = load_config(FEEDS_FILE)
    seen = load_seen(SEEN_FILE)
    client = build_llm_client()

    date_str = datetime.now(CST).strftime("%Y-%m-%d")
    sections = {}
    raw_results = {}
    statuses = {}

    for key, gen in (("ai", ai), ("world", world), ("market", market), ("deep", deep)):
        try:
            result = gen.generate(config, seen, client, date_str,
                                  posts_dir=CONTENT_DIR / key,
                                  force_refresh=force_refresh)
            if result:
                raw_results[key] = result
            sections[key] = _to_section_summary(key, result or {}, date_str)
            statuses[key] = "empty" if result is None else "ready"
        except Exception as exc:
            print(f"[error] {key} 版面生成失败: {exc}", file=sys.stderr)
            sections[key] = None
            statuses[key] = "failed"

    # 趋势层使用结构化结果，不解析 Markdown。失败不连坐日报和首页。
    trend_data_dir = CONTENT_DIR.parent / "data" / "trends"
    try:
        trend_export_dir = CONTENT_DIR.parent / "static" / "data" / "trends"
        trend_exists = (
            (trend_data_dir / "daily" / f"{date_str}.json").exists()
            and (trend_export_dir / "latest.json").exists()
        )
        if trend_exists and not force_refresh:
            print("[info] 复用已生成趋势数据")
        else:
            trend_pipeline.run(
                date_str=date_str,
                sections=raw_results,
                data_dir=trend_data_dir,
                export_dir=trend_export_dir,
            )
            print("[info] 趋势数据已生成")
    except Exception as exc:
        print(f"[warn] 趋势数据生成失败，不影响日报发布: {exc}", file=sys.stderr)

    # 资产走势预测（趋势与预测页）：历史日 K 增量更新 + 基准/模型 + 滚动回测。失败时问题退回旧规则。
    outlook_probabilities = None
    try:
        payload = outlook_build.run(CONTENT_DIR.parent, date_str)
        outlook_probabilities = outlook_build.questions_input(payload)
        print(f"[info] 资产预测 {len(payload['assets'])} 个，缺失 {len(payload['missing'])} 个")
    except Exception as exc:
        print(f"[error] 资产预测生成失败: {exc}", file=sys.stderr)

    # AI 工业革命观测台：D/B/S/C 指数、成分级预测与回测。放在资产预测之后（复用其 VIX 缓存），失败不影响其他内容。
    try:
        page = revolution_build.run(CONTENT_DIR.parent, date_str)
        print(f"[info] 观测台指标 {len(page['sources'])} 个，成分预测 {len(page['forecasts'])} 条")
    except Exception as exc:
        print(f"[error] 观测台数据生成失败: {exc}", file=sys.stderr)

    # 美债与美股风险面板（/revolution/us-macro/）：债市、股市与就业的危机预警读数。放在资产预测之后（复用其标普 500 与 VIX 缓存），失败不影响其他内容。
    try:
        macro = usmacro_build.run(CONTENT_DIR.parent, date_str)
        print(f"[info] 美债美股预警 {macro['checks']['triggered']} / {macro['checks']['total']} 项亮灯，抓取失败 {len(macro['fetch_failed'])} 个")
    except Exception as exc:
        print(f"[error] 美债美股面板生成失败: {exc}", file=sys.stderr)

    # 需求追踪（/demand/）：中国与世界各地区当地平台的热搜、讨论、App 榜单 → 分地区需求分类、主要需求与跨地区对比。失败不影响其他内容。
    try:
        demand = demand_build.run(CONTENT_DIR.parent, date_str, client=client)
        print(f"[info] 需求追踪：{len(demand['regions'])} 个地区，跨地区结论来源 {demand['global_by']}，快照 {demand['history_days']} 天")
    except Exception as exc:
        print(f"[error] 需求追踪生成失败: {exc}", file=sys.stderr)

    # 预测台账（判断类 / 事件类）：用观测台刚刷新的缓存到期结算，只追加，失败不影响其他内容。
    try:
        settled = ledger_resolve.run(CONTENT_DIR.parent, date_str)
        print(f"[info] 预测台账结算 {len(settled)} 题")
    except Exception as exc:
        print(f"[error] 预测台账结算失败: {exc}", file=sys.stderr)

    # 行情概率问题：生成与到期结算只追加记录，失败不影响其他内容。
    try:
        outcome = market_forecast.run(trend_data_dir, date_str, outlook=outlook_probabilities)
        print(f"[info] 行情问题新增 {len(outcome['created'])} 个，结算 {len(outcome['resolved'])} 个")
    except Exception as exc:
        print(f"[error] 行情概率问题生成失败: {exc}", file=sys.stderr)

    # 预测与验证页（/track-record/）：在台账结算与行情题结算之后汇总（读资产预测、观测台、行情题成绩），失败不影响其他内容。
    try:
        record = ledger_charter.write_report(CONTENT_DIR.parent, date_str)
        print(f"[info] 台账战绩：登记 {record['summary']['registered']} 题，已结算 {record['summary']['resolved']} 题")
    except Exception as exc:
        print(f"[error] 台账战绩生成失败: {exc}", file=sys.stderr)

    # 今日简报数据（首页）：在趋势之后，上升信号与预测依赖当日快照
    try:
        brief_path = CONTENT_DIR.parent / "data" / "brief" / f"{date_str}.json"
        previous = load_brief(brief_path)
        brief = build_brief(
            raw_results, date_str, datetime.now(CST).isoformat(timespec="seconds"),
            trend_dir=trend_data_dir, previous=previous, statuses=statuses,
        )
        if write_brief(brief_path, brief, previous):
            print("[info] 今日简报数据已生成")
        else:
            print("[info] 今日简报无变化，保留已有数据")
    except Exception as exc:
        print(f"[error] 今日简报数据生成失败: {exc}", file=sys.stderr)

    # 创意板块：独立抓取与评分，失败只影响创意页。
    try:
        ideas.run(date_str, config, client, CONTENT_DIR.parent / "data" / "ideas",
                  CONTENT_DIR.parent / "data" / "radar" / "ideas.json", force_refresh=force_refresh)
    except Exception as exc:
        print(f"[error] 创意数据生成失败: {exc}", file=sys.stderr)

    # 雷达页面数据，失败不影响日报和首页。
    try:
        write_radar(trend_data_dir, date_str, CONTENT_DIR.parent / "data" / "radar",
                    ideas_dir=CONTENT_DIR.parent / "data" / "ideas", client=client)
    except Exception as exc:
        print(f"[error] 雷达数据生成失败: {exc}", file=sys.stderr)

    # 实验室跟踪器：在雷达数据之后（领域内上升话题读取 trends.json）。
    try:
        lab.write_lab(CONTENT_DIR.parent, date_str, Path(__file__).resolve().parent / "trackers.yaml",
                      CONTENT_DIR.parent / "data" / "radar" / "lab.json")
    except Exception as exc:
        print(f"[error] 实验室数据生成失败: {exc}", file=sys.stderr)

    # 网站规则每次同步，内容未变时不写入。
    try:
        write_rules(config, CONTENT_DIR.parent / "data" / "radar" / "rules.json")
    except Exception as exc:
        print(f"[error] 网站规则数据生成失败: {exc}", file=sys.stderr)

    # 更新 seen
    now_iso = datetime.now(timezone.utc).isoformat()
    for key in sections:
        sec = sections.get(key)
        if not sec:
            continue
        for item in sec.get("_raw_items", []):
            seen.setdefault(link_hash(item["link"]), now_iso)
    save_seen(SEEN_FILE, seen)
    print("[info] seen.json 已更新")


def _to_section_summary(key, result, date_str):
    """生成器返回值里用于 seen 去重的部分（market 含财经要闻+研报，都需去重）。"""
    items = result.get("items") or []
    return {
        "name": SECTION_NAMES[key],
        "_raw_items": result.get("all_rss_items") or items,
    }


if __name__ == "__main__":
    main()

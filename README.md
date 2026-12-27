# news_auto — 世界雷达 / World Radar

每天定时或在 `main` 分支收到新推送时抓取 AI、国际、市场与深度刊物 RSS，用 Gemini（免费额度）生成中英双语标题与摘要（中文页在站点根目录，英文页在 `/en/`），首页“今日简报”把三个领域的条目按重要性排成事件列表，并附上升信号（相对 30 日基线的 z 值）与趋势预测；通过 Hugo + PaperMod 构建成静态站点，托管在 GitHub Pages。

站点地址：<https://hachgo.github.io/news_auto/>

## 工作原理

```
GitHub Actions (每日 UTC 22:00 / 北京 06:00，或 main 分支收到推送)
  → scripts/fetch_news.py 编排四版面（每篇同时写中文 YYYY-MM-DD.md 与英文 YYYY-MM-DD.en.md）：
    - AI与科技：RSS 抓取 → LLM 排序 + 双语摘要 → content/ai/
    - 国际资讯：RSS 抓取 → LLM 排序 + 双语摘要 → content/world/
    - 金融市场与股市：东方财富行情 + 金十日历 + 巨潮公告 + 财经要闻 RSS → content/market/
    - 深度阅读与学习：经济学人 / 科学美国人 / 卫报长读 / 大西洋月刊等 → content/deep/
  → 趋势模块保存每日结构化快照，生成周、月、季度、年度趋势数据 → static/data/trends/
  → scripts/outlook/ 增量更新历史日 K（history/），HAR 波动率 + 动量/反转/均值回复信号 + 滚动回测，生成周/月/季度上涨概率与区间 → data/radar/outlook.json、static/data/trends/outlook.json
  → scripts/revolution/ 抓取 FRED / SEC EDGAR / Epoch AI 等公开数据，计算 D/B/S/C 指数与成分级预测回测 → data/radar/revolution.json、static/data/revolution/v1/
  → scripts/usmacro/ 抓取 FRED / 财政部拍卖 / 标普等权 ETF 等公开数据，生成美债美股危机预警清单与变量表 → data/radar/usmacro.json
  → scripts/brief.py 汇总当日事件、上升信号与预测 → data/brief/YYYY-MM-DD.json（首页数据）
  → 同步生成 data/radar/rules.json（双语规则页共用的源清单与评分权重）
  → 提交回仓库 → Hugo 构建 → 部署 GitHub Pages
```

定时和手动执行会复用当天已经生成的日报；`main` 分支的新推送会强制重新抓取并覆盖当天文件。若刷新没有取得任何候选新闻，则保留已有日报，避免短时网络故障清空内容。工作流生成的机器人提交不会再次抓取，防止递归执行。

## 首次部署配置（必做）

1. **配置 API Key**：仓库 Settings → Secrets and variables → Actions → New repository secret
   - Name: `GEMINI_API_KEY`
   - Value: 你的 Gemini API Key（<https://aistudio.google.com/apikey> 获取）
   - GitHub Actions 要求必须配置；本地运行未配置时会降级为直接使用 RSS 原文摘要。
2. **开启 GitHub Pages**：仓库 Settings → Pages → Build and deployment → Source 选择 **GitHub Actions**。
3. 推送代码后，到 Actions 页面手动触发一次 **Daily News** workflow（workflow_dispatch）验证。

## 目录结构

| 路径 | 说明 |
|---|---|
| `hugo.toml` | Hugo 站点配置（PaperMod 主题、中英文两种语言、导航菜单） |
| `themes/PaperMod/` | 主题（git submodule） |
| `layouts/` | 模板覆盖：首页“今日简报”、顶栏 / 页脚、按日归档、趋势页等 |
| `i18n/` | 界面文案（`zh-cn.yaml` / `en.yaml`） |
| `content/ai/` | AI与科技版面（每日文章） |
| `content/world/` | 国际资讯版面（每日文章） |
| `content/market/` | 金融市场与股市（行情/宏观/要闻/公告研报） |
| `content/deep/` | 深度阅读与学习（刊物长读） |
| `content/trends/` | 趋势与预测版面（资产走势预测 + 话题趋势 + 预测记录；`/forecasts/` 重定向至此） |
| `content/_index.md` / `_index.en.md` | 首页标题；内容由 `data/brief/` 渲染 |
| `data/radar/rules.json` | 网站规则数据（脚本生成，与 feeds/评分/排除关键词同步） |
| `assets/css/extended/` | 站点样式（设计令牌、首页、版面、趋势页） |
| `static/fonts/` | 自托管 Geist / Geist Mono 字体（OFL，中文走系统字体） |
| `scripts/fetch_news.py` | 主入口，编排四版面 + 趋势 + 今日简报数据 + 网站规则页 |
| `scripts/brief.py` | 今日简报数据：事件排序、上升信号 z 值、预测摘要 |
| `scripts/method.py` | 网站规则页生成器 |
| `scripts/feeds.yaml` | RSS 源清单（按 section 分组） |
| `scripts/sources/` | 数据抓取器（rss/eastmoney/jin10/cninfo） |
| `scripts/generators/` | 版面生成器（ai/world/market/deep） |
| `scripts/common.py` | 共享工具（seen/LLM/渲染） |
| `data/seen.json` | 已处理文章指纹（自动维护，保留 30 天） |
| `data/trends/` | 趋势每日快照、周期聚合、预测与评估记录 |
| `history/` | 资产历史日 K 缓存（2010 年起，每日增量；不放 data/ 以免被 Hugo 解析） |
| `scripts/outlook/` | 资产走势预测：历史抓取、模型与回测、页面数据（方法见 docs/superpowers/specs/2026-11-21-trends-forecasts-merge-design.md） |
| `scripts/revolution/` | AI 工业革命观测台（`/revolution/`）：指标目录、数据抓取、D/B/S/C 指数、成分级预测与回测（方法见 docs/superpowers/specs/2026-11-22-revolution-observatory-design.md） |
| `scripts/revolution/history.py` | 观测台「历史对照」分页（`/revolution/history/`）：转折点检查清单（阈值在此定义）、五张历史对照图、前五次革命时间轴 |
| `scripts/usmacro/` | 美债与美股风险面板（`/revolution/us-macro/`）：收益率曲线、实际利率、期限溢价、信用利差、10 年期拍卖认购倍数、估值（股权市值 / GDP）、市场广度、VIX、萨姆规则与初请失业金；16 项危机预警清单（阈值在 `catalog.py`）与收益率曲线衰退概率 → `data/radar/usmacro.json` |
| `scripts/demand/` · `data/demand/` | 需求追踪：分 8 个地区，用当地平台（中国：百度、微博、抖音、B站、头条、知乎、贴吧、豆瓣、App Store；其他地区：当地 Google 趋势、App Store、はてな、Nate）+ 英文维基、美国零售 → 每个地区的需求分类与主要需求、跨地区对比（/demand/） |
| `scripts/ledger/` · `data/ledger/` | 预测台账：判断类预测与情景概率的登记（只追加）与到期自动结算 |
| `static/data/revolution/v1/` | 观测台图表数据（版本化 JSON，manifest 带文件哈希） |
| `history/revolution/` | 观测台原始数据缓存与预测登记 / 结算日志（只追加） |
| `assets/js/vendor/` | 自托管 Apache ECharts 5.6.0（Apache-2.0，只在观测台页面加载） |
| `data/brief/` | 每日首页数据（中英文共用，Hugo 通过 `site.Data.brief` 读取） |
| `.github/workflows/daily.yml` | 定时与推送触发任务 + 构建 + 部署 |

## 自定义

- **增删新闻源**：编辑 `scripts/feeds.yaml` 的 `feeds` 列表；`ai_filter: true` 表示按 `ai_keywords` 关键词过滤。
- **内容筛选**：默认不按人物、地区或政治词硬过滤；APEC、G20 等国际会议、外交与经贸事件按实际影响和事实增量评选，纯党争和宣传评论降权。评分规则在 `scripts/common.py` 的 `SCORE_BANDS` / `RANK_RULES` 中统一维护并公开到网站规则页；显式设置 `feeds.yaml` 的 `block_keywords` 会在 RSS 评分前排除命中条目，词表也会公开。修改后运行 `python scripts/method.py` 同步规则页。
- **调整条数**：`feeds.yaml` 中 `settings.total_limit`（ai/world 每日上限）、`per_source_limit`（单来源上限）、`deep_limit`（深度版面上限）。
- **调整抓取并发**：`feeds.yaml` 中 `settings.fetch_workers`（并发源数，默认 4）、`per_host_interval`（同域名最小间隔秒数，默认 2）。
- **调整 LLM 批量**：`feeds.yaml` 中 `settings.batch_size`（一次请求处理几条摘要，默认 6；越大越省调用，越容易漏项）。
- **搜索索引体积**：`hugo.toml` 中 `params.searchIndexDays`（默认 365 天）、`params.searchIndexChars`（每条正文截断字数，默认 400）。
- **调整发布时间**：修改 `.github/workflows/daily.yml` 中的 cron 表达式（UTC 时间）。
- **换模型**：设置环境变量 `LLM_MODELS`（逗号分隔，按顺序使用，前一个当天额度用完就换下一个；默认 `gemini-3.5-flash-lite,gemini-3.8-flash`）。`LLM_MIN_INTERVAL` 是两次请求的最小间隔（默认 6.5 秒），`LLM_BASE_URL` 可换成其他 OpenAI 兼容接口。各模型的免费额度见 <https://aistudio.google.com/rate-limit>。

## 本地开发

```bash
git clone --recurse-submodules https://github.com/HachGo/news_auto.git
cd news_auto
pip install -r scripts/requirements.txt        # 运行依赖
pip install -r scripts/requirements-dev.txt    # 含 pytest，跑测试需要
export GEMINI_API_KEY=xxx   # 可选
python scripts/fetch_news.py     # 生成当日文章
python -m pytest -q              # 跑测试（无 hugo / 无主题时相关用例自动 skip）
hugo server                       # 需要 Hugo extended >= 0.146
```

依赖用 `~=` 锁到次版本：新的大版本不会自动进来，避免某次库升级把每日任务搞挂。

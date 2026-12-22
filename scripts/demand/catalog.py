"""需求追踪的口径：需求分类、数据来源、维基百科关注篮子、美国零售分类。

为什么是这些来源：需求的转变要从人们“说的、搜的、装的、花钱的”四个层次看，
越往后越接近真实行为、但越慢；越往前越快、但噪声越大。四层同向时才算可信的转变。

每个地区用当地的平台（见 REGIONS）：

| 层次 | 中国 | 其他地区 | 说明什么 |
|---|---|---|---|
| 搜 | 百度热搜、百度民生榜、抖音、B站、头条热榜 | 当地 Google 搜索趋势；韩国 Nate | 此刻在找什么（注意力） |
| 说 | 微博热搜、知乎热榜、贴吧热议、豆瓣小组 | Ask HN（美）、はてな（日） | 人们自己提出、讨论的问题与痛点 |
| 装 | App Store 中国免费 / 付费榜 | 当地 App Store 免费榜 | 愿意下载、付费来解决的需求（行为） |
| 花钱 | — | 美国零售分类销售（FRED，月度） | 钱真正流向哪里 |
| 长期关注 | — | 英文维基百科浏览量（看同比） | 一年尺度的关注变化 |

小红书、Reddit 不登录抓不到，没用；中文维基在大陆不可访问，不用。所有来源都不需要 API Key。
"""

from __future__ import annotations

# ---------- 需求分类（12 类 + 非需求） ----------
# keywords 用于无模型时的兜底分类与本站新闻计数：英文按单词边界、不区分大小写，中文按子串。
NEEDS = [
    {"key": "income", "name": {"zh": "收入与就业", "en": "Jobs & income"},
     "zh": ["就业", "裁员", "求职", "招聘", "工资", "薪资", "副业", "失业", "考公", "公务员", "降薪", "零工", "灵活就业"],
     "en": ["layoff", "layoffs", "jobs", "hiring", "salary", "wage", "wages", "unemployment", "side hustle", "job market", "laid off"]},
    {"key": "cost", "name": {"zh": "省钱与生活成本", "en": "Cost of living"},
     "zh": ["降价", "优惠", "补贴", "涨价", "物价", "国补", "以旧换新", "团购", "省钱", "便宜", "返现", "比价", "关税"],
     "en": ["inflation", "prices", "price", "discount", "coupon", "deal", "deals", "tariff", "tariffs", "cheap", "grocery", "affordable"]},
    {"key": "housing", "name": {"zh": "居住", "en": "Housing"},
     "zh": ["房价", "房贷", "租房", "公积金", "楼市", "二手房", "物业", "装修", "取暖", "供暖"],
     "en": ["mortgage", "rent", "housing", "home prices", "landlord", "heating"]},
    {"key": "health", "name": {"zh": "健康与医疗", "en": "Health"},
     "zh": ["医保", "流感", "减肥", "医院", "药品", "疫苗", "体检", "肺炎", "病毒", "司美格鲁肽", "医生", "健身"],
     "en": ["flu", "vaccine", "ozempic", "wegovy", "glp-1", "health insurance", "medicare", "medicaid", "hospital", "covid", "measles", "fitness", "weight loss"]},
    {"key": "mind", "name": {"zh": "心理与陪伴", "en": "Mind & companionship"},
     "zh": ["焦虑", "抑郁", "孤独", "情绪", "陪伴", "心理", "失眠", "相亲", "恋爱", "社交"],
     "en": ["anxiety", "depression", "loneliness", "therapy", "mental health", "dating", "companion", "insomnia"]},
    {"key": "care", "name": {"zh": "养老与育儿", "en": "Elder care & children"},
     "zh": ["养老", "养老金", "育儿", "托育", "生育", "幼儿园", "延迟退休", "护理", "孩子", "家长"],
     "en": ["childcare", "child care", "retirement", "pension", "social security", "elder care", "nursing home", "parenting"]},
    {"key": "learn", "name": {"zh": "学习与技能", "en": "Learning & skills"},
     "zh": ["考研", "高考", "培训", "学习", "证书", "留学", "课程", "中考", "大学", "教育"],
     "en": ["course", "courses", "learn", "learning", "certification", "college", "student loan", "student loans", "tutor", "school"]},
    {"key": "ai", "name": {"zh": "AI 与效率工具", "en": "AI & productivity tools"},
     "zh": ["AI", "人工智能", "智能体", "大模型", "助手", "豆包", "千问", "DeepSeek", "Kimi", "元宝", "办公", "效率"],
     "en": ["ai", "chatgpt", "claude", "gemini", "copilot", "agent", "agents", "llm", "productivity", "automation"]},
    {"key": "fun", "name": {"zh": "娱乐与内容", "en": "Entertainment"},
     "zh": ["短剧", "漫剧", "游戏", "电影", "演唱会", "综艺", "音乐", "直播", "小说", "动漫", "追剧"],
     "en": ["game", "games", "movie", "movies", "concert", "streaming", "netflix", "music", "anime", "show", "trailer"]},
    {"key": "mobility", "name": {"zh": "出行与旅游", "en": "Travel & mobility"},
     "zh": ["机票", "旅游", "高铁", "春运", "签证", "打车", "自驾", "景区", "酒店", "火车票", "新能源车", "充电"],
     "en": ["flight", "flights", "travel", "visa", "airline", "hotel", "ev", "electric vehicle", "uber", "road trip"]},
    {"key": "safety", "name": {"zh": "安全与信任", "en": "Safety & trust"},
     "zh": ["诈骗", "隐私", "维权", "投诉", "食品安全", "召回", "泄露", "反诈", "身份认证", "实名"],
     "en": ["scam", "scams", "fraud", "privacy", "data breach", "recall", "phishing", "identity theft", "security"]},
    {"key": "money", "name": {"zh": "理财与投资", "en": "Saving & investing"},
     "zh": ["股票", "基金", "黄金", "金价", "存款", "利率", "比特币", "理财", "A股", "炒股", "银行", "支付"],
     "en": ["stock", "stocks", "gold", "bitcoin", "crypto", "401k", "savings", "interest rate", "investing", "bank", "payment"]},
]
NOISE = {"key": "event", "name": {"zh": "时事与八卦（不是需求）", "en": "News & gossip (not a need)"}}
NEED_KEYS = [n["key"] for n in NEEDS]
ALL_KEYS = NEED_KEYS + [NOISE["key"]]

# ---------- 地区 ----------
# 每个地区用当地人自己用的平台：中国用国内的热搜、问答、社区和应用榜；其他地区用当地的 Google 搜索趋势、
# App Store 当地榜单，再加上当地的本土社区（日本はてな、韩国 Nate）。顺序即页面顺序。
REGIONS = [
    {"key": "cn", "name": {"zh": "中国", "en": "China"},
     "note": {"zh": "百度、微博、抖音、B站、头条、知乎、贴吧、豆瓣、App Store 中国区", "en": "Baidu, Weibo, Douyin, Bilibili, Toutiao, Zhihu, Tieba, Douban, App Store China"}},
    {"key": "us", "name": {"zh": "美国", "en": "United States"},
     "note": {"zh": "Google 搜索趋势、Ask HN、App Store 美国区、英文维基、美国零售", "en": "Google Trends, Ask HN, App Store US, English Wikipedia, US retail"}},
    {"key": "jp", "name": {"zh": "日本", "en": "Japan"},
     "note": {"zh": "Google 搜索趋势、はてなブックマーク（暮らし）、App Store 日本区", "en": "Google Trends, Hatena Bookmark (life), App Store Japan"}},
    {"key": "kr", "name": {"zh": "韩国", "en": "South Korea"},
     "note": {"zh": "Google 搜索趋势、Nate 实时搜索词、App Store 韩国区", "en": "Google Trends, Nate live keywords, App Store Korea"}},
    {"key": "eu", "name": {"zh": "欧洲", "en": "Europe"},
     "note": {"zh": "英国、德国、法国的 Google 搜索趋势与 App Store 榜单", "en": "Google Trends and App Store in the UK, Germany and France"}},
    {"key": "in", "name": {"zh": "印度", "en": "India"},
     "note": {"zh": "Google 搜索趋势、App Store 印度区", "en": "Google Trends, App Store India"}},
    {"key": "latam", "name": {"zh": "拉美", "en": "Latin America"},
     "note": {"zh": "巴西、墨西哥的 Google 搜索趋势与 App Store 榜单", "en": "Google Trends and App Store in Brazil and Mexico"}},
    {"key": "sea", "name": {"zh": "东南亚", "en": "Southeast Asia"},
     "note": {"zh": "印尼、越南的 Google 搜索趋势与 App Store 榜单", "en": "Google Trends and App Store in Indonesia and Vietnam"}},
]
REGION_KEYS = [r["key"] for r in REGIONS]

# ---------- 每日快照来源 ----------
# layer：search 搜 / say 说 / use 装；榜单按名次加权（第 1 名权重最大）
APPLE = "https://rss.marketingtools.apple.com/api/v2/{cc}/apps/top-{kind}/{n}/apps.json"
GTRENDS = "https://trends.google.com/trending/rss?geo={geo}"


def _gt(geo, region, zh, en):
    return {"layer": "search", "region": region, "geo": geo, "short": {"zh": f"Google {zh}", "en": f"Google {en}"},
            "name": {"zh": f"Google 搜索趋势（{zh}）", "en": f"Google Trends ({en})"}, "url": GTRENDS.format(geo=geo), "limit": 30}


def _app(cc, region, zh, en, kind="free", n=30):
    paid = kind == "paid"
    return {"layer": "use", "region": region, "short": {"zh": f"{zh}{'付费' if paid else '免费'}榜", "en": f"{en} {kind}"},
            "name": {"zh": f"App Store {zh}{'付费' if paid else '免费'}榜", "en": f"App Store {en}, {kind}"},
            "url": APPLE.format(cc=cc, kind=kind, n=n), "limit": n}


def _cn(key, layer, short, name, url, limit, en_short, en_name):
    return key, {"layer": layer, "region": "cn", "short": {"zh": short, "en": en_short}, "name": {"zh": name, "en": en_name}, "url": url, "limit": limit}


SOURCES = dict([
    # 中国：搜（搜索与热榜）
    _cn("baidu", "search", "百度", "百度热搜", "https://top.baidu.com/api/board?platform=wise&tab=realtime", 50, "Baidu", "Baidu hot searches"),
    _cn("baidu_life", "search", "百度民生", "百度民生榜", "https://top.baidu.com/api/board?platform=wise&tab=livelihood", 30, "Baidu life", "Baidu livelihood board"),
    _cn("douyin", "search", "抖音", "抖音热榜", "https://www.iesdouyin.com/web/api/v2/hotsearch/billboard/word/", 50, "Douyin", "Douyin hot list"),
    _cn("bili", "search", "B站", "B站热搜", "https://app.bilibili.com/x/v2/search/trending/ranking?limit=30", 30, "Bilibili", "Bilibili trending searches"),
    _cn("toutiao", "search", "头条", "今日头条热榜", "https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc", 50, "Toutiao", "Toutiao hot board"),
    # 中国：说（人们自己在讨论、提问）
    _cn("weibo", "say", "微博", "微博热搜", "https://weibo.com/ajax/side/hotSearch", 50, "Weibo", "Weibo hot searches"),
    _cn("zhihu", "say", "知乎", "知乎热榜（问题）", "https://api.zhihu.com/topstory/hot-lists/total?limit=50", 30, "Zhihu", "Zhihu hot questions"),
    _cn("tieba", "say", "贴吧", "百度贴吧热议", "https://tieba.baidu.com/hottopic/browse/topicList", 30, "Tieba", "Baidu Tieba hot topics"),
    _cn("douban", "say", "豆瓣", "豆瓣小组精选", "https://www.douban.com/group/explore", 30, "Douban", "Douban groups, picks"),
    # 中国：装
    ("app_cn", {**_app("cn", "cn", "中国", "China", n=50), "short": {"zh": "中国免费榜", "en": "CN free"}}),
    ("app_cn_paid", {**_app("cn", "cn", "中国", "China", "paid", 25), "short": {"zh": "中国付费榜", "en": "CN paid"}}),
    # 美国
    ("gtrends", {**_gt("US", "us", "美国", "US"), "short": {"zh": "Google", "en": "Google"}}),
    ("askhn", {"layer": "say", "region": "us", "short": {"zh": "Ask HN", "en": "Ask HN"}, "name": {"zh": "Ask HN（技术人群的提问）", "en": "Ask HN"},
               "url": "https://hn.algolia.com/api/v1/search_by_date", "limit": 30}),
    ("app_us", {**_app("us", "us", "美国", "US", n=50), "short": {"zh": "美国免费榜", "en": "US free"}}),
    ("app_us_paid", {**_app("us", "us", "美国", "US", "paid", 25), "short": {"zh": "美国付费榜", "en": "US paid"}}),
    # 日本
    ("gt_jp", _gt("JP", "jp", "日本", "Japan")),
    ("hatena", {"layer": "say", "region": "jp", "short": {"zh": "はてな", "en": "Hatena"}, "name": {"zh": "はてなブックマーク·暮らし", "en": "Hatena Bookmark, life"},
                "url": "https://b.hatena.ne.jp/hotentry/life.rss", "limit": 30}),
    ("app_jp", _app("jp", "jp", "日本", "Japan")),
    # 韩国
    ("gt_kr", _gt("KR", "kr", "韩国", "Korea")),
    ("nate", {"layer": "search", "region": "kr", "short": {"zh": "Nate", "en": "Nate"}, "name": {"zh": "Nate 实时搜索词", "en": "Nate live keywords"},
              "url": "https://www.nate.com/js/data/jsonLiveKeywordDataV1.js", "limit": 10}),
    ("app_kr", _app("kr", "kr", "韩国", "Korea")),
    # 欧洲
    ("gt_gb", _gt("GB", "eu", "英国", "UK")), ("gt_de", _gt("DE", "eu", "德国", "Germany")), ("gt_fr", _gt("FR", "eu", "法国", "France")),
    ("app_gb", _app("gb", "eu", "英国", "UK")), ("app_de", _app("de", "eu", "德国", "Germany")), ("app_fr", _app("fr", "eu", "法国", "France")),
    # 印度
    ("gt_in", _gt("IN", "in", "印度", "India")), ("app_in", _app("in", "in", "印度", "India")),
    # 拉美
    ("gt_br", _gt("BR", "latam", "巴西", "Brazil")), ("gt_mx", _gt("MX", "latam", "墨西哥", "Mexico")),
    ("app_br", _app("br", "latam", "巴西", "Brazil")), ("app_mx", _app("mx", "latam", "墨西哥", "Mexico")),
    # 东南亚
    ("gt_id", _gt("ID", "sea", "印尼", "Indonesia")), ("gt_vn", _gt("VN", "sea", "越南", "Vietnam")),
    ("app_id", _app("id", "sea", "印尼", "Indonesia")), ("app_vn", _app("vn", "sea", "越南", "Vietnam")),
])
LAYERS = {"search": {"zh": "搜", "en": "Search"}, "say": {"zh": "说", "en": "Say"}, "use": {"zh": "装", "en": "Install"},
          "spend": {"zh": "花钱", "en": "Spend"}, "attention": {"zh": "长期关注", "en": "Long-run attention"}}

# ---------- 英文维基百科关注篮子（每类 1–2 篇） ----------
WIKI = {
    "income": ["Layoff"], "cost": ["Inflation"], "housing": ["Mortgage_loan"], "health": ["Semaglutide", "Health_insurance"],
    "mind": ["Loneliness", "Online_dating"], "care": ["Pension", "Child_care"], "learn": ["Student_loan"],
    "ai": ["Artificial_intelligence"], "fun": ["Video_game"], "mobility": ["Tourism", "Electric_vehicle"],
    "safety": ["Phishing"], "money": ["Gold_as_an_investment"],
}
WIKI_START = "20220101"

# ---------- 美国零售分类销售（FRED，月度，百万美元，季调） ----------
RETAIL = [
    ("RSNSR", "cost", {"zh": "网购（无店铺零售）", "en": "Online & nonstore"}),
    ("RSFSDP", "fun", {"zh": "餐饮", "en": "Food services & drinking"}),
    ("RSGCS", "cost", {"zh": "超市杂货", "en": "Grocery stores"}),
    ("RSHPCS", "health", {"zh": "健康与个护", "en": "Health & personal care"}),
    ("RSMVPD", "mobility", {"zh": "汽车及零部件", "en": "Motor vehicles & parts"}),
    ("RSGASS", "mobility", {"zh": "加油站", "en": "Gasoline stations"}),
    ("RSCCAS", "cost", {"zh": "服装", "en": "Clothing"}),
    ("RSEAS", "ai", {"zh": "电子与家电", "en": "Electronics & appliances"}),
    ("RSFHFS", "housing", {"zh": "家具", "en": "Furniture"}),
    ("RSBMGESD", "housing", {"zh": "建材与园艺", "en": "Building materials & garden"}),
    ("RSSGHBMS", "fun", {"zh": "运动、爱好、书籍", "en": "Sporting goods, hobby, books"}),
    ("RSGMS", "cost", {"zh": "综合商品（百货 / 仓储店）", "en": "General merchandise"}),
]
RETAIL_TOTAL = "RSAFS"

# ---------- 窗口 ----------
RECENT_DAYS = 7      # 最近
BASE_DAYS = 28       # 对照：最近 7 天之前的 28 天
MIN_BASE_DAYS = 7    # 对照期少于这么多天有数据时只显示当前占比，不算变化
KEEP_DAYS = 400      # 快照保留天数

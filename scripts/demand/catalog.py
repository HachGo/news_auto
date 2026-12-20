"""需求追踪的口径：需求分类、数据来源、维基百科关注篮子、美国零售分类。

为什么是这些来源：需求的转变要从人们“说的、搜的、装的、花钱的”四个层次看，
越往后越接近真实行为、但越慢；越往前越快、但噪声越大。四层同向时才算可信的转变。

| 层次 | 来源 | 地区 | 频率 | 说明什么 |
|---|---|---|---|---|
| 搜 | 百度热搜、Google 每日搜索趋势 | 中国 / 美国 | 每日 | 此刻在找什么（注意力） |
| 说 | Ask HN、本站新闻 | 全球 | 每日 | 主动提出的问题与痛点；媒体在报道哪些需求 |
| 装 | App Store 免费榜 / 付费榜 | 中国 / 美国 | 每日 | 愿意花时间、下载来解决的需求（行为） |
| 花钱 | 美国零售分类销售（FRED） | 美国 | 每月 | 钱真正流向哪里（结构） |
| 长期关注 | 英文维基百科浏览量 | 全球 | 每日，看同比 | 慢变量：一年尺度上的关注变化 |

中文维基在中国大陆不可访问，浏览量太小，不用。所有来源都不需要 API Key。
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

# ---------- 每日快照来源 ----------
# layer：search 搜 / say 说 / use 装；weight_by_rank：榜单按名次加权（第 1 名权重最大）
SOURCES = {
    "baidu":    {"layer": "search", "region": "cn", "short": {"zh": "百度", "en": "Baidu"}, "name": {"zh": "百度热搜", "en": "Baidu hot searches"},
                 "url": "https://top.baidu.com/api/board?platform=wise&tab=realtime", "limit": 50},
    "gtrends":  {"layer": "search", "region": "us", "short": {"zh": "Google", "en": "Google"}, "name": {"zh": "Google 搜索趋势（美国）", "en": "Google Trends (US)"},
                 "url": "https://trends.google.com/trending/rss?geo=US", "limit": 30},
    "askhn":    {"layer": "say", "region": "global", "short": {"zh": "Ask HN", "en": "Ask HN"}, "name": {"zh": "Ask HN（技术人群的提问）", "en": "Ask HN"},
                 "url": "https://hn.algolia.com/api/v1/search_by_date", "limit": 30},
    "app_cn":   {"layer": "use", "region": "cn", "short": {"zh": "中国免费榜", "en": "CN free"}, "name": {"zh": "App Store 中国免费榜", "en": "App Store China, free"},
                 "url": "https://rss.marketingtools.apple.com/api/v2/cn/apps/top-free/50/apps.json", "limit": 50},
    "app_us":   {"layer": "use", "region": "us", "short": {"zh": "美国免费榜", "en": "US free"}, "name": {"zh": "App Store 美国免费榜", "en": "App Store US, free"},
                 "url": "https://rss.marketingtools.apple.com/api/v2/us/apps/top-free/50/apps.json", "limit": 50},
    "app_cn_paid": {"layer": "use", "region": "cn", "short": {"zh": "中国付费榜", "en": "CN paid"}, "name": {"zh": "App Store 中国付费榜", "en": "App Store China, paid"},
                 "url": "https://rss.marketingtools.apple.com/api/v2/cn/apps/top-paid/25/apps.json", "limit": 25},
    "app_us_paid": {"layer": "use", "region": "us", "short": {"zh": "美国付费榜", "en": "US paid"}, "name": {"zh": "App Store 美国付费榜", "en": "App Store US, paid"},
                 "url": "https://rss.marketingtools.apple.com/api/v2/us/apps/top-paid/25/apps.json", "limit": 25},
}
NEWS_SOURCE = {"short": {"zh": "本站新闻", "en": "Our news"}, "layer": "say", "region": "global", "name": {"zh": "本站新闻（按关键词）", "en": "This site's news (keywords)"}}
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

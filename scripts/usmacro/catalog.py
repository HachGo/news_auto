"""美债与美股风险面板的变量目录与预警清单。

变量（VARIABLES）只做展示：最新读数、一年前读数、自身历史分位。
预警清单（CHECKS）每项是一个读数与固定阈值的比较，阈值写在这里，页面显示的就是判定用的阈值。
两者都不是预测：它们说明「现在像不像危机前夜」，不说明「会不会发生」。

证据类别沿用观测台的口径：observed（真实观测）、proxy（代理估算）、model（模型）。
所有来源无需 API Key。
"""

from __future__ import annotations

FRED = "https://fred.stlouisfed.org/series/"
FISCAL_AUCTIONS = ("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/od/auctions_query")

# 原始序列。fetch：fred / yahoo / local（读 history/ 下资产走势模块的日 K 缓存）/ auctions（财政部拍卖数据）
RAW = {
    "DGS10": {"fetch": "fred", "id": "DGS10"},
    "DGS2": {"fetch": "fred", "id": "DGS2"},
    "DGS3MO": {"fetch": "fred", "id": "DGS3MO"},
    "T10Y2Y": {"fetch": "fred", "id": "T10Y2Y"},
    "T10Y3M": {"fetch": "fred", "id": "T10Y3M"},
    "DFII10": {"fetch": "fred", "id": "DFII10"},
    "T10YIE": {"fetch": "fred", "id": "T10YIE"},
    "TERM_PREMIUM": {"fetch": "fred", "id": "THREEFYTP10"},
    "BAA10Y": {"fetch": "fred", "id": "BAA10Y"},
    "HY": {"fetch": "fred", "id": "BAMLH0A0HYM2"},
    "FED_UPPER": {"fetch": "fred", "id": "DFEDTARU"},
    "SAHM": {"fetch": "fred", "id": "SAHMREALTIME"},
    "CLAIMS": {"fetch": "fred", "id": "ICSA"},
    "UNRATE": {"fetch": "fred", "id": "UNRATE"},
    "CORP_EQUITY": {"fetch": "fred", "id": "NCBEILQ027S"},   # 非金融企业股权市值（百万美元，季度，Z.1）
    "GDP": {"fetch": "fred", "id": "GDP"},                    # 名义 GDP（十亿美元，季调年化）
    "SPX": {"fetch": "local", "key": "spx"},
    "VIX": {"fetch": "local", "key": "vix"},
    "RSP": {"fetch": "yahoo", "symbol": "RSP"},               # 标普 500 等权 ETF
    "SPY": {"fetch": "yahoo", "symbol": "SPY"},               # 标普 500 市值加权 ETF
    "AUCTION_10Y": {"fetch": "auctions"},
}

GROUPS = {
    "bond": {"zh": "债市", "en": "Bonds"},
    "stock": {"zh": "股市", "en": "Stocks"},
    "real": {"zh": "实体经济确认", "en": "Real-economy confirmation"},
}
GROUP_ORDER = ["bond", "stock", "real"]

# 变量：series 为 build.derived() 里的派生序列名；digits 为显示小数位
VARIABLES = [
    # ---------- 债市 ----------
    {"id": "y10", "series": "DGS10", "group": "bond", "kind": "observed", "unit": "%", "digits": 2,
     "name": {"zh": "10 年期美债收益率", "en": "10-year Treasury yield"},
     "source": {"name": "Treasury via FRED DGS10", "url": FRED + "DGS10"},
     "note": {"zh": "全球资产定价的锚。快速上行会同时压低股票估值和抬高融资成本。", "en": "The anchor for global asset prices. A fast rise squeezes equity valuations and raises funding costs at once."}},
    {"id": "y2", "series": "DGS2", "group": "bond", "kind": "observed", "unit": "%", "digits": 2,
     "name": {"zh": "2 年期美债收益率", "en": "2-year Treasury yield"},
     "source": {"name": "Treasury via FRED DGS2", "url": FRED + "DGS2"},
     "note": {"zh": "对美联储未来一两年利率路径最敏感。", "en": "Most sensitive to the Fed's path over the next year or two."}},
    {"id": "curve_10y3m", "series": "T10Y3M", "group": "bond", "kind": "observed", "unit": "pp", "digits": 2,
     "name": {"zh": "期限利差 10 年 − 3 个月", "en": "Term spread, 10-year minus 3-month"},
     "source": {"name": "FRED T10Y3M", "url": FRED + "T10Y3M"},
     "note": {"zh": "纽约联储衰退概率模型使用的利差。历史上倒挂后转正往往离衰退开始更近。", "en": "The spread used by the New York Fed recession model. Historically, the re-steepening after an inversion has tended to come closer to the start of a recession."}},
    {"id": "curve_10y2y", "series": "T10Y2Y", "group": "bond", "kind": "observed", "unit": "pp", "digits": 2,
     "name": {"zh": "期限利差 10 年 − 2 年", "en": "Term spread, 10-year minus 2-year"},
     "source": {"name": "FRED T10Y2Y", "url": FRED + "T10Y2Y"},
     "note": {"zh": "市场最常引用的曲线形态指标。", "en": "The curve measure markets quote most often."}},
    {"id": "real10", "series": "DFII10", "group": "bond", "kind": "observed", "unit": "%", "digits": 2,
     "name": {"zh": "10 年期实际利率（TIPS）", "en": "10-year real yield (TIPS)"},
     "source": {"name": "FRED DFII10", "url": FRED + "DFII10"},
     "note": {"zh": "扣除通胀预期后的真实资金成本，对高估值成长股影响最大。", "en": "The true cost of money after expected inflation; it hits richly valued growth stocks hardest."}},
    {"id": "breakeven10", "series": "T10YIE", "group": "bond", "kind": "observed", "unit": "%", "digits": 2,
     "name": {"zh": "10 年期通胀预期（盈亏平衡）", "en": "10-year breakeven inflation"},
     "source": {"name": "FRED T10YIE", "url": FRED + "T10YIE"},
     "note": {"zh": "名义收益率减实际收益率。", "en": "Nominal minus real yield."}},
    {"id": "term_premium", "series": "TERM_PREMIUM", "group": "bond", "kind": "model", "unit": "pp", "digits": 2,
     "name": {"zh": "10 年期期限溢价（Kim-Wright）", "en": "10-year term premium (Kim-Wright)"},
     "source": {"name": "Federal Reserve Board via FRED THREEFYTP10", "url": FRED + "THREEFYTP10"},
     "note": {"zh": "模型估计：投资者为持有长债要求的额外补偿。财政赤字与供给担忧会推高它。", "en": "Model estimate of the extra pay investors demand to hold long bonds. Deficit and supply worries push it up."}},
    {"id": "baa_spread", "series": "BAA10Y", "group": "bond", "kind": "observed", "unit": "pp", "digits": 2,
     "name": {"zh": "Baa 公司债利差（对 10 年国债）", "en": "Baa corporate spread over 10-year Treasury"},
     "source": {"name": "Moody's via FRED BAA10Y", "url": FRED + "BAA10Y"},
     "note": {"zh": "1986 年起的长历史信用利差，弥补高收益债利差只有三年数据的不足。", "en": "A credit spread with history back to 1986, filling the gap left by the three-year high-yield series."}},
    {"id": "hy_spread", "series": "HY", "group": "bond", "kind": "observed", "unit": "pp", "digits": 2,
     "name": {"zh": "高收益债期权调整利差", "en": "High-yield option-adjusted spread"},
     "source": {"name": "ICE BofA via FRED", "url": FRED + "BAMLH0A0HYM2"},
     "note": {"zh": "FRED 只提供最近三年，历史分位不计算。", "en": "FRED serves only the last three years, so no percentile is computed."}},
    {"id": "fed_upper", "series": "FED_UPPER", "group": "bond", "kind": "observed", "unit": "%", "digits": 2,
     "name": {"zh": "联邦基金目标利率上限", "en": "Fed funds target, upper bound"},
     "source": {"name": "Federal Reserve via FRED DFEDTARU", "url": FRED + "DFEDTARU"},
     "note": {"zh": "政策利率本身。", "en": "The policy rate itself."}},
    {"id": "fed_path", "series": "Y2_MINUS_FED", "group": "bond", "kind": "proxy", "unit": "pp", "digits": 2,
     "name": {"zh": "2 年期收益率 − 政策利率", "en": "2-year yield minus policy rate"},
     "source": {"name": "FRED DGS2 − DFEDTARU", "url": FRED + "DGS2"},
     "note": {"zh": "代理：负得越多，市场越押注美联储大幅降息，通常意味着市场在定价经济转弱。", "en": "Proxy: the more negative, the more the market bets on big Fed cuts, which usually means it is pricing a weaker economy."}},
    {"id": "auction_btc", "series": "AUCTION_10Y", "group": "bond", "kind": "observed", "unit": "x", "digits": 2,
     "name": {"zh": "10 年期国债拍卖认购倍数", "en": "10-year Treasury auction bid-to-cover"},
     "source": {"name": "U.S. Treasury Fiscal Data · Auctions", "url": "https://fiscaldata.treasury.gov/datasets/treasury-securities-auctions-data/auctions"},
     "note": {"zh": "投标总额 / 发行额，含新发与续发。越低说明需求越弱；单次拍卖噪声大，看趋势。", "en": "Bids divided by amount offered, new issues and reopenings. Lower means weaker demand; single auctions are noisy, so watch the trend."}},
    # ---------- 股市 ----------
    {"id": "spx_drawdown", "series": "SPX_DRAWDOWN", "group": "stock", "kind": "observed", "unit": "%", "digits": 1,
     "name": {"zh": "标普 500 距历史高点", "en": "S&P 500 off its record high"},
     "source": {"name": "S&P 500 日 K（资产走势模块缓存）", "url": "https://finance.yahoo.com/quote/%5EGSPC/"},
     "note": {"zh": "−10% 为调整，−20% 为熊市的常用划线。", "en": "−10% is the usual line for a correction, −20% for a bear market."}},
    {"id": "spx_vs_200d", "series": "SPX_VS_200D", "group": "stock", "kind": "observed", "unit": "%", "digits": 1,
     "name": {"zh": "标普 500 相对 200 日均线", "en": "S&P 500 vs. its 200-day average"},
     "source": {"name": "S&P 500 日 K（资产走势模块缓存）", "url": "https://finance.yahoo.com/quote/%5EGSPC/"},
     "note": {"zh": "跌破 200 日均线常被视为中期趋势转弱。", "en": "Falling below the 200-day average is commonly read as a weaker medium-term trend."}},
    {"id": "buffett", "series": "BUFFETT", "group": "stock", "kind": "proxy", "unit": "%", "digits": 0,
     "name": {"zh": "企业股权市值 / GDP（巴菲特指标）", "en": "Corporate equity value / GDP (Buffett indicator)"},
     "source": {"name": "Fed Z.1 NCBEILQ027S ÷ BEA GDP via FRED", "url": FRED + "NCBEILQ027S"},
     "note": {"zh": "代理：没有可免费获取的远期市盈率与周期调整市盈率（CAPE）数据，用美国非金融企业股权总市值占 GDP 近似整体估值。季度数据，约滞后 70 天。",
              "en": "Proxy: there is no free feed for forward P/E or CAPE, so the market value of US nonfinancial corporate equity relative to GDP stands in for overall valuation. Quarterly, about 70 days late."}},
    {"id": "breadth", "series": "RSP_SPY_52W", "group": "stock", "kind": "proxy", "unit": "%", "digits": 1,
     "name": {"zh": "等权 / 市值加权 标普 500，52 周相对表现", "en": "Equal-weight vs. cap-weight S&P 500, 52-week relative"},
     "source": {"name": "Yahoo Finance RSP ÷ SPY", "url": "https://finance.yahoo.com/quote/RSP/"},
     "note": {"zh": "代理：负值表示少数巨头跑赢普通成分股，市场集中、广度变窄。不含成分股盈利修正数据。",
              "en": "Proxy: negative means a few giants are beating the typical member, so the market is concentrated and breadth is narrow. It does not include earnings revisions."}},
    {"id": "vix", "series": "VIX", "group": "stock", "kind": "observed", "unit": "pt", "digits": 1,
     "name": {"zh": "VIX 波动率指数", "en": "VIX volatility index"},
     "source": {"name": "Cboe（资产走势模块缓存）", "url": "https://www.cboe.com/tradable_products/vix/"},
     "note": {"zh": "20 以下为平静，30 以上为恐慌。", "en": "Below 20 is calm; above 30 is panic."}},
    # ---------- 实体经济 ----------
    {"id": "sahm", "series": "SAHM", "group": "real", "kind": "observed", "unit": "pp", "digits": 2,
     "name": {"zh": "萨姆规则衰退指标（实时）", "en": "Sahm rule recession indicator (real-time)"},
     "source": {"name": "FRED SAHMREALTIME", "url": FRED + "SAHMREALTIME"},
     "note": {"zh": "失业率三个月均值较过去 12 个月低点上升的幅度；≥ 0.5 历史上通常意味着衰退已经开始。", "en": "How far the three-month average jobless rate sits above its 12-month low; at 0.5 or more a recession has usually already begun."}},
    {"id": "unrate", "series": "UNRATE", "group": "real", "kind": "observed", "unit": "%", "digits": 1,
     "name": {"zh": "失业率", "en": "Unemployment rate"},
     "source": {"name": "BLS via FRED UNRATE", "url": FRED + "UNRATE"},
     "note": {"zh": "月度。", "en": "Monthly."}},
    {"id": "claims", "series": "CLAIMS_4W", "group": "real", "kind": "observed", "unit": "k", "digits": 0,
     "name": {"zh": "首次申领失业金（4 周均值）", "en": "Initial jobless claims (4-week average)"},
     "source": {"name": "DOL via FRED ICSA", "url": FRED + "ICSA"},
     "note": {"zh": "周度，裁员最快的公开读数。", "en": "Weekly; the fastest public read on layoffs."}},
    {"id": "recession_prob", "series": "RECESSION_PROB", "group": "real", "kind": "model", "unit": "%", "digits": 0,
     "name": {"zh": "12 个月后处于衰退的概率（收益率曲线模型）", "en": "Probability of recession 12 months ahead (yield-curve model)"},
     "source": {"name": "Estrella–Mishkin 概率模型（纽约联储公开系数）", "url": "https://www.newyorkfed.org/research/capital_markets/ycfaq"},
     "note": {"zh": "模型：P = Φ(−0.5333 − 0.6330 × 月均 10 年 − 3 个月利差)。纽约联储用债券等价收益率，这里用 FRED 恒定期限收益率，读数会有小差别。只看利差，不看其他信息。",
              "en": "Model: P = Φ(−0.5333 − 0.6330 × monthly average 10-year minus 3-month spread). The New York Fed uses bond-equivalent yields; this uses FRED constant-maturity yields, so readings differ slightly. It looks only at the spread."}},
]

# 预警清单：metric 为 build.metrics() 的读数名
CHECKS = [
    # 债市
    {"key": "curve_inverted", "group": "bond", "metric": "curve_10y3m", "op": "<", "threshold": 0, "unit": "pp",
     "name": {"zh": "收益率曲线倒挂（10 年 − 3 个月 < 0）", "en": "Yield curve inverted (10-year minus 3-month < 0)"},
     "history": {"zh": "1970 年以来每次美国衰退前都倒挂过；也有误报：1966 年，以及 2022–24 年的长期倒挂至今未跟随衰退", "en": "Inverted before every US recession since 1970; there were false alarms too: 1966, and the long 2022–24 inversion has not been followed by a recession so far"}},
    {"key": "curve_resteepen", "group": "bond", "metric": "resteepen_24m", "op": "==", "threshold": 1, "unit": "",
     "name": {"zh": "倒挂后转正（过去 24 个月内倒挂过，现在 > 0）", "en": "Re-steepened after inverting (inverted in the past 24 months, now > 0)"},
     "history": {"zh": "2001、2007、2020 年衰退都在曲线转正前后开始；2024 年转正后至今未必如此", "en": "The 2001, 2007 and 2020 recessions began around the re-steepening; the 2024 re-steepening has not yet followed that pattern"}},
    {"key": "recession_prob", "group": "bond", "metric": "recession_prob", "op": ">=", "threshold": 30, "unit": "%",
     "name": {"zh": "曲线模型衰退概率 ≥ 30%", "en": "Yield-curve recession probability ≥ 30%"},
     "history": {"zh": "1970 年以来每次衰退前都越过 30%；2022–23 年一度超过 60% 却没有衰退", "en": "Crossed 30% before every recession since 1970; in 2022–23 it went above 60% without a recession"}},
    {"key": "credit_widening", "group": "bond", "metric": "hy_widening", "op": ">=", "threshold": 1.5, "unit": "pp",
     "name": {"zh": "高收益债利差较 12 个月低点走阔 ≥ 1.5 个百分点", "en": "High-yield spread ≥ 1.5 points above its 12-month low"},
     "history": {"zh": "2007、2015–16、2020、2022 年都出现过；水平低时更要看变化", "en": "Seen in 2007, 2015–16, 2020 and 2022; when the level is low, the change matters more"}},
    {"key": "baa_wide", "group": "bond", "metric": "baa_spread", "op": ">", "threshold": 3, "unit": "pp",
     "name": {"zh": "Baa 公司债利差 > 3 个百分点", "en": "Baa corporate spread > 3 points"},
     "history": {"zh": "2001–02、2008–09、2020 年 3 月都越过", "en": "Crossed in 2001–02, 2008–09 and March 2020"}},
    {"key": "y10_high", "group": "bond", "metric": "y10", "op": ">=", "threshold": 5, "unit": "%",
     "name": {"zh": "10 年期收益率 ≥ 5%", "en": "10-year yield ≥ 5%"},
     "history": {"zh": "2007 年以来没有收盘站上 5%（2023 年 10 月盘中触及）；常是财政与供给担忧的信号", "en": "No close at or above 5% since 2007 (touched intraday in October 2023); often a sign of deficit and supply worries"}},
    {"key": "real_high", "group": "bond", "metric": "real10", "op": ">=", "threshold": 2.5, "unit": "%",
     "name": {"zh": "10 年期实际利率 ≥ 2.5%", "en": "10-year real yield ≥ 2.5%"},
     "history": {"zh": "2008 年以后少见，2023 年 10 月前后接近这一水平；对高估值资产压力最大", "en": "Rare since 2008, near this level around October 2023; the heaviest pressure on richly valued assets"}},
    {"key": "auction_weak", "group": "bond", "metric": "auction_btc_avg3", "op": "<", "threshold": 2.3, "unit": "x",
     "name": {"zh": "10 年期拍卖认购倍数（近 3 次均值）< 2.3", "en": "10-year auction bid-to-cover (last 3 average) < 2.3"},
     "history": {"zh": "近几年多在 2.3 以上；持续走低说明买家变少", "en": "Mostly above 2.3 in recent years; a steady decline means fewer buyers"}},
    {"key": "cuts_priced", "group": "bond", "metric": "fed_path", "op": "<=", "threshold": -0.75, "unit": "pp",
     "name": {"zh": "2 年期收益率低于政策利率 ≥ 0.75 个百分点", "en": "2-year yield ≥ 0.75 points below the policy rate"},
     "history": {"zh": "2001、2007、2019 年降息周期前出现；2023–24 年也出现过但未衰退", "en": "Seen ahead of the 2001, 2007 and 2019 cutting cycles; also in 2023–24 without a recession"}},
    # 股市
    {"key": "valuation_extreme", "group": "stock", "metric": "buffett_pct", "op": ">=", "threshold": 95, "unit": "%",
     "name": {"zh": "整体估值处于 1952 年以来 95% 分位以上", "en": "Overall valuation above the 95th percentile since 1952"},
     "history": {"zh": "2000 年初、2021 年底都在此区间；估值高不决定何时下跌，但决定跌起来有多深", "en": "Early 2000 and late 2021 were both up here; high valuation does not time a fall, but it sets how deep one can go"}},
    {"key": "below_200d", "group": "stock", "metric": "spx_vs_200d", "op": "<", "threshold": 0, "unit": "%",
     "name": {"zh": "标普 500 跌破 200 日均线", "en": "S&P 500 below its 200-day average"},
     "history": {"zh": "2000、2007 年熊市开始前后跌破；也常有假信号", "en": "Broke below around the start of the 2000 and 2007 bear markets; false signals are common too"}},
    {"key": "bear", "group": "stock", "metric": "spx_drawdown", "op": "<=", "threshold": -20, "unit": "%",
     "name": {"zh": "标普 500 较高点回撤 ≥ 20%（熊市）", "en": "S&P 500 ≥ 20% off its high (bear market)"},
     "history": {"zh": "2000–02 年 −49%，2007–09 年 −57%，2022 年 −25%", "en": "−49% in 2000–02, −57% in 2007–09, −25% in 2022"}},
    {"key": "narrow", "group": "stock", "metric": "breadth", "op": "<=", "threshold": -5, "unit": "%",
     "name": {"zh": "等权落后市值加权 ≥ 5%（52 周）", "en": "Equal-weight trails cap-weight by ≥ 5% (52 weeks)"},
     "history": {"zh": "1999、2023–24 年行情集中在少数巨头", "en": "Gains were concentrated in a few giants in 1999 and 2023–24"}},
    {"key": "panic", "group": "stock", "metric": "vix", "op": ">=", "threshold": 30, "unit": "pt",
     "name": {"zh": "VIX ≥ 30", "en": "VIX ≥ 30"},
     "history": {"zh": "2008、2020、2022 年及 2025 年 4 月关税冲击时越过", "en": "Crossed in 2008, 2020, 2022 and during the April 2025 tariff shock"}},
    # 实体经济
    {"key": "sahm", "group": "real", "metric": "sahm", "op": ">=", "threshold": 0.5, "unit": "pp",
     "name": {"zh": "萨姆规则 ≥ 0.5", "en": "Sahm rule ≥ 0.5"},
     "history": {"zh": "1970 年以来每次衰退都触发；2024 年 8 月触发但未衰退", "en": "Triggered in every recession since 1970; triggered in August 2024 without a recession"}},
    {"key": "claims_rising", "group": "real", "metric": "claims_vs_low", "op": ">=", "threshold": 20, "unit": "%",
     "name": {"zh": "初请 4 周均值较 52 周低点上升 ≥ 20%", "en": "Claims 4-week average ≥ 20% above its 52-week low"},
     "history": {"zh": "2001、2008 年衰退初期出现", "en": "Seen early in the 2001 and 2008 recessions"}},
]

OPS = {"<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
       "==": lambda a, b: a == b}

# 解读：亮灯数与组合 → 一句话读数（判断，不计分）
READINGS = [
    {"key": "calm", "max_total": 2,
     "text": {"zh": "大部分预警未亮：债市、股市与就业都没有给出危机前夜的典型组合。", "en": "Most warnings are off: bonds, stocks and jobs show none of the usual pre-crisis combination."}},
    {"key": "watch", "max_total": 5,
     "text": {"zh": "局部亮灯：有压力，但还没有形成「信用走阔 + 股市破位 + 就业转弱」的组合。", "en": "Some lights on: there is strain, but not yet the combination of wider credit, broken stock trends and weaker jobs."}},
    {"key": "warning", "max_total": 9,
     "text": {"zh": "多处亮灯：开始接近历史上衰退或熊市前的组合，关键看实体经济一组是否跟上。", "en": "Many lights on: closer to the mix seen before past recessions or bear markets; the key is whether the real-economy group follows."}},
    {"key": "alarm", "max_total": 999,
     "text": {"zh": "大面积亮灯：与 2001、2008 年危机初期的组合相似。", "en": "Widespread warnings: similar to the mix early in the 2001 and 2008 crises."}},
]

# 已规划、尚未接入的数据：页面如实列出，不用其他数据填补
PENDING = [
    {"name": {"zh": "标普 500 远期市盈率与盈利预期修正", "en": "S&P 500 forward P/E and earnings revisions"},
     "reason": {"zh": "没有可免费、稳定获取的公开数据源（FactSet、LSEG 等为付费数据）。", "en": "No free, stable public feed (FactSet, LSEG and the like are paid)."}},
    {"name": {"zh": "周期调整市盈率 CAPE（Shiller）", "en": "Cyclically adjusted P/E (Shiller CAPE)"},
     "url": "https://shillerdata.com/",
     "reason": {"zh": "数据文件地址不固定，待找到稳定的下载入口。", "en": "The data file has no fixed address yet; waiting for a stable download link."}},
    {"name": {"zh": "ACM 期限溢价（纽约联储）", "en": "ACM term premium (New York Fed)"},
     "url": "https://www.newyorkfed.org/research/data_indicators/term-premia-tabs",
     "reason": {"zh": "发布为 Excel 文件，待解析；暂用 Kim-Wright 估计。", "en": "Published as an Excel file still to be parsed; the Kim-Wright estimate is used for now."}},
]


def variable(var_id):
    return next(item for item in VARIABLES if item["id"] == var_id)

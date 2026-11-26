"""Reference resolvers and the site's own value tables for /seeking-alpha/*.

ONE param per input: each resolver takes the bare form OR the seekingalpha.com
link of the same record and returns what the site's API is asked for. They
raise ValueError with a message for the caller (RefField answers 400 with it).

  symbol         AAPL, brk.b, shop:ca, btc-usd  |  https://seekingalpha.com/symbol/AAPL[/…]   -> "aapl"
  news           4675784                        |  https://seekingalpha.com/news/4675784-…    -> "4675784"
  article        4970829                        |  https://seekingalpha.com/article/4970829-… -> "4970829"
  press release  20740474                       |  https://seekingalpha.com/pr/20740474-…     -> "20740474"
  filing         310343945                      |  https://seekingalpha.com/filing/310343945  -> "310343945"
  author         yiannis-zourmpanos             |  https://seekingalpha.com/author/<slug>     -> the slug

The category tables are the links of the site's own pages (/market-news and
/latest-articles, read 2026-11-26); every value was asked once that day and
answered rows. A news category is sent as market-news::<slug>, an article
category as <section>::<slug> (the link with "/" written "::").
"""
import re
from urllib.parse import unquote, urlparse

SITE = "https://seekingalpha.com"

MAX_QUOTE_SYMBOLS = 100     # real_time_quotes?sa_slugs=: 100 tickers answered in one call (2026-11-26)
MAX_METRIC_SYMBOLS = 100    # metrics?filter[slugs]=: 100 answered in one call
MAX_HISTORY_SYMBOLS = 10    # the site's own message: "filter[ticker][slug] cannot have length greater than 10"
MAX_ESTIMATE_SYMBOLS = 10   # symbol_data/estimates?ticker_ids=: 10 answered in one call

_SYMBOL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-:_]{0,24}$")
_AUTHOR_RE = re.compile(r"^[a-z0-9][a-z0-9\-_.]{0,99}$")
_ID_RE = re.compile(r"^[0-9]{1,15}$")


def _site_path(value):
    """The path of a seekingalpha.com link, or None when `value` is no link.
    ValueError for a link of another site."""
    if not re.match(r"^(https?:)?//", value, re.I):
        if not re.match(r"^(www\.)?seekingalpha\.com/", value, re.I):
            return None
        value = "https://" + value
    elif value.startswith("//"):
        value = "https:" + value
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if host != "seekingalpha.com" and not host.endswith(".seekingalpha.com"):
        raise ValueError("Must be a seekingalpha.com link.")
    return unquote(parsed.path or "/")


def resolve_symbol(value):
    """A ticker or a seekingalpha.com symbol link -> the site's slug (lower case)."""
    value = (value or "").strip()
    path = _site_path(value)
    if path is not None:
        match = re.match(r"^/symbol/([^/]+)", path)
        if not match:
            raise ValueError("Must be a ticker (AAPL) or a symbol link (https://seekingalpha.com/symbol/AAPL).")
        value = match.group(1)
    if not _SYMBOL_RE.match(value):
        raise ValueError("Must be a ticker (AAPL, BRK.B, SHOP:CA, BTC-USD) or a symbol link "
                         "(https://seekingalpha.com/symbol/AAPL).")
    return value.lower()


def symbols_resolver(limit):
    """A resolver for a comma-separated list of 1 to `limit` tickers or symbol
    links -> the list of slugs, in the caller's order, each once."""
    def resolve(value):
        parts = [part.strip() for part in (value or "").split(",") if part.strip()]
        if not parts:
            raise ValueError("Give at least one ticker.")
        slugs = []
        for part in parts:
            slug = resolve_symbol(part)
            if slug not in slugs:
                slugs.append(slug)
        if len(slugs) > limit:
            raise ValueError(f"At most {limit} tickers in one call.")
        return slugs
    return resolve


def _record_resolver(segment, what, example):
    link_re = re.compile(rf"^/{segment}/([0-9]{{1,15}})(?:[-/]|$)")

    def resolve(value):
        value = (value or "").strip()
        if _ID_RE.match(value):
            return value
        path = _site_path(value)
        match = link_re.match(path) if path is not None else None
        if not match:
            raise ValueError(f"Must be {what} id ({example}) or its link (https://seekingalpha.com/{segment}/{example}-…).")
        return match.group(1)
    return resolve


resolve_news = _record_resolver("news", "a news", "4675784")
resolve_article = _record_resolver("article", "an article", "4970829")
resolve_press_release = _record_resolver("pr", "a press release", "20740474")
resolve_filing = _record_resolver("filing", "a filing", "310343945")


def resolve_author(value):
    """An author slug or a seekingalpha.com author link -> the slug."""
    value = (value or "").strip()
    path = _site_path(value)
    if path is not None:
        match = re.match(r"^/author/([^/]+)", path)
        if not match:
            raise ValueError("Must be an author slug (sa-transcripts) or an author link "
                             "(https://seekingalpha.com/author/sa-transcripts).")
        value = match.group(1)
    value = value.lower()
    if not _AUTHOR_RE.match(value):
        raise ValueError("Must be an author slug (sa-transcripts) or an author link "
                         "(https://seekingalpha.com/author/sa-transcripts).")
    return value


# ---- links -----------------------------------------------------------------------------

def site_link(path):
    """A path of the site ("/news/1-x") -> its full link; a full link as it is; None for nothing."""
    if not path or not isinstance(path, str):
        return None
    if path.startswith(("http://", "https://")):
        return path
    return SITE + (path if path.startswith("/") else "/" + path)


def symbol_link(slug):
    return f"{SITE}/symbol/{str(slug).upper()}" if slug else None


def author_link(slug):
    return f"{SITE}/author/{slug}" if slug else None


# ---- categories ------------------------------------------------------------------------

NEWS_CATEGORIES = (
    "all", "top-news", "trending", "on-the-move", "market-pulse", "notable-calls", "earnings", "guidance", "m-a",
    "ipos", "spacs", "buybacks", "issuance", "dividend-stocks", "dividend-funds", "reits", "mlps", "technology",
    "ai-tech-stocks", "magnificent-7-stocks", "energy", "nuclear", "healthcare", "biotech-stocks", "weight-loss-stocks",
    "financials", "consumer", "electric-vehicles", "defense", "commodities", "gold", "cryptocurrency", "global",
    "us-economy", "interest-rates-stocks", "jobs-employment", "politics", "budget-regulation", "tariffs",
    "graphical-news", "sa-spotlight",
)
# The news of one symbol has its own three filters (the "All Types" control of /symbol/<T>/news).
SYMBOL_NEWS_CATEGORIES = {"dividends": "dividend_news", "earnings": "earnings_news", "m-a": "m_n_a_news"}

ARTICLE_CATEGORIES = (
    "latest-articles",
    "stock-ideas", "stock-ideas/long-ideas", "stock-ideas/quick-picks", "stock-ideas/ipos", "stock-ideas/technology",
    "stock-ideas/ai-tech-stocks", "stock-ideas/magnificent-7-stocks", "stock-ideas/communication-services",
    "stock-ideas/healthcare", "stock-ideas/biotech", "stock-ideas/weight-loss", "stock-ideas/financial",
    "stock-ideas/real-estate", "stock-ideas/energy", "stock-ideas/utilities", "stock-ideas/basic-materials",
    "stock-ideas/industrial-goods", "stock-ideas/aerospace-and-defense", "stock-ideas/consumer-goods",
    "stock-ideas/consumer-staples", "stock-ideas/electric-vehicles", "stock-ideas/interest-rates", "stock-ideas/tariffs",
    "market-outlook", "market-outlook/todays-market", "market-outlook/us-economy", "market-outlook/commodities",
    "market-outlook/gold-and-precious-metals", "market-outlook/cryptocurrency", "market-outlook/forex",
    "dividends", "dividends/dividend-ideas", "dividends/dividend-quick-picks", "dividends/dividend-strategy",
    "dividends/reits",
    "etfs-and-funds", "etfs-and-funds/etf-analysis", "etfs-and-funds/closed-end-funds", "etfs-and-funds/mutual-funds",
    "investing-strategy", "investing-strategy/portfolio-strategy", "investing-strategy/retirement",
    "investing-strategy/bonds", "investing-strategy/fixed-income",
)
TRANSCRIPTS_CATEGORY = "earnings/earnings-call-transcripts"


def _category_value(value):
    """The caller's category as the site writes its link path, without the first slash."""
    value = (value or "").strip()
    path = _site_path(value)
    if path is not None:
        value = path
    return value.strip("/").replace("::", "/").lower()


def resolve_news_category(value):
    """`technology`, `market-news/technology` or https://seekingalpha.com/market-news/technology -> "technology"."""
    slug = _category_value(value)
    if slug.startswith("market-news/"):
        slug = slug[len("market-news/"):]
    elif slug == "market-news":
        slug = "all"
    if slug not in NEWS_CATEGORIES and slug not in SYMBOL_NEWS_CATEGORIES:
        raise ValueError("Unknown news category. One of: " + ", ".join(NEWS_CATEGORIES) + ".")
    return slug


def resolve_article_category(value):
    """`stock-ideas/technology`, `stock-ideas::technology` or the section's link -> "stock-ideas/technology"."""
    slug = _category_value(value)
    if slug not in ARTICLE_CATEGORIES:
        raise ValueError("Unknown article category. One of: " + ", ".join(ARTICLE_CATEGORIES) + ".")
    return slug


def news_category_token(slug):
    return "market-news::" + slug


def article_category_token(slug):
    return slug.replace("/", "::")


# ---- choices ---------------------------------------------------------------------------

# The "Select Ratings" control of /symbol/<T>/analysis sends these numbers.
ARTICLE_RATINGS = {"strong_buy": "0", "buy": "1", "hold": "2", "sell": "3", "strong_sell": "4"}
# What the article's own rating object says (its `type`), in the same words as the filter.
SENTIMENT_NAMES = {"very_bullish": "strong_buy", "bullish": "buy", "neutral": "hold", "bearish": "sell",
                   "very_bearish": "strong_sell"}

FILING_CATEGORIES = ("all", "financials", "news", "proxies", "ownership", "other")
STATEMENTS = {"income": "income-statement", "balance_sheet": "balance-sheet", "cash_flow": "cash-flow-statement"}
STATEMENT_PERIODS = ("annual", "quarterly", "ttm")
ESTIMATE_PERIODS = ("annual", "quarterly")
CHART_PERIODS = ("1D", "5D", "1M", "6M", "YTD", "1Y", "5Y", "10Y", "MAX")
HEADLINE_PERIODS = ("all", "day", "week", "month", "quarter")
SORT_ORDERS = {"oldest": "as_of_date", "newest": "-as_of_date"}

# Every metric the site's own pages ask `metrics` for (the summary, valuation, dividend and momentum
# tabs of a stock and of an ETF, read 2026-11-26).
METRIC_FIELDS = (
    "altman_z_score", "analysts_down", "analysts_up", "avg_daily_share_volume_3m", "beta24", "beta60",
    "cash_flow_per_share", "cash_from_investing", "cash_from_operations_as_reported", "cash_per_share", "current_ratio",
    "day_end_nav", "days_to_cover", "debt_eq", "diluted_eps", "diluted_eps_3y_cagr", "diluted_eps_growth",
    "div_distribution", "div_grow_rate5", "div_pay_date", "div_rate_fwd", "div_rate_ttm", "div_yield_fwd",
    "dividend_growth", "dividend_yield", "ebit_margin", "ebitda", "ev_12m_sales_ratio", "ev_ebit", "ev_ebit_fy1",
    "ev_ebitda", "ev_ebitda_fy1", "ev_sales_fy1", "expense_ratio", "gross_margin", "gross_profit", "impliedmarketcap",
    "last_div_date", "last_price_vs_sma_10d", "last_price_vs_sma_200d", "last_price_vs_sma_50d",
    "levered_free_cash_flow", "levered_free_cash_flow_yoy", "marketcap", "momentum_12m", "momentum_3m", "momentum_6m",
    "momentum_9m", "net_assets", "net_income", "net_margin", "other_cap_struct", "payout_ratio", "pb_fy1_ratio",
    "pb_ratio", "pe_gaap_fy1", "pe_nongaap", "pe_nongaap_fy1", "pe_ratio", "peg_gaap", "peg_nongaap_fy1",
    "price_cf_ratio", "price_cf_ratio_fy1", "price_high_52w", "price_low_52w", "price_return_1y", "price_return_3m",
    "price_return_6m", "price_return_9m", "ps_ratio", "ps_ratio_fy1", "quick_ratio", "return_on_avg_tot_assets",
    "revenue_growth", "revenue_growth3", "revenue_per_share", "rtn_on_common_equity", "share_class_net_assets",
    "shares", "shares_short", "short_interest_shares_outstanding", "sma_10d", "sma_200d", "sma_50d", "tev",
    "total_cash", "total_debt", "total_revenue", "turnover_ratio", "unannualized_turnover_ratio",
    "unlevered_free_cash_flow", "weighting_top_ten_holdings",
)

# Every field `symbol_data` is asked for (the fields its own pages name, 2026-11-26).
SYMBOL_DATA_FIELDS = (
    "longDesc", "aiDescription", "fundProfile", "inceptionDate", "indexFund", "prospectusPrimaryBenchmark",
    "numNetHoldings", "topTen", "stockHoldings", "bondHoldings", "divYield", "divYieldFwd", "dividendCagrs",
    "lastDivDate", "lastQuarterAnnounceDate", "releaseTime", "peRatioFwd", "lastClosePriceEarningsRatio",
    "estimateEps", "dilutedEpsExclExtraItmes", "estimateFfo", "ffoPerShareDiluted", "debtEq", "totDebtCap",
    "ltDebtEquity", "ltDebtCap", "totLiabTotAssets",
)

# Every item `symbol_data/estimates` is asked for.
ESTIMATE_ITEMS = (
    "eps_normalized_actual", "eps_normalized_consensus_low", "eps_normalized_consensus_mean",
    "eps_normalized_consensus_high", "eps_normalized_num_of_estimates", "eps_gaap_actual", "eps_gaap_consensus_mean",
    "ffo_actual", "ffo_consensus_mean", "revenue_actual", "revenue_consensus_low", "revenue_consensus_mean",
    "revenue_consensus_high", "revenue_num_of_estimates",
)
ESTIMATE_RELATIVE_PERIODS = tuple(range(-3, 12))    # what the estimates tab asks: 3 reported periods back, 11 ahead

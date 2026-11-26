"""Seeking Alpha transport: plain curl_cffi on the JSON API the site's own
pages call. No browser, no login, no cookie and no token.

Three hosts, all answering JSON:

  seekingalpha.com/api/v3            symbols, news, articles, transcripts, press releases, filings,
                                     authors, comments, both searches, the earnings calendar
  finance-api.seekingalpha.com       real_time_quotes, options/chain
  static.seekingalpha.com/cdn/…      lua_charts (price bars by period)

How the site treats a client (measured 2026-11-26, notes/config/seeking_alpha.md):

  * Its bot manager judges every call the CDN has not cached. A call it
    refuses answers HTTP 403 with a small JSON body (`appId`, `blockScript`).
  * The session is sent as config.SEEKING_ALPHA_IMPERSONATE (a mobile Chrome):
    the profile the site let in from every exit, where the desktop Chrome
    profile was refused on most.
  * One address answers 15 to 20 uncached calls, then is refused for more
    than 15 minutes, whatever the pace. So a session serves
    config.SEEKING_ALPHA_SESSION_CALLS calls and is replaced by a session on a
    fresh exit; a refused call drops its session and the retry leaves from
    the next exit of the ladder (config.SEEKING_ALPHA_EXIT, then
    config.SEEKING_ALPHA_FALLBACK_EXITS, one per try).
  * Nothing is carried from call to call: the cookie the site sets on an
    answer is dropped before the next one.

Every call is sent with the headers the site's own page sends it
(API_HEADERS / DATA_HEADERS below, from the captured requests) and a
`referer` naming the page that makes that call. The page sizes are the
page's own, so a list page is often answered from the CDN's cache.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  SeekingAlphaUpstreamError  transport failure / 5xx / unexpected body   retryable
  SeekingAlphaBlocked        403 / 429 / a page where JSON was expected   retryable
  SeekingAlphaBadRequest     the site rejected the parameters (400)       never retried
  SeekingAlphaNotFound       unknown symbol / id / author / category      never retried
"""
import threading
import time
from urllib.parse import quote

import config
import egress
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import sessions
from seeking_alpha import refs
from seeking_alpha.refs import SITE

API = SITE + "/api/v3"
FINANCE_API = "https://finance-api.seekingalpha.com"
CHARTS = "https://static.seekingalpha.com/cdn/finance-api/lua_charts"

API_TIMEOUT = 25
HISTORY_TIMEOUT = 45      # 30 years of daily prices is a 2 MB answer

# The page sizes the site's own pages ask for.
SYMBOL_LIST_SIZE = 40     # /symbol/<T>/news, /analysis, /press-releases, /sec-filings, /earnings/transcripts
NEWS_LIST_SIZE = 25       # /market-news/<category>
ARTICLES_LIST_SIZE = 40   # /latest-articles and the section pages
AUTHOR_LIST_SIZE = 40     # the author's article feed (the site caps a page at 50)
SEARCH_SIZE = 20          # both searches answer at most 20 rows a page
TRENDING_SIZE = 50        # news/trending and articles/trending
CALENDAR_SIZE = 50        # earnings_calendar/tickers
RATING_HISTORY_SIZE = 50  # rating/histories
COMMENTS_SIZE = 20        # comment ids asked in one comments call

# A call of seekingalpha.com/api/v3, as the page's own script sends it.
API_HEADERS = {
    "accept": "application/json",
    "priority": "u=1, i",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
}
# A call of the finance-api and static hosts.
DATA_HEADERS = {
    "accept": "*/*",
    "origin": SITE,
    "priority": "u=1, i",
    "referer": SITE + "/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-site",
}


class SeekingAlphaUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class SeekingAlphaBlocked(SeekingAlphaUpstreamError, Blocked):
    """403 / 429, or a page where JSON was expected — retryable on a fresh exit."""


class SeekingAlphaBadRequest(BadRequest):
    """The site rejected the parameters (HTTP 400) — never retried."""


class SeekingAlphaNotFound(NotFound):
    """No such symbol, record, author or category — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread and exit (a curl handle must not be
# shared across threads), with the number of calls it has served.
_local = threading.local()


def _ladder():
    """The exits of a call, one per try."""
    return (config.SEEKING_ALPHA_EXIT,) + tuple(config.SEEKING_ALPHA_FALLBACK_EXITS)


def _exit_name(attempt):
    ladder = _ladder()
    return ladder[min(attempt, len(ladder) - 1)] or "direct"


def _uses():
    uses = getattr(_local, "uses", None)
    if uses is None:
        uses = _local.uses = {}
    return uses


def _drop_session(exit_name):
    """Close the thread's session on `exit_name`: the next call takes a fresh exit."""
    sessions.drop_keyed(sessions.thread_store(_local), exit_name)
    _uses().pop(exit_name, None)


def _session(exit_name):
    """The thread's session on `exit_name`, replaced once it has served its calls."""
    uses = _uses()
    if uses.get(exit_name, 0) >= config.SEEKING_ALPHA_SESSION_CALLS:
        _drop_session(exit_name)
    sess = sessions.keyed(
        sessions.thread_store(_local), exit_name,
        lambda: egress.exit_session(exit_name, impersonate=config.SEEKING_ALPHA_IMPERSONATE),
        len(_ladder()) + 1)
    uses[exit_name] = uses.get(exit_name, 0) + 1
    return sess


def _retrying(fn):
    """fn(exit_name) with up to config.SEEKING_ALPHA_TRIES tries, each on the
    next exit of the ladder. Only SeekingAlphaUpstreamError (Blocked
    included) is retried, after its session is dropped; NotFound and
    BadRequest surface at once."""
    last = None
    for attempt in range(config.SEEKING_ALPHA_TRIES):
        exit_name = _exit_name(attempt)
        try:
            return fn(exit_name)
        except SeekingAlphaUpstreamError as e:
            last = e
            print(f"seeking-alpha: try {attempt + 1} of {config.SEEKING_ALPHA_TRIES} on the {exit_name} exit failed: {e}")
            _drop_session(exit_name)
            if attempt + 1 < config.SEEKING_ALPHA_TRIES:
                time.sleep(config.SEEKING_ALPHA_RETRY_BACKOFF * (attempt + 1))
    raise last


# ---- one request ---------------------------------------------------------------------

def query_string(pairs):
    """[(key, value), …] -> the query as the page writes it: keys as they are
    (`filter[since]`, `comment_ids[]`), values percent-encoded (a comma is
    %2C). A pair whose value is None is left out."""
    return "&".join(f"{key}={quote(str(value), safe='')}" for key, value in pairs if value is not None)


def _error_detail(resp):
    """The first message of the API's {"errors": [{detail, title}]} body."""
    try:
        error = resp.json()["errors"][0]
        return str(error.get("detail") or error.get("title") or "")[:200]
    except Exception:
        return ""


def _classify(resp, label):
    """A 200 passes. The bot manager's 403 and a 429 -> Blocked; the API's own
    404 -> NotFound; its 400 -> BadRequest with its message; a 403 that asks
    for a signed-in user -> NotFound for the caller (nothing public is
    there); anything else -> upstream error."""
    status = resp.status_code
    if status == 200:
        return
    if status == 404:
        raise SeekingAlphaNotFound(f"{label} not found")
    if status == 400:
        raise SeekingAlphaBadRequest(_error_detail(resp) or f"the site rejected {label}")
    if status in (401, 403, 429):
        raise SeekingAlphaBlocked(f"HTTP {status} for {label}")
    raise SeekingAlphaUpstreamError(f"HTTP {status} for {label}")


def _get(url, headers, label, timeout=API_TIMEOUT):
    """GET -> the decoded JSON (an object or a list)."""
    def once(exit_name):
        sess = _session(exit_name)
        try:
            resp = sess.get(url, headers=headers, timeout=timeout)
        except Exception as e:
            raise SeekingAlphaUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        finally:
            try:
                sess.cookies.clear()      # nothing is carried to the next call
            except Exception:
                pass
        _classify(resp, label)
        try:
            payload = resp.json()
        except Exception:
            raise SeekingAlphaBlocked(f"non-JSON answer for {label}: {resp.text[:120]!r}")
        if not isinstance(payload, (dict, list)):
            raise SeekingAlphaUpstreamError(f"unexpected payload for {label}: {resp.text[:120]!r}")
        return payload
    return _retrying(once)


def _api(path, pairs, referer, label, timeout=API_TIMEOUT):
    query = query_string(pairs)
    return _get(f"{API}/{path}" + (f"?{query}" if query else ""), {**API_HEADERS, "referer": SITE + referer}, label, timeout)


def _data(url, pairs, label, timeout=API_TIMEOUT):
    return _get(url + "?" + query_string(pairs), DATA_HEADERS, label, timeout)


def _page(size, number):
    return [("page[size]", size), ("page[number]", number)]


def _symbol_page(slug, tab=""):
    return f"/symbol/{slug.upper()}" + (f"/{tab}" if tab else "")


# ---- symbols -------------------------------------------------------------------------

def fetch_symbol(slug):
    """The symbol's record with its sector, industry and company information. Unknown: 404."""
    return _api(f"symbols/{slug}", [], _symbol_page(slug), f"symbol {slug}")


def fetch_symbol_data(slugs):
    """The fund profile, holdings, dividend and valuation fields of up to 100
    symbols. An unknown symbol comes back with every field null."""
    pairs = [("fields[]", name) for name in refs.SYMBOL_DATA_FIELDS] + [("slugs", ",".join(slugs))]
    return _api("symbol_data", pairs, _symbol_page(slugs[0]), "symbol data")


def fetch_tickers(slugs):
    """The ticker records (numeric id included) of up to 100 symbols; unknown ones are left out."""
    pairs = [("filter[slugs]", ",".join(slugs)), ("include[gics]", "true"), ("lang", "en"), ("per_page", 100)]
    return _api("tickers", pairs, _symbol_page(slugs[0]), "tickers")


def fetch_quotes(slugs):
    """Real-time quotes of up to 100 symbols; unknown ones are left out."""
    return _data(FINANCE_API + "/real_time_quotes", [("sa_slugs", ",".join(slugs))], "quotes")


def fetch_history(slugs, start, end, sort):
    """Daily prices of up to 10 symbols between two dates. An unknown symbol answers no rows."""
    pairs = [("filter[ticker][slug]", ",".join(slugs)), ("filter[as_of_date][gte]", start),
             ("filter[as_of_date][lte]", end), ("sort", sort)]
    return _api("historical_prices", pairs, _symbol_page(slugs[0], "historical-price-quotes"), "price history",
                timeout=HISTORY_TIMEOUT)


def fetch_chart(ticker_id, period):
    """The price bars of one period (1D … MAX) by numeric ticker id."""
    return _data(CHARTS, [("period", period), ("ticker_id", ticker_id)], f"chart {ticker_id}")


def fetch_dividends(slug, years=None, by_year=False):
    pairs = [("group_by", "year" if by_year else None), ("sort", None if by_year else "-date"), ("years", years)]
    return _api(f"symbols/{slug}/dividend_history", pairs, _symbol_page(slug, "dividends/history"), f"dividends of {slug}")


def fetch_splits(slug):
    return _api(f"symbols/{slug}/splits", [], _symbol_page(slug, "dividends/history"), f"splits of {slug}")


def fetch_financials(slug, statement, period, currency):
    pairs = [("lang", "en"), ("period_type", period), ("statement_type", statement), ("target_currency", currency)]
    return _api(f"symbols/{slug}/fundamentals_metrics", pairs, _symbol_page(slug, statement), f"financials of {slug}")


def fetch_estimates(ticker_ids, period, slug):
    """EPS, FFO and revenue estimates of up to 10 ticker ids."""
    pairs = [("estimates_data_items", ",".join(refs.ESTIMATE_ITEMS)), ("period_type", period),
             ("relative_periods", ",".join(str(n) for n in refs.ESTIMATE_RELATIVE_PERIODS)),
             ("ticker_ids", ",".join(str(i) for i in ticker_ids))]
    return _api("symbol_data/estimates", pairs, _symbol_page(slug, "earnings/estimates"), "estimates")


def fetch_earnings_date(slug):
    """The next earnings report of ONE symbol ({"AAPL": {release_date, release_time}})."""
    return _api("symbol_data/estimated_earning_announces", [("slug", slug)], _symbol_page(slug, "earnings/estimates"),
                f"earnings date of {slug}")


def fetch_rating_periods(slug):
    """The ratings today, 3 and 6 months ago."""
    pairs = [("filter[periods][]", 0), ("filter[periods][]", 3), ("filter[periods][]", 6)]
    return _api(f"symbols/{slug.upper()}/rating/periods", pairs, _symbol_page(slug, "ratings/quant-ratings"),
                f"ratings of {slug}")


def fetch_rating_history(slug, page):
    return _api(f"symbols/{slug}/rating/histories", [("page[number]", page)], _symbol_page(slug, "ratings/quant-ratings"),
                f"rating history of {slug}")


def fetch_metrics(slugs, fields):
    pairs = [("filter[fields]", ",".join(sorted(fields))), ("filter[slugs]", ",".join(sorted(slugs))), ("minified", "false")]
    return _api("metrics", pairs, _symbol_page(slugs[0], "valuation/metrics"), "metrics")


def fetch_shares(slug):
    return _api(f"symbols/{slug}/shares", [], _symbol_page(slug, "ownership"), f"ownership of {slug}")


def fetch_insiders(slug):
    return _api(f"symbols/{slug}/insiders_sell_buy", [], _symbol_page(slug), f"insider trades of {slug}")


def fetch_similar(slug):
    return _api(f"symbols/{slug}/suggested", [("source_type", "similarities"), ("variation", "ds_v2")],
                _symbol_page(slug), f"similar symbols of {slug}")


def fetch_also_followed(slug):
    return _api(f"symbols/{slug}/people_also_follow", [], _symbol_page(slug), f"also followed with {slug}")


def fetch_invested_etfs(slug):
    return _api(f"symbols/{slug}/invested_etfs", [], _symbol_page(slug), f"ETFs holding {slug}")


def fetch_option_expirations(slug):
    return _api(f"symbols/{slug.upper()}/option_expirations", [], _symbol_page(slug, "options"), f"option dates of {slug}")


def fetch_option_chain(ticker_id, expiration):
    """Every contract of one expiration date (YYYY-MM-DD); a date without contracts answers none."""
    return _data(FINANCE_API + "/options/chain", [("expiration_date", expiration), ("ticker_id", ticker_id)],
                 f"option chain {ticker_id}")


def fetch_filings(slug, category, page):
    pairs = [("filter[filing_category]", category), ("include", "formType"), ("isMounting", "true"), ("lang", "en"),
             *_page(SYMBOL_LIST_SIZE, page)]
    return _api(f"symbols/{slug}/sec-filings", pairs, _symbol_page(slug, "sec-filings"), f"filings of {slug}")


def fetch_filing(filing_id):
    return _api(f"filings/{filing_id}", [], f"/filing/{filing_id}", f"filing {filing_id}")


# ---- lists of news, articles, transcripts and press releases ---------------------------

_SYMBOL_LISTS = {
    # kind: (the API's path word, the page's tab, what the page asks to be included, its extra filter)
    "news": ("news", "news", "author,primaryTickers,secondaryTickers,sentiments,otherTags", None),
    "analysis": ("analysis", "analysis", "author,primaryTickers,secondaryTickers,sentiments", None),
    "transcripts": ("transcripts", "earnings/transcripts", "author,primaryTickers,secondaryTickers", ("filter[only]", "transcripts")),
    "press_releases": ("press-releases", "press-releases", "author,primaryTickers,secondaryTickers,sentiments",
                       ("filter[only]", "press_releases")),
}


def fetch_symbol_list(slug, kind, page, until=0, category=None, rating=None):
    """One page (40 rows) of a symbol's news, analysis, transcripts or press
    releases, newest first. `until` is unix seconds (0 = now), `category`
    one of the symbol-news tokens, `rating` an article-rating number."""
    word, tab, include, only = _SYMBOL_LISTS[kind]
    pairs = [("filter[since]", 0), ("filter[until]", until or 0), ("filter[category]", category),
             ("filter[sentiments][]", rating), *([only] if only else []), ("id", slug), ("include", include),
             ("isMounting", "true"), ("lang", "en"), *_page(SYMBOL_LIST_SIZE, page)]
    return _api(f"symbols/{slug}/{word}", pairs, _symbol_page(slug, tab), f"{kind} of {slug}")


def fetch_news_list(category, page, until=0):
    """One page (25 rows) of a market-news category. The list answers no author."""
    pairs = [("filter[category]", refs.news_category_token(category)), ("filter[since]", 0), ("filter[until]", until or 0),
             ("include", "primaryTickers,secondaryTickers"), ("isMounting", "true"), ("lang", "en"),
             *_page(NEWS_LIST_SIZE, page)]
    return _api("news", pairs, "/market-news" + ("" if category == "all" else f"/{category}"), f"news category {category}")


def fetch_news_trending(page):
    pairs = [("include", "author"), ("page[number]", page if page > 1 else None)]
    return _api("news/trending", pairs, "/market-news/trending", "trending news")


def fetch_articles_list(category, page, until=0):
    """One page (40 rows) of an article section (refs.ARTICLE_CATEGORIES, or the transcripts list)."""
    pairs = [("filter[category]", refs.article_category_token(category)), ("filter[since]", 0), ("filter[until]", until or 0),
             ("include", "author,primaryTickers,secondaryTickers"), ("isMounting", "true"), ("lang", "en"),
             *_page(ARTICLES_LIST_SIZE, page)]
    return _api("articles", pairs, f"/{category}", f"article category {category}")


def fetch_articles_trending(page):
    pairs = [("fields[article]", "title,links,author"), ("fields[author]", "nick,image"), ("filter[category]", "latest-articles"),
             ("include", "author"), ("lang", "en"), ("page[number]", page), ("page[size]", TRENDING_SIZE)]
    return _api("articles/trending", pairs, "/latest-articles", "trending articles")


def fetch_author_articles(slug, page):
    """One page (40 rows) of an author's articles, newest first."""
    pairs = [("all[]", slug), ("include", "primaryTickers,secondaryTickers,sentiments"), ("models[]", "Article"),
             *_page(AUTHOR_LIST_SIZE, page)]
    return _api("feed", pairs, f"/author/{slug}", f"articles of {slug}")


# ---- one record ------------------------------------------------------------------------

def fetch_news(news_id):
    pairs = [("include", "author,primaryTickers,secondaryTickers,otherTags"), ("lang", "en")]
    return _api(f"news/{news_id}", pairs, f"/news/{news_id}", f"news {news_id}")


ARTICLE_INCLUDE = ("author,primaryTickers,secondaryTickers,otherTags,presentations,presentations.slides,"
                   "author.authorResearch,author.userBioTags,co_authors,promotedService,sentiments,co_authors.author_research")


def fetch_article(article_id):
    """An article or a transcript: the open part of its text, as a visitor
    who is not signed in and has used up the site's free reads gets it."""
    return _api(f"articles/{article_id}", [("include", ARTICLE_INCLUDE), ("lang", "en")], f"/article/{article_id}",
                f"article {article_id}")


def fetch_press_release(release_id):
    pairs = [("include", "acquireService,primaryTickers,secondaryTickers,otherTags"), ("lang", "en")]
    return _api(f"press_releases/{release_id}", pairs, f"/pr/{release_id}", f"press release {release_id}")


def fetch_author(slug):
    return _api(f"authors/{slug}", [("include", "authorResearch,userBioTags"), ("lang", "en")], f"/author/{slug}",
                f"author {slug}")


def fetch_author_symbols(slug):
    return _api(f"authors/{slug}/top_covered_symbols", [], f"/author/{slug}", f"top symbols of {slug}")


# ---- comments ----------------------------------------------------------------------------

_COMMENT_PATHS = {"news": ("news", "/news/"), "article": ("articles", "/article/")}


def fetch_comment_map(kind, record_id):
    """Every comment id of a news item or an article with its place in the
    thread (parent, top parent), newest thread first: one call."""
    word, page = _COMMENT_PATHS[kind]
    pairs = [("include", "user"), ("lang", "en"), ("sort", "-top_parent_id")]
    return _api(f"{word}/{record_id}/comment_maps", pairs, f"{page}{record_id}", f"comments of {kind} {record_id}")


def fetch_comments(kind, record_id, comment_ids):
    """The comments with these ids (text, likes, the commenter)."""
    word, page = _COMMENT_PATHS[kind]
    pairs = [("comment_ids[]", comment_id) for comment_id in comment_ids] + [("include", "user"), ("lang", "en"),
                                                                              ("sort", "-top_parent_id")]
    return _api(f"{word}/{record_id}/comments", pairs, f"{page}{record_id}", f"comments of {kind} {record_id}")


# ---- search and the calendar -----------------------------------------------------------

def fetch_search(query, kind, page):
    """One page (20 rows) of the site's search: kind is "symbols" or "people"."""
    pairs = [("filter[query]", query), ("filter[type]", kind), ("filter[list]", "all"), ("filter[period]", "all"),
             *_page(SEARCH_SIZE, page)]
    return _api("searches", pairs, "/search?" + query_string([("q", query), ("tab", kind)]), f"search {query!r}")


def fetch_headlines(query, period, page):
    """One page (20 rows) of the headline search: news and articles together."""
    pairs = [("filter[query]", query), ("filter[list]", "all"), ("filter[period]", period), *_page(SEARCH_SIZE, page)]
    return _api("searches/headlines", pairs, "/search?" + query_string([("q", query), ("tab", "headlines")]),
                f"headline search {query!r}")


def fetch_earnings_calendar(date, page):
    """One page (50 rows) of the companies reporting on a date (YYYY-MM-DD)."""
    pairs = [("filter[selected_date]", date), ("filter[with_rating]", "false"), ("filter[currency]", "USD"),
             ("page[number]", page if page > 1 else None)]
    return _api("earnings_calendar/tickers", pairs, "/earnings/earnings-calendar", f"earnings calendar {date}")

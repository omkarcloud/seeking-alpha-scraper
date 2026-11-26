"""The /seeking-alpha/* endpoint functions (route_glue's route_table calls
them with the schema's loaded kwargs).

Caching (cache.cached_call) sits here, on the upstream pieces as well as on
the answers:

  seeking_alpha.ticker_ids   slug -> numeric id, which the chart, the estimates and the options chain are
                             asked by; 30 days
  seeking_alpha.comment_map  every comment id of a record: each page of news/comments and
                             articles/comments is a slice of it
  seeking_alpha.article      an article or a transcript in full: articles/details serves both

The site gives one address 15 to 20 calls (fetch.py), so an endpoint asks
for as few upstream calls as its answer needs, and the ones it makes in
parallel run on a small pool whose threads keep their own sessions.
"""
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from functools import partial
from zoneinfo import ZoneInfo

import config
from cache import cached_call
from scraper_utils import fanout
from seeking_alpha import cache_config as ttl
from seeking_alpha import fetch, parsers, refs
from seeking_alpha.fetch import SeekingAlphaBadRequest, SeekingAlphaNotFound, SeekingAlphaUpstreamError

MAX_HEADLINE_PAGES = 1000       # page 1,001 of the headline search is empty whatever the total says (2026-11-26)

_pool = ThreadPoolExecutor(max_workers=config.SEEKING_ALPHA_WORKERS, thread_name_prefix="seeking-alpha")


def _parallel(*fns):
    return fanout.on_pool_caller_first(_pool, list(fns))


def _optional(fn, default=None):
    """An extra part of an answer: when the site keeps refusing it, the answer goes out without it."""
    return fanout.soft(fn, default, (SeekingAlphaUpstreamError, SeekingAlphaNotFound))


def _has_next(rows, per_page):
    """The pagination block of a list whose total the site does not publish."""
    return lambda page: {"page": page, "items_per_page": per_page, "has_next": len(rows) >= per_page,
                         "total_pages": None, "total_count": None}


def _until(day):
    """`until` (YYYY-MM-DD) -> the unix second that day ends in UTC; None -> 0 (now)."""
    if not day:
        return 0
    end = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=timezone.utc) + timedelta(days=1)
    return int(end.timestamp()) - 1


# ---- ticker ids ----------------------------------------------------------------------------

def _fetch_ticker_ids(symbols):
    return parsers.parse_ticker_ids(fetch.fetch_tickers(symbols.split(",")))


def _ticker_ids_ttl(data, found):
    """An id never changes, so a full answer is kept. One that misses an asked
    ticker is not stored: the site may list that ticker tomorrow, and a
    stored miss would answer 404 for it until the row ran out."""
    return ttl.TICKER_ID_CACHE if all(slug in found for slug in data["symbols"].split(",")) else None


def _ticker_ids(slugs):
    """{slug: numeric id} of the known ones among `slugs`."""
    return cached_call("seeking_alpha.ticker_ids", {"symbols": ",".join(sorted(slugs))}, _fetch_ticker_ids,
                       _ticker_ids_ttl)


def _ticker_id(slug):
    found = _ticker_ids([slug]).get(slug)
    if found is None:
        raise SeekingAlphaNotFound(f"symbol {slug.upper()} not found")
    return found


# ---- searches ------------------------------------------------------------------------------

def _symbols_search(query, page):
    rows = parsers.parse_symbol_search(fetch.fetch_search(query, "symbols", page))
    return {"query": query, "results": rows, "pagination": _has_next(rows, fetch.SEARCH_SIZE)(page)}


def symbols_search(**data):
    return cached_call("seeking_alpha.symbols_search", data, _symbols_search, ttl.SEARCH_CACHE)


def _authors_search(query, page):
    rows = parsers.parse_people_search(fetch.fetch_search(query, "people", page))
    return {"query": query, "results": rows, "pagination": _has_next(rows, fetch.SEARCH_SIZE)(page)}


def authors_search(**data):
    return cached_call("seeking_alpha.authors_search", data, _authors_search, ttl.SEARCH_CACHE)


def _headlines_search(query, period, page):
    rows, total = parsers.parse_headlines(fetch.fetch_headlines(query, period, page))
    pages = min(math.ceil(total / fetch.SEARCH_SIZE), MAX_HEADLINE_PAGES) if total is not None else None
    return {"query": query, "period": period, "results": rows,
            "pagination": {"page": page, "items_per_page": fetch.SEARCH_SIZE, "total_pages": pages, "total_count": total}}


def headlines_search(**data):
    return cached_call("seeking_alpha.headlines_search", data, _headlines_search, ttl.HEADLINES_CACHE)


# ---- symbols -------------------------------------------------------------------------------

def _symbol_details(symbol):
    record, data = _parallel(partial(fetch.fetch_symbol, symbol),
                             _optional(partial(fetch.fetch_symbol_data, [symbol])))
    return parsers.parse_symbol(record, data)


def symbol_details(**data):
    return cached_call("seeking_alpha.symbol", data, _symbol_details, ttl.SYMBOL_CACHE)


def _symbols_quote(symbols):
    try:
        quotes = parsers.parse_quotes(fetch.fetch_quotes(symbols))
    except SeekingAlphaBadRequest:      # the quote service answers 400 when it knows none of the tickers
        quotes = {}
    if not quotes:
        raise SeekingAlphaNotFound("no such symbol: " + ", ".join(slug.upper() for slug in symbols))
    return {"results": [quotes[slug] for slug in symbols if slug in quotes],
            "not_found": [slug.upper() for slug in symbols if slug not in quotes]}


def symbols_quote(**data):
    return cached_call("seeking_alpha.quote", data, _symbols_quote, ttl.QUOTE_CACHE)


def _symbols_history(symbols, start_date, end_date, order):
    end = end_date or date.today().isoformat()
    start = start_date or (datetime.strptime(end, "%Y-%m-%d").date() - timedelta(days=30)).isoformat()
    if start > end:
        raise SeekingAlphaBadRequest("start_date is after end_date")
    rows, first = parsers.parse_history(fetch.fetch_history(symbols, start, end, refs.SORT_ORDERS[order]))
    if not first:
        raise SeekingAlphaNotFound("no such symbol: " + ", ".join(slug.upper() for slug in symbols))
    return {
        "start_date": start, "end_date": end, "order": order,
        "symbols": [{"symbol": slug.upper(), "first_price_date": first[slug]} for slug in symbols if slug in first],
        "not_found": [slug.upper() for slug in symbols if slug not in first],
        "results": rows,
    }


def symbols_history(**data):
    return cached_call("seeking_alpha.history", data, _symbols_history, ttl.HISTORY_CACHE)


def _symbols_chart(symbol, period):
    try:
        bars = parsers.parse_chart(fetch.fetch_chart(_ticker_id(symbol), period))
    except SeekingAlphaNotFound:
        raise SeekingAlphaNotFound(f"no {period} chart for {symbol.upper()}")
    return {"symbol": symbol.upper(), "period": period, "timezone": "America/New_York", "results": bars}


def symbols_chart(**data):
    return cached_call("seeking_alpha.chart", data, _symbols_chart, ttl.CHART_CACHE)


def _symbols_dividends(symbol, years, group_by):
    if group_by == "year":
        rows = parsers.parse_dividends_by_year(fetch.fetch_dividends(symbol, years, by_year=True))
    else:
        rows = parsers.parse_dividends(fetch.fetch_dividends(symbol, years))
    return {"symbol": symbol.upper(), "years": years, "group_by": group_by, "results": rows}


def symbols_dividends(**data):
    return cached_call("seeking_alpha.dividends", data, _symbols_dividends, ttl.DIVIDENDS_CACHE)


def _symbols_splits(symbol):
    return {"symbol": symbol.upper(), "results": parsers.parse_splits(fetch.fetch_splits(symbol))}


def symbols_splits(**data):
    return cached_call("seeking_alpha.splits", data, _symbols_splits, ttl.SPLITS_CACHE)


_STATEMENT_NAMES = {token: name for name, token in refs.STATEMENTS.items()}


def _symbols_financials(symbol, statement, period, currency):
    sections = parsers.parse_financials(fetch.fetch_financials(symbol, statement, period, currency))
    return {"symbol": symbol.upper(), "statement": _STATEMENT_NAMES[statement], "period": period, "currency": currency,
            "sections": sections}


def symbols_financials(**data):
    return cached_call("seeking_alpha.financials", data, _symbols_financials, ttl.FINANCIALS_CACHE)


def _symbols_estimates(symbols, period):
    ids = _ticker_ids(symbols)
    known = [slug for slug in symbols if slug in ids]
    if not known:
        raise SeekingAlphaNotFound("no such symbol: " + ", ".join(slug.upper() for slug in symbols))
    answers = _parallel(partial(fetch.fetch_estimates, [ids[slug] for slug in known], period, known[0]),
                        *[_optional(partial(fetch.fetch_earnings_date, slug)) for slug in known])
    estimates, dates = answers[0], answers[1:]
    return {
        "period": period,
        "results": [{"symbol": slug.upper(), "next_earnings": parsers.parse_earnings_date(found),
                     "periods": parsers.parse_estimates(estimates, ids[slug])} for slug, found in zip(known, dates)],
        "not_found": [slug.upper() for slug in symbols if slug not in ids],
    }


def symbols_estimates(**data):
    return cached_call("seeking_alpha.estimates", data, _symbols_estimates, ttl.ESTIMATES_CACHE)


def _rating_periods(symbol):
    return parsers.parse_rating_periods(fetch.fetch_rating_periods(symbol))


def _rating_history(symbol, page):
    return parsers.parse_rating_history(fetch.fetch_rating_history(symbol, page))


def symbols_ratings(symbol, page):
    periods, history = _parallel(
        partial(cached_call, "seeking_alpha.rating_periods", {"symbol": symbol}, _rating_periods, ttl.RATINGS_CACHE),
        partial(cached_call, "seeking_alpha.rating_history", {"symbol": symbol, "page": page}, _rating_history,
                ttl.RATINGS_CACHE))
    if not periods and not history:
        _ticker_id(symbol)          # the rating calls answer an unknown ticker with nothing: 404 when there is no such symbol
    return {"symbol": symbol.upper(), "ratings": periods, "history": history,
            "pagination": _has_next(history, fetch.RATING_HISTORY_SIZE)(page)}


def _symbols_metrics(symbols, fields):
    names = fields or refs.METRIC_FIELDS
    found = parsers.parse_metrics(fetch.fetch_metrics(symbols, names))
    # The answer leaves a ticker out when it is unknown AND when it has none of the asked metrics
    # (expense_ratio asked of a stock): the ticker lookup tells the two apart.
    missing = [slug for slug in symbols if slug not in found]
    known = set(found) | set(_ticker_ids(missing) if missing else ())
    if not known:
        raise SeekingAlphaNotFound("no such symbol: " + ", ".join(slug.upper() for slug in symbols))
    return {"results": [{"symbol": slug.upper(), "metrics": {name: found.get(slug, {}).get(name) for name in names}}
                        for slug in symbols if slug in known],
            "not_found": [slug.upper() for slug in symbols if slug not in known]}


def symbols_metrics(**data):
    return cached_call("seeking_alpha.metrics", data, _symbols_metrics, ttl.METRICS_CACHE)


def _symbols_ownership(symbol):
    shares, insiders = _parallel(partial(fetch.fetch_shares, symbol), _optional(partial(fetch.fetch_insiders, symbol)))
    holders, total = parsers.parse_shares(shares)
    return {"symbol": symbol.upper(), "shares_outstanding": total, "holders": holders,
            "insider_trades": parsers.parse_insiders(insiders) if insiders is not None else None}


def symbols_ownership(**data):
    return cached_call("seeking_alpha.ownership", data, _symbols_ownership, ttl.OWNERSHIP_CACHE)


def _symbols_peers(symbol):
    similar, followed, etfs = _parallel(partial(fetch.fetch_similar, symbol),
                                        _optional(partial(fetch.fetch_also_followed, symbol)),
                                        _optional(partial(fetch.fetch_invested_etfs, symbol)))
    return {"symbol": symbol.upper(),
            "similar": parsers.parse_ticker_rows(similar),
            "also_followed": parsers.parse_ticker_rows(followed) if followed is not None else None,
            "etfs_holding": parsers.parse_ticker_rows(etfs) if etfs is not None else None}


def symbols_peers(**data):
    return cached_call("seeking_alpha.peers", data, _symbols_peers, ttl.PEERS_CACHE)


def _option_dates(symbol):
    return parsers.parse_option_expirations(fetch.fetch_option_expirations(symbol))


def _option_chain(ticker_id, expiration):
    return parsers.parse_option_chain(fetch.fetch_option_chain(ticker_id, expiration))


def symbols_options(symbol, expiration):
    dates = cached_call("seeking_alpha.option_dates", {"symbol": symbol}, _option_dates, ttl.OPTION_DATES_CACHE)
    if not dates:
        return {"symbol": symbol.upper(), "expirations": [], "expiration": None, "results": []}
    if expiration is None:
        today = date.today().isoformat()
        expiration = next((day for day in dates if day >= today), dates[-1])
    elif expiration not in dates:
        raise SeekingAlphaBadRequest(f"expiration {expiration} is not one of {symbol.upper()}'s option dates: "
                                     + ", ".join(dates[:12]) + (", …" if len(dates) > 12 else "") + ".")
    contracts = cached_call("seeking_alpha.option_chain", {"ticker_id": _ticker_id(symbol), "expiration": expiration},
                            _option_chain, ttl.OPTION_CHAIN_CACHE)
    return {"symbol": symbol.upper(), "expirations": dates, "expiration": expiration, "results": contracts}


def _symbols_filings(symbol, category, page):
    payload = fetch.fetch_filings(symbol, category, page)
    return {"symbol": symbol.upper(), "category": category, "results": parsers.parse_filings(payload),
            "pagination": parsers._page_meta(payload, page, fetch.SYMBOL_LIST_SIZE)}


def symbols_filings(**data):
    return cached_call("seeking_alpha.filings", data, _symbols_filings, ttl.FILINGS_CACHE)


def _filing_details(filing):
    return parsers.parse_filing(fetch.fetch_filing(filing))


def filing_details(**data):
    return cached_call("seeking_alpha.filing", data, _filing_details, ttl.FILING_CACHE)


# ---- lists ---------------------------------------------------------------------------------

def _symbol_list(kind, symbol, page, until=None, category=None, rating=None):
    payload = fetch.fetch_symbol_list(symbol, kind, page, until=_until(until), category=category, rating=rating)
    return parsers.parse_content_list(payload, page, fetch.SYMBOL_LIST_SIZE)


def _news_list(symbol, category, until, page):
    if symbol:
        rows, pagination = _symbol_list("news", symbol, page, until, refs.SYMBOL_NEWS_CATEGORIES.get(category))
    else:
        rows, pagination = parsers.parse_content_list(fetch.fetch_news_list(category or "all", page, _until(until)),
                                                      page, fetch.NEWS_LIST_SIZE)
    return {"symbol": symbol.upper() if symbol else None, "category": category or (None if symbol else "all"),
            "until": until, "results": rows, "pagination": pagination}


def news_list(**data):
    return cached_call("seeking_alpha.news_list", data, _news_list, ttl.LIST_CACHE)


def _news_trending(page):
    rows, pagination = parsers.parse_trending(fetch.fetch_news_trending(page), page, fetch.TRENDING_SIZE)
    return {"results": rows, "pagination": pagination}


def news_trending(**data):
    return cached_call("seeking_alpha.news_trending", data, _news_trending, ttl.TRENDING_CACHE)


def _articles_list(symbol, author, category, rating, until, page):
    if symbol:
        rows, pagination = _symbol_list("analysis", symbol, page, until, rating=refs.ARTICLE_RATINGS.get(rating))
    elif author:
        rows, pagination = parsers.parse_content_list(fetch.fetch_author_articles(author, page), page, fetch.AUTHOR_LIST_SIZE)
        if not rows and page == 1:
            fetch.fetch_author(author)      # the feed answers an unknown author with an empty list: 404 when there is none
        for row in rows:        # the feed names no author: every row is the asked one's
            row["author"] = {"id": None, "name": None, "slug": author, "link": refs.author_link(author), "image": None}
    else:
        category = category or "latest-articles"
        rows, pagination = parsers.parse_content_list(fetch.fetch_articles_list(category, page, _until(until)), page,
                                                      fetch.ARTICLES_LIST_SIZE)
    return {"symbol": symbol.upper() if symbol else None, "author": author, "category": None if symbol or author else category,
            "rating": rating, "until": until, "results": rows, "pagination": pagination}


def articles_list(**data):
    return cached_call("seeking_alpha.articles_list", data, _articles_list, ttl.LIST_CACHE)


def _articles_trending(page):
    rows, pagination = parsers.parse_trending(fetch.fetch_articles_trending(page), page, fetch.TRENDING_SIZE)
    return {"results": rows, "pagination": pagination}


def articles_trending(**data):
    return cached_call("seeking_alpha.articles_trending", data, _articles_trending, ttl.TRENDING_CACHE)


def _transcripts_list(symbol, until, page):
    if symbol:
        rows, pagination = _symbol_list("transcripts", symbol, page, until)
    else:
        rows, pagination = parsers.parse_content_list(
            fetch.fetch_articles_list(refs.TRANSCRIPTS_CATEGORY, page, _until(until)), page, fetch.ARTICLES_LIST_SIZE)
    return {"symbol": symbol.upper() if symbol else None, "until": until, "results": rows, "pagination": pagination}


def transcripts_list(**data):
    return cached_call("seeking_alpha.transcripts_list", data, _transcripts_list, ttl.LIST_CACHE)


def _press_releases_list(symbol, until, page):
    rows, pagination = _symbol_list("press_releases", symbol, page, until)
    return {"symbol": symbol.upper(), "until": until, "results": rows, "pagination": pagination}


def press_releases_list(**data):
    return cached_call("seeking_alpha.press_releases_list", data, _press_releases_list, ttl.LIST_CACHE)


# ---- one record ----------------------------------------------------------------------------

def _news_details(news):
    return parsers.parse_content(fetch.fetch_news(news))


def news_details(**data):
    return cached_call("seeking_alpha.news", data, _news_details, ttl.NEWS_CACHE)


def _article_details(article):
    return parsers.parse_content(fetch.fetch_article(article), audio=config.SEEKING_ALPHA_TRANSCRIPT_AUDIO)


def article_details(**data):
    return cached_call("seeking_alpha.article", data, _article_details, ttl.ARTICLE_CACHE)


def _press_release_details(press_release):
    return parsers.parse_content(fetch.fetch_press_release(press_release))


def press_release_details(**data):
    return cached_call("seeking_alpha.press_release", data, _press_release_details, ttl.PRESS_RELEASE_CACHE)


def _author_details(author):
    record, symbols = _parallel(partial(fetch.fetch_author, author), _optional(partial(fetch.fetch_author_symbols, author)))
    return parsers.parse_author(record, symbols)


def author_details(**data):
    return cached_call("seeking_alpha.author", data, _author_details, ttl.AUTHOR_CACHE)


# ---- comments ------------------------------------------------------------------------------

def _comment_map(kind, record):
    return parsers.parse_comment_map(fetch.fetch_comment_map(kind, record))


def _comment_page(kind, record, ids):
    return parsers.parse_comments(fetch.fetch_comments(kind, record, ids.split(",")))


def _comments(kind, record, page):
    """One page of a record's comments: the next 20 ids of its map (newest
    thread first, a reply right after its parent), asked in one call. A
    comment its author or the site removed is in the map and not in the
    answer, so a page may hold fewer than 20."""
    ids = cached_call("seeking_alpha.comment_map", {"kind": kind, "record": record}, _comment_map, ttl.COMMENTS_CACHE)
    size = fetch.COMMENTS_SIZE
    wanted = ids[(page - 1) * size: page * size]
    rows = cached_call("seeking_alpha.comments", {"kind": kind, "record": record, "ids": ",".join(wanted)},
                       _comment_page, ttl.COMMENTS_CACHE) if wanted else []
    order = {int(comment_id): position for position, comment_id in enumerate(wanted)}
    # The site may add a comment nobody asked for (a reply to the last asked one): it is the next
    # page's, so it is left out here and never served twice.
    rows = sorted((row for row in rows if row["id"] in order), key=lambda row: order[row["id"]])
    return {"id": int(record), "results": rows,
            "pagination": {"page": page, "items_per_page": size, "total_pages": math.ceil(len(ids) / size),
                           "total_count": len(ids)}}


def news_comments(news, page):
    return _comments("news", news, page)


def articles_comments(article, page):
    return _comments("article", article, page)


# ---- calendar ------------------------------------------------------------------------------

def _calendar_earnings(day, page):
    rows, pagination = parsers.parse_earnings_calendar(fetch.fetch_earnings_calendar(day, page), page, fetch.CALENDAR_SIZE)
    return {"date": day, "results": rows, "pagination": pagination}


def calendar_earnings(date=None, page=1):       # noqa: A002 - the public param is `date`
    day = date or datetime.now(ZoneInfo("America/New_York")).date().isoformat()      # the site's calendar runs on New York days
    return cached_call("seeking_alpha.calendar_earnings", {"day": day, "page": page}, _calendar_earnings, ttl.CALENDAR_CACHE)

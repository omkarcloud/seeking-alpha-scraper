"""Offline tests for the /seeking-alpha/* endpoint functions: what they ask
the transport for and how they put an answer together.

    python -m pytest seeking_alpha/test_api.py -q

No network and no cache: fetch.* is replaced per test and cached_call just
calls through.
"""
import gzip
import json
import os
import sys
from datetime import date, datetime, timezone

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seeking_alpha import api, fetch, refs  # noqa: E402

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fixture(name):
    path = os.path.join(FX, name + ".json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(autouse=True)
def no_cache(monkeypatch):
    monkeypatch.setattr(api, "cached_call", lambda namespace, data, fn, ttl, **kw: fn(**data))
    monkeypatch.setattr(api, "_parallel", lambda *fns: [fn() for fn in fns])


@pytest.fixture
def calls(monkeypatch):
    """Records every fetch.* call; a test sets what each one answers with `calls.answer(name, value)`."""
    class Calls(list):
        def answer(self, name, value):
            def fake(*args, **kwargs):
                self.append((name, args, kwargs))
                if isinstance(value, Exception):
                    raise value
                return value(*args, **kwargs) if callable(value) else value
            monkeypatch.setattr(fetch, name, fake)
    return Calls()


def test_until_is_the_end_of_that_day_in_utc():
    assert api._until(None) == 0
    assert api._until("2026-11-01") == 1793577599          # 2026-11-01T23:59:59Z


# ---- symbols ---------------------------------------------------------------------------

def test_quote_keeps_the_callers_order_and_names_the_unknown(calls):
    calls.answer("fetch_quotes", fixture("quotes_mixed"))
    answer = api.symbols_quote(symbols=["spy", "zzzzqq", "aapl"])
    assert [row["symbol"] for row in answer["results"]] == ["SPY", "AAPL"] and answer["not_found"] == ["ZZZZQQ"]


def test_quote_of_unknown_tickers_only_is_a_404(calls):
    calls.answer("fetch_quotes", fetch.SeekingAlphaBadRequest("the site rejected quotes"))
    with pytest.raises(fetch.SeekingAlphaNotFound, match="ZZZZQQ"):
        api.symbols_quote(symbols=["zzzzqq"])


def test_history_defaults_to_the_last_30_days(calls):
    calls.answer("fetch_history", fixture("history_aapl_msft"))
    answer = api.symbols_history(symbols=["aapl", "msft", "zzzzqq"], start_date=None, end_date="2026-11-25", order="newest")
    assert calls[0][1] == (["aapl", "msft", "zzzzqq"], "2026-10-26", "2026-11-25", "-as_of_date")
    assert answer["symbols"] == [{"symbol": "AAPL", "first_price_date": "1996-11-08"},
                                 {"symbol": "MSFT", "first_price_date": "1996-11-15"}]
    assert answer["not_found"] == ["ZZZZQQ"] and len(answer["results"]) == 16


def test_history_of_an_unknown_symbol_is_a_404(calls):
    calls.answer("fetch_history", fixture("history_unknown"))
    with pytest.raises(fetch.SeekingAlphaNotFound):
        api.symbols_history(symbols=["zzzzqq"], start_date=None, end_date=None, order="oldest")


def test_chart_asks_by_ticker_id(calls):
    calls.answer("fetch_tickers", fixture("tickers_mixed"))
    calls.answer("fetch_chart", fixture("chart_aapl_5d"))
    answer = api.symbols_chart(symbol="aapl", period="5D")
    assert calls[1] == ("fetch_chart", (146, "5D"), {}) and answer["symbol"] == "AAPL" and len(answer["results"]) == 160
    with pytest.raises(fetch.SeekingAlphaNotFound, match="ZZZZQQ"):
        api.symbols_chart(symbol="zzzzqq", period="1Y")


def test_dividends_by_payment_and_by_year(calls):
    calls.answer("fetch_dividends", lambda slug, years, by_year=False:
                 fixture("dividends_aapl_by_year") if by_year else fixture("dividends_aapl_2y"))
    assert api.symbols_dividends(symbol="aapl", years=2, group_by="payment")["results"][0]["amount"] == 0.27
    assert api.symbols_dividends(symbol="aapl", years=6, group_by="year")["results"][0] == {
        "year": 2020, "adjusted_amount": 0.8074999999999999}


def test_estimates_ask_the_known_tickers_by_id(calls):
    calls.answer("fetch_tickers", fixture("tickers_mixed"))
    calls.answer("fetch_estimates", fixture("estimates_aapl_msft_annual"))
    calls.answer("fetch_earnings_date", fixture("earnings_date_aapl"))
    answer = api.symbols_estimates(symbols=["aapl", "zzzzqq"], period="annual")
    assert calls[1] == ("fetch_estimates", ([146], "annual", "aapl"), {})
    assert answer["not_found"] == ["ZZZZQQ"] and answer["results"][0]["symbol"] == "AAPL"
    assert answer["results"][0]["next_earnings"] == {"date": "2027-01-28", "session": "Post-Market"}
    assert answer["results"][0]["periods"]


def test_estimates_without_the_earnings_date_still_answer(calls):
    calls.answer("fetch_tickers", fixture("tickers_mixed"))
    calls.answer("fetch_estimates", fixture("estimates_aapl_msft_annual"))
    calls.answer("fetch_earnings_date", fetch.SeekingAlphaBlocked("HTTP 403"))
    assert api.symbols_estimates(symbols=["aapl"], period="annual")["results"][0]["next_earnings"] is None


def test_ratings_of_an_unknown_symbol_are_a_404(calls):
    calls.answer("fetch_rating_periods", {"data": []})
    calls.answer("fetch_rating_history", {"data": []})
    calls.answer("fetch_tickers", {"data": []})
    with pytest.raises(fetch.SeekingAlphaNotFound):
        api.symbols_ratings(symbol="zzzzqq", page=1)


def test_ratings(calls):
    calls.answer("fetch_rating_periods", fixture("rating_periods_aapl"))
    calls.answer("fetch_rating_history", fixture("rating_history_aapl"))
    answer = api.symbols_ratings(symbol="aapl", page=2)
    assert len(answer["ratings"]) == 3 and len(answer["history"]) == 50
    assert answer["pagination"] == {"page": 2, "items_per_page": 50, "has_next": True, "total_pages": None, "total_count": None}


def test_metrics_default_to_every_field(calls):
    calls.answer("fetch_metrics", fixture("metrics_aapl_spy_all"))
    calls.answer("fetch_tickers", {"data": []})                                     # zzzzqq is no ticker
    answer = api.symbols_metrics(symbols=["aapl", "zzzzqq", "spy"], fields=None)
    assert calls[0][1][1] == refs.METRIC_FIELDS
    assert [row["symbol"] for row in answer["results"]] == ["AAPL", "SPY"] and answer["not_found"] == ["ZZZZQQ"]
    assert list(answer["results"][0]["metrics"]) == list(refs.METRIC_FIELDS)        # every key, null where the site has none
    assert answer["results"][0]["metrics"]["expense_ratio"] is None
    chosen = api.symbols_metrics(symbols=["aapl"], fields=["pe_ratio", "gross_margin"])
    assert list(chosen["results"][0]["metrics"]) == ["pe_ratio", "gross_margin"]


def test_metrics_of_a_ticker_without_the_asked_metric_are_null_not_a_404(calls):
    payload = fixture("metrics_aapl_spy_all")           # as the site answers expense_ratio alone: SPY's row, none for AAPL
    kept = {item["id"] for item in payload["included"] if item["attributes"].get("field") == "expense_ratio"}
    payload["data"] = [item for item in payload["data"] if item["relationships"]["metric_type"]["data"]["id"] in kept]
    assert len(payload["data"]) == 1
    calls.answer("fetch_metrics", payload)
    calls.answer("fetch_tickers", fixture("tickers_mixed"))
    answer = api.symbols_metrics(symbols=["aapl", "spy", "zzzzqq"], fields=["expense_ratio"])
    assert calls[1] == ("fetch_tickers", (["aapl", "zzzzqq"],), {})                 # only the tickers the answer left out
    assert [(row["symbol"], row["metrics"]["expense_ratio"] is None) for row in answer["results"]] == [("AAPL", True),
                                                                                                        ("SPY", False)]
    assert answer["not_found"] == ["ZZZZQQ"]
    calls.answer("fetch_metrics", {"data": [], "included": []})
    assert api.symbols_metrics(symbols=["aapl"], fields=["expense_ratio"]) == {
        "results": [{"symbol": "AAPL", "metrics": {"expense_ratio": None}}], "not_found": []}
    calls.answer("fetch_tickers", {"data": []})
    with pytest.raises(fetch.SeekingAlphaNotFound, match="ZZZZQQ"):
        api.symbols_metrics(symbols=["zzzzqq"], fields=None)


def test_a_ticker_lookup_that_misses_a_ticker_is_not_stored():
    assert api._ticker_ids_ttl({"symbols": "aapl,spy"}, {"aapl": 146, "spy": 54}) == api.ttl.TICKER_ID_CACHE
    assert api._ticker_ids_ttl({"symbols": "aapl,zzzzqq"}, {"aapl": 146}) is None    # zzzzqq may be listed tomorrow
    assert api._ticker_ids_ttl({"symbols": "zzzzqq"}, {}) is None


def test_options_default_to_the_nearest_date_still_ahead(calls, monkeypatch):
    class Today(date):
        @classmethod
        def today(cls):
            return cls(2026, 11, 26)
    monkeypatch.setattr(api, "date", Today)
    calls.answer("fetch_option_expirations", fixture("option_expirations_aapl"))
    calls.answer("fetch_tickers", fixture("tickers_mixed"))
    calls.answer("fetch_option_chain", fixture("option_chain_aapl_2026_12_18"))
    answer = api.symbols_options(symbol="aapl", expiration=None)
    assert answer["expiration"] == "2026-11-27" and calls[-1] == ("fetch_option_chain", (146, "2026-11-27"), {})
    assert answer["expirations"][0] == "2026-11-23" and answer["results"]


def test_options_refuse_a_date_that_is_not_an_expiry(calls):
    calls.answer("fetch_option_expirations", fixture("option_expirations_aapl"))
    with pytest.raises(fetch.SeekingAlphaBadRequest, match="expiration 2026-11-28"):
        api.symbols_options(symbol="aapl", expiration="2026-11-28")


def test_ownership_without_the_insider_trades(calls):
    calls.answer("fetch_shares", fixture("shares_aapl"))
    calls.answer("fetch_insiders", fetch.SeekingAlphaBlocked("HTTP 403"))
    answer = api.symbols_ownership(symbol="aapl")
    assert answer["shares_outstanding"] == 14532182000 and len(answer["holders"]) == 6 and answer["insider_trades"] is None


# ---- lists -----------------------------------------------------------------------------

def test_news_list_of_a_symbol_and_of_a_category(calls):
    calls.answer("fetch_symbol_list", fixture("symbol_news_aapl_dividends"))
    calls.answer("fetch_news_list", fixture("news_list_technology"))
    by_symbol = api.news_list(symbol="aapl", category="dividends", until="2026-11-01", page=2)
    assert calls[0] == ("fetch_symbol_list", ("aapl", "news", 2), {"until": 1793577599, "category": "dividend_news", "rating": None})
    assert by_symbol["symbol"] == "AAPL" and by_symbol["pagination"]["items_per_page"] == 40
    market = api.news_list(symbol=None, category=None, until=None, page=1)
    assert calls[1] == ("fetch_news_list", ("all", 1, 0), {}) and market["category"] == "all"
    assert market["pagination"]["items_per_page"] == 25 and len(market["results"]) == 25


def test_articles_list_sources(calls):
    calls.answer("fetch_symbol_list", fixture("symbol_analysis_aapl_strong_sell"))
    calls.answer("fetch_articles_list", fixture("articles_list_latest"))
    calls.answer("fetch_author_articles", fixture("author_articles"))
    api.articles_list(symbol="aapl", author=None, category=None, rating="strong_sell", until=None, page=1)
    assert calls[0] == ("fetch_symbol_list", ("aapl", "analysis", 1), {"until": 0, "category": None, "rating": "4"})
    latest = api.articles_list(symbol=None, author=None, category=None, rating=None, until=None, page=1)
    assert calls[1] == ("fetch_articles_list", ("latest-articles", 1, 0), {}) and latest["category"] == "latest-articles"
    by_author = api.articles_list(symbol=None, author="yiannis-zourmpanos", category=None, rating=None, until=None, page=1)
    assert by_author["results"][0]["author"]["link"] == "https://seekingalpha.com/author/yiannis-zourmpanos"
    assert by_author["category"] is None and by_author["pagination"]["total_count"] == 832


def test_articles_of_an_unknown_author_are_a_404(calls):
    calls.answer("fetch_author_articles", {"data": [], "meta": {"page": {"total": 0, "totalPages": 0}}})
    calls.answer("fetch_author", fetch.SeekingAlphaNotFound("author nobody not found"))
    with pytest.raises(fetch.SeekingAlphaNotFound):
        api.articles_list(symbol=None, author="nobody", category=None, rating=None, until=None, page=1)
    empty = api.articles_list(symbol=None, author="nobody", category=None, rating=None, until=None, page=9)
    assert empty["results"] == [] and len(calls) == 3           # a page past the end is an empty page, not a lookup


def test_transcripts_list_of_every_company(calls):
    calls.answer("fetch_articles_list", fixture("transcripts_list"))
    answer = api.transcripts_list(symbol=None, until=None, page=3)
    assert calls[0] == ("fetch_articles_list", (refs.TRANSCRIPTS_CATEGORY, 3, 0), {}) and len(answer["results"]) == 40


def test_headline_search_pages_are_capped(calls):
    calls.answer("fetch_headlines", {"data": [], "meta": {"page": {"total": 123456}}})
    answer = api.headlines_search(query="apple", period="all", page=1)
    assert answer["pagination"] == {"page": 1, "items_per_page": 20, "total_pages": 1000, "total_count": 123456}


def test_search_pagination_follows_a_full_page(calls):
    calls.answer("fetch_search", fixture("search_symbols_apple"))
    assert api.symbols_search(query="apple", page=1)["pagination"]["has_next"] is True
    calls.answer("fetch_search", fixture("search_symbols_none"))
    assert api.symbols_search(query="zzqxjkvw", page=1)["pagination"]["has_next"] is False


# ---- comments --------------------------------------------------------------------------

def test_comments_are_pages_of_the_id_map(calls):
    calls.answer("fetch_comment_map", fixture("comment_map_news_4675784"))
    calls.answer("fetch_comments", fixture("comments_news_4675784"))
    answer = api.news_comments(news="4675784", page=1)
    assert calls[1][0] == "fetch_comments" and calls[1][1][:2] == ("news", "4675784") and len(calls[1][1][2]) == 12
    assert answer["pagination"] == {"page": 1, "items_per_page": 20, "total_pages": 1, "total_count": 12}
    assert [row["id"] for row in answer["results"]][:2] == [103916701, 103908137]       # the map's order
    past = api.news_comments(news="4675784", page=2)
    assert past["results"] == [] and len(calls) == 3                                    # no comments call for an empty page


def test_a_comment_nobody_asked_for_stays_on_its_own_page(calls, monkeypatch):
    monkeypatch.setattr(fetch, "COMMENTS_SIZE", 5)
    calls.answer("fetch_comment_map", fixture("comment_map_news_4675784"))
    calls.answer("fetch_comments", fixture("comments_news_4675784"))        # the site's answer to the first 5 ids: 6 comments
    answer = api.news_comments(news="4675784", page=1)
    asked = calls[1][1][2]
    assert len(asked) == 5 and [str(row["id"]) for row in answer["results"]] == asked
    assert 103912880 not in [row["id"] for row in answer["results"]]         # the sixth id of the map: page 2 serves it


def test_details_and_audio_switch(calls, monkeypatch):
    calls.answer("fetch_article", fixture("transcript_4961239"))
    assert "audio_link" not in api.article_details(article="4961239")
    monkeypatch.setattr(api.config, "SEEKING_ALPHA_TRANSCRIPT_AUDIO", True)
    assert api.article_details(article="4961239")["audio_link"].endswith(".mp3")


def test_calendar_defaults_to_today(calls):
    calls.answer("fetch_earnings_calendar", fixture("earnings_calendar_2026_12_01"))
    answer = api.calendar_earnings(date="2026-12-01", page=1)
    assert calls[0] == ("fetch_earnings_calendar", ("2026-12-01", 1), {}) and answer["date"] == "2026-12-01"
    api.calendar_earnings()
    assert len(calls[1][1][0]) == 10 and calls[1][1][1] == 1


def test_calendar_today_is_the_new_york_day_in_summer_time_too(calls, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 7, 15, 4, 30, tzinfo=timezone.utc).astimezone(tz)     # 00:30 in New York (UTC-4)
    monkeypatch.setattr(api, "datetime", Clock)
    calls.answer("fetch_earnings_calendar", fixture("earnings_calendar_empty"))
    assert api.calendar_earnings()["date"] == "2026-07-15"

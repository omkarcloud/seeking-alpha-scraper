"""Offline tests for the /seeking-alpha/* request schemas.

    python -m pytest seeking_alpha/test_schemas.py -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schema_fields import load_query  # noqa: E402
from seeking_alpha import refs, schemas as S  # noqa: E402


def ok(schema, query):
    data, error = load_query(schema, query)
    assert error is None, error
    return data


def bad(schema, query, field):
    data, error = load_query(schema, query)
    assert data is None and field in error["errors"], (data, error)
    return error["errors"][field][0]


# ---- one param per input ----------------------------------------------------------------

@pytest.mark.parametrize("value", ["AAPL", "aapl", "https://seekingalpha.com/symbol/AAPL", "seekingalpha.com/symbol/AAPL/news"])
def test_symbol_forms(value):
    assert ok(S.SymbolSchema, {"symbol": value}) == {"symbol": "aapl"}


def test_symbol_rejected():
    assert "ticker" in bad(S.SymbolSchema, {"symbol": "not a ticker"}, "symbol")
    assert "seekingalpha.com" in bad(S.SymbolSchema, {"symbol": "https://example.com/symbol/AAPL"}, "symbol")
    bad(S.SymbolSchema, {}, "symbol")
    bad(S.SymbolSchema, {"symbol": "AAPL", "extra": "1"}, "extra")       # a typo must not pass silently


def test_symbols_lists():
    assert ok(S.SymbolsQuoteSchema, {"symbols": "AAPL, https://seekingalpha.com/symbol/MSFT,aapl"}) == {"symbols": ["aapl", "msft"]}
    many = ",".join(f"T{n}" for n in range(101))
    assert "At most 100" in bad(S.SymbolsQuoteSchema, {"symbols": many}, "symbols")
    assert "At most 10" in bad(S.SymbolsHistorySchema, {"symbols": ",".join("abcdefghijk")}, "symbols")
    assert "At most 10" in bad(S.SymbolsEstimatesSchema, {"symbols": ",".join("abcdefghijk")}, "symbols")
    bad(S.SymbolsQuoteSchema, {"symbols": "AAPL,??"}, "symbols")


@pytest.mark.parametrize("schema,field,value,expected", [
    (S.NewsSchema, "news", "https://seekingalpha.com/news/4675784-apple-plans", "4675784"),
    (S.NewsSchema, "news", "4675784", "4675784"),
    (S.ArticleSchema, "article", "https://seekingalpha.com/article/4970829-apple-the-hidden-risk", "4970829"),
    (S.PressReleaseSchema, "press_release", "https://seekingalpha.com/pr/20740474-trump-heads", "20740474"),
    (S.FilingSchema, "filing", "https://seekingalpha.com/filing/310343945", "310343945"),
    (S.AuthorSchema, "author", "https://seekingalpha.com/author/sa-transcripts", "sa-transcripts"),
])
def test_record_forms(schema, field, value, expected):
    assert ok(schema, {field: value}) == {field: expected}


def test_record_of_another_kind_is_rejected():
    assert "news" in bad(S.NewsSchema, {"news": "https://seekingalpha.com/article/4970829-x"}, "news")
    assert "article" in bad(S.ArticleSchema, {"article": "https://seekingalpha.com/news/4675784-x"}, "article")
    bad(S.FilingSchema, {"filing": "abc"}, "filing")
    bad(S.AuthorSchema, {"author": "https://seekingalpha.com/symbol/AAPL"}, "author")


# ---- defaults and choices ---------------------------------------------------------------

def test_history_defaults_and_order():
    assert ok(S.SymbolsHistorySchema, {"symbols": "AAPL"}) == {"symbols": ["aapl"], "start_date": None, "end_date": None,
                                                               "order": "oldest"}
    data = ok(S.SymbolsHistorySchema, {"symbols": "AAPL", "start_date": "2026-11-02", "end_date": "2026-11-13", "order": "Newest"})
    assert data["order"] == "newest"
    bad(S.SymbolsHistorySchema, {"symbols": "AAPL", "order": "random"}, "order")
    assert "after" in bad(S.SymbolsHistorySchema, {"symbols": "AAPL", "start_date": "2026-11-20", "end_date": "2026-11-01"},
                          "start_date")
    bad(S.SymbolsHistorySchema, {"symbols": "AAPL", "start_date": "11/02/2026"}, "start_date")


def test_chart_periods():
    assert ok(S.SymbolsChartSchema, {"symbol": "AAPL"})["period"] == "1Y"
    for period in refs.CHART_PERIODS:
        assert ok(S.SymbolsChartSchema, {"symbol": "AAPL", "period": period.lower()})["period"] == period
    bad(S.SymbolsChartSchema, {"symbol": "AAPL", "period": "2Y"}, "period")


def test_dividends():
    assert ok(S.SymbolsDividendsSchema, {"symbol": "AAPL"}) == {"symbol": "aapl", "years": None, "group_by": "payment"}
    assert ok(S.SymbolsDividendsSchema, {"symbol": "AAPL", "years": "6", "group_by": "year"})["years"] == 6
    bad(S.SymbolsDividendsSchema, {"symbol": "AAPL", "years": "0"}, "years")
    bad(S.SymbolsDividendsSchema, {"symbol": "AAPL", "group_by": "month"}, "group_by")


def test_financials():
    assert ok(S.SymbolsFinancialsSchema, {"symbol": "AAPL"}) == {"symbol": "aapl", "statement": "income-statement",
                                                                 "period": "annual", "currency": "USD"}
    data = ok(S.SymbolsFinancialsSchema, {"symbol": "AAPL", "statement": "cash_flow", "period": "TTM", "currency": "eur"})
    assert (data["statement"], data["period"], data["currency"]) == ("cash-flow-statement", "ttm", "EUR")
    bad(S.SymbolsFinancialsSchema, {"symbol": "AAPL", "statement": "equity"}, "statement")
    bad(S.SymbolsFinancialsSchema, {"symbol": "AAPL", "period": "monthly"}, "period")


def test_estimates_metrics_options_filings():
    assert ok(S.SymbolsEstimatesSchema, {"symbols": "AAPL"})["period"] == "quarterly"
    bad(S.SymbolsEstimatesSchema, {"symbols": "AAPL", "period": "monthly"}, "period")
    assert ok(S.SymbolsMetricsSchema, {"symbols": "AAPL"})["fields"] is None
    assert ok(S.SymbolsMetricsSchema, {"symbols": "AAPL", "fields": "PE_Ratio, marketcap"})["fields"] == ["pe_ratio", "marketcap"]
    assert "not_a_metric" in bad(S.SymbolsMetricsSchema, {"symbols": "AAPL", "fields": "not_a_metric"}, "fields")
    assert ok(S.SymbolsOptionsSchema, {"symbol": "AAPL"})["expiration"] is None
    bad(S.SymbolsOptionsSchema, {"symbol": "AAPL", "expiration": "next week"}, "expiration")
    assert ok(S.SymbolsFilingsSchema, {"symbol": "AAPL"}) == {"symbol": "aapl", "category": "all", "page": 1}
    bad(S.SymbolsFilingsSchema, {"symbol": "AAPL", "category": "prospectuses"}, "category")
    bad(S.SymbolsRatingsSchema, {"symbol": "AAPL", "page": "0"}, "page")


# ---- lists ------------------------------------------------------------------------------

def test_news_list():
    assert ok(S.NewsListSchema, {}) == {"symbol": None, "category": None, "until": None, "page": 1}
    assert ok(S.NewsListSchema, {"category": "https://seekingalpha.com/market-news/technology"})["category"] == "technology"
    assert ok(S.NewsListSchema, {"symbol": "AAPL", "category": "dividends"})["category"] == "dividends"
    assert ok(S.NewsListSchema, {"symbol": "AAPL", "category": "m-a"})["category"] == "m-a"
    assert "Unknown news category" in bad(S.NewsListSchema, {"category": "nonsense"}, "category")
    assert "symbol" in bad(S.NewsListSchema, {"category": "dividends"}, "category")
    assert "With `symbol`" in bad(S.NewsListSchema, {"symbol": "AAPL", "category": "technology"}, "category")
    bad(S.NewsListSchema, {"until": "yesterday"}, "until")
    bad(S.NewsListSchema, {"symbol": "AAPL", "page": "301"}, "page")
    bad(S.NewsListSchema, {"page": "5001"}, "page")


def test_articles_list():
    assert ok(S.ArticlesListSchema, {}) == {"symbol": None, "author": None, "category": None, "rating": None, "until": None,
                                            "page": 1}
    assert ok(S.ArticlesListSchema, {"category": "stock-ideas::technology"})["category"] == "stock-ideas/technology"
    assert ok(S.ArticlesListSchema, {"symbol": "AAPL", "rating": "Strong_Sell"})["rating"] == "strong_sell"
    assert ok(S.ArticlesListSchema, {"author": "https://seekingalpha.com/author/sa-transcripts"})["author"] == "sa-transcripts"
    assert "Unknown article category" in bad(S.ArticlesListSchema, {"category": "nonsense"}, "category")
    assert "symbol" in bad(S.ArticlesListSchema, {"rating": "buy"}, "rating")
    bad(S.ArticlesListSchema, {"symbol": "AAPL", "rating": "great"}, "rating")
    assert "one of" in bad(S.ArticlesListSchema, {"symbol": "AAPL", "author": "sa-transcripts"}, "author")
    bad(S.ArticlesListSchema, {"author": "sa-transcripts", "until": "2026-01-01"}, "until")


def test_other_lists():
    assert ok(S.TranscriptsListSchema, {}) == {"symbol": None, "until": None, "page": 1}
    assert ok(S.PressReleasesListSchema, {"symbol": "AAPL", "page": "2"}) == {"symbol": "aapl", "until": None, "page": 2}
    bad(S.PressReleasesListSchema, {}, "symbol")
    bad(S.PressReleasesListSchema, {"symbol": "AAPL", "page": "301"}, "page")
    assert ok(S.PageSchema, {}) == {"page": 1}
    bad(S.PageSchema, {"page": "3"}, "page")
    assert ok(S.NewsCommentsSchema, {"news": "4667941", "page": "2"}) == {"news": "4667941", "page": 2}
    bad(S.ArticleCommentsSchema, {"article": "4953789", "page": "0"}, "page")


def test_searches_and_calendar():
    assert ok(S.SymbolsSearchSchema, {"query": "  apple  "}) == {"query": "apple", "page": 1}
    bad(S.SymbolsSearchSchema, {"query": ""}, "query")
    bad(S.AuthorsSearchSchema, {"query": "john", "page": "51"}, "page")
    assert ok(S.HeadlinesSearchSchema, {"query": "apple"})["period"] == "all"
    assert ok(S.HeadlinesSearchSchema, {"query": "apple", "period": "Month"})["period"] == "month"
    bad(S.HeadlinesSearchSchema, {"query": "apple", "period": "year"}, "period")
    assert ok(S.CalendarEarningsSchema, {}) == {"date": None, "page": 1}
    assert ok(S.CalendarEarningsSchema, {"date": "2026-12-01"})["date"] == "2026-12-01"
    assert "YYYY-MM-DD" in bad(S.CalendarEarningsSchema, {"date": "12/01/2026"}, "date")


_VALID = {"query": "apple", "symbol": "AAPL", "symbols": "AAPL", "news": "4675784", "article": "4970829",
          "press_release": "20740474", "filing": "310343945", "author": "sa-transcripts"}
_SCHEMAS = [schema for schema in vars(S).values()
            if isinstance(schema, type) and issubclass(schema, S.BaseSchema) and schema is not S.BaseSchema]


@pytest.mark.parametrize("schema", _SCHEMAS, ids=lambda schema: schema.__name__)
def test_an_optional_param_sent_empty_is_the_absent_param(schema):
    """A form or an automation that sends every field: `order=` reached the api as None (a KeyError there)."""
    fields = {field.data_key or name: field for name, field in schema().fields.items()}
    base = {key: _VALID[key] for key, field in fields.items() if field.required}
    expected = ok(schema, base)
    for key, field in fields.items():
        if field.required:
            bad(schema, {**base, key: ""}, key)                      # a required one is still refused
        else:
            assert ok(schema, {**base, key: ""}) == expected, key
    assert ok(schema, {**base, **{key: "  " for key in fields if key not in base}}) == expected


def test_every_field_has_a_description():
    for name in dir(S):
        schema = getattr(S, name)
        if isinstance(schema, type) and issubclass(schema, S.BaseSchema) and schema is not S.BaseSchema:
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name}"

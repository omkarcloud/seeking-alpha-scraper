"""Marshmallow request schemas for every /seeking-alpha/* route.

ONE param per input: each takes the bare form or the seekingalpha.com link
of the same record (seeking_alpha/refs.py).

    symbol         a ticker (AAPL, BRK.B, SHOP:CA, BTC-USD) or a symbol link
    symbols        1 to N of them, comma-separated
    news           a news id or a news link
    article        an article or transcript id, or its link
    press_release  a press release id or its link
    filing         a filing id or its link
    author         an author slug or an author link
    category       a section of the site, as its link path (technology, stock-ideas/technology) or the link

A value the site would ignore (an unknown category, a rating without a
symbol) is a 400 here. Page caps are the depths the lists were walked to
on 2026-11-26; a page past a list's end is an empty page.
"""
from marshmallow import ValidationError, pre_load, validates_schema

from schema_fields import BaseSchema as _SharedBaseSchema
from schema_fields import (ChoiceField, CommaListField, CurrencyField, DateField, PageField, PositiveInt,
                           QueryField, RefField)
from seeking_alpha import refs


class BaseSchema(_SharedBaseSchema):
    """The base of every /seeking-alpha/* schema."""

    @pre_load
    def empty_is_absent(self, data, **kwargs):
        """An optional param sent empty (`order=`, `period=`, `page=`: a form
        or an automation that sends every field) is the absent param, so it
        takes its default (a choice sent empty would reach the api as None).
        A required param sent empty is still refused."""
        required = {field.data_key or name for name, field in self.fields.items() if field.required}
        return {key: value for key, value in data.items()
                if key in required or not (isinstance(value, str) and not value.strip())}


MAX_LIST_PAGE = 5000        # the news list and the article list still answered rows at page 5,000
MAX_SYMBOL_LIST_PAGE = 300  # a symbol's analysis answered rows at page 300, its news at 200 and none at 228
MAX_SEARCH_PAGE = 50        # symbol search answered rows at page 50
MAX_HEADLINE_PAGE = 1000    # headline search: rows at page 100, none at 1,001
MAX_FILINGS_PAGE = 200      # Apple has 37 pages of filings
MAX_RATING_PAGE = 50        # the rating history answered rows at page 50 (the year 2020)
MAX_COMMENTS_PAGE = 500     # 20 comments a page
MAX_CALENDAR_PAGE = 20      # the busiest day seen had 7 pages of 50
MAX_DIVIDEND_YEARS = 100    # the site's own page asks up to this


class SymbolField(RefField):
    resolver = staticmethod(refs.resolve_symbol)


def _symbols_field(limit, **kwargs):
    return RefField(resolver=refs.symbols_resolver(limit), **kwargs)


class NewsRefField(RefField):
    resolver = staticmethod(refs.resolve_news)


class ArticleRefField(RefField):
    resolver = staticmethod(refs.resolve_article)


class PressReleaseRefField(RefField):
    resolver = staticmethod(refs.resolve_press_release)


class FilingRefField(RefField):
    resolver = staticmethod(refs.resolve_filing)


class AuthorRefField(RefField):
    resolver = staticmethod(refs.resolve_author)


_SYMBOL = {"description": "ticker (AAPL, BRK.B, SHOP:CA, BTC-USD) or a seekingalpha.com symbol link"}
_UNTIL = {"description": "only items published on or before this date (YYYY-MM-DD)"}


def _page(max_page, what="page of results"):
    return PageField(max_page=max_page, metadata={"description": f"{what}, from 1"})


# ---- searches -------------------------------------------------------------------------------

class SymbolsSearchSchema(BaseSchema):
    query = QueryField(metadata={"description": "ticker or company name to search for"})
    page = _page(MAX_SEARCH_PAGE, "page of 20 results")


class AuthorsSearchSchema(BaseSchema):
    query = QueryField(metadata={"description": "name of an author or a member to search for"})
    page = _page(MAX_SEARCH_PAGE, "page of 20 results")


class HeadlinesSearchSchema(BaseSchema):
    query = QueryField(metadata={"description": "words to find in news and article headlines and text"})
    period = ChoiceField(list(refs.HEADLINE_PERIODS), load_default="all",
                         metadata={"description": "how far back: all, day, week, month or quarter"})
    page = _page(MAX_HEADLINE_PAGE, "page of 20 results")


# ---- symbols --------------------------------------------------------------------------------

class SymbolSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)


class SymbolsQuoteSchema(BaseSchema):
    symbols = _symbols_field(refs.MAX_QUOTE_SYMBOLS, metadata={
        "description": f"1 to {refs.MAX_QUOTE_SYMBOLS} tickers or symbol links, comma-separated"})


class SymbolsHistorySchema(BaseSchema):
    symbols = _symbols_field(refs.MAX_HISTORY_SYMBOLS, metadata={
        "description": f"1 to {refs.MAX_HISTORY_SYMBOLS} tickers or symbol links, comma-separated"})
    start_date = DateField(bound="past", metadata={"description": "first day (YYYY-MM-DD); default 30 days before end_date"})
    end_date = DateField(bound="past", metadata={"description": "last day (YYYY-MM-DD); default today"})
    order = ChoiceField(list(refs.SORT_ORDERS), load_default="oldest",
                        metadata={"description": "oldest (default) or newest day first"})

    @validates_schema
    def _dates_in_order(self, data, **kwargs):
        if data.get("start_date") and data.get("end_date") and data["start_date"] > data["end_date"]:
            raise ValidationError("start_date must not be after end_date.", "start_date")


class SymbolsChartSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    period = ChoiceField({name.lower(): name for name in refs.CHART_PERIODS}, load_default="1Y",
                         metadata={"description": "1D, 5D, 1M, 6M, YTD, 1Y (default), 5Y, 10Y or MAX"})


class SymbolsDividendsSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    years = PositiveInt(max_value=MAX_DIVIDEND_YEARS, metadata={"description": "how many years back; default the whole history"})
    group_by = ChoiceField(["payment", "year"], load_default="payment",
                           metadata={"description": "payment (default: every payment) or year (one total a year)"})


class SymbolsFinancialsSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    statement = ChoiceField(refs.STATEMENTS, load_default=refs.STATEMENTS["income"],
                            metadata={"description": "income (default), balance_sheet or cash_flow"})
    period = ChoiceField(list(refs.STATEMENT_PERIODS), load_default="annual",
                         metadata={"description": "annual (default), quarterly or ttm"})
    currency = CurrencyField(load_default="USD", metadata={"description": "currency of the figures, 3-letter code (default USD)"})


class SymbolsEstimatesSchema(BaseSchema):
    symbols = _symbols_field(refs.MAX_ESTIMATE_SYMBOLS, metadata={
        "description": f"1 to {refs.MAX_ESTIMATE_SYMBOLS} tickers or symbol links, comma-separated"})
    period = ChoiceField(list(refs.ESTIMATE_PERIODS), load_default="quarterly",
                         metadata={"description": "quarterly (default) or annual periods"})


class SymbolsRatingsSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    page = _page(MAX_RATING_PAGE, "page of the daily rating history (50 days a page)")


class SymbolsMetricsSchema(BaseSchema):
    symbols = _symbols_field(refs.MAX_METRIC_SYMBOLS, metadata={
        "description": f"1 to {refs.MAX_METRIC_SYMBOLS} tickers or symbol links, comma-separated"})
    fields = CommaListField(allowed=refs.METRIC_FIELDS, upper=False, max_items=len(refs.METRIC_FIELDS), metadata={
        "description": "metric names, comma-separated (pe_ratio, dividend_yield, marketcap, …); default all of them"})


class SymbolsOptionsSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    expiration = DateField(metadata={"description": "expiry date (YYYY-MM-DD), one of the answer's `expirations`; default the nearest"})


class SymbolsFilingsSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    category = ChoiceField(list(refs.FILING_CATEGORIES), load_default="all",
                           metadata={"description": "all (default), financials, news, proxies, ownership or other"})
    page = _page(MAX_FILINGS_PAGE, "page of 40 filings")


class FilingSchema(BaseSchema):
    filing = FilingRefField(metadata={"description": "filing id (310343945) or a seekingalpha.com filing link"})


# ---- news -----------------------------------------------------------------------------------

class NewsListSchema(BaseSchema):
    symbol = SymbolField(required=False, load_default=None, metadata={
        "description": "only news about this ticker (a ticker or a symbol link); default all market news"})
    category = RefField(resolver=refs.resolve_news_category, required=False, load_default=None, metadata={
        "description": "a market-news section (technology, earnings, m-a, top-news, …) or its link; "
                       "with `symbol`: dividends, earnings or m-a"})
    until = DateField(bound="past", metadata=_UNTIL)
    page = _page(MAX_LIST_PAGE, "page of results (25 a page; 40 with `symbol`)")

    @validates_schema
    def _category_fits(self, data, **kwargs):
        category = data.get("category")
        if data.get("symbol"):
            if category and category not in refs.SYMBOL_NEWS_CATEGORIES:
                raise ValidationError("With `symbol`, category is one of: "
                                      + ", ".join(refs.SYMBOL_NEWS_CATEGORIES) + ".", "category")
            if data.get("page", 1) > MAX_SYMBOL_LIST_PAGE:
                raise ValidationError(f"With `symbol`, page is at most {MAX_SYMBOL_LIST_PAGE}.", "page")
        elif category and category not in refs.NEWS_CATEGORIES:
            raise ValidationError("`dividends` is a category of one symbol's news: give `symbol` too.", "category")


class PageSchema(BaseSchema):
    page = _page(2, "page of 50 results")


class NewsSchema(BaseSchema):
    news = NewsRefField(metadata={"description": "news id (4675784) or a seekingalpha.com news link"})


class NewsCommentsSchema(BaseSchema):
    news = NewsRefField(metadata={"description": "news id (4675784) or a seekingalpha.com news link"})
    page = _page(MAX_COMMENTS_PAGE, "page of 20 comments")


# ---- articles, transcripts, press releases --------------------------------------------------

class ArticlesListSchema(BaseSchema):
    symbol = SymbolField(required=False, load_default=None, metadata={
        "description": "analysis of this ticker (a ticker or a symbol link)"})
    author = AuthorRefField(required=False, load_default=None, metadata={
        "description": "articles by this author (a slug or an author link)"})
    category = RefField(resolver=refs.resolve_article_category, required=False, load_default=None, metadata={
        "description": "a section of the site (latest-articles, stock-ideas/technology, market-outlook, …) or its link; "
                       "default latest-articles"})
    rating = ChoiceField(list(refs.ARTICLE_RATINGS), metadata={
        "description": "with `symbol`: only articles that rate it strong_buy, buy, hold, sell or strong_sell"})
    until = DateField(bound="past", metadata=_UNTIL)
    page = _page(MAX_LIST_PAGE, "page of 40 results")

    @validates_schema
    def _one_source(self, data, **kwargs):
        given = [name for name in ("symbol", "author", "category") if data.get(name)]
        if len(given) > 1:
            raise ValidationError("Give one of symbol, author or category, not " + " and ".join(given) + ".", given[1])
        if data.get("rating") and not data.get("symbol"):
            raise ValidationError("`rating` filters one symbol's analysis: give `symbol` too.", "rating")
        if data.get("until") and data.get("author"):
            raise ValidationError("`until` is not available with `author`.", "until")
        if data.get("symbol") and data.get("page", 1) > MAX_SYMBOL_LIST_PAGE:
            raise ValidationError(f"With `symbol`, page is at most {MAX_SYMBOL_LIST_PAGE}.", "page")


class ArticleSchema(BaseSchema):
    article = ArticleRefField(metadata={"description": "article or transcript id (4970829), or its seekingalpha.com link"})


class ArticleCommentsSchema(BaseSchema):
    article = ArticleRefField(metadata={"description": "article or transcript id (4970829), or its seekingalpha.com link"})
    page = _page(MAX_COMMENTS_PAGE, "page of 20 comments")


class TranscriptsListSchema(BaseSchema):
    symbol = SymbolField(required=False, load_default=None, metadata={
        "description": "transcripts of this company (a ticker or a symbol link); default every company, newest first"})
    until = DateField(bound="past", metadata=_UNTIL)
    page = _page(MAX_LIST_PAGE, "page of 40 results")


class PressReleasesListSchema(BaseSchema):
    symbol = SymbolField(metadata=_SYMBOL)
    until = DateField(bound="past", metadata=_UNTIL)
    page = _page(MAX_SYMBOL_LIST_PAGE, "page of 40 results")


class PressReleaseSchema(BaseSchema):
    press_release = PressReleaseRefField(metadata={
        "description": "press release id (20740474) or a seekingalpha.com press release link"})


# ---- authors, calendar ----------------------------------------------------------------------

class AuthorSchema(BaseSchema):
    author = AuthorRefField(metadata={"description": "author slug (sa-transcripts) or a seekingalpha.com author link"})


class CalendarEarningsSchema(BaseSchema):
    date = DateField(metadata={"description": "the day (YYYY-MM-DD); default today in New York"})
    page = _page(MAX_CALENDAR_PAGE, "page of 50 companies")

"""Offline tests for the Seeking Alpha parsers and reference resolvers.

    python -m pytest seeking_alpha/test_parsers.py -q

Fixtures are the site's own answers, captured through seeking_alpha/fetch.py
on 2026-11-26 (seeking_alpha/fixtures/, the large ones packed as .json.gz):
a stock (AAPL), an ETF (SPY), a crypto symbol (BTC-USD: no company, no
sector), a delisted stock (TWTR), lists with a filter, a page past the end
of a list, a search without results. No network.
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from seeking_alpha import parsers as P, refs  # noqa: E402

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fixture(name):
    path = os.path.join(FX, name + ".json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
        return json.load(f)


# ---- refs -------------------------------------------------------------------------------

@pytest.mark.parametrize("value,expected", [
    ("AAPL", "aapl"),
    ("brk.b", "brk.b"),
    ("SHOP:CA", "shop:ca"),
    ("BTC-USD", "btc-usd"),
    ("https://seekingalpha.com/symbol/AAPL", "aapl"),
    ("https://seekingalpha.com/symbol/AAPL/dividends/history?x=1", "aapl"),
    ("seekingalpha.com/symbol/SHOP:CA", "shop:ca"),
    ("https://seekingalpha.com/symbol/SHOP%3ACA/news", "shop:ca"),
])
def test_resolve_symbol(value, expected):
    assert refs.resolve_symbol(value) == expected


@pytest.mark.parametrize("value", ["", "not a ticker", "!!", "https://example.com/symbol/AAPL",
                                   "https://seekingalpha.com/news/1-x", "A" * 30])
def test_resolve_symbol_rejects(value):
    with pytest.raises(ValueError):
        refs.resolve_symbol(value)


def test_resolve_symbols_list():
    resolve = refs.symbols_resolver(3)
    assert resolve("AAPL, msft,https://seekingalpha.com/symbol/SPY, aapl") == ["aapl", "msft", "spy"]
    with pytest.raises(ValueError, match="At most 3"):
        resolve("a,b,c,d")
    with pytest.raises(ValueError):
        resolve(" , ")


@pytest.mark.parametrize("resolver,value,expected", [
    (refs.resolve_news, "4675784", "4675784"),
    (refs.resolve_news, "https://seekingalpha.com/news/4675784-apple-plans-to-release", "4675784"),
    (refs.resolve_article, "https://seekingalpha.com/article/4970829-apple-the-hidden-risk?source=x", "4970829"),
    (refs.resolve_article, "https://seekingalpha.com/article/4970829", "4970829"),
    (refs.resolve_press_release, "https://seekingalpha.com/pr/20740474-trump-heads-to-arizona", "20740474"),
    (refs.resolve_filing, "https://seekingalpha.com/filing/310343945", "310343945"),
    (refs.resolve_author, "https://seekingalpha.com/author/yiannis-zourmpanos/analysis", "yiannis-zourmpanos"),
    (refs.resolve_author, "SA-Transcripts", "sa-transcripts"),
])
def test_resolve_records(resolver, value, expected):
    assert resolver(value) == expected


@pytest.mark.parametrize("resolver,value", [
    (refs.resolve_news, "abc"),
    (refs.resolve_news, "https://seekingalpha.com/article/4970829-x"),
    (refs.resolve_article, "https://seekingalpha.com/news/4675784-x"),
    (refs.resolve_filing, "https://www.sec.gov/filing/1"),
    (refs.resolve_author, "https://seekingalpha.com/symbol/AAPL"),
    (refs.resolve_author, "two words"),
])
def test_resolve_records_reject(resolver, value):
    with pytest.raises(ValueError):
        resolver(value)


def test_categories():
    assert refs.resolve_news_category("Technology") == "technology"
    assert refs.resolve_news_category("https://seekingalpha.com/market-news/m-a") == "m-a"
    assert refs.resolve_news_category("market-news/top-news") == "top-news"
    assert refs.resolve_news_category("https://seekingalpha.com/market-news") == "all"
    assert refs.resolve_news_category("dividends") == "dividends"      # a symbol's own filter
    assert refs.news_category_token("m-a") == "market-news::m-a"
    assert refs.resolve_article_category("stock-ideas::technology") == "stock-ideas/technology"
    assert refs.resolve_article_category("https://seekingalpha.com/market-outlook/todays-market") == "market-outlook/todays-market"
    assert refs.article_category_token("stock-ideas/technology") == "stock-ideas::technology"
    assert refs.article_category_token("latest-articles") == "latest-articles"
    for bad in ("nonsense", "quizzes", "https://seekingalpha.com/symbol/AAPL"):
        with pytest.raises(ValueError):
            refs.resolve_news_category(bad)
        with pytest.raises(ValueError):
            refs.resolve_article_category(bad)


def test_links():
    assert refs.site_link("/news/1-x") == "https://seekingalpha.com/news/1-x"
    assert refs.site_link("stock-ideas/x") == "https://seekingalpha.com/stock-ideas/x"
    assert refs.site_link("https://seekingalpha.com/a") == "https://seekingalpha.com/a"
    assert refs.site_link(None) is None
    assert refs.symbol_link("shop:ca") == "https://seekingalpha.com/symbol/SHOP:CA"


# ---- small helpers ----------------------------------------------------------------------

def test_helpers():
    assert P.snake("consumerCyclical") == "consumer_cyclical"
    assert P._percent("15.06%") == 15.06
    assert P._percent("(2.80%)") == -2.8
    assert P._percent("-") is None and P._percent("") is None
    assert P._grade(1) == "A+" and P._grade(13) == "F" and P._grade(None) is None and P._grade(14) is None
    assert P._text('<figure><img src="x"><figcaption>credit</figcaption></figure><p>One</p> <p>Two</p>'
                   '<div class="signup_widget_placeholder_news_bottom"></div>') == "One\n\nTwo"
    assert P._text('<div class="signup_widget_placeholder_news_bottom"></div>') is None
    assert P._bio("NA") is None and P._bio("<p>Long only.</p><p>Since 1999</p>") == "Long only.\n\nSince 1999" and P._bio(None) is None
    assert P.parse_symbol_search({"symbols": [{"id": 2087, "name": "<b>A</b>", "content": "Agilent", "url": "/symbol/A"}]})[0]["symbol"] == "A"


# ---- symbols ----------------------------------------------------------------------------

def test_symbol_stock():
    d = P.parse_symbol(fixture("symbol_aapl"), fixture("symbol_data_aapl"))
    assert (d["id"], d["symbol"], d["name"], d["type"], d["exchange"], d["currency"]) == (
        146, "AAPL", "Apple Inc.", "stocks", "NASDAQ", "USD")
    assert d["link"] == "https://seekingalpha.com/symbol/AAPL"
    assert d["sector"] == "Information Technology"
    assert d["website"] == "https://www.apple.com" and d["phone"] == "(408) 996-1010"
    assert d["address"] == {"street": "One Apple Park Way, MS 927-4GC", "city": "Cupertino", "state": "CA",
                            "postal_code": "95014", "country": "United States"}
    assert d["founded_year"] == 1976 and d["employees_count"] > 100000
    assert d["followers_count"] > 2_000_000 and d["is_defunct"] is False
    assert d["description"].startswith("Apple Inc. designs")
    assert d["valuation"]["pe_forward"] > 0 and d["dividend"]["last_ex_date"] == "2026-11-12"
    assert d["dividend"]["growth"][0]["since_year"] == 2025
    assert d["debt"]["debt_to_equity_percent"] == 84.2862
    assert d["fund"] is None and d["defunct_reason"] is None
    assert d["content_counts"]["news"] > 1000


def test_symbol_etf():
    d = P.parse_symbol(fixture("symbol_spy"), fixture("symbol_data_spy"))
    assert d["type"] == "etf" and d["asset_class"] == "U.S. Equity" and d["asset_sub_class"] == "Large-Cap Core"
    fund = d["fund"]
    assert fund["inception_date"] == "1993-01-22" and fund["is_index_fund"] is True and fund["benchmark"] == "S&P 500 TR"
    assert fund["holdings_count"] == 505 and fund["net_assets"] > 1e11
    assert [h["rank"] for h in fund["top_holdings"]] == list(range(1, len(fund["top_holdings"]) + 1))
    assert fund["top_holdings"][0] == {"rank": 1, "symbol": "AAPL", "name": "APPLE INC. ORD", "weight_percent": 7.6986,
                                       "country": "UNITED STATES", "as_of_date": "2026-10-31"}
    assert {"name": "technology", "value": 37.6468} in fund["sector_weights"]
    assert fund["bond_weights"] == [{"name": "cash_and_equiv", "value": 0.0601}]


def test_symbol_sparse_and_defunct():
    crypto = P.parse_symbol(fixture("symbol_btc_usd"))          # no company record, no symbol_data
    assert crypto["symbol"] == "BTC-USD" and crypto["type"] == "crypto"
    assert crypto["website"] is None and crypto["sector"] is None and crypto["fund"] is None
    assert crypto["address"] == {"street": None, "city": None, "state": None, "postal_code": None, "country": None}
    gone = P.parse_symbol(fixture("symbol_twtr_defunct"))
    assert gone["is_defunct"] is True and gone["defunct_reason"] == "Delisted" and gone["defunct_since"] == "2022-11-09"


def test_ticker_ids_leave_unknown_out():
    assert P.parse_ticker_ids(fixture("tickers_mixed")) == {"aapl": 146, "spy": 54, "btc-usd": 581328}


def test_quotes():
    quotes = P.parse_quotes(fixture("quotes_mixed"))
    assert set(quotes) == {"aapl", "spy", "btc-usd", "sp500"}          # zzzzqq was asked too
    q = quotes["aapl"]
    assert q["symbol"] == "AAPL" and q["id"] == 146 and q["last"] > 0 and q["previous_close"] > 0
    assert q["change"] == round(q["last"] - q["previous_close"], 4)
    assert q["last_trade_at"].endswith("Z") and q["extended_hours"]["session"] in ("pre", "post", None)
    assert quotes["btc-usd"]["close"] is None and quotes["btc-usd"]["extended_hours"]["price"] is None


def test_history():
    rows, first = P.parse_history(fixture("history_aapl_msft"))
    assert first == {"aapl": "1996-11-08", "msft": "1996-11-15"}
    assert {row["symbol"] for row in rows} == {"AAPL", "MSFT"} and len(rows) == 16
    assert rows[0]["date"] == "2026-11-16" and rows[0]["open"] > 0 and rows[0]["volume"] > 0
    assert P.parse_history(fixture("history_unknown")) == ([], {})


def test_chart():
    bars = P.parse_chart(fixture("chart_aapl_5d"))
    assert bars[0]["time"] == "2026-11-20T09:30:00" and bars[-1]["time"] == "2026-11-25T16:00:00"
    assert [bar["time"] for bar in bars] == sorted(bar["time"] for bar in bars)
    assert bars[0]["close"] == 350.64 and bars[0]["session"] == "blended"
    assert len(P.parse_chart(fixture("chart_aapl_1y"))) > 240


def test_dividends():
    rows = P.parse_dividends(fixture("dividends_aapl_2y"))
    assert rows[0] == {"ex_date": "2026-11-12", "record_date": "2026-11-12", "pay_date": "2026-11-16",
                       "declare_date": "2026-11-02", "amount": 0.27, "adjusted_amount": 0.27,
                       "split_adjustment_factor": 1, "frequency": "quarterly", "type": "Regular", "year": 2026}
    by_year = P.parse_dividends_by_year(fixture("dividends_aapl_by_year"))
    assert by_year[0]["year"] == 2020 and by_year[1] == {"year": 2021, "adjusted_amount": 0.865}
    assert P.parse_dividends(fixture("dividends_tsla_none")) == []


def test_splits_dates_are_month_first():
    rows = P.parse_splits(fixture("splits_aapl"))
    assert rows[0] == {"date": "2020-08-31", "numerator": 4, "denominator": 1, "ratio": "4:1"}
    assert rows[-1]["date"] == "1987-06-16"


def test_financials():
    sections = P.parse_financials(fixture("financials_aapl_income_annual"))
    assert [s["title"] for s in sections][:2] == ["Revenues", "Operating Expenses & Income"]
    revenue = sections[0]["rows"][0]
    assert revenue["name"] == "revenues" and revenue["label"] == "Revenues"
    assert revenue["values"][0] == {"period": "Sep 2017", "value": None, "change_percent": None,
                                    "percent_of_revenue": None, "is_locked": True}
    latest = revenue["values"][-1]
    assert latest["period"] == "TTM" and latest["value"] == 478834000000 and latest["change_percent"] == 15.06
    assert latest["percent_of_revenue"] == 100 and latest["is_locked"] is False
    dash = sections[0]["rows"][1]["values"][-1]         # the site prints "-" where it has no figure
    assert dash["value"] is None and dash["is_locked"] is False
    balance = P.parse_financials(fixture("financials_aapl_balance_quarterly"))
    assert balance[0]["title"] == "Cash & Short Term Investments" and len(balance) == 10


def test_estimates():
    payload = fixture("estimates_aapl_msft_annual")
    rows = P.parse_estimates(payload, 146)
    assert [row["relative_period"] for row in rows] == sorted(row["relative_period"] for row in rows)
    past = next(row for row in rows if row["relative_period"] == -1)
    assert past["fiscal_year"] == 2025 and past["period_end_date"] == "2025-09-30"
    assert past["eps_normalized"]["actual"] == 7.46 and past["revenue"]["actual"] == 416161000000
    assert isinstance(past["eps_normalized"]["analysts_count"], int)
    ahead = next(row for row in rows if row["relative_period"] == 1)
    assert ahead["eps_normalized"]["actual"] is None and ahead["eps_normalized"]["consensus_mean"] > 0
    assert P.parse_estimates(payload, 575) and P.parse_estimates(payload, 999) == []
    assert P.parse_earnings_date(fixture("earnings_date_aapl")) == {"date": "2027-01-28", "session": "Post-Market"}
    assert P.parse_earnings_date({"AAPL,MSFT": {"release_date": None, "release_time": None}}) is None


def test_ratings_locked_and_open():
    rows = P.parse_rating_periods(fixture("rating_periods_aapl"))
    assert [row["months_ago"] for row in rows] == [0, 3, 6]
    today, _, half_year = rows
    assert today["wall_street_rating"] > 0 and today["quant_rating"] is None and today["is_locked"] is True
    assert today["factor_grades"] is None and today["sa_analysts_ratings"] is None
    assert half_year["is_locked"] is False and half_year["quant_rating"] > 0 and half_year["sa_analysts_count"] == 23
    assert half_year["sa_analysts_ratings"] == {"strong_buy": 3, "buy": 8, "hold": 9, "sell": 1, "strong_sell": 2}
    assert half_year["factor_grades"]["profitability"] == "A+" and half_year["factor_grades"]["value"] == "F"
    history = P.parse_rating_history(fixture("rating_history_aapl"))
    assert len(history) == 50 and history[0]["date"] > history[-1]["date"] and history[0]["quant_rating"] is None


def test_no_rating_is_none_not_minus_one():
    # An ETF has no Wall Street rating: the site sends -1 (SPY, 2026-11-26).
    payload = fixture("rating_periods_aapl")
    payload["data"][0]["attributes"]["ratings"]["sellSideRating"] = -1
    today = P.parse_rating_periods(payload)[0]
    assert today["wall_street_rating"] is None
    assert P.parse_rating_periods(fixture("rating_periods_aapl"))[0]["wall_street_rating"] > 0


def test_metrics():
    found = P.parse_metrics(fixture("metrics_aapl_spy_all"))
    assert set(found) == {"aapl", "spy"}
    assert found["aapl"]["gross_margin"] == 48.7855 and "expense_ratio" in found["spy"]
    assert set(found["aapl"]) <= set(refs.METRIC_FIELDS) and set(found["spy"]) <= set(refs.METRIC_FIELDS)


def test_metric_dates_are_days():
    # The site sends div_pay_date and last_div_date as epoch seconds.
    found = P.parse_metrics(fixture("metrics_aapl_spy_all"))
    assert found["aapl"]["div_pay_date"] == "2026-11-16" and found["aapl"]["last_div_date"] == "2026-11-12"
    assert found["spy"]["last_div_date"] == "2026-09-18"


def test_ownership():
    holders, total = P.parse_shares(fixture("shares_aapl"))
    assert total == 14532182000 and holders[0]["type"] == "institutions" and 60 < holders[0]["percent"] < 70
    trade = P.parse_insiders(fixture("insiders_aapl"))[0]
    assert trade["name"] == "Jennifer Newstead" and trade["transaction_type"] == "sell" and trade["shares"] == -2398
    assert trade["price"] == 352.77 and trade["value"] == -845942.46 and trade["is_planned_10b5_1"] is True
    assert trade["date"] == "2026-11-19"


def test_peers():
    similar = P.parse_ticker_rows(fixture("similar_aapl"))
    assert len(similar) == 5 and all(row["symbol"] and row["link"].startswith("https://seekingalpha.com/symbol/") for row in similar)
    etf = P.parse_ticker_rows(fixture("invested_etfs_aapl"))[0]          # a sparser ticker record
    assert etf["type"] == "etf" and etf["followers_count"] is None and etf["logo"] is None
    assert len(P.parse_ticker_rows(fixture("also_followed_aapl"))) == 5


def test_options():
    dates = P.parse_option_expirations(fixture("option_expirations_aapl"))
    assert dates == sorted(dates) and "2026-12-18" in dates and all(len(day) == 10 for day in dates)
    contracts = P.parse_option_chain(fixture("option_chain_aapl_2026_12_18"))
    assert {row["type"] for row in contracts} == {"call", "put"}
    first = contracts[0]
    assert first["expiration_date"] == "2026-12-18" and first["strike"] > 0 and first["contract"].startswith("AAPL261218")
    assert isinstance(first["is_in_the_money"], bool) and first["currency"] == "USD"
    assert P.parse_option_chain(fixture("option_chain_no_contracts")) == []


def test_filings():
    rows = P.parse_filings(fixture("filings_aapl_financials"))
    assert rows[0]["form"] == "10-K" and rows[0]["category"] == "financials" and rows[0]["filed_at"] == "2026-11-03T13:05:15Z"
    assert rows[0]["link"] == "https://seekingalpha.com/filing/310244000"
    assert P._page_meta(fixture("filings_aapl_financials"), 1, 40) == {"page": 1, "items_per_page": 40, "total_pages": 2,
                                                                        "total_count": 64}
    assert P.parse_filings(fixture("filings_aapl_past_end")) == []
    filing = P.parse_filing(fixture("filing_310343945"))
    assert filing["form"] == "4" and filing["pdf_link"] == "https://seekingalpha.com/filings/pdf/19969053"
    assert filing["title"].startswith("Apple Inc. 4") and "<" not in filing["text"][:500] and len(filing["text"]) > 500


# ---- lists ------------------------------------------------------------------------------

def test_symbol_news_list():
    rows, pagination = P.parse_content_list(fixture("symbol_news_aapl"), 1, 40)
    assert len(rows) == 40 and pagination["items_per_page"] == 40 and pagination["total_count"] > 8000
    row = rows[0]
    assert row["type"] == "news" and row["link"].startswith("https://seekingalpha.com/news/") and row["published_at"].endswith("Z")
    assert row["preview"] and "<" not in row["preview"]
    assert row["author"]["name"] and row["author"]["link"].startswith("https://seekingalpha.com/")
    assert any(ticker["symbol"] == "AAPL" for item in rows for ticker in item["primary_tickers"] + item["secondary_tickers"])
    assert [item["published_at"] for item in rows] == sorted((item["published_at"] for item in rows), reverse=True)


def test_market_news_list_has_no_author_and_no_preview():
    rows, pagination = P.parse_content_list(fixture("news_list_technology"), 1, 25)
    assert len(rows) == 25 and pagination["total_pages"] >= 1
    assert all(row["author"] is None and row["preview"] is None for row in rows)
    assert rows[0]["primary_tickers"][0]["link"].startswith("https://seekingalpha.com/symbol/")


def test_filtered_lists():
    dividends, _ = P.parse_content_list(fixture("symbol_news_aapl_dividends"), 1, 40)
    assert len(dividends) == 40
    bearish, pagination = P.parse_content_list(fixture("symbol_analysis_aapl_strong_sell"), 1, 40)
    assert pagination["total_count"] == 67 and bearish[0]["type"] == "article" and bearish[0]["author"]["slug"] == "paul-franke"


def test_other_lists():
    transcripts, _ = P.parse_content_list(fixture("symbol_transcripts_aapl"), 1, 40)
    assert transcripts[0]["type"] == "transcript" and transcripts[0]["author"]["slug"] == "sa-transcripts"
    releases, _ = P.parse_content_list(fixture("symbol_press_releases_aapl"), 1, 40)
    assert releases[0]["type"] == "press_release" and releases[0]["link"].startswith("https://seekingalpha.com/pr/")
    assert releases[0]["author"] == {"id": 16, "name": "GlobeNewswire", "slug": None, "link": None, "image": None}
    latest, _ = P.parse_content_list(fixture("articles_list_latest"), 1, 40)
    assert len(latest) == 40 and latest[0]["themes"] and latest[0]["primary_tickers"]
    all_transcripts, pagination = P.parse_content_list(fixture("transcripts_list"), 1, 40)
    assert all(row["type"] == "transcript" for row in all_transcripts) and pagination["total_count"] > 1000
    by_author, pagination = P.parse_content_list(fixture("author_articles"), 1, 40)
    assert len(by_author) == 40 and pagination["total_count"] == 832 and by_author[0]["author"] is None


def test_page_past_the_end():
    rows, pagination = P.parse_content_list(fixture("symbol_news_past_end"), 400, 40)
    assert rows == [] and pagination["page"] == 400


def test_trending():
    news, pagination = P.parse_trending(fixture("news_trending"), 1, 50)
    assert len(news) == 50 and pagination["total_pages"] == 2 and news[0]["link"].startswith("https://seekingalpha.com/news/")
    assert news[0]["author"]["name"] and news[0]["author"]["id"]
    articles, _ = P.parse_trending(fixture("articles_trending"), 1, 50)
    assert articles[0]["author"]["name"] == "D.M. Martins Research" and articles[0]["image"]


# ---- one record -------------------------------------------------------------------------

def test_news_details_is_the_open_part():
    d = P.parse_content(fixture("news_4675784"))
    assert d["id"] == 4675784 and d["type"] == "news" and d["published_at"] == "2026-11-23T20:09:08Z"
    assert d["text"].startswith("Apple (AAPL) plans to release") and "<" not in d["text"]
    assert d["is_text_complete"] is False and d["summary"] is None
    assert d["author"]["slug"] == "sa-editor-brandon-evans" and d["author"]["bio"]
    assert d["primary_tickers"][0]["symbol"] == "AAPL" and d["primary_tickers"][0]["exchange"] == "NASDAQ"
    assert d["themes"] == [] and "audio_link" not in d and d["source"] is None


def test_article_details():
    d = P.parse_content(fixture("article_4970829"))
    assert d["type"] == "article" and len(d["summary"]) == 5 and d["is_text_complete"] is False
    assert d["link"] == "https://seekingalpha.com/article/4970829-apple-the-hidden-risk-behind-my-downgrade"
    assert d["author"]["slug"] == "yiannis-zourmpanos" and d["author"]["followers_count"] > 1000
    assert d["disclosure"].startswith("Analyst’s Disclosure") and d["ratings"] is None
    assert [ticker["symbol"] for ticker in d["primary_tickers"]] == ["AAPL", "AAPL:CA", "ZAAP:CA"]


def test_article_rating_where_the_answer_has_it():
    payload = fixture("article_4970829")
    payload["data"]["relationships"]["sentiments"] = {"data": [{"id": "1", "type": "sentiment"}]}
    payload["included"].append({"id": "1", "type": "sentiment", "attributes": {"type": "neutral", "typeId": 2}})
    assert P.parse_content(payload)["ratings"] == ["hold"]


def test_transcript_details():
    d = P.parse_content(fixture("transcript_4961239"), audio=True)
    assert d["type"] == "transcript" and d["is_text_complete"] is False and d["text"].startswith("Apple Inc. (AAPL) Q4 2026")
    assert d["audio_link"].endswith("4961239.mp3") and "Transcripts" in d["tags"]
    assert "audio_link" not in P.parse_content(fixture("transcript_4961239"))


def test_press_release_details_is_complete():
    d = P.parse_content(fixture("press_release_20740474"))
    assert d["type"] == "press_release" and d["is_text_complete"] is True and d["text"].startswith("WEST PALM BEACH")
    assert d["link"].startswith("https://seekingalpha.com/pr/20740474-") and len(d["primary_tickers"]) > 5
    assert d["source"] and d["author"] is None


def test_author():
    d = P.parse_author(fixture("author_yiannis_zourmpanos"), fixture("author_symbols"))
    assert (d["id"], d["user_id"], d["slug"], d["name"]) == (106212, 49853134, "yiannis-zourmpanos", "Yiannis Zourmpanos")
    assert d["followers_count"] > 10000 and d["articles_count"] == 832 and d["contributor_since"] == 2021
    assert d["linkedin"].startswith("https://www.linkedin.com/") and d["twitter"].startswith("https://twitter.com/")
    assert d["investing_group"]["name"] == "YIAZOU" and "<" not in d["bio"]
    assert d["tags"][0] == {"name": "Investment Style", "values": ["Growth", "Growth At A Reasonable Price", "Value",
                                                                   "Long-Term Horizon", "Long Only"]}
    assert d["top_symbols"][0]["latest_article"]["link"].startswith("https://seekingalpha.com/article/")
    assert "member_since" not in d and "created_at" not in d            # not on the author page: left out
    assert P.parse_author(fixture("author_yiannis_zourmpanos"))["top_symbols"] is None


def test_comments():
    ids = P.parse_comment_map(fixture("comment_map_news_4675784"))
    assert len(ids) == 12 and ids[0] == "103916701"
    assert len(P.parse_comment_map(fixture("comment_map_article_4970829"))) == 11       # an article's map has the same shape
    assert P.parse_comment_map({"data": [], "meta": {}}) == []
    rows = P.parse_comments(fixture("comments_news_4675784"))
    assert rows[0]["id"] == 103916701 and rows[0]["parent_id"] is None and rows[0]["thread_id"] == 103916701
    assert rows[0]["text"] == "Red is often emotional chick color" and rows[0]["posted_at"] == "2026-11-25T08:44:12Z"
    assert rows[0]["author"]["name"] and rows[0]["author"]["link"].startswith("https://seekingalpha.com/user/")
    assert isinstance(rows[0]["author"]["comments_count"], int)
    assert any(row["parent_id"] for row in rows)                        # a reply names its parent


# ---- search, calendar -------------------------------------------------------------------

def test_searches():
    symbols = P.parse_symbol_search(fixture("search_symbols_apple"))
    assert symbols[0] == {"id": 146, "symbol": "AAPL", "name": "Apple Inc.", "link": "https://seekingalpha.com/symbol/AAPL",
                          "logo": "https://static.seekingalpha.com/cdn/s3/company_logos/mark_vector_light/AAPL.svg",
                          "logo_dark": "https://static.seekingalpha.com/cdn/s3/company_logos/mark_vector_dark/AAPL.svg"}
    assert len(symbols) == 20
    people = P.parse_people_search(fixture("search_people_zourmpanos"))
    assert people == [{"id": 106212, "type": "author", "name": "Yiannis Zourmpanos", "slug": "yiannis-zourmpanos",
                       "link": "https://seekingalpha.com/author/yiannis-zourmpanos",
                       "image": "https://seekingalpha.com/images/users_profile/049/853/134/big_pic.png"}]


def test_people_search_names_each_kind_of_row():
    rows = P.parse_people_search(fixture("search_people_brad_thomas"))
    assert rows[0] == {"id": 24223, "type": "author", "name": "Brad Thomas", "slug": "brad-thomas",
                       "link": "https://seekingalpha.com/author/brad-thomas",
                       "image": "https://seekingalpha.com/images/users_profile/000/330/973/big_pic.png"}
    group = next(row for row in rows if row["type"] == "investing_group")
    assert group["name"] == "Cash Flow Compounders - Thomas Lott" and group["slug"] is None
    assert group["link"] == "https://seekingalpha.com/mp/1322-cash-flow-compounders"
    member = next(row for row in rows if row["type"] == "member")
    assert member["link"] == "https://seekingalpha.com/user/39467346" and member["slug"] == "bm-cashflow-detective"
    assert {row["type"] for row in rows} == {"author", "investing_group", "member"}
    assert P.parse_symbol_search(fixture("search_symbols_none")) == []


def test_headlines():
    rows, total = P.parse_headlines(fixture("headlines_apple_month"))
    assert len(rows) == 20 and total > 100 and {row["type"] for row in rows} <= {"news", "article"}
    assert "<b>" not in rows[0]["title"] and "<b>" not in rows[0]["snippet"] and rows[0]["published_at"].endswith("Z")
    assert rows[0]["author"]["name"] and rows[0]["author"]["link"].startswith("https://seekingalpha.com/")
    assert P.parse_headlines(fixture("headlines_none")) == ([], 0)


def test_earnings_calendar():
    rows, pagination = P.parse_earnings_calendar(fixture("earnings_calendar_2026_12_01"), 1, 50)
    assert pagination == {"page": 1, "items_per_page": 50, "total_pages": 1, "total_count": 32}
    assert rows[0]["symbol"] == "MRVL" and rows[0]["report_date"] == "2026-12-01" and rows[0]["report_session"] == "Post-Market"
    assert rows[0]["market_cap"] > 1e10
    empty, pagination = P.parse_earnings_calendar(fixture("earnings_calendar_empty"), 1, 50)
    assert empty == [] and pagination["total_count"] == 0

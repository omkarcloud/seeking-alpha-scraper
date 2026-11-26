"""Seeking Alpha JSON -> clean dicts for every /seeking-alpha/* endpoint.

Pure functions, no I/O. The fixtures in fixtures/ are the site's own
answers, captured through fetch.py on 2026-11-26.

The API answers JSON:API documents: `data` (one record or a list), each
with `attributes`, `relationships` (type + id pairs) and `links`, and the
related records once in `included`. `_index` keys those by (type, id);
`_one` / `_many` follow a relationship into them.

Conventions of the results: times are UTC ISO text, dates YYYY-MM-DD,
HTML becomes plain text, a link is absolute, a value the site keeps for
its subscribers (or for signed-in visitors) is null.
"""
import re

from scraper_utils.dates import epoch_utc, iso_date, iso_day, iso_utc
from scraper_utils.text import clean, html_to_text, plain
from scraper_utils.values import as_dict, as_list, g, number, to_int
from seeking_alpha import refs
from seeking_alpha.refs import author_link, site_link, symbol_link

_SNAKE_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_FIGURE_RE = re.compile(r"<figure\b.*?</figure>", re.S | re.I)
_WIDGET_RE = re.compile(r'<div class="signup_widget_placeholder[^"]*"></div>', re.I)


def snake(name):
    """camelCase -> snake_case ('consumerCyclical' -> 'consumer_cyclical')."""
    return _SNAKE_RE.sub("_", str(name)).lower()


def _flag(value):
    return value if isinstance(value, bool) else None


def _text(html):
    """An HTML body -> plain text, without its picture blocks and the site's sign-up placeholder."""
    if not isinstance(html, str):
        return None
    return html_to_text(_WIDGET_RE.sub("", _FIGURE_RE.sub("", html)))


def _image(images):
    """The largest of a profile picture's sizes."""
    images = as_dict(images)
    return images.get("extra_large") or images.get("big") or images.get("medium") or images.get("small") or None


def _percent(value):
    """'15.06%' / '(2.80%)' -> 15.06 / -2.8; '-' and '' -> None."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    negative = text.startswith("(") and text.endswith(")")
    found = number(text.strip("()").rstrip("%"))
    if found is None:
        return None
    return -found if negative else found


def _bio(value):
    """A member's own profile text -> plain text; the "NA" some members type is nothing."""
    text = html_to_text(value) if isinstance(value, str) else None
    return None if text is None or text.strip().lower() in ("na", "n/a", "none", "-") else text


# ---- JSON:API ---------------------------------------------------------------------------

def _index(payload):
    return {(item.get("type"), str(item.get("id"))): item for item in as_list(as_dict(payload).get("included"))
            if isinstance(item, dict)}


def _refs_of(row, name):
    data = g(row, "relationships", name, "data")
    if isinstance(data, dict):
        data = [data]
    return [ref for ref in as_list(data) if isinstance(ref, dict)]


def _find(index, ref, *types):
    """The included record a relationship names. The API does not always
    spell the type the same on both sides (subIndustry / sub_industry), so
    the id is also looked up under `types`."""
    key = str(ref.get("id"))
    for kind in (ref.get("type"), *types):
        found = index.get((kind, key))
        if found is not None:
            return found
    return None


def _one(row, name, index, *types):
    found = [_find(index, ref, *types) for ref in _refs_of(row, name)]
    return next((item for item in found if item is not None), None)


def _many(row, name, index, *types):
    return [item for item in (_find(index, ref, *types) for ref in _refs_of(row, name)) if item is not None]


def _page_meta(payload, page, per_page):
    """The `pagination` block of a list whose `meta.page` publishes its totals."""
    meta = as_dict(g(payload, "meta", "page"))
    return {"page": page, "items_per_page": per_page, "total_pages": to_int(meta.get("totalPages")),
            "total_count": to_int(meta.get("total"))}


# ---- tickers ----------------------------------------------------------------------------

def _tag_ticker(tag):
    """A ticker tag of a news item or an article -> {symbol, name, type, exchange, link}."""
    a = as_dict(tag.get("attributes"))
    return {"symbol": a.get("name") or None, "name": clean(a.get("company")), "type": a.get("equityType") or None,
            "exchange": a.get("exchange") or None, "link": symbol_link(a.get("slug"))}


def _tickers(row, name, index):
    return [_tag_ticker(tag) for tag in _many(row, name, index, "tag")
            if g(tag, "attributes", "tagKind") in (None, "Tags::Ticker")]


def ticker_row(item):
    """A ticker record (search by slug, peers, also-followed, ETF holders) -> a compact row."""
    a = as_dict(item.get("attributes"))
    meta = as_dict(item.get("meta"))
    return {
        "id": to_int(item.get("id")),
        "symbol": a.get("name") or None,
        "name": clean(a.get("companyName") or a.get("company")),
        "link": symbol_link(a.get("slug")),
        "type": a.get("equityType") or None,
        "fund_type": a.get("fundType") or None,
        "exchange": a.get("exchange") or None,
        "currency": a.get("currency") or None,
        "sector": clean(a.get("sectorDisplay")),
        "industry": clean(a.get("industryDisplay")),
        "followers_count": to_int(a.get("followersCount")),
        "is_defunct": _flag(a.get("isDefunct")),
        "logo": meta.get("companyLogoUrlLight") or None,
    }


def parse_ticker_ids(payload):
    """The bulk ticker answer -> {slug: numeric id}; unknown tickers are simply not in it."""
    found = {}
    for item in as_list(as_dict(payload).get("data")):
        slug = g(item, "attributes", "slug")
        if slug and to_int(item.get("id")) is not None:
            found[str(slug).lower()] = to_int(item.get("id"))
    return found


# ---- symbols/search, authors/search ------------------------------------------------------

def parse_symbol_search(payload):
    rows = []
    for item in as_list(as_dict(payload).get("symbols")):
        image = as_dict(item.get("image"))
        rows.append({
            "id": to_int(item.get("id")),
            "symbol": plain(item.get("name")),          # the site marks the matched letters with <b>
            "name": plain(item.get("content")),
            "link": site_link(item.get("url")),
            "logo": image.get("light") or None,
            "logo_dark": image.get("dark") or None,
        })
    return rows


# The kinds of row the people search answers, in the words of the result. An investing group
# (`author_research`) is an author's paid service, at /mp/<id>-<name>: its id is the group's, not a person's.
PEOPLE_TYPES = {"author": "author", "user": "member", "author_research": "investing_group"}


def parse_people_search(payload):
    rows = []
    for item in as_list(as_dict(payload).get("people")):
        kind = item.get("type")
        rows.append({
            "id": to_int(item.get("id")),
            "type": PEOPLE_TYPES.get(kind, kind or None),
            "name": plain(item.get("name")),
            "slug": item.get("slug") or None,
            "link": site_link(item.get("url")),
            "image": item.get("image_url") or None,
        })
    return rows


# ---- symbols/details ----------------------------------------------------------------------

def _named_values(mapping):
    """{"consumerCyclical": 9.2} -> [{"name": "consumer_cyclical", "value": 9.2}] (the site's own keys become rows)."""
    return [{"name": snake(key), "value": number(value)} for key, value in as_dict(mapping).items()] or None


def _fund(data):
    """The fund block of symbol_data (an ETF or a mutual fund); None for a symbol that has none."""
    profile = as_dict(data.get("fundProfile"))
    if not profile and data.get("topTen") is None and data.get("indexFund") is None:
        return None
    holdings = sorted((item for item in as_dict(g(data, "topTen", "list")).values() if isinstance(item, dict)),
                      key=lambda item: to_int(item.get("rank")) or 99)
    return {
        "name": clean(profile.get("fundName")),
        "legal_name": clean(profile.get("legalName")),
        "provider": clean(profile.get("providerCompany")),
        "manager": clean(profile.get("companyName")),
        "inception_date": iso_day(profile.get("inceptionDate") or data.get("inceptionDate")),
        "is_index_fund": _flag(data.get("indexFund") if data.get("indexFund") is not None else profile.get("indexFund")),
        "is_no_load": _flag(profile.get("trueNoLoadFund")),
        "benchmark": clean(data.get("prospectusPrimaryBenchmark")),
        "net_assets": number(profile.get("netAssets")),
        "currency": profile.get("currency") or None,
        "month_end_nav": number(profile.get("monthEndNav")),
        "month_end_nav_date": iso_day(profile.get("monthEndNavDate")),
        "minimum_initial_investment": number(profile.get("minimumInitialInvestment")),
        "holdings_count": to_int(data.get("numNetHoldings")) or to_int(g(data, "topTen", "numOfHoldings")),
        "top_holdings_weight_percent": number(g(data, "topTen", "total")),
        "strategy": clean(profile.get("investmentStrategy")),
        "summary": clean(data.get("aiDescription")),
        "top_holdings": [{
            "rank": to_int(item.get("rank")),
            "symbol": item.get("symbol") if item.get("isValidSymbol") else None,
            "name": clean(item.get("companyName")),
            "weight_percent": number(item.get("weighting")),
            "country": clean(item.get("country")),
            "as_of_date": iso_day(item.get("top10AsOfDate")),
        } for item in holdings] or None,
        "sector_weights": _named_values(data.get("stockHoldings")),
        "bond_weights": _named_values(data.get("bondHoldings")),
    }


def parse_symbol(payload, data_payload=None):
    """The symbol record (symbols/<slug>) with the symbol_data fields -> the details answer."""
    index = _index(payload)
    row = as_dict(as_dict(payload).get("data"))
    a = as_dict(row.get("attributes"))
    meta = as_dict(row.get("meta"))
    company = as_dict(g(_one(row, "companyInfo", index, "companyInfo") or {}, "attributes"))
    defunct = as_dict(g(_one(row, "defunct", index, "defunct") or {}, "attributes"))
    asset_class = as_dict(g(_one(row, "assetClass", index, "asset_class") or {}, "attributes"))
    sub_class = as_dict(g(_one(row, "subClass", index, "sub_class") or {}, "attributes"))
    etf_extra = as_dict(g(_one(row, "etfTagExtra", index, "etf_tag_extra") or {}, "attributes"))
    data = as_dict(g(data_payload, "data", 0, "attributes")) if data_payload else {}
    website = clean(company.get("webpage"))
    if website and not website.startswith(("http://", "https://")):
        website = "https://" + website
    street = [clean(company.get(key)) for key in ("streetaddress", "streetaddress2", "streetaddress3", "streetaddress4")]
    counters = as_dict(g(payload, "meta", "contentCounters"))
    cagrs = [{"since_year": to_int(year), "percent": number(value)}
             for year, value in sorted(as_dict(data.get("dividendCagrs")).items(), reverse=True)]
    return {
        "id": to_int(row.get("id")),
        "symbol": a.get("name") or None,
        "name": clean(a.get("companyName") or a.get("company")),
        "link": symbol_link(a.get("slug")),
        "type": a.get("equityType") or None,
        "fund_type": a.get("fundType") or None,
        "exchange": a.get("exchange") or None,
        "currency": a.get("currency") or None,
        "sector": clean(a.get("sectorDisplay")),
        "industry": clean(a.get("industryDisplay")),
        "asset_class": clean(asset_class.get("name")),
        "asset_sub_class": clean(sub_class.get("name")),
        "fund_group": clean(etf_extra.get("specific_group")),
        "description": clean(company.get("businessDescription")) or clean(data.get("longDesc")),
        "logo": meta.get("companyLogoUrlLight") or None,
        "logo_dark": meta.get("companyLogoUrlDark") or None,
        "followers_count": to_int(a.get("followersCount")),
        "is_defunct": _flag(a.get("isDefunct")),
        "defunct_reason": clean(defunct.get("reason")),
        "defunct_since": iso_day(defunct.get("since")),
        "is_reit": _flag(a.get("isReit")),
        "is_bdc": _flag(a.get("isBdc")),
        "is_etn": _flag(a.get("isEtn")),
        "founded_year": to_int(company.get("yearfounded")),
        "employees_count": to_int(company.get("numberOfEmployees")),
        "website": website,
        "phone": clean(company.get("officephonevalue")),
        "address": {
            "street": ", ".join(part for part in street if part) or None,
            "city": clean(company.get("city")),
            "state": clean(company.get("state")),
            "postal_code": clean(company.get("zipcode")),
            "country": clean(company.get("country")),
        },
        "valuation": {
            "pe_forward": number(data.get("peRatioFwd")),
            "pe_trailing": number(data.get("lastClosePriceEarningsRatio")),
            "eps_estimate": number(data.get("estimateEps")),
            "eps_diluted": number(data.get("dilutedEpsExclExtraItmes")),
            "ffo_estimate": number(data.get("estimateFfo")),
            "ffo_per_share_diluted": number(data.get("ffoPerShareDiluted")),
        },
        "dividend": {
            "yield_percent": number(data.get("divYield")),
            "forward_yield_percent": number(data.get("divYieldFwd")),
            "last_ex_date": iso_day(data.get("lastDivDate")),
            "growth": cagrs or None,
        },
        "debt": {
            "debt_to_equity_percent": number(data.get("debtEq")),
            "total_debt_to_capital_percent": number(data.get("totDebtCap")),
            "long_term_debt_to_equity_percent": number(data.get("ltDebtEquity")),
            "long_term_debt_to_capital_percent": number(data.get("ltDebtCap")),
            "total_liabilities_to_assets_percent": number(data.get("totLiabTotAssets")),
        },
        "fund": _fund(data),
        "content_counts": {
            "news": to_int(counters.get("news")),
            "analysis": to_int(counters.get("analysis")),
            "transcripts": to_int(counters.get("transcripts")),
            "press_releases": to_int(counters.get("pressReleases")),
        },
    }


# ---- symbols/quote ------------------------------------------------------------------------

def parse_quotes(payload):
    """real_time_quotes -> {slug: quote row}."""
    quotes = {}
    for item in as_list(as_dict(payload).get("real_time_quotes")):
        slug = str(item.get("sa_slug") or "").lower()
        if not slug:
            continue
        last, previous = number(item.get("last")), number(item.get("prev_close"))
        change = round(last - previous, 4) if last is not None and previous is not None else None
        quotes[slug] = {
            "symbol": slug.upper(),
            "id": to_int(item.get("sa_id")),
            "link": symbol_link(slug),
            "last": last,
            "change": change,
            "change_percent": round(change / previous * 100, 2) if change is not None and previous else None,
            "open": number(item.get("open")),
            "high": number(item.get("high")),
            "low": number(item.get("low")),
            "close": number(item.get("close")),
            "previous_close": previous,
            "volume": number(item.get("volume")),
            "volume_usd": number(item.get("volume_usd")),        # a crypto pair's volume in dollars
            "last_trade_at": iso_utc(item.get("last_time")),
            "extended_hours": {
                "price": number(item.get("ext_price")),
                "session": item.get("ext_market") or None,
                "at": iso_utc(item.get("ext_time")),
            },
            "status": clean(item.get("info")),
            "updated_at": iso_utc(item.get("updated_at")),
        }
    return quotes


# ---- symbols/history, symbols/chart -------------------------------------------------------

def parse_history(payload):
    """historical_prices -> (rows, {slug: first pricing date}). Each row names its symbol."""
    slugs = {str(item.get("id")): g(item, "attributes", "slug") for item in as_list(as_dict(payload).get("included"))
             if item.get("type") == "ticker"}
    rows = []
    for item in as_list(as_dict(payload).get("data")):
        a = as_dict(item.get("attributes"))
        slug = slugs.get(str(g(item, "relationships", "ticker", "data", "id")))
        rows.append({
            "symbol": slug.upper() if slug else None,
            "date": iso_day(a.get("as_of_date")),
            "open": number(a.get("open")),
            "high": number(a.get("high")),
            "low": number(a.get("low")),
            "close": number(a.get("close")),
            "volume": number(a.get("volume")),
            "dividend_adjustment_factor": number(a.get("div_adj_factor")),
        })
    first = {str(item.get("slug")).lower(): iso_day(item.get("first_pricing_date"))
             for item in as_list(g(payload, "meta", "first_pricing_dates")) if isinstance(item, dict) and item.get("slug")}
    return rows, first


def parse_chart(payload):
    """lua_charts -> the bars, oldest first. The site keys them by New York
    wall-clock time ('2026-11-20 09:30:00'); `time` keeps that clock."""
    bars = []
    for stamp, bar in sorted(as_dict(as_dict(payload).get("attributes")).items()):
        if not isinstance(bar, dict):
            continue
        bars.append({
            "time": stamp.replace(" ", "T"),
            "open": number(bar.get("open")),
            "high": number(bar.get("high")),
            "low": number(bar.get("low")),
            "close": number(bar.get("close")),
            "volume": number(bar.get("volume")),
            "adjustment_factor": number(bar.get("adj")),
            "session": bar.get("session") or None,
        })
    return bars


# ---- symbols/dividends, symbols/splits ----------------------------------------------------

def parse_dividends(payload):
    rows = []
    for item in as_list(as_dict(payload).get("data")):
        a = as_dict(item.get("attributes"))
        rows.append({
            "ex_date": iso_day(a.get("ex_date")),
            "record_date": iso_day(a.get("record_date")),
            "pay_date": iso_day(a.get("pay_date")),
            "declare_date": iso_day(a.get("declare_date")),
            "amount": number(a.get("amount")),
            "adjusted_amount": number(a.get("adjusted_amount")),
            "split_adjustment_factor": number(a.get("split_adj_factor")),
            "frequency": str(a["freq"]).lower() if a.get("freq") else None,
            "type": clean(a.get("type")),
            "year": to_int(a.get("year")),
        })
    return rows


def parse_dividends_by_year(payload):
    """group_by=year: one row a year with the year's total, adjusted for splits."""
    return [{"year": to_int(g(item, "attributes", "year")), "adjusted_amount": number(g(item, "attributes", "adjusted_amount"))}
            for item in as_list(as_dict(payload).get("data"))]


def parse_splits(payload):
    rows = []
    for item in as_list(as_dict(payload).get("data")):
        a = as_dict(item.get("attributes"))
        numerator, denominator = number(a.get("numerator")), number(a.get("denominator"))
        rows.append({
            "date": iso_date(a.get("date")),
            "numerator": numerator,
            "denominator": denominator,
            "ratio": f"{numerator:g}:{denominator:g}" if numerator is not None and denominator is not None else None,
        })
    return sorted(rows, key=lambda row: row["date"] or "", reverse=True)


# ---- symbols/financials -------------------------------------------------------------------

def parse_financials(payload):
    """fundamentals_metrics -> the statement's sections. A period the site
    keeps for its subscribers (anything older than five years) has null
    values and `is_locked` true."""
    sections = []
    for section in as_list(payload):
        if not isinstance(section, dict):
            continue
        rows = []
        for row in as_list(section.get("rows")):
            cells = []
            for cell in as_list(row.get("cells")):
                locked = cell.get("class") == "archive-lock"
                cells.append({
                    "period": clean(cell.get("name")),
                    "value": None if locked else number(cell.get("raw_value")) if cell.get("raw_value") is not None
                    else number(cell.get("value")),
                    "change_percent": None if locked else _percent(cell.get("yoy_value")),
                    "percent_of_revenue": None if locked else _percent(cell.get("revenue_percent")),
                    "is_locked": locked,
                })
            rows.append({"name": row.get("name") or None, "label": clean(row.get("value") or row.get("term")),
                         "is_subtotal": bool(row.get("bold")), "values": cells})
        sections.append({"title": clean(section.get("title")), "rows": rows})
    return sections


# ---- symbols/estimates --------------------------------------------------------------------

_ESTIMATE_GROUPS = {
    "eps_normalized": {"actual": "eps_normalized_actual", "consensus_low": "eps_normalized_consensus_low",
                       "consensus_mean": "eps_normalized_consensus_mean", "consensus_high": "eps_normalized_consensus_high",
                       "analysts_count": "eps_normalized_num_of_estimates"},
    "eps_gaap": {"actual": "eps_gaap_actual", "consensus_mean": "eps_gaap_consensus_mean"},
    "ffo": {"actual": "ffo_actual", "consensus_mean": "ffo_consensus_mean"},
    "revenue": {"actual": "revenue_actual", "consensus_low": "revenue_consensus_low",
                "consensus_mean": "revenue_consensus_mean", "consensus_high": "revenue_consensus_high",
                "analysts_count": "revenue_num_of_estimates"},
}


def parse_estimates(payload, ticker_id):
    """symbol_data/estimates -> one ticker's periods, oldest first. Each
    item of the answer is keyed by the period's distance from the current
    one ("-1", "0", "1"); here a period is one row with every item."""
    items = as_dict(g(payload, "estimates", str(ticker_id)))
    periods = {}
    for name, by_period in items.items():
        for relative, entries in as_dict(by_period).items():
            entry = as_dict(as_list(entries)[0] if as_list(entries) else None)
            period = as_dict(entry.get("period"))
            slot = periods.setdefault(to_int(relative), {"period": period, "values": {}})
            slot["period"] = slot["period"] or period
            slot["values"][name] = number(entry.get("dataitemvalue"))
    rows = []
    for relative in sorted(key for key in periods if key is not None):
        period, values = periods[relative]["period"], periods[relative]["values"]
        row = {
            "relative_period": relative,
            "fiscal_year": to_int(period.get("fiscalyear")),
            "fiscal_quarter": to_int(period.get("fiscalquarter")),
            "period_end_date": iso_day(period.get("periodenddate")),
            "reported_at": iso_utc(period.get("advancedate")),
        }
        for group, names in _ESTIMATE_GROUPS.items():
            row[group] = {key: (to_int(values.get(item)) if key == "analysts_count" else values.get(item))
                          for key, item in names.items()}
        rows.append(row)
    return rows


def parse_earnings_date(payload):
    """estimated_earning_announces -> {date, time} of the next report, or None."""
    entry = next((value for value in as_dict(payload).values() if isinstance(value, dict)), None)
    if not entry or not entry.get("release_date"):
        return None
    return {"date": iso_day(entry.get("release_date")), "session": clean(entry.get("release_time"))}


# ---- symbols/ratings ----------------------------------------------------------------------

_GRADES = ("A+", "A", "A-", "B+", "B", "B-", "C+", "C", "C-", "D+", "D", "D-", "F")     # the site's 1 to 13 scale


def _grade(value):
    value = to_int(value)
    return _GRADES[value - 1] if value is not None and 1 <= value <= len(_GRADES) else None


def _rating(value):
    """A rating on the site's 1 to 5 scale; the -1 it sends for "no rating" (an ETF's Wall Street rating) -> None."""
    value = number(value)
    return value if value is not None and value > 0 else None


def _rating_row(item):
    a = as_dict(item.get("attributes"))
    ratings = as_dict(a.get("ratings"))
    return {
        "date": iso_day(a.get("asDate")),
        "wall_street_rating": _rating(ratings.get("sellSideRating")),
        "quant_rating": _rating(ratings.get("quantRating")),
        "sa_analysts_rating": _rating(ratings.get("authorsRating")),
        "is_locked": _flag(g(item, "meta", "is_locked")),
    }


def parse_rating_periods(payload):
    """rating/periods -> the ratings today, 3 and 6 months ago. The quant
    and SA-analyst ratings and the factor grades are in the answer only
    where the site shows them without a subscription (the 6-months-ago row)."""
    rows = []
    for item in as_list(as_dict(payload).get("data")):
        ratings = as_dict(g(item, "attributes", "ratings"))
        row = _rating_row(item)
        counts = {name: to_int(ratings.get(key)) for name, key in (
            ("strong_buy", "authorsRatingStrongBuyCount"), ("buy", "authorsRatingBuyCount"), ("hold", "authorsRatingHoldCount"),
            ("sell", "authorsRatingSellCount"), ("strong_sell", "authorsRatingStrongSellCount"))}
        grades = {name: _grade(ratings.get(key)) for name, key in (
            ("value", "valueGrade"), ("growth", "growthGrade"), ("profitability", "profitabilityGrade"),
            ("momentum", "momentumGrade"), ("eps_revisions", "epsRevisionsGrade"),
            ("dividend_safety", "divSafetyCategoryGrade"), ("dividend_growth", "divGrowthCategoryGrade"),
            ("dividend_yield", "dividendYieldGrade"), ("dividend_consistency", "divConsistencyCategoryGrade"))}
        rows.append({
            "months_ago": to_int(g(item, "meta", "period")),
            **row,
            "sa_analysts_count": to_int(ratings.get("authorsCount")),
            "sa_analysts_ratings": counts if any(value is not None for value in counts.values()) else None,
            "factor_grades": grades if any(grades.values()) else None,
        })
    return rows


def parse_rating_history(payload):
    return [_rating_row(item) for item in as_list(as_dict(payload).get("data"))]


# ---- symbols/metrics ----------------------------------------------------------------------

_METRIC_DATES = ("div_pay_date", "last_div_date")     # the site sends these two as epoch seconds


def parse_metrics(payload):
    """metrics -> {slug: {field: value}}."""
    fields = {str(item.get("id")): g(item, "attributes", "field") for item in as_list(as_dict(payload).get("included"))
              if item.get("type") == "metric_type"}
    slugs = {str(item.get("id")): g(item, "attributes", "slug") for item in as_list(as_dict(payload).get("included"))
             if item.get("type") == "ticker"}
    found = {}
    for item in as_list(as_dict(payload).get("data")):
        field = fields.get(str(g(item, "relationships", "metric_type", "data", "id")))
        slug = slugs.get(str(g(item, "relationships", "ticker", "data", "id")))
        if not field or not slug:
            continue
        value = g(item, "attributes", "value")
        if field in _METRIC_DATES:
            value = iso_day(epoch_utc(value)) or iso_day(value)
        elif number(value) is not None:
            value = number(value)
        elif isinstance(value, str):
            value = clean(value)
        else:
            value = None
        found.setdefault(str(slug).lower(), {})[field] = value
    return found


# ---- symbols/ownership --------------------------------------------------------------------

def parse_shares(payload):
    holders = [{
        "type": g(item, "attributes", "ownertypeid") or None,
        "shares": to_int(g(item, "attributes", "sharesheld")),
        "percent": number(g(item, "attributes", "percentage")),
    } for item in as_list(as_dict(payload).get("data"))]
    return holders, to_int(g(payload, "meta", "totalShares"))


def parse_insiders(payload):
    rows = []
    for item in as_list(as_dict(payload).get("data")):
        a = as_dict(item.get("attributes"))
        rows.append({
            "id": to_int(item.get("id")),
            "name": clean(a.get("fullName")),
            "position": clean(a.get("position")),
            "transaction_type": str(a["transactionType"]).lower() if a.get("transactionType") else None,
            "transaction_kind": a.get("insidertransactiontypeid") or None,
            "date": iso_day(a.get("date")),
            "shares": number(a.get("shares")),
            "price": number(a.get("price")),
            "value": number(a.get("totalValue")),
            "shares_owned_after": number(a.get("remainingOwnership")),
            "is_planned_10b5_1": _flag(a.get("10b5-1")),
        })
    return rows


def parse_ticker_rows(payload):
    return [ticker_row(item) for item in as_list(as_dict(payload).get("data")) if isinstance(item, dict)]


# ---- symbols/options ----------------------------------------------------------------------

def parse_option_expirations(payload):
    """option_expirations -> the expiry dates (YYYY-MM-DD), soonest first."""
    dates = [iso_date(value) for value in as_list(g(payload, "data", "attributes", "dates"))]
    return sorted(date for date in dates if date)


def parse_option_chain(payload):
    rows = []
    for item in as_list(as_dict(payload).get("options")):
        rows.append({
            "contract": item.get("symbol") or None,
            "type": item.get("option_type") or None,
            "strike": number(item.get("strike_price")),
            "expiration_date": iso_day(item.get("expiration_date")),
            "currency": item.get("currency") or None,
            "last": number(item.get("last")),
            "change": number(item.get("change")),
            "change_percent": number(item.get("percent_change")),
            "bid": number(item.get("bid")),
            "bid_size": to_int(item.get("bid_size")),
            "ask": number(item.get("ask")),
            "ask_size": to_int(item.get("ask_size")),
            "open": number(item.get("open")),
            "high": number(item.get("high")),
            "low": number(item.get("low")),
            "close": number(item.get("close")),
            "previous_close": number(item.get("previous_close")),
            "volume": to_int(item.get("volume")),
            "open_interest": to_int(item.get("open_interest")),
            "open_interest_date": iso_day(item.get("open_interest_date")),
            "is_in_the_money": _flag(item.get("in_the_money")),
            "last_trade_at": iso_utc(item.get("last_time")),
        })
    return rows


# ---- filings ------------------------------------------------------------------------------

def parse_filings(payload):
    index = _index(payload)
    rows = []
    for item in as_list(as_dict(payload).get("data")):
        a = as_dict(item.get("attributes"))
        form = as_dict(g(_one(item, "form_type", index, "filing_form_type") or {}, "attributes"))
        rows.append({
            "id": to_int(item.get("id")),
            "form": form.get("sec_code") or None,
            "description": clean(form.get("description")),
            "category": form.get("category") or None,
            "link": site_link(g(item, "links", "self")),
            "accession_number": a.get("dcn") or None,
            "filed_at": iso_utc(a.get("filed_at")),
            "added_at": iso_utc(a.get("date_added")),
            "comments_count": to_int(a.get("comment_count")),
            "is_pro_only": _flag(a.get("is_locked_pro")),
        })
    return rows


def parse_filing(payload):
    row = as_dict(as_dict(payload).get("data"))
    a = as_dict(row.get("attributes"))
    return {
        "id": to_int(row.get("id")),
        "title": clean(g(payload, "meta", "page", "title")),
        "form": a.get("sec_code") or None,
        "description": clean(a.get("description")),
        "link": site_link(g(row, "links", "canonical") or g(row, "links", "self")),
        "filed_at": iso_utc(a.get("filed_at")),
        "pdf_link": site_link(a.get("pdf_path")) if a.get("has_pdf") else None,
        "text": html_to_text(a.get("content")) if a.get("has_html") else None,
    }


# ---- news, articles, transcripts, press releases ------------------------------------------

_KINDS = {"pressRelease": "press_release", "fullPressRelease": "press_release", "fullArticle": "article"}


def _author_of(item, full=False):
    """An author as a list row carries it (`full` adds what a details answer has)."""
    if not item:
        return None
    a = as_dict(item.get("attributes"))
    profile = g(item, "links", "profileUrl") or g(item, "links", "self")
    # A news editor's record carries the news desk's slug; the profile link names the editor's own page.
    slug = profile.rsplit("/", 1)[-1] if isinstance(profile, str) and "/author/" in profile else a.get("slug")
    author = {
        "id": to_int(a.get("userId")) or to_int(item.get("id")),
        "name": clean(a.get("nick")),
        "slug": slug or None,
        "link": author_link(slug) or site_link(profile),
        "image": _image(a.get("image")),
    }
    if full:
        author.update({
            "company": clean(a.get("company")),
            "bio": html_to_text(a.get("bio")),
            "followers_count": to_int(a.get("followersCount")),
            "contributor_since": to_int(a.get("contributorSince")),
        })
    return author


def _themes(value):
    """The record's themes: the title the site shows, or the slug of a theme
    it lists without one (multiple-expansion). Its other untitled tags are
    internal labels (news-metered, gics-sector-tags) and are left out."""
    names = []
    for theme in as_dict(value).values():
        if not isinstance(theme, dict):
            continue
        name = clean(theme.get("title")) or (theme.get("slug") if theme.get("kind") == "common" else None)
        if name and name not in names:
            names.append(name)
    return names


def content_row(item, index):
    """One row of a list of news, articles, transcripts or press releases."""
    a = as_dict(item.get("attributes"))
    kind = item.get("type")
    author = _one(item, "author", index, "author", "newsAuthorUser", "pressReleaseAuthor", "user")
    return {
        "id": to_int(item.get("id")),
        "type": _KINDS.get(kind, kind),
        "title": clean(a.get("title")),
        "link": site_link(g(item, "links", "self")),
        "published_at": iso_utc(a.get("publishOn")),
        "preview": _text(a.get("content")),
        "image": a.get("gettyImageUrl") or g(item, "links", "uriImage") or None,
        "comments_count": to_int(a.get("commentCount")),
        "is_pro_only": _flag(a.get("isLockedPro")),
        "is_paywalled": _flag(a.get("isPaywalled")),
        "themes": _themes(a.get("themes")),
        "primary_tickers": _tickers(item, "primaryTickers", index),
        "secondary_tickers": _tickers(item, "secondaryTickers", index),
        "author": _author_of(author),
    }


def parse_content_list(payload, page, per_page):
    """A list whose meta publishes its totals -> (rows, pagination)."""
    index = _index(payload)
    rows = [content_row(item, index) for item in as_list(as_dict(payload).get("data")) if isinstance(item, dict)]
    return rows, _page_meta(payload, page, per_page)


def _ratings(item, index):
    """The article's own ratings (one per ticker it rates), in the words of the rating filter."""
    names = [refs.SENTIMENT_NAMES.get(g(found, "attributes", "type")) for found in _many(item, "sentiments", index, "sentiment")]
    return sorted(set(name for name in names if name)) or None


def parse_content(payload, audio=False):
    """A news item, an article, a transcript or a press release in full ->
    the details answer. `text` is the part the site gives a visitor who is
    not signed in: `is_text_complete` says whether that is all of it.
    `audio` adds the recording a transcript links to."""
    index = _index(payload)
    item = as_dict(as_dict(payload).get("data"))
    a = as_dict(item.get("attributes"))
    kind = _KINDS.get(item.get("type"), item.get("type"))
    if a.get("isTranscript"):
        kind = "transcript"
    author = _one(item, "author", index, "author", "newsAuthorUser", "pressReleaseAuthor", "user")
    text = _text(a.get("content"))
    locked = bool(a.get("isMpwLocked") or a.get("isPaywalled") or a.get("isLockedPro"))
    tags = [clean(g(tag, "attributes", "name")) for tag in _many(item, "otherTags", index, "tag")
            if g(tag, "attributes", "tagKind") != "Tags::Ticker"]
    result = {
        "id": to_int(item.get("id")),
        "type": kind,
        "title": clean(a.get("title")),
        "link": site_link(g(item, "links", "canonical") or g(item, "links", "self")),
        "published_at": iso_utc(a.get("publishOn")),
        "modified_at": iso_utc(a.get("lastModified")),
        "description": clean(g(payload, "meta", "page", "description")),
        "summary": [clean(line) for line in as_list(a.get("summary")) if clean(line)] or None,
        "text": text,
        "is_text_complete": bool(text) and not locked,
        "is_pro_only": _flag(a.get("isLockedPro")),
        "is_paywalled": _flag(a.get("isPaywalled")),
        "is_exclusive": _flag(a.get("isExclusive")),
        "ratings": _ratings(item, index),
        "source": clean(g(_one(item, "acquireService", index, "acquireService") or {}, "attributes", "providerName")),
        "disclosure": plain(a.get("disclosure")),
        "image": a.get("gettyImageUrl") or None,
        "audio_duration_seconds": number(a.get("audioDuration")),
        "comments_count": to_int(a.get("commentCount")),
        "likes_count": to_int(a.get("likesCount")),
        "language": a.get("locale") or None,
        "translations": [code for code in as_list(a.get("availableTranslations")) if isinstance(code, str)],
        "themes": _themes(a.get("themes")),
        "tags": [tag for tag in tags if tag],
        "primary_tickers": _tickers(item, "primaryTickers", index),
        "secondary_tickers": _tickers(item, "secondaryTickers", index),
        "author": _author_of(author, full=True),
    }
    if audio:
        result["audio_link"] = a.get("transcriptPath") or None
    return result


def parse_trending(payload, page, per_page):
    """news/trending, articles/trending -> (rows, pagination): title, link, picture and author."""
    index = _index(payload)
    rows = []
    for item in as_list(as_dict(payload).get("data")):
        author = _one(item, "author", index, "author", "user", "newsAuthorUser")
        rows.append({
            "id": to_int(item.get("id")),
            "type": item.get("type") or None,
            "title": clean(g(item, "attributes", "title")),
            "link": site_link(g(item, "links", "self")),
            "image": g(item, "links", "uriImage") or None,
            "author": _author_of(author),
        })
    return rows, _page_meta(payload, page, per_page)


# ---- headlines/search ---------------------------------------------------------------------

def parse_headlines(payload):
    """searches/headlines -> (rows, total). News and articles come mixed, in the site's own shape."""
    rows = []
    for item in as_list(as_dict(payload).get("data")):
        rows.append({
            "id": to_int(item.get("id")),
            "type": item.get("type") or None,
            "title": plain(item.get("name")),
            "link": site_link(item.get("url")),
            "snippet": plain(item.get("content")),
            "published_at": iso_utc(item.get("date")),
            "comments_count": to_int(item.get("comments_count")),
            "author": {
                "name": clean(item.get("author")),
                "link": site_link(item.get("author_uri")),
                "image": item.get("author_image") or None,
            },
        })
    return rows, to_int(g(payload, "meta", "page", "total"))


# ---- comments -----------------------------------------------------------------------------

def parse_comment_map(payload):
    """comment_maps -> every comment id in the site's order (newest thread first, a reply after its parent)."""
    return [str(item.get("id")) for item in as_list(as_dict(payload).get("data")) if item.get("id") is not None]


def parse_comments(payload):
    index = _index(payload)
    rows = []
    for item in as_list(as_dict(payload).get("data")):
        a = as_dict(item.get("attributes"))
        user = as_dict(g(_one(item, "user", index, "commentAuthor") or {}, "attributes"))
        rows.append({
            "id": to_int(item.get("id")),
            "parent_id": to_int(a.get("parentId")),
            "thread_id": to_int(a.get("topParentId")),
            "text": _text(a.get("content")),
            "posted_at": iso_utc(a.get("createdOn")),
            "likes_count": to_int(a.get("likesCount")),
            "is_pinned": _flag(a.get("pinned")),
            "is_edited": _flag(a.get("edited")),
            "language": a.get("originalLanguage") or None,
            "author": {
                "id": to_int(user.get("userId")),
                "name": clean(user.get("nick")),
                "link": site_link(f"/user/{user['userId']}") if user.get("userId") else None,
                "image": _image(user.get("image")),
                "bio": _bio(user.get("bio")),
                "comments_count": to_int(user.get("commentsCount")),
                "contributor_status": user.get("contributorStatus") or None,
                "badges": [badge for badge in as_list(user.get("authorBadges")) if isinstance(badge, str)],
            },
        })
    return rows


# ---- authors/details ----------------------------------------------------------------------

def parse_author(payload, symbols_payload=None):
    item = as_dict(as_dict(payload).get("data"))
    a = as_dict(item.get("attributes"))
    links = as_dict(item.get("links"))
    counts = as_dict(a.get("count"))
    details = as_dict(a.get("contributorDetails"))
    service = as_dict(links.get("site"))
    return {
        "id": to_int(item.get("id")),
        "user_id": to_int(a.get("userId")),
        "name": clean(a.get("nick")),
        "slug": a.get("slug") or None,
        "link": author_link(a.get("slug")),
        "title": clean(a.get("authorTitle")),
        "company": clean(a.get("company")),
        "bio": html_to_text(a.get("bio")),
        "image": _image(a.get("image")),
        "contributor_since": to_int(a.get("contributorSince")),
        "followers_count": to_int(a.get("followersCount")),
        "following_count": to_int(counts.get("following")),
        "articles_count": to_int(counts.get("articles")),
        "blog_posts_count": to_int(counts.get("instablogs")),
        "comments_count": to_int(counts.get("comments")),
        "likes_count": to_int(counts.get("likes")),
        "comment_likes_count": to_int(counts.get("comment_likes")),
        "tags": [{"name": clean(name), "values": [clean(value) for value in as_list(values) if clean(value)]}
                 for name, values in as_dict(details.get("bio_tags")).items()],
        "experience": [clean(value) if isinstance(value, str) else value for value in as_list(details.get("professional_experience"))],
        "education": [clean(value) if isinstance(value, str) else value for value in as_list(details.get("education"))],
        "memberships": [clean(value) if isinstance(value, str) else value for value in as_list(details.get("professional_membership"))],
        "linkedin": links.get("linkedinUrl") or None,
        "twitter": links.get("twitterUrl") or None,
        "investing_group": {"name": clean(service.get("name")), "link": service.get("url") or None} if service.get("url") else None,
        "top_symbols": parse_author_symbols(symbols_payload) if symbols_payload is not None else None,
    }


def parse_author_symbols(payload):
    """top_covered_symbols -> the tickers the author writes about most, each with the latest article on it."""
    latest = as_dict(as_dict(payload).get("meta"))
    rows = []
    for item in as_list(as_dict(payload).get("data")):
        a = as_dict(item.get("attributes"))
        article = as_dict(latest.get(a.get("slug")))
        rows.append({
            "symbol": a.get("name") or None,
            "name": clean(a.get("company")),
            "link": symbol_link(a.get("slug")),
            "exchange": a.get("exchange") or None,
            "latest_article": {"title": clean(article.get("title")), "link": site_link(article.get("uri"))} if article else None,
        })
    return rows


# ---- calendar/earnings --------------------------------------------------------------------

def parse_earnings_calendar(payload, page, per_page):
    rows = []
    for item in as_list(as_dict(payload).get("data")):
        a = as_dict(item.get("attributes"))
        rows.append({
            "id": to_int(item.get("id")),
            "symbol": a.get("slug") or None,
            "name": clean(a.get("name")),
            "link": symbol_link(a.get("slug")),
            "exchange": a.get("exchange") or None,
            "report_date": iso_day(a.get("release_date")),
            "report_session": clean(a.get("release_time")),
            "market_cap": number(a.get("marketcap")),
        })
    meta = as_dict(as_dict(payload).get("meta"))
    return rows, {"page": page, "items_per_page": per_page, "total_pages": to_int(meta.get("total_pages")),
                  "total_count": to_int(meta.get("total_count"))}

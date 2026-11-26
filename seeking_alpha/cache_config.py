"""Cache TTL per /seeking-alpha/* surface (cache.py, keyed on the validated
params). A cached answer is also a call the site never sees, and the site
gives one address only 15 to 20 calls (notes/config/seeking_alpha.md), so
every TTL is as long as its data stays true.
"""
from datetime import timedelta

# a ticker's numeric id (chart, estimates, options chain need it): it never changes
TICKER_ID_CACHE = timedelta(days=30)
# the symbol record: profile, company information, fund holdings (monthly), follower count
SYMBOL_CACHE = timedelta(hours=6)
# real-time quotes: the site's own page refreshes them every 60 s
QUOTE_CACHE = timedelta(seconds=30)
# daily prices: a closed day never changes, today's row moves until the close
HISTORY_CACHE = timedelta(minutes=30)
# price bars: the 1D and 5D charts carry the running session
CHART_CACHE = timedelta(minutes=5)
# dividends are declared a few times a year, splits once in years
DIVIDENDS_CACHE = timedelta(hours=12)
SPLITS_CACHE = timedelta(hours=24)
# statements change with a quarterly filing
FINANCIALS_CACHE = timedelta(hours=12)
# analysts revise estimates through the day
ESTIMATES_CACHE = timedelta(hours=2)
# ratings: one row a day
RATINGS_CACHE = timedelta(hours=2)
# metrics: price-based ratios move with the quote, the rest quarterly
METRICS_CACHE = timedelta(minutes=30)
# holder shares are filed quarterly, insider trades within two days
OWNERSHIP_CACHE = timedelta(hours=6)
# similar and also-followed tickers: recomputed by the site now and then
PEERS_CACHE = timedelta(hours=24)
# the list of expiry dates changes once a day at most; a chain's prices move all session
OPTION_DATES_CACHE = timedelta(hours=6)
OPTION_CHAIN_CACHE = timedelta(minutes=5)
# a symbol's filings: a new one appears within minutes of the SEC's release
FILINGS_CACHE = timedelta(minutes=30)
# a filing's text never changes
FILING_CACHE = timedelta(days=30)
# lists of news, articles, transcripts and press releases: a busy list gains a row every few minutes
LIST_CACHE = timedelta(minutes=5)
TRENDING_CACHE = timedelta(minutes=15)
# a news item is short and may be updated in its first hour
NEWS_CACHE = timedelta(hours=1)
# an article, a transcript and a press release are final once published; their comment count is not
ARTICLE_CACHE = timedelta(hours=6)
PRESS_RELEASE_CACHE = timedelta(hours=24)
# comments: the id map of a record and each page of comment bodies
COMMENTS_CACHE = timedelta(minutes=10)
# symbol and people search: tickers and authors are added slowly
SEARCH_CACHE = timedelta(hours=12)
# headline search ranks fresh news
HEADLINES_CACHE = timedelta(minutes=15)
# an author's profile and counts
AUTHOR_CACHE = timedelta(hours=6)
# the earnings calendar of a day: report dates are confirmed or moved through the week
CALENDAR_CACHE = timedelta(hours=1)

# 🚀 Seeking Alpha Scraper

Seeking Alpha Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Seeking Alpha data for free.

## ✨ What Can I Get?

- 📈 **Full profiles of 10,000+ rated stocks and ETFs** — company, website, phone, HQ, employees, valuation, dividend growth, debt ratios and fund holdings
- 💹 **Prices back to 1996 and 92 metrics per ticker** — live quotes, charts, 5 years of financial statements, EPS & revenue estimates, options chains and insider trades
- 📰 **5,000+ analysis articles a month & 400 news updates a day** — title, summary bullets, author, tickers, ratings and comment count
- 💬 **200,000 comments a month & 18,000+ analysts** — comment text, likes and replies; analyst bio, followers, LinkedIn and X

## 📈 Example: A Full Seeking Alpha Stock

```json
{
  "id": 146,
  "symbol": "AAPL",
  "name": "Apple Inc.",
  "link": "https://seekingalpha.com/symbol/AAPL",
  "type": "stocks",
  "exchange": "NASDAQ",
  "sector": "Information Technology",
  "industry": "Technology Hardware, Storage and Peripherals",
  "description": "Apple Inc. designs, manufactures, and markets smartphones, personal computers, tablets, wearables, and accessories. …",
  "followers_count": 2920505,
  "founded_year": 1976,
  "employees_count": 167000,
  "website": "https://www.apple.com",
  "phone": "(408) 996-1010",
  "address": { "street": "One Apple Park Way, MS 927-4GC", "city": "Cupertino", "state": "CA", "postal_code": "95014", "country": "United States" },
  "valuation": { "pe_forward": 37.74971, "pe_trailing": 39.59688, "eps_estimate": 9.41941, "eps_diluted": 8.98 },
  "dividend": {
    "yield_percent": 0.3,
    "last_ex_date": "2026-11-12",
    "growth": [{ "since_year": 2025, "percent": 3.88349514563107 }]
  },
  "debt": { "debt_to_equity_percent": 84.2862, "total_debt_to_capital_percent": 45.7365 },
  "content_counts": { "news": 8969, "analysis": 10685, "transcripts": 92, "press_releases": 386 }
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Seeking Alpha Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/seeking-alpha-scraper
cd seeking-alpha-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

No browser needed: the scraper calls the same JSON API Seeking Alpha's own pages use, over plain HTTP.

Running more than a few calls? Seeking Alpha answers one connection about 15 new calls, then refuses it for 15 minutes or more. Set `SEEKING_ALPHA_PROXY=http://user:pass@host:port` to a rotating datacenter proxy and keep going: every session of 10 calls leaves from a fresh address.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/symbols/details?symbol=AAPL"
```

```json
{
  "id": 146,
  "symbol": "AAPL",
  "name": "Apple Inc.",
  "link": "https://seekingalpha.com/symbol/AAPL",
  "type": "stocks",
  "exchange": "NASDAQ",
  "currency": "USD",
  "sector": "Information Technology",
  "industry": "Technology Hardware, Storage and Peripherals",
  "followers_count": 2920505,
  "founded_year": 1976,
  "employees_count": 167000,
  "website": "https://www.apple.com",
  "phone": "(408) 996-1010",
  "address": { "street": "One Apple Park Way, MS 927-4GC", "city": "Cupertino", "state": "CA", "postal_code": "95014", "country": "United States" },
  "valuation": { "pe_forward": 37.74971, "pe_trailing": 39.59688, "eps_estimate": 9.41941, "eps_diluted": 8.98 },
  "dividend": { "yield_percent": 0.3, "last_ex_date": "2026-11-12" },
  "content_counts": { "news": 8969, "analysis": 10685, "transcripts": 92, "press_releases": 386 }
}
```

All 31 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

31 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Symbol Details | `/symbols/details` | The whole stock or ETF profile in a single call (website contacts: hosted API only) |
| Search Symbols | `/symbols/search` | Stocks, ETFs, funds and crypto by ticker or name |
| Symbol Quotes | `/symbols/quote` | Live prices for up to 100 tickers in one call |
| Price History / Chart | `/symbols/history`, `/symbols/chart` | Daily prices for any date range and charts from 1 day to max |
| Financials / Estimates | `/symbols/financials`, `/symbols/estimates` | Income, balance sheet, cash flow, EPS and revenue estimates |
| Metrics / Ratings | `/symbols/metrics`, `/symbols/ratings` | 92 metrics per ticker, Wall Street ratings and factor grades |
| Dividends / Splits | `/symbols/dividends`, `/symbols/splits` | Every dividend and stock split, with all the dates |
| Ownership / Peers | `/symbols/ownership`, `/symbols/peers` | Who owns it, insider trades and similar stocks |
| Options | `/symbols/options` | Full options chains for every expiry date |
| SEC Filings | `/symbols/filings`, `/filings/details` | Every SEC filing, with its full text and PDF |
| Search Headlines | `/headlines/search` | News and analysis headlines for any keyword |
| Articles | `/articles/list`, `/articles/details`, `/articles/comments`, `/articles/trending` | Analysis by ticker, author or section, with its comments |
| News | `/news/list`, `/news/details`, `/news/comments`, `/news/trending` | Market news by section or ticker, with its comments |
| Earnings Call Transcripts | `/transcripts/list` | Every earnings call transcript, by company or market-wide |
| Press Releases | `/press-releases/list`, `/press-releases/details` | Company press releases with their full text |
| Authors | `/authors/search`, `/authors/details` | Analyst profiles with bio, followers, articles and top tickers |
| Earnings Calendar | `/calendar/earnings` | Who reports earnings on any day, before or after the market |

## 🔍 Exploring Parameters

The same API is published on RapidAPI, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Subscribe to the free plan](https://rapidapi.com/OmkarCloud/api/best-seeking-alpha-scraper-free-1000-calls/pricing) — 1,000 calls/month, no credit card.
2. [Try the endpoints in the playground](https://rapidapi.com/OmkarCloud/api/best-seeking-alpha-scraper-free-1000-calls/playground) — every param is pre-filled, so you see real data in one click.
3. Copy the generated code and replace `https://best-seeking-alpha-scraper-free-1000-calls.p.rapidapi.com` with `http://localhost:8000`. It will now run against your local API.

```python
import requests

# generated by the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/symbols/details",
    params={"symbol": "AAPL"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Seeking Alpha Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/seeking-alpha-scraper-github-whatsapp)

[![Ask Us by Email about Seeking Alpha Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Seeking%20Alpha%20Scraper%20API&body=I%20need%20help%20using%20the%20Seeking%20Alpha%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/seeking-alpha-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/seeking-alpha-scraper)

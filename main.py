"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from seeking_alpha import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # Apple's full profile: company, website, phone, HQ, employees, valuation, dividends and debt ratios
    save("symbols_details.json", run(schemas.SymbolSchema, api.symbol_details, symbol='AAPL'))

    # Stocks, ETFs and funds matching "apple": symbol, name, link and logo, 20 per page
    save("symbols_search.json", run(schemas.SymbolsSearchSchema, api.symbols_search, query='apple'))

    # Real-time quotes of Apple, Microsoft and NVIDIA: last price, change, volume and after-hours price
    save("symbols_quote.json", run(schemas.SymbolsQuoteSchema, api.symbols_quote, symbols='AAPL,MSFT,NVDA'))

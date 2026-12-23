"""Free public market and macroeconomic data provider (Yahoo Finance, US Treasury, World Bank)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import httpx

from fin_mcp.storage import FinStorage

YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
YAHOO_SEARCH_URL = "https://query1.finance.yahoo.com/v1/finance/search"
TREASURY_AVG_RATES_URL = (
    "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/avg_interest_rates"
)
TREASURY_DEBT_URL = (
    "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny"
)
WORLD_BANK_URL = "https://api.worldbank.org/v2/country/{country}/indicator/{indicator}"

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
    "Accept": "application/json",
}

MACRO_PROXIES: tuple[tuple[str, str, str], ...] = (
    ("^IRX", "US 13-Week T-Bill Yield (%)", "rates"),
    ("^FVX", "US 5-Year Treasury Yield (%)", "rates"),
    ("^TNX", "US 10-Year Treasury Yield (%)", "rates"),
    ("^VIX", "CBOE Volatility Index (VIX)", "volatility"),
    ("SPY", "S&P 500 ETF (SPY)", "equities"),
    ("QQQ", "Nasdaq 100 ETF (QQQ)", "equities"),
    ("IWM", "Russell 2000 ETF (IWM)", "equities"),
    ("TLT", "20+ Year Treasury Bond ETF (TLT)", "fixed_income"),
    ("GLD", "SPDR Gold Shares (GLD)", "commodities"),
    ("DX-Y.NYB", "US Dollar Index (DXY)", "fx"),
)

WORLD_BANK_INDICATORS: tuple[tuple[str, str, str], ...] = (
    ("FP.CPI.TOTL.ZG", "cpi_inflation_pct", "Inflation, consumer prices (annual %)"),
    ("NY.GDP.MKTP.KD.ZG", "gdp_growth_pct", "GDP growth (annual %)"),
    ("SL.UEM.TOTL.ZS", "unemployment_pct", "Unemployment (% of labor force)"),
)

VALID_RANGES = {"5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "10y", "max"}
VALID_INTERVALS = {"1d", "1wk", "1mo"}


def _epoch_to_iso(ts: int | float) -> str:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%d")


class MarketDataClient:
    """Async market & macro data fetcher with SQLite TTL caching."""

    def __init__(
        self,
        storage: FinStorage | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.storage = storage
        self._external_client = client

    async def _get_json(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        cache_key: str | None = None,
        ttl_seconds: int = 300,
    ) -> Any:
        if cache_key and self.storage is not None:
            cached = self.storage.cache_get(cache_key)
            if cached is not None:
                return cached

        if self._external_client is not None:
            resp = await self._external_client.get(url, params=params, headers=DEFAULT_HEADERS, timeout=15.0)
            resp.raise_for_status()
            data = resp.json()
        else:
            async with httpx.AsyncClient(follow_redirects=True, timeout=15.0) as client:
                resp = await client.get(url, params=params, headers=DEFAULT_HEADERS)
                resp.raise_for_status()
                data = resp.json()

        if cache_key and self.storage is not None:
            self.storage.cache_set(cache_key, data, ttl_seconds=ttl_seconds)
        return data

    async def search_assets(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        """Search tickers and companies via Yahoo Finance search API."""
        clean_q = query.strip()
        if not clean_q:
            return []
        capped = max(1, min(int(limit), 25))
        data = await self._get_json(
            YAHOO_SEARCH_URL,
            params={"q": clean_q, "quotesCount": capped, "newsCount": 0},
            cache_key=f"yf_search:{clean_q.lower()}:{capped}",
            ttl_seconds=1800,
        )
        quotes = data.get("quotes") or []
        results: list[dict[str, Any]] = []
        for q in quotes[:capped]:
            sym = q.get("symbol")
            if not sym:
                continue
            results.append(
                {
                    "symbol": sym,
                    "name": q.get("longname") or q.get("shortname") or sym,
                    "quote_type": q.get("quoteType", "EQUITY"),
                    "exchange": q.get("exchDisp") or q.get("exchange", ""),
                    "sector": q.get("sectorDisp") or q.get("sector", ""),
                    "industry": q.get("industryDisp") or q.get("industry", ""),
                }
            )
        return results

    async def get_chart(
        self,
        symbol: str,
        range_: str = "1y",
        interval: str = "1d",
        ttl_seconds: int = 300,
    ) -> dict[str, Any]:
        """Fetch normalized OHLCV chart data and quote summary for a symbol."""
        clean_sym = symbol.strip().upper()
        use_range = range_ if range_ in VALID_RANGES else "1y"
        use_interval = interval if interval in VALID_INTERVALS else "1d"
        raw = await self._get_json(
            YAHOO_CHART_URL.format(symbol=clean_sym),
            params={"range": use_range, "interval": use_interval, "events": "div,splits"},
            cache_key=f"yf_chart:{clean_sym}:{use_range}:{use_interval}",
            ttl_seconds=ttl_seconds,
        )
        chart_root = raw.get("chart") or {}
        if chart_root.get("error"):
            err = chart_root["error"]
            raise ValueError(f"Market API error for {clean_sym}: {err.get('description') or err}")
        results = chart_root.get("result") or []
        if not results:
            raise ValueError(f"No chart data returned for {clean_sym}")

        node = results[0]
        meta = node.get("meta") or {}
        timestamps = node.get("timestamp") or []
        quote = ((node.get("indicators") or {}).get("quote") or [{}])[0]
        adj_list = (((node.get("indicators") or {}).get("adjclose") or [{}])[0]).get("adjclose") or []

        opens = quote.get("open") or []
        highs = quote.get("high") or []
        lows = quote.get("low") or []
        closes = quote.get("close") or []
        volumes = quote.get("volume") or []

        bars: list[dict[str, Any]] = []
        for idx, ts in enumerate(timestamps):
            c = closes[idx] if idx < len(closes) else None
            if c is None:
                continue
            adj = adj_list[idx] if idx < len(adj_list) and adj_list[idx] is not None else c
            bars.append(
                {
                    "date": _epoch_to_iso(ts),
                    "open": round(float(opens[idx]), 4) if idx < len(opens) and opens[idx] is not None else round(float(c), 4),
                    "high": round(float(highs[idx]), 4) if idx < len(highs) and highs[idx] is not None else round(float(c), 4),
                    "low": round(float(lows[idx]), 4) if idx < len(lows) and lows[idx] is not None else round(float(c), 4),
                    "close": round(float(c), 4),
                    "adj_close": round(float(adj), 4),
                    "volume": int(volumes[idx]) if idx < len(volumes) and volumes[idx] is not None else 0,
                }
            )

        last_close = bars[-1]["close"] if bars else meta.get("regularMarketPrice")
        price = float(meta.get("regularMarketPrice") or last_close or 0.0)
        prev_close = float(
            meta.get("chartPreviousClose")
            or meta.get("previousClose")
            or (bars[-2]["close"] if len(bars) >= 2 else price)
        )
        # Prefer daily change from previous bar when available
        day_prev = bars[-2]["close"] if len(bars) >= 2 else prev_close
        day_change = price - day_prev
        day_change_pct = (day_change / day_prev) if day_prev else 0.0

        return {
            "symbol": meta.get("symbol") or clean_sym,
            "name": meta.get("longName") or meta.get("shortName") or clean_sym,
            "currency": meta.get("currency") or "USD",
            "exchange": meta.get("fullExchangeName") or meta.get("exchangeName") or "",
            "instrument_type": meta.get("instrumentType") or "EQUITY",
            "price": round(price, 4),
            "previous_close": round(day_prev, 4),
            "day_change": round(day_change, 4),
            "day_change_pct": round(day_change_pct, 6),
            "fifty_two_week_high": meta.get("fiftyTwoWeekHigh"),
            "fifty_two_week_low": meta.get("fiftyTwoWeekLow"),
            "day_high": meta.get("regularMarketDayHigh"),
            "day_low": meta.get("regularMarketDayLow"),
            "volume": meta.get("regularMarketVolume"),
            "range": use_range,
            "interval": use_interval,
            "bars": bars,
        }

    async def get_quotes_batch(self, symbols: list[str], range_: str = "1y") -> dict[str, dict[str, Any]]:
        """Fetch charts concurrently for a deduplicated list of symbols."""
        unique = list(dict.fromkeys(s.strip().upper() for s in symbols if s.strip()))
        if not unique:
            return {}

        async def _safe_fetch(sym: str) -> tuple[str, dict[str, Any] | None]:
            try:
                return sym, await self.get_chart(sym, range_=range_, interval="1d")
            except Exception as exc:
                return sym, {"symbol": sym, "error": str(exc), "bars": []}

        pairs = await asyncio.gather(*(_safe_fetch(s) for s in unique))
        return {sym: data for sym, data in pairs if data is not None}

    async def _fetch_treasury_snapshot(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        try:
            rates = await self._get_json(
                TREASURY_AVG_RATES_URL,
                params={"sort": "-record_date", "page[size]": 8},
                cache_key="treasury_avg_rates",
                ttl_seconds=21600,
            )
            out["avg_interest_rates"] = [
                {
                    "date": r.get("record_date"),
                    "security": r.get("security_desc"),
                    "rate_pct": float(r["avg_interest_rate_amt"]) if r.get("avg_interest_rate_amt") else None,
                }
                for r in (rates.get("data") or [])[:6]
            ]
        except Exception as exc:
            out["avg_interest_rates_error"] = str(exc)

        try:
            debt = await self._get_json(
                TREASURY_DEBT_URL,
                params={"sort": "-record_date", "page[size]": 2},
                cache_key="treasury_debt_to_penny",
                ttl_seconds=21600,
            )
            latest = (debt.get("data") or [{}])[0]
            if latest:
                out["public_debt"] = {
                    "date": latest.get("record_date"),
                    "total_debt_usd": float(latest["tot_pub_debt_out_amt"])
                    if latest.get("tot_pub_debt_out_amt")
                    else None,
                }
        except Exception as exc:
            out["public_debt_error"] = str(exc)
        return out

    async def _fetch_world_bank_indicators(self, country: str = "USA") -> dict[str, Any]:
        clean_country = country.strip().upper() or "USA"

        async def _one(code: str, key: str, label: str) -> tuple[str, dict[str, Any]]:
            try:
                raw = await self._get_json(
                    WORLD_BANK_URL.format(country=clean_country, indicator=code),
                    params={"format": "json", "per_page": 6},
                    cache_key=f"wb:{clean_country}:{code}",
                    ttl_seconds=43200,
                )
                series = raw[1] if isinstance(raw, list) and len(raw) > 1 and isinstance(raw[1], list) else []
                obs = [{"year": row.get("date"), "value": row.get("value")} for row in series if row.get("value") is not None]
                return key, {
                    "label": label,
                    "latest": obs[0] if obs else None,
                    "history": obs[:5],
                }
            except Exception as exc:
                return key, {"label": label, "error": str(exc)}

        items = await asyncio.gather(*(_one(c, k, l) for c, k, l in WORLD_BANK_INDICATORS))
        return dict(items)

    async def get_macro_snapshot(self, country: str = "USA") -> dict[str, Any]:
        """Return live macro proxies, yield curve spreads, Treasury stats, and World Bank series."""
        symbols = [item[0] for item in MACRO_PROXIES]
        charts_task = self.get_quotes_batch(symbols, range_="3mo")
        treasury_task = self._fetch_treasury_snapshot()
        wb_task = self._fetch_world_bank_indicators(country=country)
        charts, treasury, wb = await asyncio.gather(charts_task, treasury_task, wb_task)

        market_proxies: list[dict[str, Any]] = []
        by_sym: dict[str, dict[str, Any]] = {}
        for sym, label, category in MACRO_PROXIES:
            c = charts.get(sym, {})
            entry = {
                "symbol": sym,
                "label": label,
                "category": category,
                "price": c.get("price"),
                "day_change_pct": c.get("day_change_pct"),
                "error": c.get("error"),
            }
            if c.get("bars"):
                first_close = c["bars"][0]["close"]
                if first_close and c.get("price"):
                    entry["three_month_change_pct"] = round((c["price"] - first_close) / first_close, 6)
            market_proxies.append(entry)
            by_sym[sym] = entry

        # Yahoo reports ^TNX/^FVX/^IRX directly in percentage points (e.g. 4.25)
        y10 = by_sym.get("^TNX", {}).get("price")
        y3m = by_sym.get("^IRX", {}).get("price")
        y5 = by_sym.get("^FVX", {}).get("price")
        yield_curve = {
            "ten_year_pct": y10,
            "five_year_pct": y5,
            "three_month_pct": y3m,
            "spread_10y_3m_bps": round((y10 - y3m) * 100, 1) if (y10 is not None and y3m is not None) else None,
            "spread_10y_5y_bps": round((y10 - y5) * 100, 1) if (y10 is not None and y5 is not None) else None,
        }

        return {
            "country": country.strip().upper() or "USA",
            "market_proxies": market_proxies,
            "yield_curve": yield_curve,
            "us_treasury": treasury,
            "economic_indicators": wb,
        }

"""Free SEC EDGAR submissions and XBRL company-facts provider."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any

import httpx

from fin_mcp.storage import FinStorage

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
SEC_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
SEC_ARCHIVES_DOC_URL = "https://www.sec.gov/Archives/edgar/data/{cik_num}/{acc_no_nodash}/{primary_doc}"

DEFAULT_SEC_USER_AGENT = os.environ.get(
    "FIN_MCP_SEC_USER_AGENT",
    "FinStudioMCP/1.0 (fin-studio@local.dev)",
)

ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "40-F"}
FILING_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "DEF 14A", "4", "20-F"}

FLOW_TAGS: dict[str, tuple[tuple[str, str], ...]] = {
    "revenue": (
        ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
        ("us-gaap", "Revenues"),
        ("us-gaap", "SalesRevenueNet"),
        ("us-gaap", "RevenueFromContractWithCustomerIncludingAssessedTax"),
    ),
    "operating_income": (("us-gaap", "OperatingIncomeLoss"),),
    "net_income": (("us-gaap", "NetIncomeLoss"),),
    "operating_cash_flow": (("us-gaap", "NetCashProvidedByUsedInOperatingActivities"),),
    "capex": (
        ("us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment"),
        ("us-gaap", "CapitalExpendituresIncurredButNotYetPaid"),
    ),
    "eps_diluted": (("us-gaap", "EarningsPerShareDiluted"),),
}

INSTANT_TAGS: dict[str, tuple[tuple[str, str], ...]] = {
    "cash": (
        ("us-gaap", "CashAndCashEquivalentsAtCarryingValue"),
        ("us-gaap", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"),
    ),
    "long_term_debt": (
        ("us-gaap", "LongTermDebtNoncurrent"),
        ("us-gaap", "LongTermDebt"),
        ("us-gaap", "LongTermDebtAndCapitalLeaseObligations"),
    ),
    "short_term_debt": (
        ("us-gaap", "LongTermDebtCurrent"),
        ("us-gaap", "ShortTermBorrowings"),
        ("us-gaap", "DebtCurrent"),
    ),
    "stockholders_equity": (("us-gaap", "StockholdersEquity"),),
    "shares_outstanding": (
        ("dei", "EntityCommonStockSharesOutstanding"),
        ("us-gaap", "CommonStockSharesOutstanding"),
        ("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding"),
    ),
}


def _days_between(start: str | None, end: str | None) -> int | None:
    if not start or not end:
        return None
    try:
        d1 = datetime.strptime(start[:10], "%Y-%m-%d")
        d2 = datetime.strptime(end[:10], "%Y-%m-%d")
        return (d2 - d1).days
    except ValueError:
        return None


def _pick_units_items(concept_node: dict[str, Any]) -> list[dict[str, Any]]:
    units = concept_node.get("units") or {}
    for preferred in ("USD", "USD/shares", "shares"):
        if preferred in units:
            return units[preferred]
    for values in units.values():
        if isinstance(values, list):
            return values
    return []


def _extract_annual_series(
    facts_root: dict[str, Any],
    tag_candidates: tuple[tuple[str, str], ...],
    is_flow: bool,
    limit_years: int = 5,
) -> list[dict[str, Any]]:
    """Extract clean annual series ordered newest-first across prioritized XBRL tags."""
    facts = facts_root.get("facts") or {}
    by_year: dict[str, dict[str, Any]] = {}

    for taxonomy, tag in tag_candidates:
        concept = (facts.get(taxonomy) or {}).get(tag)
        if not concept:
            continue
        items = _pick_units_items(concept)
        for item in items:
            form = str(item.get("form") or "")
            if form not in ANNUAL_FORMS:
                continue
            val = item.get("val")
            end = item.get("end")
            if val is None or not end:
                continue
            if is_flow:
                days = _days_between(item.get("start"), end)
                # Filter out 90-day quarterly comparative rows stored inside 10-K filings
                if days is None or days < 330 or days > 385:
                    continue
            year_key = str(end)[:4]
            filed = str(item.get("filed") or "")
            existing = by_year.get(year_key)
            # Keep first prioritized tag that covers that year, or newer filing of same tag
            if existing is None:
                by_year[year_key] = {
                    "year": year_key,
                    "end": str(end)[:10],
                    "filed": filed,
                    "value": float(val),
                    "tag": f"{taxonomy}:{tag}",
                }
            elif existing["tag"] == f"{taxonomy}:{tag}" and filed > existing["filed"]:
                by_year[year_key] = {
                    "year": year_key,
                    "end": str(end)[:10],
                    "filed": filed,
                    "value": float(val),
                    "tag": f"{taxonomy}:{tag}",
                }
        if len(by_year) >= limit_years:
            break

    ordered = sorted(by_year.values(), key=lambda x: x["end"], reverse=True)
    return ordered[:limit_years]


def _extract_latest_instant(
    facts_root: dict[str, Any],
    tag_candidates: tuple[tuple[str, str], ...],
) -> dict[str, Any] | None:
    """Extract most recent reported balance-sheet/share-count observation across 10-K/10-Q."""
    facts = facts_root.get("facts") or {}
    for taxonomy, tag in tag_candidates:
        concept = (facts.get(taxonomy) or {}).get(tag)
        if not concept:
            continue
        items = _pick_units_items(concept)
        valid = [
            it
            for it in items
            if it.get("val") is not None
            and it.get("end")
            and str(it.get("form") or "") in {"10-K", "10-K/A", "10-Q", "10-Q/A", "20-F"}
        ]
        if valid:
            best = max(valid, key=lambda x: (str(x.get("end")), str(x.get("filed") or "")))
            return {
                "end": str(best["end"])[:10],
                "filed": str(best.get("filed") or ""),
                "form": str(best.get("form") or ""),
                "value": float(best["val"]),
                "tag": f"{taxonomy}:{tag}",
            }
    return None


class SecEdgarClient:
    """Async SEC EDGAR lookup client with SQLite caching."""

    def __init__(
        self,
        storage: FinStorage | None = None,
        client: httpx.AsyncClient | None = None,
        user_agent: str = DEFAULT_SEC_USER_AGENT,
    ) -> None:
        self.storage = storage
        self._external_client = client
        self.headers = {
            "User-Agent": user_agent,
            "Accept": "application/json",
        }

    async def _get_json(self, url: str, cache_key: str, ttl_seconds: int) -> Any:
        if self.storage is not None:
            cached = self.storage.cache_get(cache_key)
            if cached is not None:
                return cached

        if self._external_client is not None:
            resp = await self._external_client.get(url, headers=self.headers, timeout=20.0)
            resp.raise_for_status()
            data = resp.json()
        else:
            async with httpx.AsyncClient(follow_redirects=True, timeout=20.0) as client:
                resp = await client.get(url, headers=self.headers)
                resp.raise_for_status()
                data = resp.json()

        if self.storage is not None:
            self.storage.cache_set(cache_key, data, ttl_seconds=ttl_seconds)
        return data

    async def resolve_cik(self, symbol: str) -> dict[str, str] | None:
        """Resolve a US equity ticker (e.g., AAPL or BRK-B) to its 10-digit CIK."""
        clean = symbol.strip().upper()
        if not clean:
            return None
        tickers_map = await self._get_json(
            SEC_TICKERS_URL,
            cache_key="sec_company_tickers",
            ttl_seconds=86400,
        )
        candidates = {clean, clean.replace(".", "-"), clean.replace("-", ".")}
        for row in tickers_map.values():
            tk = str(row.get("ticker") or "").upper()
            if tk in candidates:
                cik_int = int(row["cik_str"])
                return {
                    "ticker": tk,
                    "cik": f"{cik_int:010d}",
                    "cik_num": str(cik_int),
                    "title": str(row.get("title") or tk),
                }
        return None

    async def get_company_fundamentals_and_filings(
        self,
        symbol: str,
        max_filings: int = 12,
    ) -> dict[str, Any]:
        """Fetch recent SEC filings and multi-year GAAP fundamentals for a US ticker."""
        resolved = await self.resolve_cik(symbol)
        if resolved is None:
            return {
                "available": False,
                "reason": f"No SEC EDGAR CIK found for {symbol.upper()} (may be an ETF, index, crypto, or non-US listing).",
            }

        cik = resolved["cik"]
        cik_num = resolved["cik_num"]
        sub = await self._get_json(
            SEC_SUBMISSIONS_URL.format(cik=cik),
            cache_key=f"sec_sub:{cik}",
            ttl_seconds=21600,
        )
        facts_raw = await self._get_json(
            SEC_FACTS_URL.format(cik=cik),
            cache_key=f"sec_facts:{cik}",
            ttl_seconds=21600,
        )

        recent = ((sub.get("filings") or {}).get("recent")) or {}
        forms = recent.get("form") or []
        dates = recent.get("filingDate") or []
        reports = recent.get("reportDate") or []
        accessions = recent.get("accessionNumber") or []
        primary_docs = recent.get("primaryDocument") or []
        descs = recent.get("primaryDocDescription") or []

        filings: list[dict[str, Any]] = []
        for idx, form in enumerate(forms):
            if form not in FILING_FORMS:
                continue
            acc = accessions[idx] if idx < len(accessions) else ""
            doc = primary_docs[idx] if idx < len(primary_docs) else ""
            acc_nodash = acc.replace("-", "")
            url = (
                SEC_ARCHIVES_DOC_URL.format(cik_num=cik_num, acc_no_nodash=acc_nodash, primary_doc=doc)
                if acc_nodash and doc
                else ""
            )
            filings.append(
                {
                    "form": form,
                    "filing_date": dates[idx] if idx < len(dates) else "",
                    "report_date": reports[idx] if idx < len(reports) else "",
                    "description": descs[idx] if idx < len(descs) else "",
                    "url": url,
                }
            )
            if len(filings) >= max_filings:
                break

        annual_series: dict[str, list[dict[str, Any]]] = {}
        for metric_name, tags in FLOW_TAGS.items():
            annual_series[metric_name] = _extract_annual_series(facts_raw, tags, is_flow=True)

        latest_balance: dict[str, dict[str, Any] | None] = {}
        for metric_name, tags in INSTANT_TAGS.items():
            latest_balance[metric_name] = _extract_latest_instant(facts_raw, tags)

        # Build aligned annual financial table by fiscal year
        years_set = {
            row["year"]
            for series in annual_series.values()
            for row in series
        }
        annual_rows: list[dict[str, Any]] = []
        lookup = {
            metric: {r["year"]: r["value"] for r in series}
            for metric, series in annual_series.items()
        }
        for yr in sorted(years_set, reverse=True)[:5]:
            rev = lookup["revenue"].get(yr)
            op_inc = lookup["operating_income"].get(yr)
            net_inc = lookup["net_income"].get(yr)
            ocf = lookup["operating_cash_flow"].get(yr)
            capex = lookup["capex"].get(yr)
            fcf = (ocf - abs(capex)) if (ocf is not None and capex is not None) else None
            annual_rows.append(
                {
                    "year": yr,
                    "revenue": rev,
                    "operating_income": op_inc,
                    "net_income": net_inc,
                    "operating_cash_flow": ocf,
                    "capex": abs(capex) if capex is not None else None,
                    "free_cash_flow": fcf,
                    "eps_diluted": lookup["eps_diluted"].get(yr),
                    "operating_margin": round(op_inc / rev, 4) if (op_inc is not None and rev) else None,
                    "net_margin": round(net_inc / rev, 4) if (net_inc is not None and rev) else None,
                    "fcf_margin": round(fcf / rev, 4) if (fcf is not None and rev) else None,
                }
            )

        # Compute YoY revenue growth on latest full year
        rev_growth_yoy = None
        if len(annual_rows) >= 2 and annual_rows[0]["revenue"] and annual_rows[1]["revenue"]:
            r0, r1 = annual_rows[0]["revenue"], annual_rows[1]["revenue"]
            rev_growth_yoy = round((r0 - r1) / abs(r1), 4)

        cash_val = (latest_balance.get("cash") or {}).get("value")
        lt_debt = (latest_balance.get("long_term_debt") or {}).get("value") or 0.0
        st_debt = (latest_balance.get("short_term_debt") or {}).get("value") or 0.0
        has_debt = bool(latest_balance.get("long_term_debt") or latest_balance.get("short_term_debt"))
        total_debt = (lt_debt + st_debt) if has_debt else None
        equity_val = (latest_balance.get("stockholders_equity") or {}).get("value")
        shares_val = (latest_balance.get("shares_outstanding") or {}).get("value")
        latest_net_inc = annual_rows[0]["net_income"] if annual_rows else None

        return {
            "available": True,
            "cik": cik,
            "entity_name": sub.get("name") or resolved["title"],
            "sic_description": sub.get("sicDescription") or "",
            "fiscal_year_end": sub.get("fiscalYearEnd") or "",
            "latest_summary": {
                "revenue_yoy_growth": rev_growth_yoy,
                "cash_and_equivalents": cash_val,
                "total_debt": total_debt,
                "net_cash": (cash_val - total_debt) if (cash_val is not None and total_debt is not None) else None,
                "stockholders_equity": equity_val,
                "debt_to_equity": round(total_debt / equity_val, 3) if (total_debt is not None and equity_val) else None,
                "roe": round(latest_net_inc / equity_val, 4) if (latest_net_inc is not None and equity_val) else None,
                "shares_outstanding": shares_val,
            },
            "annual_financials": annual_rows,
            "recent_filings": filings,
        }

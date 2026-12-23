"""Integration tests for MCP server tools, UI resource, storage, and mocked providers."""

from __future__ import annotations

import json
import math
from pathlib import Path

import httpx
import pytest

from fin_mcp.server import APP_URI, build_server


def _mock_chart_payload(symbol: str, start: float = 100.0, count: int = 80) -> dict:
    timestamps = [1_740_000_000 + i * 86400 for i in range(count)]
    closes = [round(start * (1.0 + 0.001 * i + 0.01 * math.sin(i * 0.4)), 4) for i in range(count)]
    return {
        "chart": {
            "result": [
                {
                    "meta": {
                        "symbol": symbol,
                        "longName": f"{symbol} Corp",
                        "currency": "USD",
                        "fullExchangeName": "NASDAQ",
                        "instrumentType": "EQUITY",
                        "regularMarketPrice": closes[-1],
                        "chartPreviousClose": closes[0],
                        "fiftyTwoWeekHigh": max(closes),
                        "fiftyTwoWeekLow": min(closes),
                        "regularMarketVolume": 12_500_000,
                    },
                    "timestamp": timestamps,
                    "indicators": {
                        "quote": [
                            {
                                "open": closes,
                                "high": [round(c * 1.01, 4) for c in closes],
                                "low": [round(c * 0.99, 4) for c in closes],
                                "close": closes,
                                "volume": [1_000_000] * count,
                            }
                        ],
                        "adjclose": [{"adjclose": closes}],
                    },
                }
            ],
            "error": None,
        }
    }


def _mock_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "v1/finance/search" in url:
            return httpx.Response(
                200,
                json={"quotes": [{"symbol": "AAPL", "longname": "Apple Inc.", "quoteType": "EQUITY", "exchDisp": "NASDAQ"}]},
            )
        if "v8/finance/chart/" in url:
            sym = url.split("v8/finance/chart/")[1].split("?")[0]
            base = {"SPY": 500.0, "TLT": 92.0, "^TNX": 4.25, "^IRX": 4.10, "^FVX": 4.05, "^VIX": 16.5}.get(sym, 180.0)
            return httpx.Response(200, json=_mock_chart_payload(sym, start=base))
        if "company_tickers.json" in url:
            return httpx.Response(
                200,
                json={"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}},
            )
        if "submissions/CIK0000320193.json" in url:
            return httpx.Response(
                200,
                json={
                    "name": "Apple Inc.",
                    "sicDescription": "Electronic Computers",
                    "fiscalYearEnd": "0930",
                    "filings": {
                        "recent": {
                            "form": ["10-K", "10-Q"],
                            "filingDate": ["2025-11-01", "2026-02-01"],
                            "reportDate": ["2025-09-27", "2025-12-27"],
                            "accessionNumber": ["0000320193-25-000106", "0000320193-26-000012"],
                            "primaryDocument": ["aapl-20250927.htm", "aapl-20251227.htm"],
                            "primaryDocDescription": ["10-K", "10-Q"],
                        }
                    },
                },
            )
        if "companyfacts/CIK0000320193.json" in url:
            return httpx.Response(
                200,
                json={
                    "facts": {
                        "dei": {
                            "EntityCommonStockSharesOutstanding": {
                                "units": {
                                    "shares": [
                                        {"end": "2025-12-27", "filed": "2026-02-01", "form": "10-Q", "val": 15_000_000_000}
                                    ]
                                }
                            }
                        },
                        "us-gaap": {
                            "Revenues": {
                                "units": {
                                    "USD": [
                                        {"start": "2024-09-29", "end": "2025-09-27", "filed": "2025-11-01", "form": "10-K", "val": 400_000_000_000},
                                        {"start": "2023-10-01", "end": "2024-09-28", "filed": "2024-11-01", "form": "10-K", "val": 385_000_000_000},
                                    ]
                                }
                            },
                            "NetIncomeLoss": {
                                "units": {
                                    "USD": [
                                        {"start": "2024-09-29", "end": "2025-09-27", "filed": "2025-11-01", "form": "10-K", "val": 100_000_000_000}
                                    ]
                                }
                            },
                            "NetCashProvidedByUsedInOperatingActivities": {
                                "units": {
                                    "USD": [
                                        {"start": "2024-09-29", "end": "2025-09-27", "filed": "2025-11-01", "form": "10-K", "val": 115_000_000_000}
                                    ]
                                }
                            },
                            "PaymentsToAcquirePropertyPlantAndEquipment": {
                                "units": {
                                    "USD": [
                                        {"start": "2024-09-29", "end": "2025-09-27", "filed": "2025-11-01", "form": "10-K", "val": 10_000_000_000}
                                    ]
                                }
                            },
                            "CashAndCashEquivalentsAtCarryingValue": {
                                "units": {
                                    "USD": [{"end": "2025-12-27", "filed": "2026-02-01", "form": "10-Q", "val": 60_000_000_000}]
                                }
                            },
                            "LongTermDebtNoncurrent": {
                                "units": {
                                    "USD": [{"end": "2025-12-27", "filed": "2026-02-01", "form": "10-Q", "val": 85_000_000_000}]
                                }
                            },
                            "StockholdersEquity": {
                                "units": {
                                    "USD": [{"end": "2025-12-27", "filed": "2026-02-01", "form": "10-Q", "val": 70_000_000_000}]
                                }
                            },
                        },
                    }
                },
            )
        if "fiscaldata.treasury.gov" in url:
            return httpx.Response(200, json={"data": [{"record_date": "2026-11-30", "security_desc": "Total", "avg_interest_rate_amt": "3.42", "tot_pub_debt_out_amt": "36000000000000"}]})
        if "api.worldbank.org" in url:
            return httpx.Response(200, json=[{}, [{"date": "2025", "value": 2.8}]])
        return httpx.Response(404, json={"error": f"Unhandled mock URL: {url}"})

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_mcp_server_end_to_end(tmp_path: Path) -> None:
    ui_html = Path(__file__).resolve().parent.parent / "ui" / "dist" / "app.html"
    async with httpx.AsyncClient(transport=_mock_transport()) as client:
        srv = build_server(data_dir=tmp_path, ui_html_path=ui_html, http_client=client)

        tools = await srv.list_tools()
        by_name = {t.name: t for t in tools}
        assert "fin_open_dashboard" in by_name
        assert by_name["fin_open_dashboard"].meta["com.google.antigravity/ui"]["entrypoints"][0]["type"] == "aux_pane"
        assert by_name["app_get_state"].meta["ui"]["visibility"] == ["app"]
        assert by_name["fin_research_company"].meta["ui"]["resourceUri"] == APP_URI

        resources = await srv.list_resources()
        assert any(str(r.uri) == APP_URI and r.mime_type == "text/html;profile=mcp-app" for r in resources)
        read_res = await srv.read_resource(APP_URI)
        assert "Fin Studio" in read_res[0].content

        # Research tools
        search = await srv.call_tool("fin_search_assets", {"query": "Apple"})
        assert search.structured_content["count"] == 1

        comp = await srv.call_tool("fin_research_company", {"symbol": "AAPL"})
        assert comp.structured_content["activeTab"] == "research"
        assert comp.structured_content["company_research"]["sec"]["available"] is True
        assert comp.structured_content["company_research"]["sec"]["annual_financials"][0]["free_cash_flow"] == 105_000_000_000.0

        macro = await srv.call_tool("fin_macro_snapshot", {})
        assert macro.structured_content["macro_snapshot"]["yield_curve"]["ten_year_pct"] is not None

        # Prediction & DCF tools
        pred = await srv.call_tool("fin_predict_asset_scenarios", {"symbol": "AAPL", "horizon_days": 60, "seed": 1})
        assert pred.structured_content["asset_prediction"]["terminal_distribution"]["p50"] > 0

        mc = await srv.call_tool("fin_monte_carlo_forecast", {"initial_amount": 10000, "monthly_contribution": 500, "years": 10, "seed": 1})
        assert mc.structured_content["monte_carlo"]["summary"]["nominal_p50"] > 10000

        basket = await srv.call_tool(
            "fin_simulate_correlated_portfolio",
            {"symbols_weights": {"AAPL": 0.6, "TLT": 0.4}, "initial_value": 500000, "horizon_days": 60, "seed": 1},
        )
        assert basket.structured_content["correlated_portfolio"]["terminal_distribution"]["p50"] > 0
        assert len(basket.structured_content["correlated_portfolio"]["correlation_matrix"]["symbols"]) == 2

        dcf = await srv.call_tool("fin_dcf_valuation", {"symbol": "AAPL"})
        assert dcf.structured_content["dcf_valuation"]["valuation"]["intrinsic_price_per_share"] > 0

        # Support tools
        await srv.call_tool(
            "fin_manage_holdings",
            {"action": "upsert", "symbol": "AAPL", "shares": 25, "avg_cost": 150.0, "asset_class": "equity", "target_weight": 0.6},
        )
        await srv.call_tool(
            "fin_manage_holdings",
            {"action": "upsert", "symbol": "TLT", "shares": 50, "avg_cost": 90.0, "asset_class": "fixed_income", "target_weight": 0.4},
        )
        support = await srv.call_tool("fin_portfolio_support", {})
        assert support.structured_content["portfolio_support"]["empty"] is False
        assert len(support.structured_content["portfolio_support"]["rebalance_trades"]) == 2
        assert len(support.structured_content["portfolio_support"]["stress_test"]["scenarios"]) == 4

        # Planning tools
        await srv.call_tool("fin_manage_cashflows", {"action": "upsert", "name": "Salary", "kind": "income", "monthly_amount": 9000})
        await srv.call_tool("fin_manage_cashflows", {"action": "upsert", "name": "Living", "kind": "expense", "monthly_amount": 4500})
        await srv.call_tool(
            "fin_manage_plan",
            {"action": "upsert", "name": "Retirement", "current_savings": 50000, "monthly_contribution": 1800, "target_amount": 800000, "horizon_years": 20},
        )
        ev = await srv.call_tool("fin_evaluate_plan", {"plan_name": "Retirement"})
        assert ev.structured_content["activeTab"] == "plan"
        assert ev.structured_content["plan_evaluation"]["cashflow_feasibility"]["feasible_from_current_cashflow"] is True

        # Entrypoint empty-args call
        dash = await srv.call_tool("fin_open_dashboard", {})
        dash_summary = json.loads(dash.content[0].text)
        assert dash_summary["positions_count"] == 2
        assert "Retirement" in dash_summary["saved_plans"]

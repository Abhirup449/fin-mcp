"""Fin Studio MCP Server: Financial research, prediction, decision-support, and planning."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
from typing import Any

import httpx
from mcp import types
from mcp.server.mcpserver import MCPServer

from fin_mcp.engines.planning import evaluate_financial_plan, summarize_cashflows
from fin_mcp.engines.prediction import (
    compute_dcf_valuation,
    compute_price_metrics,
    predict_asset_scenarios,
    run_monte_carlo_wealth,
    simulate_correlated_portfolio,
)
from fin_mcp.engines.support import analyze_portfolio, stress_test_portfolio
from fin_mcp.providers.market import MarketDataClient
from fin_mcp.providers.sec import SecEdgarClient
from fin_mcp.storage import FinStorage

APP_URI = "ui://fin-studio/dashboard.html"

INLINE_UI_META: dict[str, Any] = {"ui": {"resourceUri": APP_URI}}
PANE_UI_META: dict[str, Any] = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "Fin Studio", "hideFloatingComposer": True},
            {"type": "global", "title": "Fin Studio"},
        ]
    },
}
APP_ONLY_META: dict[str, Any] = {"ui": {"visibility": ["app"]}}

READ_ONLY_ANNOTATIONS = types.ToolAnnotations(read_only_hint=True, open_world_hint=True)
LOCAL_WRITE_ANNOTATIONS = types.ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=True)


def _default_data_dir() -> Path:
    env_dir = os.environ.get("FIN_MCP_DATA_DIR")
    if env_dir:
        return Path(env_dir)
    return Path.home() / ".local" / "share" / "fin-studio"


def _resolve_ui_html_path(explicit_path: str | Path | None = None) -> Path:
    if explicit_path:
        return Path(explicit_path)
    env_html = os.environ.get("FIN_STUDIO_APP_HTML")
    if env_html:
        return Path(env_html)
    pkg_root = Path(__file__).resolve().parent
    # Check packaged plugin layout (../ui/app.html) and source repo layout (../../ui/dist/app.html)
    candidates = [
        pkg_root.parent / "ui" / "app.html",
        pkg_root.parent.parent / "ui" / "dist" / "app.html",
        pkg_root / "ui" / "app.html",
    ]
    for path in candidates:
        if path.exists():
            return path
    return candidates[1]


def _downsample_bars(bars: list[dict[str, Any]], max_points: int = 240) -> list[dict[str, Any]]:
    if len(bars) <= max_points:
        return bars
    step = len(bars) / float(max_points)
    sampled = [bars[int(i * step)] for i in range(max_points - 1)]
    sampled.append(bars[-1])
    return sampled


def _tool_result(
    summary_text: str,
    structured: dict[str, Any],
    is_error: bool = False,
) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=summary_text)],
        structured_content=structured,
        is_error=is_error,
    )


def build_server(
    data_dir: str | Path | None = None,
    ui_html_path: str | Path | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> MCPServer:
    """Create and configure the Fin Studio MCPServer instance."""
    resolved_data = Path(data_dir) if data_dir else _default_data_dir()
    storage = FinStorage(resolved_data / "fin_studio.db")
    market = MarketDataClient(storage=storage, client=http_client)
    sec = SecEdgarClient(storage=storage, client=http_client)
    html_path = _resolve_ui_html_path(ui_html_path)

    server = MCPServer(
        name="fin-studio",
        title="Fin Studio MCP",
        instructions=(
            "Financial research, prediction, decision-support, and planning suite. "
            "Uses free public market/SEC/macro data and a persistent SQLite workspace for holdings, "
            "watchlists, cashflows, plans, and research notes."
        ),
        version="0.1.0",
    )

    async def _build_workspace_payload(
        active_tab: str = "overview",
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        holdings = storage.list_holdings()
        watchlist = storage.list_watchlist()
        cashflows = storage.list_cashflows()
        plans = storage.list_plans()
        notes = storage.list_research_notes()[:20]

        symbols = list({h["symbol"] for h in holdings} | {w["symbol"] for w in watchlist})
        quotes: dict[str, dict[str, Any]] = {}
        if symbols:
            quotes = await market.get_quotes_batch(symbols, range_="1y")

        portfolio = analyze_portfolio(holdings, quotes)
        cf_summary = summarize_cashflows(cashflows)
        plan_eval = evaluate_financial_plan(plans[0], cashflow_summary=cf_summary) if plans else None

        enriched_watchlist = []
        for w in watchlist:
            q = quotes.get(w["symbol"]) or {}
            enriched_watchlist.append(
                {
                    **w,
                    "name": q.get("name") or w["symbol"],
                    "price": q.get("price"),
                    "day_change_pct": q.get("day_change_pct"),
                    "error": q.get("error"),
                }
            )

        payload: dict[str, Any] = {
            "activeTab": active_tab,
            "workspace": {
                "portfolio": portfolio,
                "watchlist": enriched_watchlist,
                "cashflow_summary": cf_summary,
                "plans": plans,
                "active_plan_evaluation": plan_eval,
                "research_notes": notes,
            },
        }
        if extra:
            payload.update(extra)
        return payload

    # ------------------------------------------------------------------
    # UI Resource
    # ------------------------------------------------------------------

    @server.resource(
        APP_URI,
        name="fin_studio_dashboard",
        title="Fin Studio Interactive Dashboard",
        description="Interactive MCP App for financial research, forecasting, portfolio support, and planning.",
        mime_type="text/html;profile=mcp-app",
        meta={"ui": {"prefersBorder": False}},
    )
    def get_dashboard_html() -> str:
        target = _resolve_ui_html_path(html_path)
        if target.exists():
            return target.read_text(encoding="utf-8")
        return (
            "<!doctype html><html><body style='font-family:system-ui;padding:24px'>"
            "<h2>Fin Studio UI not built yet</h2>"
            "<p>Run <code>npm --prefix ui run build</code> in the fin-mcp workspace.</p>"
            "</body></html>"
        )

    # ------------------------------------------------------------------
    # Dashboard Entrypoint
    # ------------------------------------------------------------------

    @server.tool(
        name="fin_open_dashboard",
        title="Open Fin Studio Dashboard",
        description=(
            "Open or refresh the interactive Fin Studio dashboard in Antigravity. "
            "All parameters are optional; calling with {} loads the user's portfolio, cashflow, watchlist, and plans."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        meta=PANE_UI_META,
    )
    async def fin_open_dashboard(
        tab: str = "overview",
        symbol: str | None = None,
        plan_name: str | None = None,
    ) -> types.CallToolResult:
        valid_tabs = {"overview", "research", "predict", "support", "plan"}
        use_tab = tab if tab in valid_tabs else "overview"
        extra: dict[str, Any] = {}

        if symbol:
            try:
                chart = await market.get_chart(symbol, range_="1y", interval="1d")
                metrics = compute_price_metrics(chart["bars"])
                filings = await sec.get_company_fundamentals_and_filings(symbol, max_filings=8)
                extra["company_research"] = {
                    **chart,
                    "bars": _downsample_bars(chart["bars"]),
                    "metrics": metrics,
                    "sec": filings,
                }
            except Exception as exc:
                extra["company_research_error"] = str(exc)

        if plan_name:
            found_plan = storage.get_plan(plan_name)
            if found_plan:
                cf_summary = summarize_cashflows(storage.list_cashflows())
                extra["plan_evaluation"] = evaluate_financial_plan(found_plan, cashflow_summary=cf_summary)

        payload = await _build_workspace_payload(active_tab=use_tab, extra=extra)
        ws = payload["workspace"]
        summary = {
            "active_tab": use_tab,
            "portfolio_value": ws["portfolio"]["total_market_value"],
            "positions_count": len(ws["portfolio"]["positions"]),
            "watchlist_count": len(ws["watchlist"]),
            "monthly_surplus": ws["cashflow_summary"]["monthly_total_surplus"],
            "saved_plans": [p["name"] for p in ws["plans"]],
        }
        return _tool_result(json.dumps(summary, indent=2), payload)

    # ------------------------------------------------------------------
    # Pillar 1: Financial Research
    # ------------------------------------------------------------------

    @server.tool(
        name="fin_search_assets",
        title="Search Financial Assets",
        description="Search stocks, ETFs, indices, crypto, or currencies by company name or ticker symbol.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def fin_search_assets(query: str, limit: int = 10) -> types.CallToolResult:
        matches = await market.search_assets(query, limit=limit)
        payload = {"query": query, "count": len(matches), "matches": matches}
        return _tool_result(json.dumps(payload, indent=2), payload)

    @server.tool(
        name="fin_research_company",
        title="Research Company & Filings",
        description=(
            "Fetch live market quote, historical price series, volatility/Sharpe/drawdown/RSI metrics, "
            "and SEC EDGAR GAAP fundamentals + recent filings (10-K/10-Q/8-K) for a ticker symbol."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        meta=INLINE_UI_META,
    )
    async def fin_research_company(
        symbol: str,
        range: str = "1y",
        include_filings: bool = True,
    ) -> types.CallToolResult:
        chart = await market.get_chart(symbol, range_=range, interval="1d")
        metrics = compute_price_metrics(chart["bars"])
        sec_data: dict[str, Any] = {"available": False, "reason": "Skipped by request"}
        if include_filings:
            try:
                sec_data = await sec.get_company_fundamentals_and_filings(symbol, max_filings=10)
            except Exception as exc:
                sec_data = {"available": False, "reason": f"SEC lookup failed: {exc}"}

        notes = storage.list_research_notes(symbol=chart["symbol"])
        company_research = {
            **chart,
            "bars": _downsample_bars(chart["bars"]),
            "metrics": metrics,
            "sec": sec_data,
            "notes": notes,
        }
        payload = await _build_workspace_payload(
            active_tab="research",
            extra={"company_research": company_research},
        )
        llm_summary = {
            "symbol": chart["symbol"],
            "name": chart["name"],
            "currency": chart["currency"],
            "price": chart["price"],
            "day_change_pct": chart["day_change_pct"],
            "fifty_two_week_low": chart["fifty_two_week_low"],
            "fifty_two_week_high": chart["fifty_two_week_high"],
            "metrics": metrics,
            "sec_summary": {
                "available": sec_data.get("available"),
                "entity_name": sec_data.get("entity_name"),
                "sic_description": sec_data.get("sic_description"),
                "latest_summary": sec_data.get("latest_summary"),
                "annual_financials": (sec_data.get("annual_financials") or [])[:4],
                "recent_filings": (sec_data.get("recent_filings") or [])[:5],
                "reason": sec_data.get("reason"),
            },
            "saved_notes_count": len(notes),
        }
        return _tool_result(json.dumps(llm_summary, indent=2), payload)

    @server.tool(
        name="fin_macro_snapshot",
        title="Macroeconomic & Rates Snapshot",
        description=(
            "Fetch live Treasury yields (^IRX, ^FVX, ^TNX), 10Y-3M curve spread, VIX, equity/bond/gold/DXY "
            "benchmarks, US Treasury debt/interest rates, and World Bank macro indicators (CPI, GDP, unemployment)."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        meta=INLINE_UI_META,
    )
    async def fin_macro_snapshot(country: str = "USA") -> types.CallToolResult:
        macro = await market.get_macro_snapshot(country=country)
        payload = await _build_workspace_payload(
            active_tab="research",
            extra={"macro_snapshot": macro},
        )
        return _tool_result(json.dumps(macro, indent=2), payload)

    @server.tool(
        name="fin_research_notes",
        title="Manage Research Thesis Notes",
        description="Save or list persistent investment research notes and thesis valuation ranges.",
        annotations=LOCAL_WRITE_ANNOTATIONS,
    )
    async def fin_research_notes(
        action: str = "list",
        symbol: str | None = None,
        title: str | None = None,
        thesis: str | None = None,
        stance: str = "watch",
        valuation_low: float | None = None,
        valuation_high: float | None = None,
    ) -> types.CallToolResult:
        act = action.strip().lower()
        if act == "add":
            if not symbol or not title or not thesis:
                return _tool_result(
                    "symbol, title, and thesis are required when action='add'.",
                    {"error": "Missing required fields"},
                    is_error=True,
                )
            note = storage.add_research_note(
                symbol=symbol,
                title=title,
                thesis=thesis,
                stance=stance,
                valuation_low=valuation_low,
                valuation_high=valuation_high,
            )
            res = {"saved": note}
            return _tool_result(json.dumps(res, indent=2), res)

        notes = storage.list_research_notes(symbol=symbol)
        res = {"count": len(notes), "notes": notes}
        return _tool_result(json.dumps(res, indent=2), res)

    # ------------------------------------------------------------------
    # Pillar 2: Financial Prediction & Valuation
    # ------------------------------------------------------------------

    @server.tool(
        name="fin_predict_asset_scenarios",
        title="Predict Asset Scenario Cone",
        description=(
            "Calibrate forward statistical price distributions (p10/p25/p50/p75/p90 cones, upside/downside "
            "probabilities, expected shortfall) from historical returns via bootstrap or GBM."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        meta=INLINE_UI_META,
    )
    async def fin_predict_asset_scenarios(
        symbol: str,
        horizon_days: int = 252,
        lookback_years: int = 3,
        num_simulations: int = 2000,
        method: str = "bootstrap",
        seed: int | None = None,
    ) -> types.CallToolResult:
        range_map = {1: "1y", 2: "2y", 3: "5y", 5: "5y", 10: "10y"}
        lookback_range = range_map.get(lookback_years, "5y" if lookback_years >= 3 else "2y")
        chart = await market.get_chart(symbol, range_=lookback_range, interval="1d")
        bars = chart["bars"]
        # Trim to approximate trading days requested
        max_bars = max(40, int(lookback_years) * 252 + 1)
        if len(bars) > max_bars:
            bars = bars[-max_bars:]
        prediction = predict_asset_scenarios(
            bars=bars,
            horizon_days=horizon_days,
            num_simulations=num_simulations,
            method=method,
            seed=seed,
        )
        prediction["symbol"] = chart["symbol"]
        prediction["name"] = chart["name"]
        prediction["currency"] = chart["currency"]

        payload = await _build_workspace_payload(
            active_tab="predict",
            extra={"asset_prediction": prediction},
        )
        summary = {
            "symbol": chart["symbol"],
            "spot_price": prediction["spot_price"],
            "method": prediction["method"],
            "horizon_trading_days": prediction["horizon_trading_days"],
            "calibrated_annual_return": prediction["calibrated_annual_return"],
            "calibrated_annual_volatility": prediction["calibrated_annual_volatility"],
            "terminal_distribution": prediction["terminal_distribution"],
            "disclaimer": prediction["disclaimer"],
        }
        return _tool_result(json.dumps(summary, indent=2), payload)

    @server.tool(
        name="fin_monte_carlo_forecast",
        title="Monte Carlo Wealth Forecast",
        description=(
            "Run a monthly Monte Carlo simulation for portfolio/wealth growth with contributions, fee drag, "
            "inflation adjustment (nominal & real), optional withdrawals, and target achievement probability."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        meta=INLINE_UI_META,
    )
    async def fin_monte_carlo_forecast(
        initial_amount: float = 25000.0,
        monthly_contribution: float = 1000.0,
        years: int = 15,
        expected_annual_return: float = 0.08,
        annual_volatility: float = 0.15,
        inflation_rate: float = 0.025,
        target_amount: float | None = None,
        annual_contribution_growth: float = 0.0,
        fee_rate: float = 0.001,
        annual_withdrawal: float = 0.0,
        num_simulations: int = 3000,
        seed: int | None = None,
    ) -> types.CallToolResult:
        mc = run_monte_carlo_wealth(
            initial_amount=initial_amount,
            monthly_contribution=monthly_contribution,
            years=years,
            expected_annual_return=expected_annual_return,
            annual_volatility=annual_volatility,
            inflation_rate=inflation_rate,
            target_amount=target_amount,
            annual_contribution_growth=annual_contribution_growth,
            fee_rate=fee_rate,
            annual_withdrawal=annual_withdrawal,
            num_simulations=num_simulations,
            seed=seed,
        )
        payload = await _build_workspace_payload(
            active_tab="predict",
            extra={"monte_carlo": mc},
        )
        summary = {"inputs": mc["inputs"], "summary": mc["summary"]}
        return _tool_result(json.dumps(summary, indent=2), payload)

    @server.tool(
        name="fin_simulate_correlated_portfolio",
        title="Correlated Multi-Asset Portfolio Monte Carlo",
        description=(
            "Simulate joint multi-asset portfolio trajectories using PSD Cholesky decomposition "
            "(cholesky_lognormal) or empirical joint resampling (block_bootstrap). Uses symbols_weights "
            "or saved portfolio holdings when omitted."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        meta=INLINE_UI_META,
    )
    async def fin_simulate_correlated_portfolio(
        symbols_weights: dict[str, float] | None = None,
        initial_value: float = 1_000_000.0,
        horizon_days: int = 252,
        lookback_years: int = 3,
        method: str = "cholesky_lognormal",
        num_simulations: int = 2000,
        seed: int | None = None,
    ) -> types.CallToolResult:
        use_weights: dict[str, float] = {}
        use_initial = initial_value
        if symbols_weights:
            use_weights = {str(k).strip().upper(): float(v) for k, v in symbols_weights.items() if float(v) > 0}
        else:
            holdings = storage.list_holdings()
            if holdings:
                syms = list({h["symbol"] for h in holdings})
                q_map = await market.get_quotes_batch(syms, range_="3mo")
                totals: dict[str, float] = {}
                grand = 0.0
                for h in holdings:
                    sym = h["symbol"]
                    px = float((q_map.get(sym) or {}).get("price") or h.get("avg_cost") or 0.0)
                    mv = float(h["shares"]) * px
                    totals[sym] = totals.get(sym, 0.0) + mv
                    grand += mv
                if grand > 0:
                    use_weights = {s: mv / grand for s, mv in totals.items() if mv > 0}
                    if initial_value == 1_000_000.0:
                        use_initial = grand

        if not use_weights:
            msg = "Provide symbols_weights (e.g. {'NIFTYBEES.NS': 0.6, 'GOLDBEES.NS': 0.4}) or save holdings first."
            return _tool_result(msg, {"error": msg}, is_error=True)

        range_map = {1: "1y", 2: "2y", 3: "5y", 5: "5y", 10: "10y"}
        lookback_range = range_map.get(lookback_years, "5y" if lookback_years >= 3 else "2y")
        symbols_list = list(use_weights.keys())
        weights_list = [use_weights[s] for s in symbols_list]
        quotes = await market.get_quotes_batch(symbols_list, range_=lookback_range)
        bars_by_sym = {s: (quotes.get(s) or {}).get("bars") or [] for s in symbols_list}

        sim = simulate_correlated_portfolio(
            symbols=symbols_list,
            weights=weights_list,
            bars_by_symbol=bars_by_sym,
            initial_value=use_initial,
            horizon_days=horizon_days,
            num_simulations=num_simulations,
            method=method,
            seed=seed,
        )
        payload = await _build_workspace_payload(
            active_tab="predict",
            extra={"correlated_portfolio": sim},
        )
        summary = {
            "method": sim["method"],
            "initial_value": sim["initial_value"],
            "horizon_trading_days": sim["horizon_trading_days"],
            "assets": sim["assets"],
            "correlation_matrix": sim["correlation_matrix"],
            "terminal_distribution": sim["terminal_distribution"],
        }
        return _tool_result(json.dumps(summary, indent=2), payload)

    @server.tool(
        name="fin_dcf_valuation",
        title="DCF Valuation & Sensitivity",
        description=(
            "Run a Discounted Cash Flow intrinsic valuation with a 5x5 WACC x terminal growth sensitivity matrix. "
            "Automatically pulls Free Cash Flow, cash, debt, and shares from SEC EDGAR when available."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        meta=INLINE_UI_META,
    )
    async def fin_dcf_valuation(
        symbol: str,
        growth_rate: float = 0.08,
        discount_rate: float = 0.095,
        terminal_growth: float = 0.025,
        projection_years: int = 5,
        base_fcf: float | None = None,
        shares_outstanding: float | None = None,
        net_cash: float | None = None,
    ) -> types.CallToolResult:
        chart = await market.get_chart(symbol, range_="3mo", interval="1d")
        sec_data = await sec.get_company_fundamentals_and_filings(symbol, max_filings=4)

        sec_summary = sec_data.get("latest_summary") or {}
        annuals = sec_data.get("annual_financials") or []
        auto_fcf = annuals[0].get("free_cash_flow") if annuals else None
        auto_shares = sec_summary.get("shares_outstanding")
        auto_net_cash = sec_summary.get("net_cash")

        use_fcf = base_fcf if base_fcf is not None else auto_fcf
        use_shares = shares_outstanding if shares_outstanding is not None else auto_shares
        use_net_cash = net_cash if net_cash is not None else (auto_net_cash or 0.0)

        if use_fcf is None or use_shares is None:
            msg = (
                f"Unable to auto-resolve base_fcf ({use_fcf}) or shares_outstanding ({use_shares}) from SEC EDGAR "
                f"for {chart['symbol']}. Pass base_fcf and shares_outstanding explicitly."
            )
            return _tool_result(msg, {"error": msg, "symbol": chart["symbol"]}, is_error=True)

        dcf = compute_dcf_valuation(
            base_fcf=float(use_fcf),
            current_price=float(chart["price"]),
            shares_outstanding=float(use_shares),
            net_cash=float(use_net_cash),
            growth_rate=growth_rate,
            terminal_growth=terminal_growth,
            discount_rate=discount_rate,
            projection_years=projection_years,
        )
        dcf["symbol"] = chart["symbol"]
        dcf["name"] = chart["name"]
        dcf["currency"] = chart["currency"]
        dcf["data_sources"] = {
            "price_source": "Yahoo Finance",
            "fundamentals_source": "SEC EDGAR XBRL" if (base_fcf is None or shares_outstanding is None) else "Manual override",
        }
        payload = await _build_workspace_payload(
            active_tab="predict",
            extra={"dcf_valuation": dcf},
        )
        return _tool_result(json.dumps(dcf, indent=2), payload)

    # ------------------------------------------------------------------
    # Pillar 3: Decision Support (Holdings, Watchlist, Risk & Stress Tests)
    # ------------------------------------------------------------------

    @server.tool(
        name="fin_manage_holdings",
        title="Manage Portfolio Holdings",
        description="List, add/update, or delete persistent portfolio holdings (with optional target_weight between 0 and 1).",
        annotations=LOCAL_WRITE_ANNOTATIONS,
    )
    async def fin_manage_holdings(
        action: str = "list",
        symbol: str | None = None,
        shares: float | None = None,
        avg_cost: float = 0.0,
        asset_class: str = "equity",
        account_name: str = "Main",
        target_weight: float | None = None,
        currency: str = "USD",
    ) -> types.CallToolResult:
        act = action.strip().lower()
        if act == "upsert":
            if not symbol or shares is None or shares < 0:
                return _tool_result(
                    "symbol and non-negative shares are required when action='upsert'.",
                    {"error": "Invalid parameters"},
                    is_error=True,
                )
            row = storage.upsert_holding(
                symbol=symbol,
                shares=float(shares),
                avg_cost=float(avg_cost),
                asset_class=asset_class,
                account_name=account_name,
                target_weight=target_weight,
                currency=currency,
            )
            res = {"upserted": row, "holdings": storage.list_holdings()}
            return _tool_result(json.dumps(res, indent=2), res)

        if act == "delete":
            if not symbol:
                return _tool_result("symbol is required when action='delete'.", {"error": "Missing symbol"}, is_error=True)
            deleted = storage.delete_holding(symbol=symbol, account_name=account_name if account_name != "Main" else None)
            res = {"deleted_count": deleted, "holdings": storage.list_holdings()}
            return _tool_result(json.dumps(res, indent=2), res)

        rows = storage.list_holdings()
        res = {"count": len(rows), "holdings": rows}
        return _tool_result(json.dumps(res, indent=2), res)

    @server.tool(
        name="fin_manage_watchlist",
        title="Manage Asset Watchlist",
        description="List, add/update, or delete symbols on your research watchlist with target buy/sell prices.",
        annotations=LOCAL_WRITE_ANNOTATIONS,
    )
    async def fin_manage_watchlist(
        action: str = "list",
        symbol: str | None = None,
        notes: str = "",
        target_buy: float | None = None,
        target_sell: float | None = None,
    ) -> types.CallToolResult:
        act = action.strip().lower()
        if act == "upsert":
            if not symbol:
                return _tool_result("symbol is required when action='upsert'.", {"error": "Missing symbol"}, is_error=True)
            row = storage.upsert_watchlist(symbol=symbol, notes=notes, target_buy=target_buy, target_sell=target_sell)
            res = {"upserted": row, "watchlist": storage.list_watchlist()}
            return _tool_result(json.dumps(res, indent=2), res)

        if act == "delete":
            if not symbol:
                return _tool_result("symbol is required when action='delete'.", {"error": "Missing symbol"}, is_error=True)
            removed = storage.remove_watchlist(symbol)
            res = {"removed": removed, "watchlist": storage.list_watchlist()}
            return _tool_result(json.dumps(res, indent=2), res)

        rows = storage.list_watchlist()
        res = {"count": len(rows), "watchlist": rows}
        return _tool_result(json.dumps(res, indent=2), res)

    @server.tool(
        name="fin_portfolio_support",
        title="Portfolio Risk, Rebalance & Stress Support",
        description=(
            "Analyze saved portfolio holdings with live market prices: P&L, allocation breakdown, Sharpe/drawdown/VaR/"
            "beta, pairwise correlations, rebalancing trade suggestions, and macro stress tests."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        meta=INLINE_UI_META,
    )
    async def fin_portfolio_support(
        account_name: str | None = None,
        benchmark: str = "SPY",
        lookback_years: int = 1,
        include_stress_test: bool = True,
        custom_shocks: dict[str, float] | None = None,
    ) -> types.CallToolResult:
        holdings = storage.list_holdings(account_name=account_name)
        range_str = "5y" if lookback_years >= 3 else ("2y" if lookback_years >= 2 else "1y")
        symbols = list({h["symbol"] for h in holdings} | ({benchmark.strip().upper()} if benchmark else set()))
        quotes = await market.get_quotes_batch(symbols, range_=range_str) if symbols else {}
        bench_bars = (quotes.get(benchmark.strip().upper()) or {}).get("bars") if benchmark else None

        portfolio = analyze_portfolio(holdings, quotes, benchmark_bars=bench_bars)
        stress = (
            stress_test_portfolio(portfolio["positions"], custom_shocks=custom_shocks)
            if include_stress_test and not portfolio["empty"]
            else None
        )
        portfolio["benchmark"] = benchmark.upper() if benchmark else None
        portfolio["stress_test"] = stress

        payload = await _build_workspace_payload(
            active_tab="support",
            extra={"portfolio_support": portfolio},
        )
        return _tool_result(json.dumps(portfolio, indent=2), payload)

    # ------------------------------------------------------------------
    # Pillar 4: Financial Planning
    # ------------------------------------------------------------------

    @server.tool(
        name="fin_manage_cashflows",
        title="Manage Monthly Cashflows",
        description=(
            "List, add/update, or delete monthly income, expense, debt payment, or contribution items "
            "and compute savings rate, debt-to-income ratio, and emergency fund targets."
        ),
        annotations=LOCAL_WRITE_ANNOTATIONS,
    )
    async def fin_manage_cashflows(
        action: str = "list",
        name: str | None = None,
        kind: str | None = None,
        monthly_amount: float | None = None,
        annual_growth_rate: float = 0.0,
        interest_rate: float = 0.0,
        notes: str = "",
        item_id: int | None = None,
    ) -> types.CallToolResult:
        act = action.strip().lower()
        if act == "upsert":
            valid_kinds = {"income", "expense", "debt", "contribution"}
            if not name or not kind or kind.strip().lower() not in valid_kinds or monthly_amount is None:
                return _tool_result(
                    "name, valid kind ('income'|'expense'|'debt'|'contribution'), and monthly_amount are required.",
                    {"error": "Invalid cashflow item"},
                    is_error=True,
                )
            storage.upsert_cashflow(
                name=name,
                kind=kind,
                monthly_amount=float(monthly_amount),
                annual_growth_rate=float(annual_growth_rate),
                interest_rate=float(interest_rate),
                notes=notes,
            )
        elif act == "delete":
            if item_id is None:
                return _tool_result("item_id is required when action='delete'.", {"error": "Missing item_id"}, is_error=True)
            storage.delete_cashflow(int(item_id))

        summary = summarize_cashflows(storage.list_cashflows())
        return _tool_result(json.dumps(summary, indent=2), summary)

    @server.tool(
        name="fin_manage_plan",
        title="Manage Financial Plans",
        description="List, create/update, or delete persistent financial goal plans (retirement, wealth, purchase, etc.).",
        annotations=LOCAL_WRITE_ANNOTATIONS,
    )
    async def fin_manage_plan(
        action: str = "list",
        name: str | None = None,
        target_amount: float | None = None,
        horizon_years: int | None = None,
        current_savings: float = 0.0,
        monthly_contribution: float = 0.0,
        goal_type: str = "wealth",
        expected_return: float = 0.08,
        volatility: float = 0.15,
        inflation_rate: float = 0.025,
        target_success_prob: float = 0.75,
        notes: str = "",
    ) -> types.CallToolResult:
        act = action.strip().lower()
        if act == "upsert":
            if not name or target_amount is None or horizon_years is None:
                return _tool_result(
                    "name, target_amount, and horizon_years are required when action='upsert'.",
                    {"error": "Missing required plan parameters"},
                    is_error=True,
                )
            plan = storage.upsert_plan(
                name=name,
                target_amount=float(target_amount),
                horizon_years=int(horizon_years),
                current_savings=float(current_savings),
                monthly_contribution=float(monthly_contribution),
                goal_type=goal_type,
                expected_return=float(expected_return),
                volatility=float(volatility),
                inflation_rate=float(inflation_rate),
                target_success_prob=float(target_success_prob),
                notes=notes,
            )
            res = {"upserted": plan, "plans": storage.list_plans()}
            return _tool_result(json.dumps(res, indent=2), res)

        if act == "delete":
            if not name:
                return _tool_result("name is required when action='delete'.", {"error": "Missing plan name"}, is_error=True)
            removed = storage.delete_plan(name)
            res = {"removed": removed, "plans": storage.list_plans()}
            return _tool_result(json.dumps(res, indent=2), res)

        plans = storage.list_plans()
        res = {"count": len(plans), "plans": plans}
        return _tool_result(json.dumps(res, indent=2), res)

    @server.tool(
        name="fin_evaluate_plan",
        title="Evaluate & Solve Financial Plan",
        description=(
            "Evaluate a saved financial plan (by plan_name) or ad-hoc goal parameters. Computes Monte Carlo odds, "
            "solves the required monthly contribution, checks cashflow feasibility, and compares Current/Boosted/Stress paths."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        meta=INLINE_UI_META,
    )
    async def fin_evaluate_plan(
        plan_name: str | None = None,
        target_amount: float | None = None,
        horizon_years: int | None = None,
        current_savings: float | None = None,
        monthly_contribution: float | None = None,
        expected_return: float = 0.08,
        volatility: float = 0.15,
        inflation_rate: float = 0.025,
        target_success_prob: float = 0.75,
    ) -> types.CallToolResult:
        plan_obj: dict[str, Any] | None = None
        if plan_name:
            plan_obj = storage.get_plan(plan_name)
            if plan_obj is None and target_amount is None:
                return _tool_result(
                    f"No saved plan named '{plan_name}'. Pass target_amount and horizon_years or create it first.",
                    {"error": f"Plan '{plan_name}' not found"},
                    is_error=True,
                )
        elif not storage.list_plans() and target_amount is None:
            return _tool_result(
                "No saved financial plans found. Provide target_amount and horizon_years or create a plan via fin_manage_plan.",
                {"error": "No plan parameters provided"},
                is_error=True,
            )

        if plan_obj is None:
            if target_amount is None or horizon_years is None:
                plan_obj = storage.list_plans()[0]
            else:
                plan_obj = {
                    "name": plan_name or "Ad-Hoc Goal Plan",
                    "goal_type": "custom",
                    "current_savings": float(current_savings or 0.0),
                    "monthly_contribution": float(monthly_contribution or 0.0),
                    "target_amount": float(target_amount),
                    "horizon_years": int(horizon_years),
                    "expected_return": expected_return,
                    "volatility": volatility,
                    "inflation_rate": inflation_rate,
                    "target_success_prob": target_success_prob,
                }
        else:
            # Allow temporary overrides on top of saved plan
            plan_obj = {
                **plan_obj,
                "current_savings": float(current_savings) if current_savings is not None else plan_obj["current_savings"],
                "monthly_contribution": (
                    float(monthly_contribution) if monthly_contribution is not None else plan_obj["monthly_contribution"]
                ),
            }

        cf_summary = summarize_cashflows(storage.list_cashflows())
        evaluation = evaluate_financial_plan(plan_obj, cashflow_summary=cf_summary)
        payload = await _build_workspace_payload(
            active_tab="plan",
            extra={"plan_evaluation": evaluation},
        )
        llm_view = {
            "plan": evaluation["plan"],
            "status": evaluation["status"],
            "required_monthly_contribution": evaluation["required_monthly_contribution"],
            "scenarios": evaluation["scenarios"],
            "cashflow_feasibility": evaluation["cashflow_feasibility"],
        }
        return _tool_result(json.dumps(llm_view, indent=2), payload)

    # ------------------------------------------------------------------
    # App-Only Tools (hidden from model, callable from MCP App UI)
    # ------------------------------------------------------------------

    @server.tool(name="app_get_state", meta=APP_ONLY_META)
    async def app_get_state(active_tab: str = "overview") -> types.CallToolResult:
        payload = await _build_workspace_payload(active_tab=active_tab)
        return _tool_result("ok", payload)

    @server.tool(name="app_upsert_holding", meta=APP_ONLY_META)
    async def app_upsert_holding(
        symbol: str,
        shares: float,
        avg_cost: float = 0.0,
        asset_class: str = "equity",
        account_name: str = "Main",
        target_weight: float | None = None,
    ) -> types.CallToolResult:
        storage.upsert_holding(
            symbol=symbol,
            shares=shares,
            avg_cost=avg_cost,
            asset_class=asset_class,
            account_name=account_name,
            target_weight=target_weight,
        )
        payload = await _build_workspace_payload(active_tab="support")
        return _tool_result("saved", payload)

    @server.tool(name="app_delete_holding", meta=APP_ONLY_META)
    async def app_delete_holding(symbol: str, account_name: str | None = None) -> types.CallToolResult:
        storage.delete_holding(symbol=symbol, account_name=account_name)
        payload = await _build_workspace_payload(active_tab="support")
        return _tool_result("deleted", payload)

    @server.tool(name="app_upsert_watchlist", meta=APP_ONLY_META)
    async def app_upsert_watchlist(
        symbol: str,
        notes: str = "",
        target_buy: float | None = None,
        target_sell: float | None = None,
    ) -> types.CallToolResult:
        storage.upsert_watchlist(symbol=symbol, notes=notes, target_buy=target_buy, target_sell=target_sell)
        payload = await _build_workspace_payload(active_tab="overview")
        return _tool_result("saved", payload)

    @server.tool(name="app_delete_watchlist", meta=APP_ONLY_META)
    async def app_delete_watchlist(symbol: str) -> types.CallToolResult:
        storage.remove_watchlist(symbol)
        payload = await _build_workspace_payload(active_tab="overview")
        return _tool_result("deleted", payload)

    @server.tool(name="app_upsert_cashflow", meta=APP_ONLY_META)
    async def app_upsert_cashflow(
        name: str,
        kind: str,
        monthly_amount: float,
        notes: str = "",
    ) -> types.CallToolResult:
        storage.upsert_cashflow(name=name, kind=kind, monthly_amount=monthly_amount, notes=notes)
        payload = await _build_workspace_payload(active_tab="plan")
        return _tool_result("saved", payload)

    @server.tool(name="app_delete_cashflow", meta=APP_ONLY_META)
    async def app_delete_cashflow(item_id: int) -> types.CallToolResult:
        storage.delete_cashflow(item_id)
        payload = await _build_workspace_payload(active_tab="plan")
        return _tool_result("deleted", payload)

    @server.tool(name="app_upsert_plan", meta=APP_ONLY_META)
    async def app_upsert_plan(
        name: str,
        target_amount: float,
        horizon_years: int,
        current_savings: float = 0.0,
        monthly_contribution: float = 0.0,
        expected_return: float = 0.08,
        volatility: float = 0.15,
        inflation_rate: float = 0.025,
        target_success_prob: float = 0.75,
    ) -> types.CallToolResult:
        plan = storage.upsert_plan(
            name=name,
            target_amount=target_amount,
            horizon_years=horizon_years,
            current_savings=current_savings,
            monthly_contribution=monthly_contribution,
            expected_return=expected_return,
            volatility=volatility,
            inflation_rate=inflation_rate,
            target_success_prob=target_success_prob,
        )
        cf = summarize_cashflows(storage.list_cashflows())
        evaluation = evaluate_financial_plan(plan, cashflow_summary=cf)
        payload = await _build_workspace_payload(active_tab="plan", extra={"plan_evaluation": evaluation})
        return _tool_result("saved", payload)

    @server.tool(name="app_delete_plan", meta=APP_ONLY_META)
    async def app_delete_plan(name: str) -> types.CallToolResult:
        storage.delete_plan(name)
        payload = await _build_workspace_payload(active_tab="plan")
        return _tool_result("deleted", payload)

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Fin Studio MCP Server")
    parser.add_argument("--data-dir", dest="data_dir", default=None, help="Directory for persistent SQLite data")
    parser.add_argument("--ui-html", dest="ui_html", default=None, help="Path to built single-file app.html")
    args, _unknown = parser.parse_known_args()
    srv = build_server(data_dir=args.data_dir, ui_html_path=args.ui_html)
    srv.run()


if __name__ == "__main__":
    main()

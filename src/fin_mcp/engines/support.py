"""Portfolio diagnostics, risk analytics, rebalancing, and stress-testing support."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from fin_mcp.engines.prediction import compute_price_metrics

DEFAULT_STRESS_SCENARIOS: dict[str, dict[str, Any]] = {
    "equity_drawdown_20": {
        "label": "Equity Sell-off (-20%)",
        "description": "Broad risk-off equity drawdown with mild flight-to-safety Treasury bid.",
        "shocks": {
            "equity": -0.20,
            "etf": -0.18,
            "fixed_income": 0.03,
            "bond": 0.03,
            "cash": 0.0,
            "commodity": 0.04,
            "crypto": -0.35,
            "real_estate": -0.15,
        },
    },
    "rate_spike_200bps": {
        "label": "Rate Spike (+200 bps)",
        "description": "Sharp rise in long-term yields compressing duration & growth multiples.",
        "shocks": {
            "equity": -0.10,
            "etf": -0.09,
            "fixed_income": -0.12,
            "bond": -0.12,
            "cash": 0.01,
            "commodity": -0.03,
            "crypto": -0.15,
            "real_estate": -0.14,
        },
    },
    "stagflation_shock": {
        "label": "Stagflation Regime",
        "description": "Sticky inflation with slowing growth; commodities outperform financial assets.",
        "shocks": {
            "equity": -0.15,
            "etf": -0.14,
            "fixed_income": -0.08,
            "bond": -0.08,
            "cash": -0.03,
            "commodity": 0.18,
            "crypto": -0.20,
            "real_estate": -0.10,
        },
    },
    "risk_on_rally": {
        "label": "Risk-On Expansion (+20%)",
        "description": "Strong earnings & soft-landing expansion driving risk assets higher.",
        "shocks": {
            "equity": 0.20,
            "etf": 0.18,
            "fixed_income": 0.02,
            "bond": 0.02,
            "cash": 0.0,
            "commodity": 0.05,
            "crypto": 0.35,
            "real_estate": 0.14,
        },
    },
}


def analyze_portfolio(
    holdings: list[dict[str, Any]],
    quotes_by_symbol: dict[str, dict[str, Any]],
    benchmark_bars: list[dict[str, Any]] | None = None,
    risk_free_rate: float = 0.04,
) -> dict[str, Any]:
    """Compute portfolio valuation, P&L, concentration, risk, correlation, and rebalance actions."""
    if not holdings:
        return {
            "empty": True,
            "total_market_value": 0.0,
            "total_cost_basis": 0.0,
            "total_unrealized_pnl": 0.0,
            "total_unrealized_pnl_pct": 0.0,
            "day_change_usd": 0.0,
            "positions": [],
            "asset_class_allocation": [],
            "rebalance_trades": [],
            "risk_metrics": {},
            "correlation_matrix": None,
        }

    enriched: list[dict[str, Any]] = []
    total_mv = 0.0
    total_cost = 0.0
    total_day_pnl = 0.0

    for h in holdings:
        sym = str(h["symbol"]).upper()
        shares = float(h["shares"])
        avg_cost = float(h.get("avg_cost") or 0.0)
        q = quotes_by_symbol.get(sym) or {}
        live_price = float(q.get("price") or avg_cost or 0.0)
        day_change = float(q.get("day_change") or 0.0)
        mv = shares * live_price
        cost = shares * avg_cost
        pnl = mv - cost if cost > 0 else 0.0
        pnl_pct = (pnl / cost) if cost > 0 else None
        day_pnl = shares * day_change

        total_mv += mv
        total_cost += cost
        total_day_pnl += day_pnl

        enriched.append(
            {
                "id": h.get("id"),
                "account_name": h.get("account_name", "Main"),
                "symbol": sym,
                "name": q.get("name") or sym,
                "asset_class": str(h.get("asset_class") or "equity").lower(),
                "shares": round(shares, 6),
                "avg_cost": round(avg_cost, 4),
                "live_price": round(live_price, 4),
                "market_value": round(mv, 2),
                "cost_basis": round(cost, 2),
                "unrealized_pnl": round(pnl, 2),
                "unrealized_pnl_pct": round(pnl_pct, 4) if pnl_pct is not None else None,
                "day_change_usd": round(day_pnl, 2),
                "target_weight": h.get("target_weight"),
                "quote_error": q.get("error"),
            }
        )

    asset_class_totals: dict[str, float] = {}
    rebalance_trades: list[dict[str, Any]] = []
    weights: list[float] = []

    for pos in enriched:
        w = (pos["market_value"] / total_mv) if total_mv > 0 else 0.0
        pos["weight"] = round(w, 6)
        weights.append(w)

        ac = pos["asset_class"]
        asset_class_totals[ac] = asset_class_totals.get(ac, 0.0) + pos["market_value"]

        tw = pos.get("target_weight")
        if tw is not None and total_mv > 0:
            tw_f = float(tw)
            drift = w - tw_f
            delta_usd = (tw_f - w) * total_mv
            price = pos["live_price"]
            delta_shares = (delta_usd / price) if price > 0 else 0.0
            if abs(delta_usd) < 25.0:
                action = "HOLD"
            elif delta_usd > 0:
                action = "BUY"
            else:
                action = "SELL"
            rebalance_trades.append(
                {
                    "symbol": pos["symbol"],
                    "account_name": pos["account_name"],
                    "current_weight": round(w, 4),
                    "target_weight": round(tw_f, 4),
                    "drift": round(drift, 4),
                    "action": action,
                    "delta_usd": round(delta_usd, 2),
                    "delta_shares": round(delta_shares, 4),
                }
            )

    hhi = sum(w**2 for w in weights)
    effective_positions = (1.0 / hhi) if hhi > 0 else 0.0
    max_weight = max(weights) if weights else 0.0

    allocation = [
        {
            "asset_class": ac,
            "market_value": round(val, 2),
            "weight": round((val / total_mv) if total_mv > 0 else 0.0, 4),
        }
        for ac, val in sorted(asset_class_totals.items(), key=lambda x: x[1], reverse=True)
    ]

    # Portfolio historical risk analytics using overlapping dates
    risk_metrics: dict[str, Any] = {
        "concentration_hhi": round(hhi, 4),
        "effective_positions": round(effective_positions, 2),
        "largest_position_weight": round(max_weight, 4),
    }
    correlation_matrix: dict[str, Any] | None = None

    # Aggregate symbol weights across accounts for time-series risk
    sym_weights: dict[str, float] = {}
    for pos in enriched:
        sym_weights[pos["symbol"]] = sym_weights.get(pos["symbol"], 0.0) + pos["weight"]

    series_by_sym: dict[str, dict[str, float]] = {}
    for sym, w in sym_weights.items():
        if w <= 0:
            continue
        bars = (quotes_by_symbol.get(sym) or {}).get("bars") or []
        if len(bars) >= 20:
            series_by_sym[sym] = {str(b["date"]): float(b["close"]) for b in bars if b.get("close") is not None}

    if series_by_sym:
        common_dates = sorted(set.intersection(*(set(d.keys()) for d in series_by_sym.values())))
        if len(common_dates) >= 20:
            syms_ordered = list(series_by_sym.keys())
            ret_matrix = []
            for sym in syms_ordered:
                px = np.array([series_by_sym[sym][d] for d in common_dates], dtype=float)
                ret_matrix.append(np.diff(px) / px[:-1])
            mat = np.vstack(ret_matrix)  # shape (n_assets, n_days)
            w_vec = np.array([sym_weights[s] for s in syms_ordered], dtype=float)
            w_sum = float(np.sum(w_vec))
            if w_sum > 0:
                w_vec = w_vec / w_sum

            port_returns = w_vec @ mat
            synthetic_bars = [{"close": 100.0}]
            lvl = 100.0
            for r in port_returns:
                lvl *= 1.0 + float(r)
                synthetic_bars.append({"close": lvl})
            port_stats = compute_price_metrics(synthetic_bars, risk_free_rate=risk_free_rate)
            var_95_usd = abs(port_stats["var_95_daily"] or 0.0) * total_mv
            risk_metrics.update(
                {
                    "lookback_days": len(port_returns),
                    "annualized_return": port_stats["annualized_return"],
                    "annualized_volatility": port_stats["annualized_volatility"],
                    "sharpe_ratio": port_stats["sharpe_ratio"],
                    "sortino_ratio": port_stats["sortino_ratio"],
                    "max_drawdown": port_stats["max_drawdown"],
                    "var_95_daily_pct": port_stats["var_95_daily"],
                    "var_95_daily_usd": round(var_95_usd, 2),
                }
            )

            if benchmark_bars:
                bench_map = {str(b["date"]): float(b["close"]) for b in benchmark_bars if b.get("close") is not None}
                joint_dates = [d for d in common_dates if d in bench_map]
                if len(joint_dates) >= 20:
                    b_px = np.array([bench_map[d] for d in joint_dates], dtype=float)
                    b_ret = np.diff(b_px) / b_px[:-1]
                    # Recompute port returns on joint_dates
                    j_mat = np.vstack(
                        [
                            np.diff(np.array([series_by_sym[s][d] for d in joint_dates], dtype=float))
                            / np.array([series_by_sym[s][d] for d in joint_dates[:-1]], dtype=float)
                            for s in syms_ordered
                        ]
                    )
                    j_port = w_vec @ j_mat
                    b_var = float(np.var(b_ret, ddof=1))
                    if b_var > 1e-12:
                        cov = float(np.cov(j_port, b_ret, ddof=1)[0, 1])
                        risk_metrics["portfolio_beta"] = round(cov / b_var, 3)

            if len(syms_ordered) >= 2:
                corr = np.corrcoef(mat)
                correlation_matrix = {
                    "symbols": syms_ordered,
                    "matrix": [
                        [round(float(corr[i, j]), 3) if math.isfinite(float(corr[i, j])) else 0.0 for j in range(len(syms_ordered))]
                        for i in range(len(syms_ordered))
                    ],
                }

    total_pnl = total_mv - total_cost if total_cost > 0 else 0.0
    total_pnl_pct = (total_pnl / total_cost) if total_cost > 0 else None

    return {
        "empty": False,
        "total_market_value": round(total_mv, 2),
        "total_cost_basis": round(total_cost, 2),
        "total_unrealized_pnl": round(total_pnl, 2),
        "total_unrealized_pnl_pct": round(total_pnl_pct, 4) if total_pnl_pct is not None else None,
        "day_change_usd": round(total_day_pnl, 2),
        "positions": sorted(enriched, key=lambda x: x["market_value"], reverse=True),
        "asset_class_allocation": allocation,
        "rebalance_trades": rebalance_trades,
        "risk_metrics": risk_metrics,
        "correlation_matrix": correlation_matrix,
    }


def stress_test_portfolio(
    positions: list[dict[str, Any]],
    custom_shocks: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Run macro and optional custom asset/ticker shock scenarios against portfolio positions."""
    total_mv = sum(float(p["market_value"]) for p in positions)
    if total_mv <= 0:
        return {"total_market_value": 0.0, "scenarios": []}

    scenarios_to_run: dict[str, dict[str, Any]] = dict(DEFAULT_STRESS_SCENARIOS)
    if custom_shocks:
        scenarios_to_run["custom_shock"] = {
            "label": "Custom Scenario",
            "description": "User-specified symbol and asset-class return shocks.",
            "shocks": {k.lower(): float(v) for k, v in custom_shocks.items()},
        }

    results: list[dict[str, Any]] = []
    for key, spec in scenarios_to_run.items():
        shock_map: dict[str, float] = spec["shocks"]
        impact_usd = 0.0
        contributors: list[dict[str, Any]] = []
        for pos in positions:
            sym_key = str(pos["symbol"]).lower()
            ac_key = str(pos.get("asset_class") or "equity").lower()
            shock_pct = shock_map.get(sym_key, shock_map.get(ac_key, shock_map.get("default", 0.0)))
            pos_impact = float(pos["market_value"]) * shock_pct
            impact_usd += pos_impact
            contributors.append(
                {
                    "symbol": pos["symbol"],
                    "shock_pct": round(shock_pct, 4),
                    "impact_usd": round(pos_impact, 2),
                }
            )
        results.append(
            {
                "id": key,
                "label": spec["label"],
                "description": spec["description"],
                "impact_usd": round(impact_usd, 2),
                "impact_pct": round(impact_usd / total_mv, 4),
                "post_shock_value": round(total_mv + impact_usd, 2),
                "contributors": sorted(contributors, key=lambda x: abs(x["impact_usd"]), reverse=True)[:5],
            }
        )

    return {
        "total_market_value": round(total_mv, 2),
        "scenarios": results,
    }

"""Prediction, statistical forecasting, Monte Carlo, and DCF valuation engines."""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def _safe_float(val: float) -> float:
    return float(val) if math.isfinite(float(val)) else 0.0


def compute_price_metrics(bars: list[dict[str, Any]], risk_free_rate: float = 0.04) -> dict[str, Any]:
    """Compute realized return, volatility, Sharpe/Sortino, max drawdown, SMAs, RSI, and 95% VaR."""
    closes = np.array([float(b["close"]) for b in bars if b.get("close") is not None], dtype=float)
    if len(closes) < 2:
        return {
            "observations": int(len(closes)),
            "period_return": 0.0,
            "annualized_return": None,
            "annualized_volatility": None,
            "sharpe_ratio": None,
            "sortino_ratio": None,
            "max_drawdown": None,
            "var_95_daily": None,
            "sma_20": None,
            "sma_50": None,
            "sma_200": None,
            "rsi_14": None,
        }

    returns = np.diff(closes) / closes[:-1]
    n_days = len(returns)
    period_ret = (closes[-1] / closes[0]) - 1.0
    years = max(n_days / 252.0, 1.0 / 252.0)
    ann_return = ((closes[-1] / closes[0]) ** (1.0 / years)) - 1.0 if closes[0] > 0 else 0.0
    ann_vol = float(np.std(returns, ddof=1) * math.sqrt(252.0)) if n_days > 1 else 0.0
    sharpe = (ann_return - risk_free_rate) / ann_vol if ann_vol > 1e-9 else None

    downside = returns[returns < 0]
    downside_vol = float(np.std(downside, ddof=1) * math.sqrt(252.0)) if len(downside) > 1 else 0.0
    sortino = (ann_return - risk_free_rate) / downside_vol if downside_vol > 1e-9 else None

    running_max = np.maximum.accumulate(closes)
    drawdowns = (closes / running_max) - 1.0
    max_dd = float(np.min(drawdowns))
    var_95 = float(np.percentile(returns, 5))

    def _sma(window: int) -> float | None:
        return round(float(np.mean(closes[-window:])), 4) if len(closes) >= window else None

    rsi_14 = None
    if len(returns) >= 14:
        diffs = np.diff(closes[-15:])
        gains = np.where(diffs > 0, diffs, 0.0)
        losses = np.where(diffs < 0, -diffs, 0.0)
        avg_gain = float(np.mean(gains))
        avg_loss = float(np.mean(losses))
        if avg_loss < 1e-12:
            rsi_14 = 100.0 if avg_gain > 0 else 50.0
        else:
            rs = avg_gain / avg_loss
            rsi_14 = round(100.0 - (100.0 / (1.0 + rs)), 2)

    return {
        "observations": int(len(closes)),
        "period_return": round(_safe_float(period_ret), 6),
        "annualized_return": round(_safe_float(ann_return), 6),
        "annualized_volatility": round(_safe_float(ann_vol), 6),
        "sharpe_ratio": round(_safe_float(sharpe), 3) if sharpe is not None else None,
        "sortino_ratio": round(_safe_float(sortino), 3) if sortino is not None else None,
        "max_drawdown": round(_safe_float(max_dd), 6),
        "var_95_daily": round(_safe_float(var_95), 6),
        "sma_20": _sma(20),
        "sma_50": _sma(50),
        "sma_200": _sma(200),
        "rsi_14": rsi_14,
    }


def predict_asset_scenarios(
    bars: list[dict[str, Any]],
    horizon_days: int = 252,
    num_simulations: int = 2000,
    method: str = "bootstrap",
    seed: int | None = None,
) -> dict[str, Any]:
    """Simulate forward price cones using historical bootstrap or calibrated GBM."""
    closes = np.array([float(b["close"]) for b in bars if b.get("close") is not None], dtype=float)
    if len(closes) < 20:
        raise ValueError("Need at least 20 historical price bars to calibrate forward scenarios.")

    horizon = max(5, min(int(horizon_days), 1260))
    sims = max(200, min(int(num_simulations), 10000))
    use_method = method.strip().lower()
    if use_method not in {"bootstrap", "gbm"}:
        use_method = "bootstrap"

    returns = np.diff(closes) / closes[:-1]
    log_returns = np.log(closes[1:] / closes[:-1])
    spot = float(closes[-1])
    rng = np.random.default_rng(seed)

    if use_method == "bootstrap":
        idx = rng.integers(0, len(returns), size=(sims, horizon))
        sampled = 1.0 + returns[idx]
        paths = spot * np.cumprod(sampled, axis=1)
    else:
        mu_daily = float(np.mean(log_returns))
        sigma_daily = float(np.std(log_returns, ddof=1))
        shocks = rng.normal(loc=mu_daily, scale=sigma_daily, size=(sims, horizon))
        paths = spot * np.exp(np.cumsum(shocks, axis=1))

    # Prepend day 0 spot price
    full_paths = np.column_stack([np.full(sims, spot), paths])
    step_count = min(25, horizon)
    checkpoint_days = np.unique(np.round(np.linspace(0, horizon, step_count + 1)).astype(int))

    cone_points: list[dict[str, Any]] = []
    for day in checkpoint_days:
        col = full_paths[:, day]
        cone_points.append(
            {
                "day": int(day),
                "p10": round(float(np.percentile(col, 10)), 2),
                "p25": round(float(np.percentile(col, 25)), 2),
                "p50": round(float(np.percentile(col, 50)), 2),
                "p75": round(float(np.percentile(col, 75)), 2),
                "p90": round(float(np.percentile(col, 90)), 2),
            }
        )

    terminal = full_paths[:, -1]
    terminal_returns = (terminal / spot) - 1.0
    cutoff_5 = float(np.percentile(terminal, 5))
    tail = terminal[terminal <= cutoff_5]
    cvar_5 = float(np.mean(tail)) if len(tail) > 0 else cutoff_5

    hist_stats = compute_price_metrics(bars)
    return {
        "method": use_method,
        "spot_price": round(spot, 4),
        "horizon_trading_days": horizon,
        "num_simulations": sims,
        "calibrated_annual_return": hist_stats["annualized_return"],
        "calibrated_annual_volatility": hist_stats["annualized_volatility"],
        "cone": cone_points,
        "terminal_distribution": {
            "p10": round(float(np.percentile(terminal, 10)), 2),
            "p25": round(float(np.percentile(terminal, 25)), 2),
            "p50": round(float(np.percentile(terminal, 50)), 2),
            "p75": round(float(np.percentile(terminal, 75)), 2),
            "p90": round(float(np.percentile(terminal, 90)), 2),
            "mean": round(float(np.mean(terminal)), 2),
            "expected_shortfall_p5": round(cvar_5, 2),
            "prob_positive_return": round(float(np.mean(terminal_returns > 0.0)), 4),
            "prob_up_20pct": round(float(np.mean(terminal_returns >= 0.20)), 4),
            "prob_down_20pct": round(float(np.mean(terminal_returns <= -0.20)), 4),
        },
        "disclaimer": (
            "Statistical distribution derived from historical return dynamics. "
            "Not a guaranteed forecast or personalized investment advice."
        ),
    }


def run_monte_carlo_wealth(
    initial_amount: float,
    monthly_contribution: float,
    years: int,
    expected_annual_return: float = 0.08,
    annual_volatility: float = 0.15,
    inflation_rate: float = 0.025,
    target_amount: float | None = None,
    annual_contribution_growth: float = 0.0,
    fee_rate: float = 0.001,
    annual_withdrawal: float = 0.0,
    num_simulations: int = 3000,
    seed: int | None = None,
) -> dict[str, Any]:
    """Run monthly Monte Carlo wealth projection with contributions, inflation, fees, and optional withdrawals."""
    horizon_years = max(1, min(int(years), 60))
    sims = max(200, min(int(num_simulations), 15000))
    months = horizon_years * 12
    dt = 1.0 / 12.0

    net_mu = float(expected_annual_return) - max(0.0, float(fee_rate))
    sigma = max(0.0, float(annual_volatility))
    infl = max(-0.05, float(inflation_rate))
    drift = (net_mu - 0.5 * (sigma**2)) * dt
    vol_step = sigma * math.sqrt(dt)

    rng = np.random.default_rng(seed)
    shocks = rng.normal(loc=drift, scale=vol_step, size=(sims, months))
    growth_factors = np.exp(shocks)

    balances = np.full(sims, max(0.0, float(initial_amount)), dtype=float)
    contributed_total = max(0.0, float(initial_amount))
    monthly_withdraw = max(0.0, float(annual_withdrawal)) / 12.0

    yearly_points: list[dict[str, Any]] = [
        {
            "year": 0,
            "contributed": round(contributed_total, 2),
            "nominal_p10": round(contributed_total, 2),
            "nominal_p25": round(contributed_total, 2),
            "nominal_p50": round(contributed_total, 2),
            "nominal_p75": round(contributed_total, 2),
            "nominal_p90": round(contributed_total, 2),
            "real_p10": round(contributed_total, 2),
            "real_p50": round(contributed_total, 2),
            "real_p90": round(contributed_total, 2),
        }
    ]

    depleted_ever = np.zeros(sims, dtype=bool)
    for m in range(months):
        yr_idx = m // 12
        contrib = float(monthly_contribution) * ((1.0 + float(annual_contribution_growth)) ** yr_idx)
        balances = balances * growth_factors[:, m] + contrib - monthly_withdraw
        if monthly_withdraw > 0:
            depleted_ever |= balances <= 0.0
            balances = np.maximum(balances, 0.0)
        contributed_total += contrib

        if (m + 1) % 12 == 0:
            yr = (m + 1) // 12
            deflator = (1.0 + infl) ** yr
            real_bal = balances / deflator
            yearly_points.append(
                {
                    "year": yr,
                    "contributed": round(contributed_total, 2),
                    "nominal_p10": round(float(np.percentile(balances, 10)), 2),
                    "nominal_p25": round(float(np.percentile(balances, 25)), 2),
                    "nominal_p50": round(float(np.percentile(balances, 50)), 2),
                    "nominal_p75": round(float(np.percentile(balances, 75)), 2),
                    "nominal_p90": round(float(np.percentile(balances, 90)), 2),
                    "real_p10": round(float(np.percentile(real_bal, 10)), 2),
                    "real_p50": round(float(np.percentile(real_bal, 50)), 2),
                    "real_p90": round(float(np.percentile(real_bal, 90)), 2),
                }
            )

    final_deflator = (1.0 + infl) ** horizon_years
    final_real = balances / final_deflator

    prob_target_nom = float(np.mean(balances >= target_amount)) if target_amount is not None else None
    prob_target_real = float(np.mean(final_real >= target_amount)) if target_amount is not None else None

    return {
        "inputs": {
            "initial_amount": round(float(initial_amount), 2),
            "monthly_contribution": round(float(monthly_contribution), 2),
            "years": horizon_years,
            "expected_annual_return": round(float(expected_annual_return), 4),
            "annual_volatility": round(sigma, 4),
            "inflation_rate": round(infl, 4),
            "fee_rate": round(float(fee_rate), 4),
            "annual_contribution_growth": round(float(annual_contribution_growth), 4),
            "annual_withdrawal": round(float(annual_withdrawal), 2),
            "target_amount": round(float(target_amount), 2) if target_amount is not None else None,
            "num_simulations": sims,
        },
        "summary": {
            "total_contributed": round(contributed_total, 2),
            "nominal_p10": round(float(np.percentile(balances, 10)), 2),
            "nominal_p25": round(float(np.percentile(balances, 25)), 2),
            "nominal_p50": round(float(np.percentile(balances, 50)), 2),
            "nominal_p75": round(float(np.percentile(balances, 75)), 2),
            "nominal_p90": round(float(np.percentile(balances, 90)), 2),
            "nominal_mean": round(float(np.mean(balances)), 2),
            "real_p10": round(float(np.percentile(final_real, 10)), 2),
            "real_p50": round(float(np.percentile(final_real, 50)), 2),
            "real_p90": round(float(np.percentile(final_real, 90)), 2),
            "prob_meet_target_nominal": round(prob_target_nom, 4) if prob_target_nom is not None else None,
            "prob_meet_target_real": round(prob_target_real, 4) if prob_target_real is not None else None,
            "depletion_probability": round(float(np.mean(depleted_ever)), 4) if monthly_withdraw > 0 else 0.0,
        },
        "trajectory": yearly_points,
    }


def _dcf_intrinsic_price(
    base_fcf: float,
    shares_outstanding: float,
    net_cash: float,
    growth_rate: float,
    discount_rate: float,
    terminal_growth: float,
    projection_years: int,
) -> tuple[float, float, float, list[dict[str, Any]]]:
    projected: list[dict[str, Any]] = []
    pv_fcf_sum = 0.0
    fcf = base_fcf
    for yr in range(1, projection_years + 1):
        # Smooth fade from initial growth toward terminal growth in later years
        fade = (yr - 1) / max(1, projection_years)
        g_yr = growth_rate * (1.0 - 0.35 * fade) + terminal_growth * (0.35 * fade)
        fcf = fcf * (1.0 + g_yr)
        df = (1.0 + discount_rate) ** yr
        pv = fcf / df
        pv_fcf_sum += pv
        projected.append(
            {
                "year": yr,
                "growth_rate": round(g_yr, 4),
                "projected_fcf": round(fcf, 2),
                "pv_fcf": round(pv, 2),
            }
        )

    terminal_fcf = fcf * (1.0 + terminal_growth)
    terminal_value = terminal_fcf / (discount_rate - terminal_growth)
    pv_terminal = terminal_value / ((1.0 + discount_rate) ** projection_years)
    enterprise_value = pv_fcf_sum + pv_terminal
    equity_value = enterprise_value + net_cash
    per_share = equity_value / shares_outstanding
    return enterprise_value, equity_value, per_share, projected


def compute_dcf_valuation(
    base_fcf: float,
    current_price: float,
    shares_outstanding: float,
    net_cash: float = 0.0,
    growth_rate: float = 0.08,
    terminal_growth: float = 0.025,
    discount_rate: float = 0.095,
    projection_years: int = 5,
) -> dict[str, Any]:
    """Compute Discounted Cash Flow intrinsic value per share and a 5x5 WACC x terminal growth matrix."""
    if shares_outstanding <= 0:
        raise ValueError("shares_outstanding must be positive for per-share DCF valuation.")
    if base_fcf <= 0:
        raise ValueError("base_fcf must be positive; pass an explicit normalized base_fcf for negative-FCF companies.")
    if discount_rate <= terminal_growth + 0.005:
        raise ValueError("discount_rate must exceed terminal_growth by at least 0.5% (0.005).")

    years = max(3, min(int(projection_years), 10))
    ev, eq_val, fair_price, schedule = _dcf_intrinsic_price(
        base_fcf=base_fcf,
        shares_outstanding=shares_outstanding,
        net_cash=net_cash,
        growth_rate=growth_rate,
        discount_rate=discount_rate,
        terminal_growth=terminal_growth,
        projection_years=years,
    )

    upside_pct = ((fair_price / current_price) - 1.0) if current_price > 0 else None

    # 5x5 sensitivity grid across WACC and terminal growth
    wacc_steps = [round(discount_rate + delta, 4) for delta in (-0.02, -0.01, 0.0, 0.01, 0.02)]
    tg_steps = [round(terminal_growth + delta, 4) for delta in (-0.01, -0.005, 0.0, 0.005, 0.01)]
    sensitivity_rows: list[dict[str, Any]] = []
    for w in wacc_steps:
        cells: list[dict[str, Any]] = []
        for tg in tg_steps:
            if w <= tg + 0.005:
                cells.append({"terminal_growth": tg, "fair_price": None})
            else:
                _, _, p, _ = _dcf_intrinsic_price(
                    base_fcf=base_fcf,
                    shares_outstanding=shares_outstanding,
                    net_cash=net_cash,
                    growth_rate=growth_rate,
                    discount_rate=w,
                    terminal_growth=tg,
                    projection_years=years,
                )
                cells.append({"terminal_growth": tg, "fair_price": round(p, 2)})
        sensitivity_rows.append({"discount_rate": w, "cells": cells})

    return {
        "inputs": {
            "base_fcf": round(base_fcf, 2),
            "shares_outstanding": round(shares_outstanding, 2),
            "net_cash": round(net_cash, 2),
            "growth_rate": round(growth_rate, 4),
            "terminal_growth": round(terminal_growth, 4),
            "discount_rate": round(discount_rate, 4),
            "projection_years": years,
        },
        "valuation": {
            "enterprise_value": round(ev, 2),
            "equity_value": round(eq_val, 2),
            "intrinsic_price_per_share": round(fair_price, 2),
            "current_price": round(current_price, 2),
            "implied_upside_pct": round(upside_pct, 4) if upside_pct is not None else None,
        },
        "projection_schedule": schedule,
        "sensitivity_matrix": {
            "terminal_growth_headers": tg_steps,
            "rows": sensitivity_rows,
        },
    }


def _nearest_psd_cholesky(cov: np.ndarray, floor: float = 1e-10) -> np.ndarray:
    """Compute Cholesky factor after symmetrizing and clipping eigenvalues to stay positive definite."""
    sym = 0.5 * (cov + cov.T)
    eigvals, eigvecs = np.linalg.eigh(sym)
    clipped = np.maximum(eigvals, floor)
    psd = eigvecs @ np.diag(clipped) @ eigvecs.T
    psd = 0.5 * (psd + psd.T)
    return np.linalg.cholesky(psd)


def simulate_correlated_portfolio(
    symbols: list[str],
    weights: list[float],
    bars_by_symbol: dict[str, list[dict[str, Any]]],
    initial_value: float = 1_000_000.0,
    horizon_days: int = 252,
    num_simulations: int = 2000,
    method: str = "cholesky_lognormal",
    seed: int | None = None,
) -> dict[str, Any]:
    """Simulate a correlated multi-asset portfolio using PSD Cholesky diffusion or joint block bootstrap."""
    if not symbols or len(symbols) != len(weights):
        raise ValueError("symbols and weights must be non-empty lists of equal length.")

    clean_syms = [s.strip().upper() for s in symbols]
    w_raw = np.array([max(0.0, float(w)) for w in weights], dtype=float)
    w_sum = float(np.sum(w_raw))
    if w_sum <= 0:
        raise ValueError("Portfolio weights must sum to a positive number.")
    w_vec = w_raw / w_sum

    price_maps: dict[str, dict[str, float]] = {}
    for sym in clean_syms:
        bars = bars_by_symbol.get(sym) or []
        pmap = {str(b["date"]): float(b["close"]) for b in bars if b.get("close") is not None and float(b["close"]) > 0}
        if len(pmap) < 20:
            raise ValueError(f"Need at least 20 historical price bars for {sym}.")
        price_maps[sym] = pmap

    common_dates = sorted(set.intersection(*(set(m.keys()) for m in price_maps.values())))
    if len(common_dates) < 20:
        raise ValueError("Need at least 20 overlapping trading dates across all portfolio assets.")

    n_assets = len(clean_syms)
    simple_cols: list[np.ndarray] = []
    log_cols: list[np.ndarray] = []
    asset_stats: list[dict[str, Any]] = []

    for idx, sym in enumerate(clean_syms):
        px = np.array([price_maps[sym][d] for d in common_dates], dtype=float)
        rets = np.diff(px) / px[:-1]
        lrets = np.log(px[1:] / px[:-1])
        simple_cols.append(rets)
        log_cols.append(lrets)
        ann_ret = float((px[-1] / px[0]) ** (252.0 / max(1, len(rets))) - 1.0)
        ann_vol = float(np.std(rets, ddof=1) * math.sqrt(252.0))
        asset_stats.append(
            {
                "symbol": sym,
                "weight": round(float(w_vec[idx]), 4),
                "spot_price": round(float(px[-1]), 4),
                "annualized_return": round(ann_ret, 6),
                "annualized_volatility": round(ann_vol, 6),
            }
        )

    simple_mat = np.vstack(simple_cols)  # shape (n_assets, n_obs)
    log_mat = np.vstack(log_cols)
    n_obs = simple_mat.shape[1]

    cov_log = np.atleast_2d(np.cov(log_mat, ddof=1))
    corr_mat = np.atleast_2d(np.corrcoef(simple_mat))
    mu_log = np.mean(log_mat, axis=1)  # shape (n_assets,)

    horizon = max(5, min(int(horizon_days), 1260))
    sims = max(200, min(int(num_simulations), 10000))
    use_method = method.strip().lower()
    if use_method not in {"cholesky_lognormal", "block_bootstrap"}:
        use_method = "cholesky_lognormal"

    rng = np.random.default_rng(seed)
    start_val = max(1.0, float(initial_value))

    if use_method == "cholesky_lognormal":
        chol = _nearest_psd_cholesky(cov_log)
        z = rng.standard_normal(size=(sims, horizon, n_assets))
        # Correlated log returns across all assets -> simple returns -> portfolio daily returns
        corr_log = z @ chol.T + mu_log[None, None, :]
        asset_simple = np.exp(corr_log) - 1.0
        port_daily = np.tensordot(asset_simple, w_vec, axes=([2], [0]))
    else:
        # Joint empirical block/day bootstrap preserving synchronous cross-asset tail co-movements
        idx_draws = rng.integers(0, n_obs, size=(sims, horizon))
        port_hist_rets = w_vec @ simple_mat
        port_daily = port_hist_rets[idx_draws]

    growth = np.cumprod(np.maximum(0.1, 1.0 + port_daily), axis=1)
    full_paths = np.column_stack([np.full(sims, start_val), start_val * growth])

    step_count = min(25, horizon)
    checkpoint_days = np.unique(np.round(np.linspace(0, horizon, step_count + 1)).astype(int))
    cone_points: list[dict[str, Any]] = []
    for day in checkpoint_days:
        col = full_paths[:, day]
        cone_points.append(
            {
                "day": int(day),
                "p5": round(float(np.percentile(col, 5)), 2),
                "p10": round(float(np.percentile(col, 10)), 2),
                "p25": round(float(np.percentile(col, 25)), 2),
                "p50": round(float(np.percentile(col, 50)), 2),
                "p75": round(float(np.percentile(col, 75)), 2),
                "p90": round(float(np.percentile(col, 90)), 2),
                "p95": round(float(np.percentile(col, 95)), 2),
            }
        )

    terminal = full_paths[:, -1]
    term_rets = (terminal / start_val) - 1.0
    cutoff_5 = float(np.percentile(terminal, 5))
    tail = terminal[terminal <= cutoff_5]
    cvar_5 = float(np.mean(tail)) if len(tail) > 0 else cutoff_5

    # Pick 16 quantile-spread sample paths + risk-adjusted optimum path
    ranked = np.argsort(terminal)
    sample_count = min(16, sims)
    sample_paths: list[dict[str, Any]] = []
    years = max(horizon / 252.0, 1.0 / 252.0)
    for k in range(sample_count):
        q_pos = int(min(sims - 1, ((0.04 + 0.92 * (k / max(1, sample_count - 1))) * sims)))
        p_idx = int(ranked[q_pos])
        vals = [round(float(full_paths[p_idx, d]), 2) for d in checkpoint_days]
        arr = np.array(vals, dtype=float)
        running_pk = np.maximum.accumulate(arr)
        max_dd = float(np.min((arr / running_pk) - 1.0))
        step_r = np.diff(arr) / arr[:-1]
        ann_v = float(np.std(step_r, ddof=1) * math.sqrt((len(arr) - 1) / years)) if len(step_r) > 1 else 0.0
        ann_r = float((arr[-1] / start_val) ** (1.0 / years) - 1.0)
        eff = ((ann_r - 0.05) / max(0.05, ann_v)) - 1.5 * abs(max_dd)
        if float(np.percentile(terminal, 25)) <= arr[-1] <= float(np.percentile(terminal, 85)):
            eff += 0.8
        sample_paths.append(
            {
                "id": p_idx,
                "values": vals,
                "terminal": vals[-1],
                "annualized_return": round(ann_r, 4),
                "annualized_vol": round(ann_v, 4),
                "max_drawdown": round(max_dd, 4),
                "efficiency_score": round(eff, 4),
                "is_optimum": False,
            }
        )
    if sample_paths:
        best_sample = max(sample_paths, key=lambda x: x["efficiency_score"])
        best_sample["is_optimum"] = True

    return {
        "method": use_method,
        "initial_value": round(start_val, 2),
        "horizon_trading_days": horizon,
        "lookback_observations": int(n_obs),
        "num_simulations": sims,
        "assets": asset_stats,
        "correlation_matrix": {
            "symbols": clean_syms,
            "matrix": [
                [round(float(corr_mat[i, j]), 3) if math.isfinite(float(corr_mat[i, j])) else 0.0 for j in range(n_assets)]
                for i in range(n_assets)
            ],
        },
        "cone": cone_points,
        "sample_paths": sample_paths,
        "terminal_distribution": {
            "p10": round(float(np.percentile(terminal, 10)), 2),
            "p25": round(float(np.percentile(terminal, 25)), 2),
            "p50": round(float(np.percentile(terminal, 50)), 2),
            "p75": round(float(np.percentile(terminal, 75)), 2),
            "p90": round(float(np.percentile(terminal, 90)), 2),
            "mean": round(float(np.mean(terminal)), 2),
            "expected_shortfall_p5": round(cvar_5, 2),
            "prob_positive_return": round(float(np.mean(term_rets > 0.0)), 4),
            "prob_down_10pct": round(float(np.mean(term_rets <= -0.10)), 4),
            "prob_down_20pct": round(float(np.mean(term_rets <= -0.20)), 4),
        },
        "disclaimer": (
            "Correlated multi-asset Monte Carlo using historical covariance and PSD Cholesky / joint bootstrap. "
            "Not a guaranteed forecast or investment advice."
        ),
    }

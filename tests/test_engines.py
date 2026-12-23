"""Unit tests for prediction, support, and planning quantitative engines."""

from __future__ import annotations

import math

import pytest

from fin_mcp.engines.planning import (
    evaluate_financial_plan,
    solve_required_monthly_contribution,
    summarize_cashflows,
)
from fin_mcp.engines.prediction import (
    compute_dcf_valuation,
    compute_price_metrics,
    predict_asset_scenarios,
    run_monte_carlo_wealth,
    simulate_correlated_portfolio,
)
from fin_mcp.engines.support import analyze_portfolio, stress_test_portfolio


def _make_bars(count: int = 120, start: float = 100.0, daily_drift: float = 0.0005) -> list[dict]:
    bars = []
    px = start
    for i in range(count):
        # Deterministic slight oscillation around trend
        wiggle = 0.008 * math.sin(i * 0.45)
        px = px * (1.0 + daily_drift + wiggle)
        bars.append(
            {
                "date": f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
                "open": round(px * 0.995, 4),
                "high": round(px * 1.01, 4),
                "low": round(px * 0.99, 4),
                "close": round(px, 4),
                "adj_close": round(px, 4),
                "volume": 1_000_000,
            }
        )
    return bars


def test_price_metrics_and_prediction_cones() -> None:
    bars = _make_bars(120)
    metrics = compute_price_metrics(bars)
    assert metrics["observations"] == 120
    assert metrics["annualized_volatility"] is not None and metrics["annualized_volatility"] > 0
    assert metrics["max_drawdown"] <= 0
    assert metrics["sma_20"] is not None
    assert metrics["sma_50"] is not None
    assert metrics["sma_200"] is None
    assert 0 <= metrics["rsi_14"] <= 100

    for method in ("bootstrap", "gbm"):
        pred = predict_asset_scenarios(bars, horizon_days=60, num_simulations=500, method=method, seed=7)
        assert pred["method"] == method
        assert len(pred["cone"]) >= 2
        td = pred["terminal_distribution"]
        assert td["p10"] <= td["p25"] <= td["p50"] <= td["p75"] <= td["p90"]
        assert 0.0 <= td["prob_positive_return"] <= 1.0

    with pytest.raises(ValueError, match="at least 20"):
        predict_asset_scenarios(bars[:10])


def test_monte_carlo_wealth_and_depletion() -> None:
    res = run_monte_carlo_wealth(
        initial_amount=50_000,
        monthly_contribution=1_000,
        years=10,
        expected_annual_return=0.08,
        annual_volatility=0.14,
        inflation_rate=0.03,
        target_amount=220_000,
        num_simulations=1000,
        seed=42,
    )
    s = res["summary"]
    assert len(res["trajectory"]) == 11
    assert s["nominal_p10"] <= s["nominal_p25"] <= s["nominal_p50"] <= s["nominal_p75"] <= s["nominal_p90"]
    assert s["real_p50"] < s["nominal_p50"]
    assert 0.0 <= s["prob_meet_target_nominal"] <= 1.0
    assert s["depletion_probability"] == 0.0

    depleted = run_monte_carlo_wealth(
        initial_amount=50_000,
        monthly_contribution=0,
        years=10,
        expected_annual_return=0.03,
        annual_volatility=0.10,
        annual_withdrawal=20_000,
        num_simulations=500,
        seed=42,
    )
    assert depleted["summary"]["depletion_probability"] > 0.9


def test_dcf_valuation_and_validation() -> None:
    dcf = compute_dcf_valuation(
        base_fcf=100_000_000,
        current_price=150.0,
        shares_outstanding=10_000_000,
        net_cash=50_000_000,
        growth_rate=0.08,
        terminal_growth=0.025,
        discount_rate=0.095,
        projection_years=5,
    )
    assert dcf["valuation"]["intrinsic_price_per_share"] > 0
    assert len(dcf["projection_schedule"]) == 5
    assert len(dcf["sensitivity_matrix"]["rows"]) == 5

    with pytest.raises(ValueError, match="discount_rate"):
        compute_dcf_valuation(
            base_fcf=100.0,
            current_price=10.0,
            shares_outstanding=10.0,
            discount_rate=0.02,
            terminal_growth=0.03,
        )


def test_portfolio_support_and_stress_test() -> None:
    bars_a = _make_bars(80, start=100.0, daily_drift=0.001)
    bars_b = _make_bars(80, start=50.0, daily_drift=0.0002)
    bars_spy = _make_bars(80, start=400.0, daily_drift=0.0006)
    holdings = [
        {"id": 1, "account_name": "Main", "symbol": "AAPL", "asset_class": "equity", "shares": 10, "avg_cost": 90.0, "target_weight": 0.5},
        {"id": 2, "account_name": "Main", "symbol": "TLT", "asset_class": "fixed_income", "shares": 20, "avg_cost": 48.0, "target_weight": 0.5},
    ]
    quotes = {
        "AAPL": {"symbol": "AAPL", "name": "Apple", "price": bars_a[-1]["close"], "day_change": 1.0, "bars": bars_a},
        "TLT": {"symbol": "TLT", "name": "Treasury ETF", "price": bars_b[-1]["close"], "day_change": -0.2, "bars": bars_b},
    }
    report = analyze_portfolio(holdings, quotes, benchmark_bars=bars_spy)
    assert report["empty"] is False
    assert math.isclose(sum(p["weight"] for p in report["positions"]), 1.0, abs_tol=1e-4)
    assert len(report["rebalance_trades"]) == 2
    assert report["risk_metrics"]["sharpe_ratio"] is not None
    assert report["risk_metrics"]["portfolio_beta"] is not None
    assert report["correlation_matrix"]["symbols"] == ["AAPL", "TLT"]

    stress = stress_test_portfolio(report["positions"], custom_shocks={"aapl": -0.30, "fixed_income": 0.05})
    assert len(stress["scenarios"]) == 5
    custom = [s for s in stress["scenarios"] if s["id"] == "custom_shock"][0]
    assert custom["impact_usd"] < 0


def test_planning_cashflow_and_solver() -> None:
    cf = summarize_cashflows(
        [
            {"id": 1, "name": "Salary", "kind": "income", "monthly_amount": 8000},
            {"id": 2, "name": "Rent & Living", "kind": "expense", "monthly_amount": 4000},
            {"id": 3, "name": "Car Loan", "kind": "debt", "monthly_amount": 500},
            {"id": 4, "name": "Index Fund", "kind": "contribution", "monthly_amount": 1500},
        ]
    )
    assert cf["monthly_total_surplus"] == 3500.0
    assert cf["monthly_unallocated_cashflow"] == 2000.0
    assert cf["emergency_fund_targets"]["six_months"] == 27000.0

    req = solve_required_monthly_contribution(
        current_savings=50_000,
        target_amount=400_000,
        horizon_years=15,
        expected_return=0.08,
        volatility=0.14,
        inflation_rate=0.025,
        target_success_prob=0.75,
        seed=42,
    )
    assert req > 0
    check = run_monte_carlo_wealth(
        initial_amount=50_000,
        monthly_contribution=req,
        years=15,
        expected_annual_return=0.08,
        annual_volatility=0.14,
        inflation_rate=0.025,
        target_amount=400_000,
        num_simulations=1000,
        seed=42,
    )
    assert check["summary"]["prob_meet_target_nominal"] >= 0.72

    ev = evaluate_financial_plan(
        {
            "name": "Home Fund",
            "current_savings": 50_000,
            "monthly_contribution": 1_500,
            "target_amount": 400_000,
            "horizon_years": 15,
            "expected_return": 0.08,
            "volatility": 0.14,
            "inflation_rate": 0.025,
            "target_success_prob": 0.75,
        },
        cashflow_summary=cf,
        seed=42,
    )
    assert len(ev["scenarios"]) == 3
    assert ev["cashflow_feasibility"]["feasible_from_current_cashflow"] is True


def test_correlated_portfolio_psd_cholesky_and_bootstrap() -> None:
    bars_a = _make_bars(90, start=100.0, daily_drift=0.0008)
    bars_b = _make_bars(90, start=50.0, daily_drift=0.0003)
    # Include an exactly collinear duplicate of AAPL to verify PSD Cholesky clipping avoids LinAlgError
    bars_map = {"AAPL": bars_a, "AAPL_DUP": bars_a, "TLT": bars_b}

    for method in ("cholesky_lognormal", "block_bootstrap"):
        sim = simulate_correlated_portfolio(
            symbols=["AAPL", "AAPL_DUP", "TLT"],
            weights=[0.4, 0.3, 0.3],
            bars_by_symbol=bars_map,
            initial_value=1_000_000,
            horizon_days=90,
            num_simulations=400,
            method=method,
            seed=42,
        )
        assert sim["method"] == method
        assert sim["correlation_matrix"]["matrix"][0][1] == pytest.approx(1.0, abs=1e-3)
        td = sim["terminal_distribution"]
        assert td["p10"] <= td["p25"] <= td["p50"] <= td["p75"] <= td["p90"]
        assert any(sp["is_optimum"] for sp in sim["sample_paths"])

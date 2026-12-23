"""Personal cashflow analysis, goal solving, and scenario planning engine."""

from __future__ import annotations

from typing import Any

from fin_mcp.engines.prediction import run_monte_carlo_wealth


def summarize_cashflows(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize monthly income, expenses, debt service, contributions, savings rate, and runway."""
    totals = {"income": 0.0, "expense": 0.0, "debt": 0.0, "contribution": 0.0}
    for row in items:
        kind = str(row.get("kind") or "").lower()
        amt = max(0.0, float(row.get("monthly_amount") or 0.0))
        if kind in totals:
            totals[kind] += amt

    income = totals["income"]
    essential_outflow = totals["expense"] + totals["debt"]
    total_allocated_savings = totals["contribution"]
    net_unallocated_fcf = income - essential_outflow - total_allocated_savings
    total_surplus = income - essential_outflow
    savings_rate = (total_surplus / income) if income > 0 else None
    dti_ratio = (totals["debt"] / income) if income > 0 else None

    return {
        "monthly_income": round(income, 2),
        "monthly_expenses": round(totals["expense"], 2),
        "monthly_debt_payments": round(totals["debt"], 2),
        "monthly_planned_contributions": round(total_allocated_savings, 2),
        "monthly_total_surplus": round(total_surplus, 2),
        "monthly_unallocated_cashflow": round(net_unallocated_fcf, 2),
        "annual_surplus": round(total_surplus * 12.0, 2),
        "savings_rate_pct": round(savings_rate, 4) if savings_rate is not None else None,
        "debt_to_income_pct": round(dti_ratio, 4) if dti_ratio is not None else None,
        "emergency_fund_targets": {
            "three_months": round(essential_outflow * 3.0, 2),
            "six_months": round(essential_outflow * 6.0, 2),
            "twelve_months": round(essential_outflow * 12.0, 2),
        },
        "items": items,
    }


def solve_required_monthly_contribution(
    current_savings: float,
    target_amount: float,
    horizon_years: int,
    expected_return: float,
    volatility: float,
    inflation_rate: float,
    target_success_prob: float = 0.75,
    use_real_target: bool = False,
    seed: int = 42,
) -> float:
    """Binary-search monthly contribution needed to hit target_amount at target_success_prob."""
    if target_amount <= current_savings and not use_real_target:
        # Check if zero contribution already meets probability
        res0 = run_monte_carlo_wealth(
            initial_amount=current_savings,
            monthly_contribution=0.0,
            years=horizon_years,
            expected_annual_return=expected_return,
            annual_volatility=volatility,
            inflation_rate=inflation_rate,
            target_amount=target_amount,
            num_simulations=1000,
            seed=seed,
        )
        p0 = res0["summary"]["prob_meet_target_nominal"] or 0.0
        if p0 >= target_success_prob:
            return 0.0

    low = 0.0
    # Upper bound assuming 0% growth plus buffer
    high = max(500.0, (target_amount / max(1, horizon_years * 12)) * 2.5)
    prob_key = "prob_meet_target_real" if use_real_target else "prob_meet_target_nominal"

    for _ in range(18):
        mid = 0.5 * (low + high)
        res = run_monte_carlo_wealth(
            initial_amount=current_savings,
            monthly_contribution=mid,
            years=horizon_years,
            expected_annual_return=expected_return,
            annual_volatility=volatility,
            inflation_rate=inflation_rate,
            target_amount=target_amount,
            num_simulations=1000,
            seed=seed,
        )
        prob = float(res["summary"][prob_key] or 0.0)
        if prob >= target_success_prob:
            high = mid
        else:
            low = mid
    return round(high, 2)


def evaluate_financial_plan(
    plan: dict[str, Any],
    cashflow_summary: dict[str, Any] | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    """Evaluate a financial plan with Monte Carlo odds, required savings solver, and 3 scenarios."""
    current_savings = float(plan.get("current_savings") or 0.0)
    monthly_contrib = float(plan.get("monthly_contribution") or 0.0)
    target_amount = float(plan["target_amount"])
    years = max(1, int(plan["horizon_years"]))
    exp_ret = float(plan.get("expected_return") or 0.08)
    vol = float(plan.get("volatility") or 0.15)
    infl = float(plan.get("inflation_rate") or 0.025)
    target_prob = float(plan.get("target_success_prob") or 0.75)

    current_proj = run_monte_carlo_wealth(
        initial_amount=current_savings,
        monthly_contribution=monthly_contrib,
        years=years,
        expected_annual_return=exp_ret,
        annual_volatility=vol,
        inflation_rate=infl,
        target_amount=target_amount,
        num_simulations=2500,
        seed=seed,
    )

    boosted_contrib = max(monthly_contrib * 1.15, monthly_contrib + 250.0)
    boosted_proj = run_monte_carlo_wealth(
        initial_amount=current_savings,
        monthly_contribution=boosted_contrib,
        years=years,
        expected_annual_return=exp_ret,
        annual_volatility=vol,
        inflation_rate=infl,
        target_amount=target_amount,
        num_simulations=2000,
        seed=seed,
    )

    stress_proj = run_monte_carlo_wealth(
        initial_amount=current_savings,
        monthly_contribution=monthly_contrib,
        years=years,
        expected_annual_return=max(0.01, exp_ret - 0.02),
        annual_volatility=vol + 0.03,
        inflation_rate=infl + 0.01,
        target_amount=target_amount,
        num_simulations=2000,
        seed=seed,
    )

    required_nominal = solve_required_monthly_contribution(
        current_savings=current_savings,
        target_amount=target_amount,
        horizon_years=years,
        expected_return=exp_ret,
        volatility=vol,
        inflation_rate=infl,
        target_success_prob=target_prob,
        use_real_target=False,
        seed=seed,
    )
    required_real = solve_required_monthly_contribution(
        current_savings=current_savings,
        target_amount=target_amount,
        horizon_years=years,
        expected_return=exp_ret,
        volatility=vol,
        inflation_rate=infl,
        target_success_prob=target_prob,
        use_real_target=True,
        seed=seed,
    )

    cur_prob = float(current_proj["summary"]["prob_meet_target_nominal"] or 0.0)
    monthly_gap = round(required_nominal - monthly_contrib, 2)
    status = "on_track" if cur_prob >= target_prob else ("close" if cur_prob >= target_prob - 0.15 else "needs_adjustment")

    feasibility = None
    if cashflow_summary and cashflow_summary.get("monthly_income", 0) > 0:
        surplus = float(cashflow_summary["monthly_total_surplus"])
        feasibility = {
            "monthly_surplus": round(surplus, 2),
            "required_monthly_for_plan": required_nominal,
            "surplus_after_required": round(surplus - required_nominal, 2),
            "feasible_from_current_cashflow": surplus >= required_nominal,
        }

    return {
        "plan": plan,
        "status": status,
        "current_projection": current_proj,
        "required_monthly_contribution": {
            "target_success_probability": target_prob,
            "for_nominal_target": required_nominal,
            "for_inflation_adjusted_target": required_real,
            "monthly_gap_vs_current": monthly_gap,
        },
        "scenarios": [
            {
                "id": "current",
                "label": "Current Path",
                "monthly_contribution": round(monthly_contrib, 2),
                "median_ending_nominal": current_proj["summary"]["nominal_p50"],
                "median_ending_real": current_proj["summary"]["real_p50"],
                "success_prob_nominal": current_proj["summary"]["prob_meet_target_nominal"],
                "success_prob_real": current_proj["summary"]["prob_meet_target_real"],
            },
            {
                "id": "boosted",
                "label": "Boosted Savings (+15% / +$250)",
                "monthly_contribution": round(boosted_contrib, 2),
                "median_ending_nominal": boosted_proj["summary"]["nominal_p50"],
                "median_ending_real": boosted_proj["summary"]["real_p50"],
                "success_prob_nominal": boosted_proj["summary"]["prob_meet_target_nominal"],
                "success_prob_real": boosted_proj["summary"]["prob_meet_target_real"],
            },
            {
                "id": "stress",
                "label": "Lower Return / Higher Inflation (-2% ret, +1% CPI)",
                "monthly_contribution": round(monthly_contrib, 2),
                "median_ending_nominal": stress_proj["summary"]["nominal_p50"],
                "median_ending_real": stress_proj["summary"]["real_p50"],
                "success_prob_nominal": stress_proj["summary"]["prob_meet_target_nominal"],
                "success_prob_real": stress_proj["summary"]["prob_meet_target_real"],
            },
        ],
        "cashflow_feasibility": feasibility,
    }

---
name: fin-research-planning
description: >-
  Orchestrate financial research, statistical prediction, portfolio
  decision-support, and wealth planning using the Fin Studio MCP tools and
  interactive dashboard. Use when researching equities/ETFs/macro trends,
  running Monte Carlo or DCF forecasts, analyzing portfolio risk and
  rebalancing, or building financial goal plans.
---

# Fin Studio Research, Prediction, Support & Planning

Use the `fin-studio` (`fin_mcp`) tools together across four pillars:

1. **Research**
   - Use `fin_search_assets` to resolve unfamiliar company names or tickers.
   - Use `fin_research_company` for live price series, Sharpe/volatility/drawdown/RSI metrics, SEC EDGAR GAAP financials, and recent 10-K/10-Q/8-K filings.
   - Use `fin_macro_snapshot` for Treasury yields (`^IRX`, `^FVX`, `^TNX`), yield-curve spreads, `^VIX`, benchmark indices, US Treasury debt/rates, and World Bank CPI/GDP/unemployment.
   - Persist theses and fair-value bands with `fin_research_notes`.

2. **Prediction & Valuation**
   - Use `fin_predict_asset_scenarios` for empirical bootstrap or GBM forward price percentile cones (`p10`/`p50`/`p90`). Present outputs as probabilistic ranges, never guarantees.
   - Use `fin_simulate_correlated_portfolio` for joint multi-asset simulations using PSD Cholesky log-normal diffusion or empirical block bootstrap across correlated tickers or saved holdings.
   - Use `fin_monte_carlo_forecast` for monthly wealth projections with contributions, fee drag, inflation adjustment (nominal vs. real), and optional withdrawals.
   - Use `fin_dcf_valuation` for intrinsic equity valuation + 5×5 WACC × terminal growth sensitivity matrices (auto-hydrated from SEC EDGAR when available).

3. **Support (Portfolio Risk & Rebalancing)**
   - Save or inspect positions via `fin_manage_holdings` and watchlist targets via `fin_manage_watchlist`.
   - Run `fin_portfolio_support` for live market value, unrealized P&L, Sharpe/beta/max drawdown/95% VaR, correlation matrix, exact BUY/SELL rebalancing tickets, and macro stress tests.

4. **Planning (Cashflow & Goals)**
   - Record income, expenses, debt, and contributions via `fin_manage_cashflows`.
   - Save goals via `fin_manage_plan` and run `fin_evaluate_plan` to solve the required monthly savings for the target probability, verify cashflow feasibility, and compare Current vs. Boosted vs. Stress scenarios.

5. **Interactive UI**
   - Call `fin_open_dashboard` (or any UI-linked analysis tool) to open or update the interactive **Fin Studio** dashboard pane.

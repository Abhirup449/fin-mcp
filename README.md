# Fin Studio MCP (`fin-mcp`)

A local Python MCP server + Antigravity **MCP App** plugin covering four financial pillars:

1. **Research** — Live market quotes & historical OHLCV charts (Yahoo Finance), US GAAP financials & recent 10-K/10-Q/8-K filings (SEC EDGAR), macroeconomic rates/yield curves/debt/CPI/GDP (Yahoo macro proxies, US Treasury Fiscal Data, World Bank), and persistent research notes.
2. **Prediction** — Statistical asset forward price cones (historical bootstrap & calibrated GBM), Monte Carlo wealth simulations (contributions, fee drag, inflation-adjusted real purchasing power, withdrawals), and SEC-hydrated DCF intrinsic valuation with 5×5 WACC × terminal growth sensitivity matrices.
3. **Support** — Persistent portfolio holdings & watchlist, live P&L, Sharpe/Sortino/max drawdown/beta/95% VaR, pairwise correlations, rebalancing trade tickets, and macro stress testing.
4. **Planning** — Monthly cashflow ledger (income, expense, debt, contribution), savings rate & emergency-fund runway targets, binary-search solver for required monthly savings, cashflow feasibility checks, and Current vs. Boosted vs. Stress plan comparison.

## Project Layout

* `src/fin_mcp/` — Python MCP server, SQLite store, data providers (`providers/`), and quantitative engines (`engines/`).
* `ui/` — Single-file `@modelcontextprotocol/ext-apps` interactive dashboard built with `esbuild`.
* `tests/` — Unit and mocked integration tests (`pytest`).
* `scripts/sync_plugin.sh` — Builds the UI and syncs the runnable plugin bundle to `~/.gemini/config/plugins/fin-studio/`.

## Commands

```bash
# Build interactive UI bundle
npm --prefix ui run build

# Run test suite
.venv/bin/pytest -v

# Sync plugin bundle to ~/.gemini/config/plugins/fin-studio
bash scripts/sync_plugin.sh
```

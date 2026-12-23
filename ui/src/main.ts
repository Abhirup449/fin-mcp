import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';
import { renderFanChartSvg, renderLineChartSvg } from './charts';

type TabId = 'overview' | 'research' | 'predict' | 'support' | 'plan';
type PredictMode = 'asset' | 'wealth' | 'dcf' | 'basket';

interface AppState {
  activeTab: TabId;
  predictMode: PredictMode;
  loading: boolean;
  statusMessage: string | null;
  workspace: any;
  companyResearch: any;
  macroSnapshot: any;
  assetPrediction: any;
  monteCarlo: any;
  dcfValuation: any;
  correlatedPortfolio: any;
  portfolioSupport: any;
  planEvaluation: any;
  researchQuery: string;
  predictSymbol: string;
  dcfSymbol: string;
  basketSpec: string;
}

const state: AppState = {
  activeTab: 'overview',
  predictMode: 'wealth',
  loading: false,
  statusMessage: null,
  workspace: null,
  companyResearch: null,
  macroSnapshot: null,
  assetPrediction: null,
  monteCarlo: null,
  dcfValuation: null,
  correlatedPortfolio: null,
  portfolioSupport: null,
  planEvaluation: null,
  researchQuery: 'AAPL',
  predictSymbol: 'SPY',
  dcfSymbol: 'AAPL',
  basketSpec: 'NIFTYBEES.NS:0.60, ^NSEBANK:0.25, GOLDBEES.NS:0.15',
};

const app = new App({ name: 'Fin Studio', version: '0.1.0' }, {});

function esc(val: unknown): string {
  return String(val ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function fmtMoney(val: unknown, digits = 0): string {
  const n = Number(val);
  if (!Number.isFinite(n)) return '—';
  const abs = Math.abs(n);
  if (abs >= 1e12) return `$${(n / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `$${(n / 1e9).toFixed(2)}B`;
  if (abs >= 1e6 && digits === 0) return `$${(n / 1e6).toFixed(2)}M`;
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(n);
}

function fmtPct(val: unknown, digits = 1): string {
  const n = Number(val);
  if (!Number.isFinite(n)) return '—';
  return `${(n * 100).toFixed(digits)}%`;
}

function fmtSignedPct(val: unknown, digits = 2): string {
  const n = Number(val);
  if (!Number.isFinite(n)) return '—';
  const sign = n > 0 ? '+' : '';
  return `${sign}${(n * 100).toFixed(digits)}%`;
}

function applyPayload(sc: any): void {
  if (!sc || typeof sc !== 'object') return;
  if (sc.workspace) {
    state.workspace = sc.workspace;
    if (sc.workspace.active_plan_evaluation && !sc.plan_evaluation) {
      state.planEvaluation = sc.workspace.active_plan_evaluation;
    }
  }
  if (sc.company_research) {
    state.companyResearch = sc.company_research;
    state.researchQuery = sc.company_research.symbol || state.researchQuery;
  }
  if (sc.macro_snapshot) state.macroSnapshot = sc.macro_snapshot;
  if (sc.asset_prediction) {
    state.assetPrediction = sc.asset_prediction;
    state.predictSymbol = sc.asset_prediction.symbol || state.predictSymbol;
    state.predictMode = 'asset';
  }
  if (sc.monte_carlo) {
    state.monteCarlo = sc.monte_carlo;
    state.predictMode = 'wealth';
  }
  if (sc.dcf_valuation) {
    state.dcfValuation = sc.dcf_valuation;
    state.dcfSymbol = sc.dcf_valuation.symbol || state.dcfSymbol;
    state.predictMode = 'dcf';
  }
  if (sc.correlated_portfolio) {
    state.correlatedPortfolio = sc.correlated_portfolio;
    state.predictMode = 'basket';
  }
  if (sc.portfolio_support) state.portfolioSupport = sc.portfolio_support;
  if (sc.plan_evaluation) state.planEvaluation = sc.plan_evaluation;

  if (sc.activeTab && ['overview', 'research', 'predict', 'support', 'plan'].includes(sc.activeTab)) {
    state.activeTab = sc.activeTab;
  }
  if (sc.error) {
    state.statusMessage = `Error: ${sc.error}`;
  }
}

async function invokeTool(name: string, args: Record<string, unknown> = {}): Promise<void> {
  state.loading = true;
  state.statusMessage = null;
  render();
  try {
    const res: any = await app.callServerTool({ name, arguments: args });
    if (res?.structuredContent) {
      applyPayload(res.structuredContent);
    } else if (res?.isError) {
      const txt = res?.content?.[0]?.text ?? 'Tool call failed';
      state.statusMessage = txt;
    }
  } catch (err: any) {
    state.statusMessage = err?.message || String(err);
  } finally {
    state.loading = false;
    render();
  }
}

function buildContextSummaryText(): string {
  const ws = state.workspace;
  const parts: string[] = [`Fin Studio Active Tab: ${state.activeTab}`];
  if (ws?.portfolio) {
    parts.push(
      `Portfolio Value: ${fmtMoney(ws.portfolio.total_market_value, 2)} (${ws.portfolio.positions?.length ?? 0} positions, Unrealized P&L: ${fmtMoney(ws.portfolio.total_unrealized_pnl, 2)})`,
    );
  }
  if (ws?.cashflow_summary) {
    parts.push(
      `Monthly Surplus: ${fmtMoney(ws.cashflow_summary.monthly_total_surplus)} (Savings rate: ${fmtPct(ws.cashflow_summary.savings_rate_pct)})`,
    );
  }
  if (state.companyResearch) {
    parts.push(
      `Researched Asset: ${state.companyResearch.symbol} @ ${fmtMoney(state.companyResearch.price, 2)} (Ann Vol: ${fmtPct(state.companyResearch.metrics?.annualized_volatility)})`,
    );
  }
  if (state.planEvaluation) {
    const req = state.planEvaluation.required_monthly_contribution;
    parts.push(
      `Plan "${state.planEvaluation.plan?.name}": Status ${state.planEvaluation.status}, Required/mo: ${fmtMoney(req?.for_nominal_target)}`,
    );
  }
  return parts.join('\n');
}

function renderOverview(): string {
  const ws = state.workspace || {};
  const portfolio = ws.portfolio || {};
  const cf = ws.cashflow_summary || {};
  const planEval = state.planEvaluation || ws.active_plan_evaluation;
  const watchlist: any[] = ws.watchlist || [];
  const plans: any[] = ws.plans || [];

  const planProb = planEval?.current_projection?.summary?.prob_meet_target_nominal;
  const pnlPct = portfolio.total_unrealized_pnl_pct;

  return `
    <div class="grid-4">
      <div class="card">
        <div class="kpi-label">Portfolio Value</div>
        <div class="kpi-val">${fmtMoney(portfolio.total_market_value ?? 0, 2)}</div>
        <div class="kpi-sub ${Number(portfolio.total_unrealized_pnl) >= 0 ? 'good-txt' : 'bad-txt'}">
          P&L ${fmtMoney(portfolio.total_unrealized_pnl ?? 0, 2)} ${pnlPct != null ? `(${fmtSignedPct(pnlPct)})` : ''}
        </div>
      </div>
      <div class="card">
        <div class="kpi-label">Monthly Surplus</div>
        <div class="kpi-val">${fmtMoney(cf.monthly_total_surplus ?? 0)}</div>
        <div class="kpi-sub">Savings rate: ${fmtPct(cf.savings_rate_pct)} · DTI: ${fmtPct(cf.debt_to_income_pct)}</div>
      </div>
      <div class="card">
        <div class="kpi-label">Active Financial Plan</div>
        <div class="kpi-val">${planProb != null ? fmtPct(planProb, 0) : `${plans.length} saved`}</div>
        <div class="kpi-sub">${planEval ? `${esc(planEval.plan?.name)} target odds` : 'Create a goal in Plan tab'}</div>
      </div>
      <div class="card">
        <div class="kpi-label">Watchlist & Notes</div>
        <div class="kpi-val">${watchlist.length} symbols</div>
        <div class="kpi-sub">${(ws.research_notes || []).length} saved research notes</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-title">
          <span>Watchlist</span>
          <button class="btn sm" data-action="load-macro">Load Macro Pulse</button>
        </div>
        <form id="watchlist-form" class="form-row">
          <div class="field" style="flex:1">
            <label>Ticker</label>
            <input name="symbol" placeholder="NVDA" required />
          </div>
          <div class="field">
            <label>Target Buy</label>
            <input name="target_buy" type="number" step="0.01" placeholder="Optional" />
          </div>
          <div class="field" style="flex:1.4">
            <label>Notes</label>
            <input name="notes" placeholder="Watch catalyst" />
          </div>
          <button class="btn primary" type="submit">Add</button>
        </form>
        ${
          watchlist.length
            ? `<table>
                <thead><tr><th>Symbol</th><th class="num">Price</th><th class="num">Day</th><th class="num">Buy Target</th><th></th></tr></thead>
                <tbody>
                  ${watchlist
                    .map(
                      (w) => `<tr>
                        <td><button class="link-btn" data-research-sym="${esc(w.symbol)}"><strong>${esc(w.symbol)}</strong></button><div class="muted" style="font-size:11px">${esc(w.notes || w.name)}</div></td>
                        <td class="num">${w.price != null ? fmtMoney(w.price, 2) : '—'}</td>
                        <td class="num ${Number(w.day_change_pct) >= 0 ? 'good-txt' : 'bad-txt'}">${fmtSignedPct(w.day_change_pct)}</td>
                        <td class="num">${w.target_buy != null ? fmtMoney(w.target_buy, 2) : '—'}</td>
                        <td class="num"><button class="btn sm danger" data-del-watch="${esc(w.symbol)}">×</button></td>
                      </tr>`,
                    )
                    .join('')}
                </tbody>
              </table>`
            : '<div class="empty-state">No watchlist symbols yet. Add one above or click Research.</div>'
        }
      </div>

      <div class="card">
        <div class="card-title"><span>Quick Workflows</span></div>
        <div style="display:flex;flex-direction:column;gap:8px">
          <div class="status-banner">
            <div><strong>Company & SEC Research</strong><div class="muted">Live chart, Sharpe/drawdown/RSI, GAAP revenue & 10-K/10-Q filings</div></div>
            <button class="btn" data-nav="research">Open</button>
          </div>
          <div class="status-banner">
            <div><strong>Forecasting & Valuation</strong><div class="muted">Asset return cones, Monte Carlo wealth & SEC-hydrated DCF</div></div>
            <button class="btn" data-nav="predict">Open</button>
          </div>
          <div class="status-banner">
            <div><strong>Portfolio Support</strong><div class="muted">Risk metrics, VaR, correlation, rebalancing trades & stress tests</div></div>
            <button class="btn" data-action="run-portfolio-support">Analyze</button>
          </div>
          <div class="status-banner">
            <div><strong>Financial Planning</strong><div class="muted">Cashflow budget, required savings solver & stress scenarios</div></div>
            <button class="btn" data-nav="plan">Open</button>
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderResearch(): string {
  const cr = state.companyResearch;
  const macro = state.macroSnapshot;
  const m = cr?.metrics || {};
  const sec = cr?.sec || {};
  const secSum = sec.latest_summary || {};
  const annuals: any[] = sec.annual_financials || [];
  const filings: any[] = sec.recent_filings || [];

  return `
    <div class="card">
      <div class="card-title">
        <span>Company & Market Lookup</span>
        <button class="btn sm" data-action="load-macro">Refresh Macro Snapshot</button>
      </div>
      <form id="research-form" class="form-row">
        <div class="field">
          <label>Ticker Symbol</label>
          <input name="symbol" value="${esc(state.researchQuery)}" placeholder="AAPL, MSFT, SPY" required />
        </div>
        <div class="field">
          <label>Range</label>
          <select name="range">
            <option value="3mo">3 Months</option>
            <option value="6mo">6 Months</option>
            <option value="1y" selected>1 Year</option>
            <option value="2y">2 Years</option>
            <option value="5y">5 Years</option>
          </select>
        </div>
        <button class="btn primary" type="submit">Research</button>
        ${cr ? `<button class="btn" type="button" data-predict-sym="${esc(cr.symbol)}">Predict Cone</button>` : ''}
        ${cr ? `<button class="btn" type="button" data-dcf-sym="${esc(cr.symbol)}">Run DCF</button>` : ''}
      </form>

      ${
        cr
          ? `
        <div class="grid-4" style="margin-bottom:10px">
          <div class="card">
            <div class="kpi-label">${esc(cr.symbol)} · ${esc(cr.exchange || cr.instrument_type)}</div>
            <div class="kpi-val">${fmtMoney(cr.price, 2)}</div>
            <div class="kpi-sub ${Number(cr.day_change_pct) >= 0 ? 'good-txt' : 'bad-txt'}">Day ${fmtSignedPct(cr.day_change_pct)} · 52w ${fmtMoney(cr.fifty_two_week_low, 2)}–${fmtMoney(cr.fifty_two_week_high, 2)}</div>
          </div>
          <div class="card">
            <div class="kpi-label">Return & Volatility</div>
            <div class="kpi-val">${fmtSignedPct(m.annualized_return, 1)}</div>
            <div class="kpi-sub">Vol ${fmtPct(m.annualized_volatility)} · Sharpe ${m.sharpe_ratio ?? '—'}</div>
          </div>
          <div class="card">
            <div class="kpi-label">Risk & Momentum</div>
            <div class="kpi-val">${fmtPct(m.max_drawdown)}</div>
            <div class="kpi-sub">Max Drawdown · RSI(14): ${m.rsi_14 ?? '—'}</div>
          </div>
          <div class="card">
            <div class="kpi-label">SEC Balance Sheet</div>
            <div class="kpi-val">${secSum.net_cash != null ? fmtMoney(secSum.net_cash) : 'N/A'}</div>
            <div class="kpi-sub">Net Cash · ROE ${secSum.roe != null ? fmtPct(secSum.roe) : '—'}</div>
          </div>
        </div>
        <div class="chart-wrap">
          ${renderLineChartSvg((cr.bars || []).map((b: any) => ({ label: b.date, value: Number(b.close) })))}
        </div>
      `
          : '<div class="empty-state">Enter a ticker (e.g. AAPL, NVDA, SPY) and click Research.</div>'
      }
    </div>

    ${
      sec.available
        ? `
      <div class="grid-2">
        <div class="card">
          <div class="card-title"><span>SEC EDGAR Annual GAAP (${esc(sec.entity_name)})</span><span class="pill info">CIK ${esc(sec.cik)}</span></div>
          <table>
            <thead><tr><th>FY</th><th class="num">Revenue</th><th class="num">Net Inc</th><th class="num">FCF</th><th class="num">FCF Margin</th></tr></thead>
            <tbody>
              ${annuals
                .map(
                  (r) => `<tr>
                    <td>${esc(r.year)}</td>
                    <td class="num">${fmtMoney(r.revenue)}</td>
                    <td class="num">${fmtMoney(r.net_income)}</td>
                    <td class="num">${fmtMoney(r.free_cash_flow)}</td>
                    <td class="num">${fmtPct(r.fcf_margin)}</td>
                  </tr>`,
                )
                .join('')}
            </tbody>
          </table>
        </div>
        <div class="card">
          <div class="card-title"><span>Recent SEC Filings</span></div>
          <table>
            <thead><tr><th>Form</th><th>Filed</th><th>Description</th></tr></thead>
            <tbody>
              ${filings
                .slice(0, 7)
                .map(
                  (f) => `<tr>
                    <td><span class="pill info">${esc(f.form)}</span></td>
                    <td>${esc(f.filing_date)}</td>
                    <td>${f.url ? `<button class="link-btn" data-open-url="${esc(f.url)}">${esc(f.description || f.form)}</button>` : esc(f.description || f.form)}</td>
                  </tr>`,
                )
                .join('')}
            </tbody>
          </table>
        </div>
      </div>`
        : ''
    }

    ${
      macro
        ? `
      <div class="card">
        <div class="card-title"><span>Macro Pulse (${esc(macro.country)})</span><span>10Y-3M Spread: ${macro.yield_curve?.spread_10y_3m_bps ?? '—'} bps</span></div>
        <div class="grid-4">
          ${(macro.market_proxies || [])
            .slice(0, 8)
            .map(
              (p: any) => `<div class="card">
                <div class="kpi-label">${esc(p.symbol)}</div>
                <div class="kpi-val">${p.price != null ? Number(p.price).toFixed(2) : '—'}</div>
                <div class="kpi-sub ${Number(p.day_change_pct) >= 0 ? 'good-txt' : 'bad-txt'}">1D ${fmtSignedPct(p.day_change_pct)} · 3M ${fmtSignedPct(p.three_month_change_pct)}</div>
              </div>`,
            )
            .join('')}
        </div>
      </div>`
        : ''
    }
  `;
}

function renderPredict(): string {
  const mode = state.predictMode;
  const ap = state.assetPrediction;
  const mc = state.monteCarlo;
  const dcf = state.dcfValuation;
  const cp = state.correlatedPortfolio;

  return `
    <div class="card">
      <div class="card-title">
        <span>Quantitative Prediction & Valuation</span>
        <div class="tabs">
          <button class="tab-btn ${mode === 'wealth' ? 'active' : ''}" data-pmode="wealth">Monte Carlo Wealth</button>
          <button class="tab-btn ${mode === 'asset' ? 'active' : ''}" data-pmode="asset">Asset Return Cone</button>
          <button class="tab-btn ${mode === 'basket' ? 'active' : ''}" data-pmode="basket">Correlated Basket (Cholesky)</button>
          <button class="tab-btn ${mode === 'dcf' ? 'active' : ''}" data-pmode="dcf">DCF Valuation</button>
        </div>
      </div>

      ${
        mode === 'wealth'
          ? `
        <form id="mc-form" class="form-row">
          <div class="field"><label>Initial ($)</label><input name="initial_amount" type="number" value="${mc?.inputs?.initial_amount ?? 25000}" /></div>
          <div class="field"><label>Monthly ($)</label><input name="monthly_contribution" type="number" value="${mc?.inputs?.monthly_contribution ?? 1200}" /></div>
          <div class="field"><label>Years</label><input name="years" type="number" min="1" max="50" value="${mc?.inputs?.years ?? 15}" /></div>
          <div class="field"><label>Exp Return</label><input name="expected_annual_return" type="number" step="0.005" value="${mc?.inputs?.expected_annual_return ?? 0.08}" /></div>
          <div class="field"><label>Volatility</label><input name="annual_volatility" type="number" step="0.01" value="${mc?.inputs?.annual_volatility ?? 0.15}" /></div>
          <div class="field"><label>Target ($)</label><input name="target_amount" type="number" value="${mc?.inputs?.target_amount ?? 500000}" /></div>
          <button class="btn primary" type="submit">Simulate</button>
        </form>
        ${
          mc
            ? `
          <div class="grid-4" style="margin-bottom:10px">
            <div class="card"><div class="kpi-label">Median (p50) Nominal</div><div class="kpi-val">${fmtMoney(mc.summary.nominal_p50)}</div><div class="kpi-sub">Real (CPI-adj): ${fmtMoney(mc.summary.real_p50)}</div></div>
            <div class="card"><div class="kpi-label">Downside (p10)</div><div class="kpi-val">${fmtMoney(mc.summary.nominal_p10)}</div><div class="kpi-sub">Contributed: ${fmtMoney(mc.summary.total_contributed)}</div></div>
            <div class="card"><div class="kpi-label">Upside (p90)</div><div class="kpi-val">${fmtMoney(mc.summary.nominal_p90)}</div><div class="kpi-sub">Mean: ${fmtMoney(mc.summary.nominal_mean)}</div></div>
            <div class="card"><div class="kpi-label">Target Odds</div><div class="kpi-val">${mc.summary.prob_meet_target_nominal != null ? fmtPct(mc.summary.prob_meet_target_nominal, 0) : '—'}</div><div class="kpi-sub">Real target odds: ${mc.summary.prob_meet_target_real != null ? fmtPct(mc.summary.prob_meet_target_real, 0) : '—'}</div></div>
          </div>
          <div class="chart-wrap">
            ${renderFanChartSvg(
              (mc.trajectory || []).map((t: any) => ({
                xLabel: `Yr ${t.year}`,
                p10: t.nominal_p10,
                p25: t.nominal_p25,
                p50: t.nominal_p50,
                p75: t.nominal_p75,
                p90: t.nominal_p90,
                baseline: t.contributed,
              })),
            )}
          </div>`
            : '<div class="empty-state">Adjust parameters and click Simulate to run 3,000 Monte Carlo paths.</div>'
        }`
          : ''
      }

      ${
        mode === 'asset'
          ? `
        <form id="asset-predict-form" class="form-row">
          <div class="field"><label>Symbol</label><input name="symbol" value="${esc(state.predictSymbol)}" required /></div>
          <div class="field"><label>Horizon (Trading Days)</label><input name="horizon_days" type="number" min="10" max="1000" value="${ap?.horizon_trading_days ?? 252}" /></div>
          <div class="field"><label>Method</label>
            <select name="method">
              <option value="bootstrap" ${ap?.method !== 'gbm' ? 'selected' : ''}>Historical Bootstrap</option>
              <option value="gbm" ${ap?.method === 'gbm' ? 'selected' : ''}>GBM Log-Normal</option>
            </select>
          </div>
          <button class="btn primary" type="submit">Run Forecast Cone</button>
        </form>
        ${
          ap
            ? `
          <div class="grid-4" style="margin-bottom:10px">
            <div class="card"><div class="kpi-label">${esc(ap.symbol)} Spot</div><div class="kpi-val">${fmtMoney(ap.spot_price, 2)}</div><div class="kpi-sub">Hist Return ${fmtSignedPct(ap.calibrated_annual_return, 1)} · Vol ${fmtPct(ap.calibrated_annual_volatility)}</div></div>
            <div class="card"><div class="kpi-label">Median Target (p50)</div><div class="kpi-val">${fmtMoney(ap.terminal_distribution.p50, 2)}</div><div class="kpi-sub">Range p10–p90: ${fmtMoney(ap.terminal_distribution.p10, 2)}–${fmtMoney(ap.terminal_distribution.p90, 2)}</div></div>
            <div class="card"><div class="kpi-label">Positive Return Odds</div><div class="kpi-val">${fmtPct(ap.terminal_distribution.prob_positive_return, 0)}</div><div class="kpi-sub">+20% odds: ${fmtPct(ap.terminal_distribution.prob_up_20pct, 0)}</div></div>
            <div class="card"><div class="kpi-label">Tail Risk (-20% Odds)</div><div class="kpi-val">${fmtPct(ap.terminal_distribution.prob_down_20pct, 0)}</div><div class="kpi-sub">5% ES: ${fmtMoney(ap.terminal_distribution.expected_shortfall_p5, 2)}</div></div>
          </div>
          <div class="chart-wrap">
            ${renderFanChartSvg(
              (ap.cone || []).map((c: any) => ({
                xLabel: `D${c.day}`,
                p10: c.p10,
                p25: c.p25,
                p50: c.p50,
                p75: c.p75,
                p90: c.p90,
                baseline: ap.spot_price,
              })),
            )}
          </div>
          <div class="muted" style="font-size:11px;margin-top:6px">${esc(ap.disclaimer)}</div>`
            : '<div class="empty-state">Choose a ticker and click Run Forecast Cone.</div>'
        }`
          : ''
      }

      ${
        mode === 'basket'
          ? `
        <form id="basket-form" class="form-row">
          <div class="field" style="flex:2"><label>Tickers : Weights (leave blank to use saved holdings)</label><input name="spec" value="${esc(state.basketSpec)}" placeholder="NIFTYBEES.NS:0.60, ^NSEBANK:0.25, GOLDBEES.NS:0.15" /></div>
          <div class="field"><label>Initial Value</label><input name="initial_value" type="number" value="${cp?.initial_value ?? 1000000}" /></div>
          <div class="field"><label>Horizon (Days)</label><input name="horizon_days" type="number" min="10" max="1260" value="${cp?.horizon_trading_days ?? 252}" /></div>
          <div class="field"><label>Method</label>
            <select name="method">
              <option value="cholesky_lognormal" ${cp?.method !== 'block_bootstrap' ? 'selected' : ''}>PSD Cholesky Log-Normal</option>
              <option value="block_bootstrap" ${cp?.method === 'block_bootstrap' ? 'selected' : ''}>Joint Block Bootstrap</option>
            </select>
          </div>
          <button class="btn primary" type="submit">Simulate Basket</button>
        </form>
        ${
          cp
            ? `
          <div class="grid-4" style="margin-bottom:10px">
            <div class="card"><div class="kpi-label">Median (p50)</div><div class="kpi-val">${fmtMoney(cp.terminal_distribution.p50)}</div><div class="kpi-sub">Initial: ${fmtMoney(cp.initial_value)}</div></div>
            <div class="card"><div class="kpi-label">80% Band (p10–p90)</div><div class="kpi-val" style="font-size:14px">${fmtMoney(cp.terminal_distribution.p10)} – ${fmtMoney(cp.terminal_distribution.p90)}</div><div class="kpi-sub">5% ES: ${fmtMoney(cp.terminal_distribution.expected_shortfall_p5)}</div></div>
            <div class="card"><div class="kpi-label">Positive Odds</div><div class="kpi-val">${fmtPct(cp.terminal_distribution.prob_positive_return, 0)}</div><div class="kpi-sub">-10% / -20%: ${fmtPct(cp.terminal_distribution.prob_down_10pct, 1)} / ${fmtPct(cp.terminal_distribution.prob_down_20pct, 1)}</div></div>
            <div class="card"><div class="kpi-label">Joint Observations</div><div class="kpi-val">${cp.lookback_observations}</div><div class="kpi-sub">${esc(cp.method)}</div></div>
          </div>
          <div class="chart-wrap" style="margin-bottom:10px">
            ${renderFanChartSvg(
              (cp.cone || []).map((c: any) => ({
                xLabel: `D${c.day}`,
                p10: c.p10,
                p25: c.p25,
                p50: c.p50,
                p75: c.p75,
                p90: c.p90,
                baseline: cp.initial_value,
              })),
            )}
          </div>
          <div class="card">
            <div class="card-title"><span>Empirical Correlation Matrix</span></div>
            <table>
              <thead><tr><th>Asset</th>${(cp.correlation_matrix?.symbols || []).map((s: string) => `<th class="num">${esc(s)}</th>`).join('')}</tr></thead>
              <tbody>
                ${(cp.correlation_matrix?.symbols || [])
                  .map(
                    (sym: string, i: number) => `<tr>
                      <td><strong>${esc(sym)}</strong></td>
                      ${(cp.correlation_matrix?.matrix?.[i] || []).map((val: number) => `<td class="num">${val.toFixed(2)}</td>`).join('')}
                    </tr>`,
                  )
                  .join('')}
              </tbody>
            </table>
          </div>`
            : '<div class="empty-state">Enter Ticker:Weight pairs or leave blank to simulate your saved portfolio with PSD Cholesky correlation.</div>'
        }`
          : ''
      }

      ${
        mode === 'dcf'
          ? `
        <form id="dcf-form" class="form-row">
          <div class="field"><label>Symbol</label><input name="symbol" value="${esc(state.dcfSymbol)}" required /></div>
          <div class="field"><label>FCF Growth</label><input name="growth_rate" type="number" step="0.005" value="${dcf?.inputs?.growth_rate ?? 0.08}" /></div>
          <div class="field"><label>WACC</label><input name="discount_rate" type="number" step="0.005" value="${dcf?.inputs?.discount_rate ?? 0.095}" /></div>
          <div class="field"><label>Terminal g</label><input name="terminal_growth" type="number" step="0.002" value="${dcf?.inputs?.terminal_growth ?? 0.025}" /></div>
          <button class="btn primary" type="submit">Value Equity</button>
        </form>
        ${
          dcf
            ? `
          <div class="grid-4" style="margin-bottom:10px">
            <div class="card"><div class="kpi-label">Intrinsic Fair Value</div><div class="kpi-val">${fmtMoney(dcf.valuation.intrinsic_price_per_share, 2)}</div><div class="kpi-sub">Current: ${fmtMoney(dcf.valuation.current_price, 2)}</div></div>
            <div class="card"><div class="kpi-label">Implied Margin of Safety</div><div class="kpi-val ${Number(dcf.valuation.implied_upside_pct) >= 0 ? 'good-txt' : 'bad-txt'}">${fmtSignedPct(dcf.valuation.implied_upside_pct, 1)}</div><div class="kpi-sub">Base FCF: ${fmtMoney(dcf.inputs.base_fcf)}</div></div>
            <div class="card"><div class="kpi-label">Enterprise Value</div><div class="kpi-val">${fmtMoney(dcf.valuation.enterprise_value)}</div><div class="kpi-sub">Net Cash: ${fmtMoney(dcf.inputs.net_cash)}</div></div>
            <div class="card"><div class="kpi-label">Source</div><div class="kpi-val" style="font-size:14px">${esc(dcf.data_sources?.fundamentals_source || 'SEC EDGAR')}</div><div class="kpi-sub">${dcf.inputs.projection_years}-yr projection</div></div>
          </div>
          <div class="card">
            <div class="card-title"><span>WACC × Terminal Growth Sensitivity Matrix</span></div>
            <table>
              <thead>
                <tr>
                  <th>WACC \\ g</th>
                  ${(dcf.sensitivity_matrix?.terminal_growth_headers || []).map((g: number) => `<th class="num">${fmtPct(g, 1)}</th>`).join('')}
                </tr>
              </thead>
              <tbody>
                ${(dcf.sensitivity_matrix?.rows || [])
                  .map(
                    (row: any) => `<tr>
                      <td><strong>${fmtPct(row.discount_rate, 1)}</strong></td>
                      ${(row.cells || [])
                        .map((cell: any) => {
                          const p = cell.fair_price;
                          const cur = dcf.valuation.current_price;
                          const cls = p == null ? 'muted' : p >= cur ? 'good-txt' : 'bad-txt';
                          return `<td class="num ${cls}"><strong>${p != null ? fmtMoney(p, 2) : '—'}</strong></td>`;
                        })
                        .join('')}
                    </tr>`,
                  )
                  .join('')}
              </tbody>
            </table>
          </div>`
            : '<div class="empty-state">Enter a US stock ticker to auto-pull SEC EDGAR Free Cash Flow & run a DCF sensitivity grid.</div>'
        }`
          : ''
      }
    </div>
  `;
}

function renderSupport(): string {
  const port = state.portfolioSupport || state.workspace?.portfolio || {};
  const positions: any[] = port.positions || [];
  const rebal: any[] = port.rebalance_trades || [];
  const risk = port.risk_metrics || {};
  const stress = port.stress_test?.scenarios || [];
  const alloc: any[] = port.asset_class_allocation || [];

  return `
    <div class="card">
      <div class="card-title">
        <span>Portfolio Diagnostics & Holdings</span>
        <button class="btn primary sm" data-action="run-portfolio-support">Run Full Risk & Stress Analysis</button>
      </div>
      <form id="holding-form" class="form-row">
        <div class="field"><label>Symbol</label><input name="symbol" placeholder="VOO" required /></div>
        <div class="field"><label>Shares</label><input name="shares" type="number" step="0.0001" required /></div>
        <div class="field"><label>Avg Cost</label><input name="avg_cost" type="number" step="0.01" value="0" /></div>
        <div class="field"><label>Asset Class</label>
          <select name="asset_class">
            <option value="equity">Equity</option>
            <option value="etf">ETF</option>
            <option value="fixed_income">Fixed Income</option>
            <option value="commodity">Commodity</option>
            <option value="cash">Cash</option>
            <option value="crypto">Crypto</option>
          </select>
        </div>
        <div class="field"><label>Target Wt (0-1)</label><input name="target_weight" type="number" step="0.01" min="0" max="1" placeholder="0.25" /></div>
        <button class="btn primary" type="submit">Save Holding</button>
      </form>

      ${
        positions.length
          ? `
        <div class="grid-4" style="margin-bottom:10px">
          <div class="card"><div class="kpi-label">Market Value</div><div class="kpi-val">${fmtMoney(port.total_market_value, 2)}</div><div class="kpi-sub">Day: ${fmtMoney(port.day_change_usd, 2)}</div></div>
          <div class="card"><div class="kpi-label">Sharpe / Beta</div><div class="kpi-val">${risk.sharpe_ratio ?? '—'} / ${risk.portfolio_beta ?? '—'}</div><div class="kpi-sub">Ann Vol: ${fmtPct(risk.annualized_volatility)}</div></div>
          <div class="card"><div class="kpi-label">Max Drawdown</div><div class="kpi-val">${fmtPct(risk.max_drawdown)}</div><div class="kpi-sub">Effective positions: ${risk.effective_positions ?? '—'}</div></div>
          <div class="card"><div class="kpi-label">95% 1D Value-at-Risk</div><div class="kpi-val">${risk.var_95_daily_usd != null ? fmtMoney(risk.var_95_daily_usd, 2) : '—'}</div><div class="kpi-sub">${fmtPct(risk.var_95_daily_pct)} daily</div></div>
        </div>
        <table>
          <thead><tr><th>Symbol</th><th>Class</th><th class="num">Shares</th><th class="num">Price</th><th class="num">Value</th><th class="num">Weight</th><th class="num">P&L</th><th></th></tr></thead>
          <tbody>
            ${positions
              .map(
                (p) => `<tr>
                  <td><button class="link-btn" data-research-sym="${esc(p.symbol)}"><strong>${esc(p.symbol)}</strong></button></td>
                  <td>${esc(p.asset_class)}</td>
                  <td class="num">${p.shares}</td>
                  <td class="num">${fmtMoney(p.live_price, 2)}</td>
                  <td class="num">${fmtMoney(p.market_value, 2)}</td>
                  <td class="num">${fmtPct(p.weight)}</td>
                  <td class="num ${Number(p.unrealized_pnl) >= 0 ? 'good-txt' : 'bad-txt'}">${fmtMoney(p.unrealized_pnl, 2)}</td>
                  <td class="num"><button class="btn sm danger" data-del-hold="${esc(p.symbol)}" data-acct="${esc(p.account_name)}">×</button></td>
                </tr>`,
              )
              .join('')}
          </tbody>
        </table>`
          : '<div class="empty-state">No holdings saved yet. Add a holding above to unlock risk, correlation, and rebalancing support.</div>'
      }
    </div>

    ${
      positions.length
        ? `<div class="grid-2">
            <div class="card">
              <div class="card-title"><span>Asset Allocation & Rebalancing</span></div>
              ${alloc
                .map(
                  (a) => `<div class="bar-row">
                    <div class="bar-label">${esc(a.asset_class)}</div>
                    <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, a.weight * 100)}%"></div></div>
                    <div class="bar-val">${fmtPct(a.weight)}</div>
                  </div>`,
                )
                .join('')}
              ${
                rebal.length
                  ? `<table style="margin-top:8px">
                      <thead><tr><th>Symbol</th><th>Action</th><th class="num">Delta $</th><th class="num">Shares</th></tr></thead>
                      <tbody>
                        ${rebal
                          .map(
                            (r) => `<tr>
                              <td><strong>${esc(r.symbol)}</strong></td>
                              <td><span class="pill ${r.action === 'BUY' ? 'good' : r.action === 'SELL' ? 'warn' : 'info'}">${esc(r.action)}</span></td>
                              <td class="num">${fmtMoney(r.delta_usd, 2)}</td>
                              <td class="num">${r.delta_shares}</td>
                            </tr>`,
                          )
                          .join('')}
                      </tbody>
                    </table>`
                  : '<div class="muted" style="font-size:11px;margin-top:8px">Set Target Wt (e.g. 0.40) on holdings to generate rebalance tickets.</div>'
              }
            </div>
            <div class="card">
              <div class="card-title"><span>Macro Stress Tests</span></div>
              ${
                stress.length
                  ? stress
                      .map(
                        (s: any) => `<div class="status-banner" style="margin-bottom:6px">
                          <div><strong>${esc(s.label)}</strong><div class="muted" style="font-size:11px">${esc(s.description)}</div></div>
                          <div style="text-align:right">
                            <strong class="${Number(s.impact_usd) >= 0 ? 'good-txt' : 'bad-txt'}">${fmtMoney(s.impact_usd)}</strong>
                            <div class="muted" style="font-size:11px">${fmtSignedPct(s.impact_pct, 1)}</div>
                          </div>
                        </div>`,
                      )
                      .join('')
                  : '<div class="empty-state">Click "Run Full Risk & Stress Analysis" above to compute macro shocks.</div>'
              }
            </div>
          </div>`
        : ''
    }
  `;
}

function renderPlan(): string {
  const ws = state.workspace || {};
  const cf = ws.cashflow_summary || {};
  const cfItems: any[] = cf.items || [];
  const plans: any[] = ws.plans || [];
  const evalData = state.planEvaluation || ws.active_plan_evaluation;
  const req = evalData?.required_monthly_contribution;

  return `
    <div class="grid-2">
      <div class="card">
        <div class="card-title"><span>Monthly Cashflow Ledger</span><span>Surplus: ${fmtMoney(cf.monthly_total_surplus ?? 0)}/mo</span></div>
        <form id="cashflow-form" class="form-row">
          <div class="field" style="flex:1"><label>Name</label><input name="name" placeholder="Salary / Rent" required /></div>
          <div class="field"><label>Type</label>
            <select name="kind">
              <option value="income">Income</option>
              <option value="expense">Expense</option>
              <option value="debt">Debt</option>
              <option value="contribution">Contribution</option>
            </select>
          </div>
          <div class="field"><label>Monthly $</label><input name="monthly_amount" type="number" step="10" required /></div>
          <button class="btn primary" type="submit">Add</button>
        </form>
        <div class="grid-4" style="margin-bottom:8px">
          <div class="card"><div class="kpi-label">Income</div><div class="kpi-val" style="font-size:14px">${fmtMoney(cf.monthly_income ?? 0)}</div></div>
          <div class="card"><div class="kpi-label">Expenses+Debt</div><div class="kpi-val" style="font-size:14px">${fmtMoney((cf.monthly_expenses ?? 0) + (cf.monthly_debt_payments ?? 0))}</div></div>
          <div class="card"><div class="kpi-label">Savings Rate</div><div class="kpi-val" style="font-size:14px">${fmtPct(cf.savings_rate_pct)}</div></div>
          <div class="card"><div class="kpi-label">6M Emergency</div><div class="kpi-val" style="font-size:14px">${fmtMoney(cf.emergency_fund_targets?.six_months ?? 0)}</div></div>
        </div>
        ${
          cfItems.length
            ? `<table>
                <thead><tr><th>Item</th><th>Type</th><th class="num">Monthly</th><th></th></tr></thead>
                <tbody>
                  ${cfItems
                    .map(
                      (c) => `<tr>
                        <td>${esc(c.name)}</td>
                        <td><span class="pill ${c.kind === 'income' ? 'good' : c.kind === 'debt' ? 'bad' : 'info'}">${esc(c.kind)}</span></td>
                        <td class="num">${fmtMoney(c.monthly_amount)}</td>
                        <td class="num"><button class="btn sm danger" data-del-cf="${esc(c.id)}">×</button></td>
                      </tr>`,
                    )
                    .join('')}
                </tbody>
              </table>`
            : '<div class="empty-state">Add your monthly income, expenses, and debt payments to test plan feasibility.</div>'
        }
      </div>

      <div class="card">
        <div class="card-title"><span>Create / Update Goal Plan</span><span>${plans.length} saved</span></div>
        <form id="plan-form" class="form-row">
          <div class="field" style="flex:1"><label>Plan Name</label><input name="name" value="${esc(evalData?.plan?.name || 'Financial Independence')}" required /></div>
          <div class="field"><label>Current ($)</label><input name="current_savings" type="number" value="${evalData?.plan?.current_savings ?? 50000}" /></div>
          <div class="field"><label>Monthly ($)</label><input name="monthly_contribution" type="number" value="${evalData?.plan?.monthly_contribution ?? 1500}" /></div>
          <div class="field"><label>Target ($)</label><input name="target_amount" type="number" value="${evalData?.plan?.target_amount ?? 1000000}" required /></div>
          <div class="field"><label>Years</label><input name="horizon_years" type="number" min="1" max="50" value="${evalData?.plan?.horizon_years ?? 20}" required /></div>
          <button class="btn primary" type="submit">Save & Solve</button>
        </form>
        ${
          plans.length
            ? `<div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px">
                ${plans
                  .map(
                    (p) => `<button class="btn sm ${evalData?.plan?.name === p.name ? 'primary' : ''}" data-eval-plan="${esc(p.name)}">${esc(p.name)}</button>`,
                  )
                  .join('')}
              </div>`
            : ''
        }
        ${
          evalData
            ? `
          <div class="grid-4" style="margin-bottom:8px">
            <div class="card"><div class="kpi-label">Status</div><div class="kpi-val" style="font-size:15px">${esc(evalData.status)}</div><div class="kpi-sub">Gap: ${fmtMoney(req?.monthly_gap_vs_current)}/mo</div></div>
            <div class="card"><div class="kpi-label">Req / Mo (Nominal)</div><div class="kpi-val" style="font-size:15px">${fmtMoney(req?.for_nominal_target)}</div><div class="kpi-sub">For ${fmtPct(req?.target_success_probability, 0)} odds</div></div>
            <div class="card"><div class="kpi-label">Req / Mo (Real)</div><div class="kpi-val" style="font-size:15px">${fmtMoney(req?.for_inflation_adjusted_target)}</div><div class="kpi-sub">Inflation-adjusted</div></div>
            <div class="card"><div class="kpi-label">Cashflow Check</div><div class="kpi-val" style="font-size:15px">${evalData.cashflow_feasibility ? (evalData.cashflow_feasibility.feasible_from_current_cashflow ? 'Feasible' : 'Shortfall') : 'Add Income'}</div><div class="kpi-sub">${evalData.cashflow_feasibility ? `Buffer ${fmtMoney(evalData.cashflow_feasibility.surplus_after_required)}/mo` : '—'}</div></div>
          </div>
          <table>
            <thead><tr><th>Scenario</th><th class="num">Monthly</th><th class="num">Median Nominal</th><th class="num">Odds</th></tr></thead>
            <tbody>
              ${(evalData.scenarios || [])
                .map(
                  (s: any) => `<tr>
                    <td>${esc(s.label)}</td>
                    <td class="num">${fmtMoney(s.monthly_contribution)}</td>
                    <td class="num">${fmtMoney(s.median_ending_nominal)}</td>
                    <td class="num"><strong>${fmtPct(s.success_prob_nominal, 0)}</strong></td>
                  </tr>`,
                )
                .join('')}
            </tbody>
          </table>`
            : '<div class="empty-state">Save a financial plan above to calculate odds and required savings.</div>'
        }
      </div>
    </div>
  `;
}

function render(): void {
  const root = document.getElementById('app');
  if (!root) return;

  const caps = app.getHostCapabilities() as Record<string, unknown> | undefined;
  const canMessage = Boolean(caps?.message);
  const canUpdateCtx = Boolean(caps?.updateModelContext);

  const tabBody =
    state.activeTab === 'overview'
      ? renderOverview()
      : state.activeTab === 'research'
        ? renderResearch()
        : state.activeTab === 'predict'
          ? renderPredict()
          : state.activeTab === 'support'
            ? renderSupport()
            : renderPlan();

  root.innerHTML = `
    <div class="shell">
      <div class="topbar">
        <div class="brand">
          <div class="brand-dot"></div>
          <div>
            <div class="brand-title">Fin Studio</div>
            <div class="brand-sub">Research · Prediction · Support · Planning</div>
          </div>
        </div>
        <div class="tabs">
          ${(['overview', 'research', 'predict', 'support', 'plan'] as TabId[])
            .map(
              (t) => `<button class="tab-btn ${state.activeTab === t ? 'active' : ''}" data-nav="${t}">${t[0].toUpperCase() + t.slice(1)}</button>`,
            )
            .join('')}
        </div>
        <div class="actions-bar">
          <button class="btn sm" data-action="refresh" ${state.loading ? 'disabled' : ''}>${state.loading ? 'Working…' : 'Refresh'}</button>
          ${canUpdateCtx ? `<button class="btn sm" data-action="attach-ctx">Attach Context</button>` : ''}
          ${canMessage ? `<button class="btn sm primary" data-action="ask-ai">Ask AI</button>` : ''}
        </div>
      </div>
      ${state.statusMessage ? `<div class="status-banner"><span>${esc(state.statusMessage)}</span><button class="btn sm" data-action="clear-msg">Dismiss</button></div>` : ''}
      ${tabBody}
    </div>
  `;

  bindEvents(root);
}

function bindEvents(root: HTMLElement): void {
  root.querySelectorAll<HTMLElement>('[data-nav]').forEach((el) => {
    el.onclick = () => {
      state.activeTab = el.dataset.nav as TabId;
      render();
    };
  });

  root.querySelectorAll<HTMLElement>('[data-pmode]').forEach((el) => {
    el.onclick = () => {
      state.predictMode = el.dataset.pmode as PredictMode;
      render();
    };
  });

  root.querySelectorAll<HTMLElement>('[data-research-sym]').forEach((el) => {
    el.onclick = () => {
      const sym = el.dataset.researchSym!;
      state.researchQuery = sym;
      state.activeTab = 'research';
      void invokeTool('fin_research_company', { symbol: sym, range: '1y', include_filings: true });
    };
  });

  root.querySelectorAll<HTMLElement>('[data-predict-sym]').forEach((el) => {
    el.onclick = () => {
      const sym = el.dataset.predictSym!;
      state.predictSymbol = sym;
      state.activeTab = 'predict';
      state.predictMode = 'asset';
      void invokeTool('fin_predict_asset_scenarios', { symbol: sym, horizon_days: 252, method: 'bootstrap' });
    };
  });

  root.querySelectorAll<HTMLElement>('[data-dcf-sym]').forEach((el) => {
    el.onclick = () => {
      const sym = el.dataset.dcfSym!;
      state.dcfSymbol = sym;
      state.activeTab = 'predict';
      state.predictMode = 'dcf';
      void invokeTool('fin_dcf_valuation', { symbol: sym });
    };
  });

  root.querySelectorAll<HTMLElement>('[data-open-url]').forEach((el) => {
    el.onclick = () => {
      const url = el.dataset.openUrl!;
      void app.openLink({ url }).catch(() => {
        window.open(url, '_blank', 'noopener');
      });
    };
  });

  root.querySelectorAll<HTMLElement>('[data-del-watch]').forEach((el) => {
    el.onclick = () => void invokeTool('app_delete_watchlist', { symbol: el.dataset.delWatch! });
  });

  root.querySelectorAll<HTMLElement>('[data-del-hold]').forEach((el) => {
    el.onclick = () =>
      void invokeTool('app_delete_holding', {
        symbol: el.dataset.delHold!,
        account_name: el.dataset.acct || 'Main',
      });
  });

  root.querySelectorAll<HTMLElement>('[data-del-cf]').forEach((el) => {
    el.onclick = () => void invokeTool('app_delete_cashflow', { item_id: Number(el.dataset.delCf) });
  });

  root.querySelectorAll<HTMLElement>('[data-eval-plan]').forEach((el) => {
    el.onclick = () => void invokeTool('fin_evaluate_plan', { plan_name: el.dataset.evalPlan! });
  });

  root.querySelectorAll<HTMLElement>('[data-action]').forEach((el) => {
    el.onclick = async () => {
      const act = el.dataset.action;
      if (act === 'clear-msg') {
        state.statusMessage = null;
        render();
      } else if (act === 'refresh') {
        await invokeTool('app_get_state', { active_tab: state.activeTab });
      } else if (act === 'load-macro') {
        state.activeTab = 'research';
        await invokeTool('fin_macro_snapshot', { country: 'USA' });
      } else if (act === 'run-portfolio-support') {
        state.activeTab = 'support';
        await invokeTool('fin_portfolio_support', { include_stress_test: true });
      } else if (act === 'attach-ctx') {
        await app.updateModelContext({
          content: [
            {
              type: 'text',
              text: buildContextSummaryText(),
              _meta: { 'com.google.antigravity/ui': { label: 'Fin Studio Snapshot' } } as any,
            },
          ],
        });
        state.statusMessage = 'Attached current financial snapshot to your next message.';
        render();
      } else if (act === 'ask-ai') {
        await app.sendMessage({
          role: 'user',
          content: [
            {
              type: 'text',
              text: `Review my current Fin Studio state and give concise actionable takeaways:\n\n${buildContextSummaryText()}`,
            },
          ],
        });
      }
    };
  });

  const wlForm = root.querySelector<HTMLFormElement>('#watchlist-form');
  if (wlForm) {
    wlForm.onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(wlForm);
      const tb = fd.get('target_buy') ? Number(fd.get('target_buy')) : null;
      void invokeTool('app_upsert_watchlist', {
        symbol: String(fd.get('symbol') || '').trim().toUpperCase(),
        notes: String(fd.get('notes') || '').trim(),
        target_buy: tb,
      });
    };
  }

  const resForm = root.querySelector<HTMLFormElement>('#research-form');
  if (resForm) {
    resForm.onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(resForm);
      const sym = String(fd.get('symbol') || '').trim().toUpperCase();
      state.researchQuery = sym;
      void invokeTool('fin_research_company', {
        symbol: sym,
        range: String(fd.get('range') || '1y'),
        include_filings: true,
      });
    };
  }

  const mcForm = root.querySelector<HTMLFormElement>('#mc-form');
  if (mcForm) {
    mcForm.onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(mcForm);
      void invokeTool('fin_monte_carlo_forecast', {
        initial_amount: Number(fd.get('initial_amount') || 0),
        monthly_contribution: Number(fd.get('monthly_contribution') || 0),
        years: Number(fd.get('years') || 15),
        expected_annual_return: Number(fd.get('expected_annual_return') || 0.08),
        annual_volatility: Number(fd.get('annual_volatility') || 0.15),
        target_amount: fd.get('target_amount') ? Number(fd.get('target_amount')) : null,
      });
    };
  }

  const apForm = root.querySelector<HTMLFormElement>('#asset-predict-form');
  if (apForm) {
    apForm.onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(apForm);
      const sym = String(fd.get('symbol') || '').trim().toUpperCase();
      state.predictSymbol = sym;
      void invokeTool('fin_predict_asset_scenarios', {
        symbol: sym,
        horizon_days: Number(fd.get('horizon_days') || 252),
        method: String(fd.get('method') || 'bootstrap'),
      });
    };
  }

  const basketForm = root.querySelector<HTMLFormElement>('#basket-form');
  if (basketForm) {
    basketForm.onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(basketForm);
      const rawSpec = String(fd.get('spec') || '').trim();
      state.basketSpec = rawSpec;
      const weightsMap: Record<string, number> = {};
      if (rawSpec) {
        for (const pair of rawSpec.split(',')) {
          const [symRaw, wtRaw] = pair.split(':').map((x) => x.trim());
          if (symRaw && wtRaw && Number.isFinite(Number(wtRaw)) && Number(wtRaw) > 0) {
            weightsMap[symRaw.toUpperCase()] = Number(wtRaw);
          }
        }
      }
      void invokeTool('fin_simulate_correlated_portfolio', {
        symbols_weights: Object.keys(weightsMap).length ? weightsMap : null,
        initial_value: Number(fd.get('initial_value') || 1000000),
        horizon_days: Number(fd.get('horizon_days') || 252),
        method: String(fd.get('method') || 'cholesky_lognormal'),
      });
    };
  }

  const dcfForm = root.querySelector<HTMLFormElement>('#dcf-form');
  if (dcfForm) {
    dcfForm.onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(dcfForm);
      const sym = String(fd.get('symbol') || '').trim().toUpperCase();
      state.dcfSymbol = sym;
      void invokeTool('fin_dcf_valuation', {
        symbol: sym,
        growth_rate: Number(fd.get('growth_rate') || 0.08),
        discount_rate: Number(fd.get('discount_rate') || 0.095),
        terminal_growth: Number(fd.get('terminal_growth') || 0.025),
      });
    };
  }

  const holdForm = root.querySelector<HTMLFormElement>('#holding-form');
  if (holdForm) {
    holdForm.onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(holdForm);
      const twRaw = String(fd.get('target_weight') || '').trim();
      void invokeTool('app_upsert_holding', {
        symbol: String(fd.get('symbol') || '').trim().toUpperCase(),
        shares: Number(fd.get('shares') || 0),
        avg_cost: Number(fd.get('avg_cost') || 0),
        asset_class: String(fd.get('asset_class') || 'equity'),
        target_weight: twRaw ? Number(twRaw) : null,
      });
    };
  }

  const cfForm = root.querySelector<HTMLFormElement>('#cashflow-form');
  if (cfForm) {
    cfForm.onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(cfForm);
      void invokeTool('app_upsert_cashflow', {
        name: String(fd.get('name') || '').trim(),
        kind: String(fd.get('kind') || 'expense'),
        monthly_amount: Number(fd.get('monthly_amount') || 0),
      });
    };
  }

  const planForm = root.querySelector<HTMLFormElement>('#plan-form');
  if (planForm) {
    planForm.onsubmit = (e) => {
      e.preventDefault();
      const fd = new FormData(planForm);
      void invokeTool('app_upsert_plan', {
        name: String(fd.get('name') || 'Financial Plan').trim(),
        current_savings: Number(fd.get('current_savings') || 0),
        monthly_contribution: Number(fd.get('monthly_contribution') || 0),
        target_amount: Number(fd.get('target_amount') || 1000000),
        horizon_years: Number(fd.get('horizon_years') || 20),
      });
    };
  }
}

async function bootstrap(): Promise<void> {
  // Register handlers BEFORE connect() so no initial notification is missed
  app.ontoolinput = ({ arguments: args }) => {
    state.loading = true;
    if (args && typeof args === 'object' && 'symbol' in args && typeof args.symbol === 'string') {
      state.researchQuery = args.symbol.toUpperCase();
    }
    render();
  };

  app.ontoolresult = (result) => {
    state.loading = false;
    if (result?.structuredContent) {
      applyPayload(result.structuredContent);
    }
    render();
  };

  app.ontoolcancelled = () => {
    state.loading = false;
    state.statusMessage = 'Request cancelled.';
    render();
  };

  app.onhostcontextchanged = (ctx) => {
    if (ctx.theme) applyDocumentTheme(ctx.theme);
    if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  };

  render();
  await app.connect();
  const ctx = app.getHostContext();
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  render();
}

void bootstrap();

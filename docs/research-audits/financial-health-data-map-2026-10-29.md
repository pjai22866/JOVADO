# Financial Health: input inventory and sources

Audit date: 29 October 2026. Reference: the supplied StockeZee five-dimension screenshot. JOVADO implements its own visible research checklist, not the reference site's unpublished score algorithm.

## Current saved data

174 companies have statement values in the local database at this audit. Provider annual revenue, parent profit, equity and annual OCF are present for all174 latest annual observations; EBIT for172 and debt for168. Quarterly income exists for171, quarterly balance for168, and quarterly cash flow for9. Availability does not imply five-year completeness, recency or audited reconciliation.

The resumable queue has2535 untouched entries,173 partial-coverage results,12 unavailable results and5 retries. An official TCS consolidated report and reviewed annual FY2026/FY2025 data are archived independently. Saved company-profile snapshots and explicit provider-adjusted daily history have been piloted for TCS, LT and HDFCBANK. Future financial downloads now retain both, without an extra profile request.

## What each reference dimension needs

| Dimension | Already available / derived | Remaining data | Free primary/reference sources |
|---|---|---|---|
| Quality | Annual PAT, revenue, operating income, EBIT, average equity/assets, OCF; ROE, ROA, ROCE, operating margin and OCF/PAT calculated with matched periods | Full historical stability, auditor qualifications, complete five-year series; bank NIM/GNPA and insurer/broker-specific metrics | Issuer annual reports, notes, earnings releases and investor presentations; exchange filings directory linked by SEBI |
| Valuation | Identity-checked Yahoo profile P/E, P/B, EV/EBITDA, price/sales, with retrieval timestamp | Same-industry, same-date, same-definition peer medians; historical valuation distribution and reliable forward estimate consensus | Locally accumulated company snapshots and issuer reports for denominator checks. Free sources do not guarantee a comprehensive consensus-estimate feed |
| Growth | Matched annual revenue/PAT YoY,3-year CAGR; matching year-ago quarterly growth where supplied | Missing quarters, eight consecutive EPS quarters for TTM EPS YoY, comparable acquisitions/restatements/segment history | Issuer quarterly results and annual-report comparatives; existing Yahoo history is only the available subset |
| Momentum | Local completed-session close context; explicit `auto_adjust=True` Yahoo closes piloted for3 symbols | Exchange reconciliation of split/bonus adjustments; expand adjusted histories to remaining queue | Existing NSE bhavcopy for raw price context; Yahoo adjusted series with provider metadata; official issuer/exchange corporate-action notices for reconciliation |
| Safety | Same-year debt/equity, EBIT/interest expense, current ratio, annual OCF; debt includes provider-defined leases | Pledged holdings, contingent liabilities, debt maturity, audit issues and banking/insurance regulatory ratios | Official shareholding disclosures, annual-report notes, issuer bank/insurance investor presentations and regulatory disclosures |
| Flags/news | Factual annual growth/cash-flow flags; existing company/industry news feed | Verified auditor/filing flags; news coverage is incomplete and cannot certify financial quality | Existing dated news links plus primary issuer/exchange filings. News is never converted into a financial score |

Reference directories and published definitions:

- [SEBI corporate-filings directory](https://www.sebi.gov.in/curation/corporate_filings.html): links to exchange financial results and shareholding filings.
- [TCS issuer financial statements](https://www.tcs.com/investor-relations/financial-statements) and [official annual report download](https://www.ar.tcs.com/files/TCS_Annual_Report_2025-26.pdf).
- [Infosys annual reports](https://www.infosys.com/investors/reports-filings/annual-report/annual-reports.html): example of a free issuer historical archive; a separate issuer-specific adapter/review is needed.
- [Nifty100 Quality30](https://www.niftyindices.com/indices/equity/strategy-indices/nifty100-quality-30): published quality inputs include ROE, leverage and EPS stability. This is a conceptual reference, not JOVADO's scoring formula.
- [Nifty200 Momentum30](https://niftyindices.com/indices/equity/strategy-indices/nifty-200-momentum-30): uses6/12-month volatility-adjusted returns. JOVADO does not replicate its universe, z-scores or index construction.
- [Department of Financial Services analytics](https://financialservices.gov.in/financial-institution-analytics): illustrates financial-sector indicators such as asset quality and capital adequacy; not a complete per-stock API.
- [yfinance project](https://github.com/ranaroussi/yfinance): provider acquisition, with source/adjustment metadata retained. Public access is not a promise of complete issuer data or a redistribution licence.

No paid subscription, StockeZee data scraping or fabricated third-party scores were added. No exchange anti-bot restrictions were bypassed. The issuer-report import path remains the way to add reviewed older periods; automated issuer-specific discovery/parsing is not yet exchange-wide.

## Implemented view

Financials now contains five equal cards. Clicking a card opens its actual figures, period, formula and underlying inputs. Factual strengths, risks and review flags are separate from dated news links. The existing full statements, source selector and source-comparison view remain accessible below. INR amounts use ₹ crore; EPS, percentages and ratios retain their own units.

Scores are explicitly **Provisional JOVADO checklist v1**. They are not a probability, credit rating, broker recommendation or StockeZee score. The displayed input coverage explains withheld scores; missing data never becomes a zero or is silently removed from the denominator.

### Exact v1 scoring rules

For every scored metric, clamp its linear result to0–100; average four equal weights only when all four are available. Scores remain withheld for annual periods older than550 days or unsupported sector models.

- Quality: ROE scales0–20%, ROCE0–20%, annual OCF/parent PAT0–1×, operating margin0–20%.
- Growth: annual revenue YoY, parent PAT YoY, revenue3Y CAGR and parent PAT3Y CAGR each scale0–15%.
- Safety: debt/equity scales inversely2×→0.5×; EBIT/interest1×→5×; current ratio0.75×→2×; positive annual OCF passes its fourth check. A high result means these four historical checks passed; it does not establish company safety.
- Momentum: six-/twelve-month adjusted returns divided by annualized daily-log-return volatility each scale0–1; adjusted close>SMA200 and SMA50>SMA200 supply the remaining checks. At least253 closes through the verified last completed NSE session are required. The series is provider-adjusted, not independently exchange-reconciled.
- Valuation: multiples are shown, but a score is withheld until comparable industry benchmarks exist. A low standalone P/E is never automatically called cheap.

ROE uses parent PAT / average opening and closing parent equity. ROCE uses annual EBIT / average(assets−current liabilities). Quarterly YoY needs an actual year-ago quarter; an adjacent quarter is never substituted. Positive starting values are required for percentage growth; negative/zero bases are shown in statements but remain unscored for those growth inputs. Annual and TTM figures are never equated.

Banks require NIM, GNPA, NII/advances growth and regulatory capital disclosures. Bank metrics are not applied to brokers or insurers; those have their own pending sector models. Generic industrial Safety/Quality scores are withheld for financial institutions. Their separately available price momentum can still be shown.

## Pilot findings

- TCS has annual quality/growth/safety inputs. The most recent supplied quarterly income lacks its matching year-ago quarter, so quarterly YoY remains unavailable. Two cash-balance observations differ between issuer and provider; both sources remain intact and trigger a reconciliation flag.
- LT has comparable annual metrics and provider-adjusted history; consolidated group debt can include financing exposure and must be read in context.
- HDFCBANK has annual profit/equity data but sparse/stale quarterly history. Its bank-specific financial scores are withheld rather than filled with industrial leverage or cash-flow tests.

## Remaining sequence

1. Continue the queue and reviewed issuer history imports; finish source discrepancies before treating a source as verified.
2. Accumulate comparable company/industry snapshots and historical valuation benchmarks.
3. Add bank/NBFC/insurance/broker input schemas and issuer disclosure adapters.
4. Validate/calibrate the provisional score thresholds, including different industries and historical out-of-sample periods.
5. Only then add a strong-financial-stock scanner with weekly/monthly technical alignment; these scores are not currently wired to Telegram or automatic trading decisions.

# TCS financial sample audit — 29 October 2026

Scope: read-only sample review of JOVADO's running Financials page and API against company disclosures. This is not a company-wide certification, an investment recommendation, or a completed automatic verification system. No product code was changed for this audit.

## Sources and identity

- JOVADO: http://localhost:3010/research/stock-profile/TCS?tab=Financials
- JOVADO API: `/api/research/stock-profile/TCS/financial-statements`; provider Yahoo Finance, INR, retrieved 2026-10-29 05:47:19 UTC. API status READY means all six statement streams returned; it does not certify their semantic completeness.
- Official FY26 consolidated statements: https://www.tcs.com/content/dam/tcs/investor-relations/financial-statements/2025-26/q4/IND%20AS/Consolidated.pdf
- Official September 2026 integrated consolidated filing: https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_INDAS_200121_08102026220810_iXBRL_WEB.html
- Company Q2FY27 release: https://www.tcs.com/who-we-are/newsroom/press-release/tcs-financial-results-q2-fy-2027
- Official identity: Tata Consultancy Services Limited, NSE TCS, BSE 532540, ISIN INE467B01029. Provider independently matches NSE equity symbol; sampled statement values match consolidated filings, while the provider does not explicitly supply the reporting basis.

## Sampled cross-checks

Amounts below are INR crore, except EPS and percentage values. JOVADO currently displays statement monetary values in original INR units; conversion divides by 10,000,000.

| Metric | Period | JOVADO provider | Official reference | Finding |
|---|---|---:|---:|---|
| Revenue from operations | FY ended 31-03-2026 | 267,021 | 267,021 | Match |
| Profit attributable to parent shareholders | FY ended 31-03-2026 | 49,210 | 49,210 | Match; full-group profit including NCI is 49,454 |
| Operating cash flow | FY ended 31-03-2026 | 52,094 | 52,094 | Match |
| Revenue from operations | Quarter ended 30-09-2026 | 73,188 | 73,188 | Match; official filing INR lakh values divided by 100 |
| Profit attributable to parent shareholders | Quarter ended 30-09-2026 | 13,884 | 13,884 | Match; full-group PAT is 13,934 |
| Diluted EPS | Quarter ended 30-09-2026 | 38.37 | 38.37 | Match; INR/share, never convert to crore |
| Total assets | As of 30-09-2026 | 190,782 | 190,782 | Match |
| Equity attributable to parent | As of 30-09-2026 | 118,986 | 118,986 | Match |
| Provider total debt | As of 30-09-2026 | 11,808 | Lease liabilities 10,059 + 1,749 = 11,808 | Definition reconciliation, not ordinary borrowing |
| Bank/financial borrowings | As of 30-09-2026 | Not separately exposed in the current card | Current and non-current borrowings both zero | Needs a dedicated borrowing/lease split before financial screening |

## Derived analysis, separate from official reported metrics

- FY26 revenue growth: (267021 / 255324 - 1) * 100 = 4.58%.
- FY26 parent-shareholder profit growth: (49210 / 48553 - 1) * 100 = 1.35%.
- FY23 to FY26 revenue CAGR: (267021 / 225458)^(1/3) - 1 = 5.80%.
- FY23 to FY26 parent-profit CAGR: (49210 / 42147)^(1/3) - 1 = 5.30%.
- FY26 ROE using average parent equity: 49210 / ((107240 + 94756) / 2) = 48.72%. This is an explicitly defined calculation, not a claim that every provider's TTM/latest-equity ROE must equal it.
- FY26 operating cash / parent profit = 1.059x. Group-level operating cash / full-group PAT = 1.053x; do not confuse the two definitions.
- Provider FY26 FCF 47,948 = OCF 52,094 less provider capex magnitude 4,146. Provider capex includes PPE, intangibles and certain right-of-use payments; FCF definitions must be labelled and are not a filed FCF line here.
- September-quarter operating-income margin: 17553 / 73188 = 23.98%, consistent with the company's rounded 24.0% headline.
- September revenue QoQ = 1.26%; parent-profit QoQ = 4.01%. Do not substitute these for YoY.

Interpretation: sampled data supports meaningful profitability and positive cash generation, while annual sales/profit growth is moderate. Financial strength and fast growth are separate characteristics. This does not establish a three/four-month trade or a valuation conclusion.

## Data gaps discovered before building ratings/filters

1. Quarterly income history returns Sep26, Jun26, Mar26, Dec25, Jun25: Sep25 is missing. September-quarter YoY cannot be calculated from this source set. Do not use Jun25 as the comparison or assume a calendar-contiguous history.
2. Provider stream status READY does not prove that all comparable periods or required rating inputs exist. Ratings need their own coverage checks.
3. Borrowings must be separated from lease liabilities. A rising Total Debt line alone would misdescribe this sample.
4. Parent-shareholder profit versus full-group PAT must be explicit, especially when reconciling cash conversion and ROE.
5. Financial statement UI needs readable crore units while keeping EPS/share counts/ratios in their proper units.
6. Each financial formula must declare period/basis, including average versus closing equity, TTM versus annual, and reported versus adjusted profit.
7. Quarterly source freshness must compare the latest company filing date/period; a recent retrieval time alone is not evidence of a current filing.

## Proposed next sequence

First harden these data semantics and publish a one-company auditable analysis panel. Then validate on several different non-financial industries and a separate bank/NBFC model. Only then build financial shortlist filters, followed by independently verified Weekly/Monthly structural support and Daily confirmed setups. Position-size/addition rules must fit one pre-defined total risk budget; financial quality does not automatically authorize an entry or addition.

# Persistent financial history

Financial source captures and period revisions are stored in PostgreSQL. Raw provider captures are archived in `data/financials/<SYMBOL>/captures/`; official PDFs supplied for import live in `reports/`. These files are intentionally excluded from Git. They contain research evidence, not code. PostgreSQL backups include the full provider captures and normalized revisions, but the PDF folder needs its own file backup.

## What is covered

- Six streams: annual / quarterly income, balance sheet and cash flow.
- Five completed annual periods and twenty completed calendar quarter-end income periods are the target. Quarterly balance and cash statements retain their actual reporting cadence.
- The coverage check requires revenue/profit, assets/equity and operating cash flow where relevant; it distinguishes real zero from missing values.
- Recent quarter ends can be missing before the filing is due. The coverage panel is a target comparison, not a late-filing accusation.
- Yahoo Finance normally supplies about four annual years and five quarters. A successful fetch does **not** establish five-year completion or verify an official filing. Bank-specific financial health scoring is not implemented by these coverage checks.
- Each provider/source, reporting basis and currency is isolated. Yahoo consolidation basis is UNDECLARED. Official consolidated imports cannot silently fill unknown-basis Yahoo history.
- A revised non-null value creates a version. A partial refresh does not erase a previously stored non-null value. Captures retain the actual responses, including omissions.

## Operation

From the project directory (use the existing JOVADO Python environment):

```sh
PYTHONPATH=backend .venv/bin/python -m app.engines.data.jobs.refresh_financial_history --status
PYTHONPATH=backend .venv/bin/python -m app.engines.data.jobs.refresh_financial_history --enqueue-all --limit 100 --delay-seconds 15 --max-seconds 2400
```

The worker is single-threaded and guarded by a PostgreSQL advisory lock. A new run recovers interrupted RUNNING claims only after acquiring that lock. Completed and partial captures become due again after seven days; temporary errors back off from six to forty-eight hours. Empty statement responses are UNAVAILABLE for thirty days; identity mismatches are IDENTITY_REVIEW for seven days. These symbol-specific outcomes do not trip the provider-outage circuit. Three consecutive explicit temporary errors stop the batch. There is no infinite retry loop. Rerunning enqueue does not reset completed or delayed jobs.

The existing after-market worker now includes a bounded financial stage after market analysis and before backup. At most 100 due symbols / 40 minutes per run, with 15 seconds between symbols. Existing market notifications run first. A second scheduled market refresh resumes the same queue without overlap. Activation requires the normal JOVADO launcher to copy the updated code and register its existing schedule. macOS, Docker and network availability still apply.

The launcher supplies persistent config/archive paths to launchd and immediate catch-up runs. `JOVADO_FINANCIAL_DATA_DIR` overrides the archive directory. The default is next to the user-owned backend config, never a temporary working directory.

## Read-only display

- `GET /api/research/stock-profile/{symbol}/financial-statements`: saved provider history first, source fetch only if none exists.
- `GET /api/research/stock-profile/{symbol}/financial-sources`: saved source/basis/currency partitions.
- Add `?source_id=<catalog id>` to financial-statements to read one saved partition without a provider call. Unknown IDs and IDs from another stock return404.
- `GET /api/research/stock-profile/financial-history/status`: queue, saved evidence counts and latest attempts. Does not call the provider.
- Research → Financials → Saved financial history: stream counts, missing periods and key metric gaps.
- Data Health → Financial history: queue state and collection progress (30-second status refresh).

## Official report import

Download the genuine PDF through the issuer's permitted download route. Do not bypass blocks or substitute an unofficial PDF. Example:

```sh
PYTHONPATH=backend .venv/bin/python -m app.engines.data.jobs.import_financial_report \
  --symbol TCS --pdf /path/to/report.pdf \
  --source-url 'https://issuer.example/official-report.pdf' \
  --note 'FY2026 consolidated annual report'
```

Optional `--values-json /path/to/reviewed-values.json --basis CONSOLIDATED --accounting-standard IND_AS` imports reviewed numerical data using the six-stream periods/rows/values shape. The JSON requires `reported_on` (the statement/report authorisation date) and every row requires an explicit unit: INR, INR_CRORE, INR_LAKH, INR_PER_SHARE, COUNT, PERCENT or RATIO. Monetary crore/lakh rows are normalized to INR; EPS/counts/ratios are not scaled. Original input values and units remain in the capture. Non-finite values and future/duplicate periods are rejected. Maximum PDF size is64MiB. Dates, symbol, column lengths and numeric values are checked; the PDF SHA256 is linked to the capture. This is an explicit reviewed import, not automatic OCR. A URL is a provenance reference, not automatic proof that a human-entered figure is correct. Imported reports share a stable issuer/standard source group, with consolidation basis and currency remaining separate. Individual report URLs and checksums remain in the provenance. Reports from different dates can extend the same history; older publications downloaded later cannot override later restatements. The Financials source selector exposes these saved partitions. Its optional provider comparison uses only matching metric names, periods and currency; agreement is not proof of accounting equivalence, and no mismatch overwrites either source.

## Pilot (29 October 2026)

TCS, LT and HDFCBANK were fetched and saved: 3 captures, 74 statement versions initially. All three have PARTIAL target coverage. TCS FY2022 income and several quarterly periods are missing. HDFCBANK's supplied quarterly history is particularly sparse. The TCS official consolidated FY2026 PDF endpoint returned HTTP403 to the downloader; no official PDF or unverified extracted figures were inserted.

All 2,725 NSE EQ symbols were added to the resumable queue. Universe membership is not a guarantee of provider coverage; source identity checks still require an NSE EQUITY result. Some EQ names can legitimately be unavailable. Full completion depends on source coverage and separately imported older reports.


## Official-source pilot added 29 October 2026

The main TCS DAM PDF route returned403, but the issuer-linked annual-report download center provided a permitted public download:
https://www.ar.tcs.com/files/TCS_Annual_Report_2025-26.pdf

The complete30,438,344-byte report is archived (SHA256 e63271f157389386caac416cb70d2443b3e864ba35053706135a879d0aaba691). PDF pages166,167,172,173 (printed196,197,202,203) were rendered and visually checked. Reviewed input is in `docs/research-audits/tcs-fy26-reviewed-values.json`.

Consolidated Ind AS FY2026 and comparative FY2025 annual income, balance and cash-flow figures were imported. Monetary source figures were in crore; EPS was per share. Net Income means parent-shareholder profit; total group profit is separately labelled. No FCF, operating-income or debt value was inferred. Quarterly/older-year gaps remain PARTIAL. This is a pilot for reviewed issuer data, not a claim of complete exchange-wide official backfill.

API and build checks verify the implementation. Automated browser launch was unavailable in the current desktop permission environment, so a visual browser check of this update remains to be done after launching JOVADO normally.

## Display units

Financial tables, source comparisons and the research financial summary display INR monetary amounts in ₹ crore (Cr). Conversion is display-only; the stored INR values and calculations stay unchanged. Exact stored amounts remain available in table-cell tooltips. EPS retains rupees per share, share counts remain counts, and ratios/percentages use their own units. Explicit imported row units are returned by the statements API. Foreign or unspecified currency is never relabelled as INR. Small nonzero values retain extra precision instead of appearing as zero.

## Financial Health input layer

`GET /api/research/stock-profile/{symbol}/financial-health` reads saved statement history, company-profile captures, local completed-session prices and any saved provider-adjusted momentum history. `source_id` selects exactly the same saved statement partition as the Financials table. The endpoint does not download company data or news. Formula inputs, periods, missing reasons and versioned provisional methodology are returned with every card.

Financial collection now retains the identity-checked company-profile facts from its existing info response. For equities with statement values it also captures up to300 provider-adjusted closes from an explicit `auto_adjust=True` two-year history request, excluding uncompleted NSE sessions using the verified calendar. Adjusted history failure does not invalidate otherwise available financial statements. The data stays inside the existing immutable source captures, so no additional database migration is needed. New collection runs obtain this metadata; pre-existing captures can legitimately lack it until refreshed.

See `docs/research-audits/financial-health-data-map-2026-10-29.md` for the input inventory, free source references, precise v1 thresholds, bank/broker exceptions and remaining gaps. Final valuation, bank-specific models, historical score calibration and the financial+technical scanner are not declared complete. No financial scores were wired to Telegram alerts in this change.

## Growth / valuation v2 (supersedes those two v1 cards)

The health endpoint now attaches `comparison` from the saved-data peer service. Growth uses TTM EPS/revenue peer ranks (60/40); valuation uses locally reproducible positive TTM P/E and P/B ranks (60/40). Annual checklist growth is separate context. Other v1 checklist dimensions are unchanged. Weights and the five-other-peer floor are provisional and visible in the response. The same exact complete cohort is used for all metrics in a score; reporting basis, accounting standard, source family, currency, industry, period and completed quote session must match. Unknown basis and absent EPS review block a score even when provider ratios exist.

Review metadata is per statement period in `period_metadata`. A reviewed quarterly income entry uses `period_kind: "DISCRETE_QUARTER"`, `eps_comparable: true` and a descriptive `review_note` identifying diluted EPS and split/bonus comparability evidence. `CUMULATIVE_YTD` and `ANNUAL` amounts cannot enter TTM sums. A balance entry may specify `shares_verified_through` with a note documenting ordinary shares and subsequent corporate actions; this date must cover the price session to use P/B. Setting a boolean is not a substitute for actually reviewing the linked issuer disclosure. The existing importer retains this metadata and provenance; no migration is required.

Collection now adds `research_readiness` to each refreshed queue coverage report: recent eight-quarter targets, missing revenue/PAT/EPS, EPS review gaps and missing annual observations for a five-year CAGR (six annual observations). Targets are collection goals, not filing deadlines. The UI also calculates requirements immediately from selected saved history, including older captures. Provider retries cannot guarantee older quarters; reviewed issuer results are the backfill path.

Read-only pilot audit, with no provider requests:

```sh
PYTHONPATH=backend .venv/bin/python -m app.engines.data.jobs.audit_financial_comparisons \
  --symbols TCS,LT,HDFCBANK --output /tmp/financial-comparison-audit.json
```

The audit includes included/excluded peers and reasons. It never approves missing data or inserts synthetic statements. See `docs/research-audits/financial-comparison-implementation-2026-10-29.md` for the implementation boundary and remaining issuer-review stages. Normal runtime relaunch/update is needed before the installed app and scheduled collector use these source changes.

## Download-first collection run (29 October 2026)

The user requested collecting available data before further scoring/calibration work. The existing NSE EQ queue was resumed with a bounded 24-hour / 2,725-attempt foreground worker, 15-second inter-symbol delay and its existing single-worker lock/backoff/circuit breaker. This is a running local process, not a new recurring automation. It can be interrupted by process termination, system sleep, network failures or the provider-outage circuit. The queue persists and future collector runs resume due symbols; successful partial histories do not become complete just because the queue drains.

Raw issuer-document collection is a separate registry-backed pilot (`download_official_financials`). It uses normal public L&T financial-year form submissions, HDFC Bank's public PDF-list endpoint used by its website, and observed issuer links. Registered hosts are explicit; third-party redirects are refused. Each original file retains its source URL, discovery page, SHA256, byte count and download/review status. Downloaded PDFs are indexed in the existing report archive; **no numerical values are imported by this job**. Reports, presentations and other investor documents can contain overlapping figures and are not counted as unique quarters.

```sh
PYTHONPATH=backend .venv/bin/python -m app.engines.data.jobs.download_official_financials \
  --discover --download --symbols TCS,LT,HDFCBANK,INFY --min-fy 2021 \
  --limit 250 --delay-seconds 1 --max-seconds 3600
```

Rerunning resumes QUEUED documents and verifies existing downloaded checksums. Blocked, unavailable and review-required failures are not automatically retried. HTTP429 stops the document batch. The issuer pilot has its own file lock; it can run beside the advisory-locked provider collector. Documents over64MiB are held for review. Blocked TCS/Infosys routes were recorded; there was no access-block bypass. An already known permitted TCS annual-report download remains available independently.

`data/financials/official-downloads.json` is the durable source-file ledger. Per-symbol discovery snapshots and reports live beneath the financial archive. The two run logs are in `data/financials/download-runs/`. The raw files are ignored by Git. The snapshots in `docs/research-audits/` record the audit time only; regenerate them for current progress:

```sh
PYTHONPATH=backend .venv/bin/python -m app.engines.data.jobs.financial_collection_inventory \
  --output /tmp/financial-download-inventory.csv --summary-output /tmp/financial-download-summary.json
```

This export covers every NSE EQ symbol, including those whose issuer source still needs discovery. It records provider state, source discovery/download status, available income columns, archived PDFs and calculation-input gaps where evaluated. Blank gap lists with `PENDING_REFRESH` do not mean complete coverage. The currently registered issuer adapters do **not** provide official-report coverage for all2,725 companies; that remains visible as `SOURCE_DISCOVERY_REQUIRED`.

## Structured official collection (30 October 2026)

The new collectors prefer official machine-readable filings over PDF crawls. They do not alter the old PDF ledger, review numbers, update PostgreSQL statements or make Research scores ready.

`collect_official_financial_history` reads the NSE website's public Integrated Filing CSV and legacy result indexes for equity and SME filings. The initial inventory selected 33,299 file references for 2,144 instruments. Its twenty-quarter targets are explicit; six available annual fiscal ends support later five-year CAGR review. Index snapshots preserve all discovered revisions. The download plan selects the latest publication per period, one preferred basis per issuer (consolidated when available, otherwise standalone), and deduplicates identical file URLs. Unknown instrument/identity cases remain held. These are source-file selections, not certified complete metric coverage.

```sh
PYTHONPATH=backend .venv/bin/python -m app.engines.data.jobs.collect_official_financial_history \
  --inventory /path/to/stock-inventory.json --discover --download \
  --delay-seconds 1 --max-seconds 86400
```

Omit `--discover` to resume the existing selected manifest without refetching indexes. The inventory input is the dated stock snapshot, so a future universe refresh must regenerate it. This is not a newly installed recurring schedule.

`collect_bse_financial_fallback` checks the 492 unheld instruments with no selected NSE XML. It uses BSE's public exact ticker search, verifies one unambiguous scrip code and ISIN, and saves issuer-linked inline-XBRL HTML/XML from its current result index window. It selects the preferred reporting basis and deduplicates repeated links. Its index window is limited; older BSE periods and source absence still require discovery. No fuzzy company-name or inferred ticker mapping is accepted. Some instruments in the local EQ master are BSE-only: Abbott's official filing explicitly reports the NSE symbol as NOTLISTED. Downloading this source does not correct the master automatically.

```sh
PYTHONPATH=backend .venv/bin/python -m app.engines.data.jobs.collect_bse_financial_fallback
```

Both jobs use separate file locks, low-rate bounded requests, checked official redirect hosts and finite document sizes. 401/403/429 stops that source's batch without bypass or automatic retries. Individual missing files are retained as source failures. Historical symbol changes and unfamiliar XBRL layouts retain original evidence as IDENTITY_REVIEW / DATA_REVIEW. Such cases do not masquerade as reviewed statements or an exchange-wide outage.

Original bytes are losslessly gzip-compressed under `<symbol>/structured/` and `<symbol>/bse-structured/`. The original SHA256, source URL, index metadata and publication reference are in `official-structured.sqlite3` / `official-bse.sqlite3`. Derived JSON keeps raw fact strings, namespaces, context dates, unit references and rounding attributes. No quarterly/annual totals, unit scaling, parent-profit substitutions or EPS corporate-action equivalence are inferred. Never set review flags solely because these downloads succeeded.

Status and evidence files:

- `required-structured-manifest.json`, `structured-period-coverage.json`: the current selection and stock-wise source gaps.
- `structured-index-status.json`: official index routes, dates, checksums and failures.
- `official-structured-status.json`, `official-bse-status.json`: progress snapshots, including explicit unreviewed state.
- `download-runs/structured-2026-10-30.log`, `download-runs/bse-structured-2026-10-30.log`: current one-shot worker logs and corresponding `.pid` files.

After both workers release their locks, a one-shot finalizer checks each saved original checksum and each successful parsed-facts sidecar. With `--backup` it makes a consistent local recovery ZIP of original evidence, metadata and SQLite snapshots, then checks the ZIP CRC and whole-file SHA256. It excludes prior backups and transient logs. PostgreSQL backups remain separate. A local recovery ZIP is on the same disk; it is not an off-device backup or a full application restore test.

```sh
PYTHONPATH=backend .venv/bin/python -m app.engines.data.jobs.finalize_financial_collection --wait --backup
```

The final report is `official-collection-final-audit.json`. Queued/failed sources, raw schema/identity reviews and unverified stock-period coverage remain explicit even if the saved-file checks pass. A sleeping/offline Mac, access rejection or the bounded run limit can leave the queues incomplete. Resume only the selected collector after examining its status. Additional issuer PDFs should be fetched only for specific gaps that these structured sources cannot supply.

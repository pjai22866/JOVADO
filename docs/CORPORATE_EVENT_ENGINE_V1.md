# JOVADO Corporate Action & Event Risk Engine v1

Status: implemented as a clean-room safety foundation on 2026-09-10.

Version: jovado-corporate-events-1.0.0.

## Purpose and boundary

The engine protects technical analysis from corporate-action discontinuities and adds official
event awareness before a later setup or alert is evaluated. It does not predict whether results or
an announcement will be positive or negative, interpret market sentiment, authorize a trade or
place an order.

No news website, social network, blog, video channel, Telegram feed or generic aggregator is an
accepted source.

## Official-source policy

V1 accepts only:

- NSE exchange filings and archives on approved NSE domains;
- BSE exchange filings on approved BSE domains;
- SEBI disclosures, circulars and orders on approved SEBI domains.

Each input requires source type, official filing ID, HTTPS source URL, title, announcement time and
capture time. The source URL host must match its declared source. A record labelled NSE cannot use a
BSE, media or arbitrary URL.

NSE's corporate-action page publishes structured fields such as purpose, ex-date and record date:
<https://www.nseindia.com/companies-listing/corporate-filings-actions>

NSE's corporate-filings page publishes company announcements, board meetings and financial results:
<https://www.nseindia.com/companies-listing/corporate-filings-application?id=allAnnouncements>

SEBI Regulation 30 and 30A require listed entities to disclose material events/information to stock
exchanges:
<https://www.sebi.gov.in/legal/circulars/jul-2023/disclosure-of-material-events-information-by-listed-entities-under-regulations-30-and-30a-of-securities-and-exchange-board-of-india-listing-obligations-and-disclosure-requirements-regulations-201-_73910.html>

The NSE filing page states that company-uploaded information is disseminated by the exchange without
the exchange independently verifying its adequacy, accuracy or veracity. JOVADO therefore labels it
an official exchange filing, not an independently proven fact. Corrections and cancellations remain
separate event states.

## Supported event types

- financial results and board meetings;
- dividends;
- stock splits, bonus issues and share consolidation;
- rights issues, buybacks and fundraising;
- merger/demerger;
- symbol or identity changes;
- suspension, relisting and delisting;
- regulatory action;
- default or insolvency;
- management change;
- other officially filed material disclosures.

V1 intentionally excludes free-text news sentiment and rumours.

## Event timing

The engine uses the supplied verified ExchangeCalendar rather than assuming Monday through Friday.
For each event it selects the relevant meeting, ex, effective or record date and calculates signed
trading sessions from the snapshot:

- TODAY;
- UPCOMING_1_TO_2_SESSIONS;
- UPCOMING_3_TO_5_SESSIONS;
- FUTURE;
- RECENT_1_TO_3_SESSIONS;
- HISTORICAL;
- DATE_UNKNOWN;
- CANCELLED.

The aggregate state is EVENT_TODAY, EVENT_UPCOMING, POST_EVENT_REVIEW,
EVENT_SCHEDULED_LATER, NO_KNOWN_EVENT or DATA_UNAVAILABLE.

If the relevant date falls outside verified calendar coverage, the engine leaves the session count
unknown and raises a quality flag. It does not substitute a weekday estimate.

## Price-history protection

Stock splits, bonus issues, consolidations and merger/demerger events can make pre-event and
post-event prices non-comparable.

For an event inside the supplied candle history:

- one consistently declared split-adjusted or total-return source becomes
  PROVIDER_ADJUSTED_DECLARED;
- raw, unknown or mixed adjustment sources become REBASE_REQUIRED;
- merger/demerger becomes MANUAL_RECONCILIATION_REQUIRED.

A rebase requirement explicitly affects:

- price history;
- support/resistance level comparability;
- ATR/volatility recalculation;
- seasonality recalculation.

A future split is FUTURE_PRICE_REBASE_SCHEDULED and does not rewrite current history.

Dividends remain cash-distribution context rather than being treated as a stock split. The engine
does not mechanically rebase raw price levels for a dividend.

## Event-risk context

Financial results and board meetings add GAP_RISK_CONTEXT_REQUIRED. Rights issues, buybacks and
fundraising add capital-structure and gap context. Symbol changes require identity reconciliation.
Suspension/relisting/delisting events require trading-availability context. Other official material
disclosures require explicit review.

These are deterministic data-impact labels, not severity, sentiment or direction scores.

An upcoming event does not automatically reject a technically valid setup. The future Decision
Orchestrator may apply the user's event policy, such as avoiding fresh entries before results, but
that policy does not belong inside this evidence engine.

## Data integrity

The engine:

- requires the event instrument ID to match the canonical snapshot;
- requires exchange calendar exchange and timezone to match the snapshot;
- excludes filings announced after the snapshot as-of time;
- preserves stale/unavailable reasons;
- keeps cancelled events visible but inactive;
- validates split/bonus/rights ratios when supplied;
- validates dividend amount/currency pairing;
- validates old/new symbol identity changes;
- detects mixed or unknown candle adjustment modes.

Missing information is never converted to zero or treated as no event.

## API

POST /api/v1/research-v2/corporate-events

Input: canonical market snapshot, verified exchange calendar and explicit CorporateEventSeries.

Output: deterministic CorporateEventReport containing official source policy, adjustment audit,
event timing, price comparability, affected analysis modules, nearest scheduled event, quality
flags and trade_authorization=false.

The calculation module performs no provider/database/network I/O. Separate adapters will retrieve
and normalize official NSE/BSE/SEBI data.

## Verified cases

Automated tests cover unauthorized-domain rejection, source/domain mismatch, empty-versus-missing
event ledgers, holiday-aware session distance, today/upcoming/recent/later/cancelled timing,
results gap context, unadjusted and adjusted splits, future splits, merger reconciliation,
dividends, symbol changes, post-snapshot filing exclusion, unavailable data, identity checks,
deterministic API output and the clean-room boundary.

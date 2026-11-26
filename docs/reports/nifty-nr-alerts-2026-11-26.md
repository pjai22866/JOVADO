# Nifty NR5 / NR7 alerts

Independent scheduled worker for Nifty spot completed 5-minute and 15-minute candles. Strict high-minus-low range must be smaller than each preceding four or six candles respectively. Equal ranges do not qualify. NR7 and NR5 appear in one combined label.

Events: setup formed; candle close outside the armed setup range; later close back inside. Wicks do not trigger a break. A new setup supersedes an older unbroken setup. Broken ranges remain tracked until a return inside. Same-session history only; missing candles remain gaps.

The worker checks one to three minutes after each five-minute boundary during verified regular NSE index sessions. It evaluates 15-minute events only at 15-minute boundaries. Initialization does not replay historical setups. Installation activates from a future boundary. Only current-slot events are emitted after interruptions; observation gaps are explicit.

Available completed 15-minute futures price/OI is supplementary, timestamped reference, never an NR eligibility gate. Aligned or mixed refers to directional agreement, not an option entry recommendation.

Pattern state and frozen event batch commit together. Existing Telegram delivery records prevent duplicate delivery. SENDING/UNKNOWN deliveries require review; failed deliveries may retry. Pending batches older than fifteen minutes expire rather than replay stale alerts. Images group events and paginate when needed. Existing hourly and quarter-hour reports remain unchanged.

Verification: six targeted tests; actual 26-Nov-2026 feed independently cross-checked using rational arithmetic across 75 completed 5m and 25 completed 15m slots, finding 16 and 8 qualifying setups. Preview is archived and was not sent to Telegram. Installation and health verification are separate from proof of a future qualifying live delivery.

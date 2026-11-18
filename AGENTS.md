# JOVADO data and calculation accuracy

- Correctness takes priority over shipping a result. When the required market data is missing, stale, invalid, or insufficient, show that status explicitly. Never substitute fabricated data or mark an unevaluated stock as a non-match.
- Before calling a calculation verified, compare representative results against an authoritative source or an independent calculation using matching instruments, sessions, timeframes, settings, and inputs.
- Distinguish formula verification from a match against another application's displayed values or screener results. State the scope of the check, any discrepancies, and what remains unverified.

## Website change approval

- Ask Jaimin for explicit approval before implementing any JOVADO website change, including additions, edits, removals, rollbacks, deployments, and changes to website behavior.
- If the request is ambiguous, ask for clarification and wait for the answer before starting implementation.
- Requests to compare, verify, review, or report are read-only. Share findings in the chat or a requested report. Propose website changes separately and wait for approval before making them.

## JOVADO report image design

- Jaimin's default for new JOVADO report images is the approved Morning Market Brief visual style. Match its 1500 × 1620 px canvas, dark teal palette, typography, compact card grid, and spacing. Reuse the visual constants in `backend/app/services/morning_brief_image.py`.
- Keep the most important reading and next focus visible at the top. Preserve each report's approved details and use additional same-size pages when needed.
- Preserve every existing report field and data item in redesigns and mockups. Remove an item only when Jaimin explicitly asks to remove it. Use additional pages when a single page cannot fit the existing content legibly.

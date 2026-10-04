# JOVADO date-display standard

All dates visible in the JOVADO website, reports, exports and newly added UI
must use **DD-MM-YYYY**.

Example: `02-10-2026`.

This is a display rule only. Database and API dates may remain ISO
(`YYYY-MM-DD`) so they can be sorted and exchanged safely. Frontend code should
use `formatDisplayDate` from `frontend/src/lib/date-format.ts` for a full date.

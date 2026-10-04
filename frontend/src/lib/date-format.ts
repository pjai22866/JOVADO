/**
 * JOVADO display-date standard.
 *
 * Dates shown to the user must always be DD-MM-YYYY. API and database values
 * may remain ISO (YYYY-MM-DD), because that is safer for storage and sorting.
 */
export function formatDisplayDate(value: string | Date): string {
  const date = typeof value === "string"
    ? new Date(value.length === 10 ? `${value}T00:00:00` : value)
    : value;

  if (Number.isNaN(date.getTime())) return typeof value === "string" ? value : "—";

  const day = String(date.getDate()).padStart(2, "0");
  const month = String(date.getMonth() + 1).padStart(2, "0");
  return `${day}-${month}-${date.getFullYear()}`;
}

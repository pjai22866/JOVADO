import type { CurrentFuture } from "./home-live";

export const POSITION_GROUPS = ["LONG_BUILDUP", "SHORT_BUILDUP", "SHORT_COVERING", "LONG_UNWINDING", "MIXED", "NO_MATERIAL_CHANGE", "UNAVAILABLE"];
export const positionLabel = (group: string) => group === "ALL" ? "All positions" : group.toLowerCase().replaceAll("_", " ").replace(/^./, letter => letter.toUpperCase());
export const researchFnoHref = (symbol: string) => `/research/stock-profile/${encodeURIComponent(symbol)}?tab=${encodeURIComponent("F&O data")}`;
export type WorkspaceFilters = { search: string; group: string; expiry: string; priority: string; rollover: boolean; sort: string };
export const defaultWorkspaceFilters: WorkspaceFilters = { search: "", group: "ALL", expiry: "ALL", priority: "ALL", rollover: false, sort: "symbol" };

/** View-only filtering: positioning and priority remain the shared source's values. */
export function filterFutures(rows: CurrentFuture[], filters: WorkspaceFilters): CurrentFuture[] {
  const query = filters.search.trim().toUpperCase();
  const value = (row: CurrentFuture) => filters.sort === "price" ? row.price_change_pct : row.oi_change_pct;
  return rows.filter(row => row.symbol.toUpperCase().includes(query)
    && (filters.group === "ALL" || row.group === filters.group)
    && (filters.expiry === "ALL" || row.expiry === filters.expiry)
    && (filters.priority === "ALL" || (row.priority?.level ?? "UNAVAILABLE") === filters.priority)
    && (!filters.rollover || row.rollover_window))
    .sort((a, b) => {
      if (filters.sort === "priority") return (a.priority?.sort_order ?? Infinity) - (b.priority?.sort_order ?? Infinity) || a.symbol.localeCompare(b.symbol);
      if (filters.sort !== "symbol") {
        const left = value(a), right = value(b);
        if (left == null && right != null) return 1;
        if (right == null && left != null) return -1;
        if (left != null && right != null && left !== right) return right - left;
      }
      return a.symbol.localeCompare(b.symbol) || a.expiry.localeCompare(b.expiry);
    });
}

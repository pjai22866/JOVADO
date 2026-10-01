export type Theme = "dark" | "light";

export const THEME_STORAGE_KEY = "jovado-theme";
// Fired after a same-tab theme write — the native `storage` event only
// fires in OTHER tabs, so components that want to react to this tab's own
// toggle (via useSyncExternalStore) need this instead.
export const THEME_CHANGE_EVENT = "jovado-theme-change";

// Rendered through Next's beforeInteractive Script in the root layout so it
// runs before paint — avoids a flash of the wrong theme. Keep in sync with
// getStoredTheme/setTheme below (duplicated as a raw string on purpose:
// this one runs pre-hydration, outside the React/module graph).
export const THEME_INIT_SCRIPT = `
(function() {
  try {
    var stored = localStorage.getItem(${JSON.stringify(THEME_STORAGE_KEY)});
    var theme = stored === 'light' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', theme);
  } catch (e) {}
})();
`;

export function getStoredTheme(): Theme | null {
  if (typeof window === "undefined") return null;
  const v = window.localStorage.getItem(THEME_STORAGE_KEY);
  return v === "light" || v === "dark" ? v : null;
}

export function applyTheme(theme: Theme): void {
  document.documentElement.setAttribute("data-theme", theme);
  window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  window.dispatchEvent(new Event(THEME_CHANGE_EVENT));
}

import { Lang } from "./i18n";

const API_BASE =
  typeof window !== "undefined" && window.location.protocol === "tauri:"
    ? "http://127.0.0.1:8741"
    : typeof window !== "undefined" && window.location.port === "5173"
      ? ""
      : "http://127.0.0.1:8741";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(txt || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

function qSince(since: string): string {
  return since ? `&since=${encodeURIComponent(since)}` : "";
}

export const api = {
  baseUrl: API_BASE,
  getHealth: () => req<any>("/api/health"),
  getStatus: () => req<any>("/api/status"),
  getScanner: (budget: number, minRoi: number, lang: Lang, since: string) =>
    req<any>(
      `/api/scanner?budget=${encodeURIComponent(budget)}&min_roi=${encodeURIComponent(minRoi)}&lang=${lang}${qSince(since)}`
    ),
  getSwings: (minVol: number, minRoi: number, lang: Lang, since: string) =>
    req<any>(
      `/api/swings?min_vol=${encodeURIComponent(minVol)}&min_roi=${encodeURIComponent(minRoi)}&lang=${lang}${qSince(since)}`
    ),
  getAnomalies: (budget: number, lang: Lang, since: string) =>
    req<any>(`/api/anomalies?budget=${encodeURIComponent(budget)}&lang=${lang}${qSince(since)}`),
  getWatchlist: (lang: Lang, since: string) =>
    req<any>(`/api/watchlist?lang=${lang}${qSince(since)}`),
  upsertWatchlist: (payload: {
    item_id: number;
    tag?: string;
    target_buy?: number | null;
    target_sell?: number | null;
    notes?: string;
  }) => req<any>("/api/watchlist", { method: "POST", body: JSON.stringify(payload) }),
  removeWatchlist: (itemId: number) =>
    req<any>(`/api/watchlist/${itemId}`, { method: "DELETE" }),
  getBlacklist: (lang: Lang) => req<any>(`/api/blacklist?lang=${lang}`),
  muteItem: (payload: {
    item_id: number;
    reason?: string;
    event_tag?: string;
    hours?: number | null;
  }) => req<any>("/api/blacklist", { method: "POST", body: JSON.stringify(payload) }),
  mutePreset: (preset: string, hours?: number) =>
    req<any>("/api/blacklist/preset", {
      method: "POST",
      body: JSON.stringify({ preset, hours }),
    }),
  unmuteItem: (itemId: number) =>
    req<any>(`/api/blacklist/${itemId}`, { method: "DELETE" }),
  getItemInspector: (
    itemId: number,
    lang: Lang,
    since: string,
    limit = 168,
    qty = 100,
    buyPrice?: number
  ) => {
    const bp = buyPrice && buyPrice > 0 ? `&buy_price=${Math.round(buyPrice)}` : "";
    return req<any>(
      `/api/item/${itemId}?lang=${lang}&limit=${limit}&qty=${qty}${bp}${qSince(since)}`
    );
  },
  searchItems: (q: string, lang: Lang) =>
    req<any>(`/api/search?q=${encodeURIComponent(q)}&lang=${lang}`),
  launchWatchConsole: (minute = 4, background = false) =>
    req<any>("/api/console/launch-watch", {
      method: "POST",
      body: JSON.stringify({ minute, background }),
    }),
  stopWatchConsole: () =>
    req<any>("/api/console/stop-watch", {
      method: "POST",
      body: "{}",
    }),
  clearLogs: () =>
    req<any>("/api/logs/clear", {
      method: "POST",
      body: "{}",
    }),
  shutdownApp: () =>
    req<any>("/api/app/shutdown", {
      method: "POST",
      body: "{}",
    }),
  restartApp: () =>
    req<any>("/api/app/restart", {
      method: "POST",
      body: "{}",
    }),
  checkUpdate: (force = false) =>
    req<any>(`/api/app/update/check${force ? "?force=1" : ""}`),
  applyUpdate: () =>
    req<any>("/api/app/update/apply", {
      method: "POST",
      body: "{}",
    }),
  collectNow: () => req<any>("/api/collect", { method: "POST", body: "{}" }),
  portfolio: (lang: Lang) => req<any>(`/api/portfolio?lang=${lang}`),
  setCostBasis: (item_id: number, avg_buy_unit: number, note = "") =>
    req<any>("/api/portfolio/cost-basis", {
      method: "POST",
      body: JSON.stringify({ item_id, avg_buy_unit, note }),
    }),
  updatePortfolioSettings: (payload: { wow_dir?: string; goal_copper?: number }) =>
    req<any>("/api/portfolio/settings", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  installAddon: (wow_dir?: string) =>
    req<any>("/api/portfolio/install-addon", {
      method: "POST",
      body: JSON.stringify({ wow_dir }),
    }),
  catalogStatus: () => req<any>("/api/catalog/status"),
  syncCatalog: () => req<any>("/api/catalog/sync", { method: "POST", body: "{}" }),
  getPatterns: (lang: Lang, minVol = 150, since = "") =>
    req<any>(
      `/api/patterns?lang=${lang}&min_vol=${minVol}${
        since ? `&since=${encodeURIComponent(since)}` : ""
      }`
    ),
  getActions: (lang: Lang, since = "") =>
    req<any>(`/api/actions?lang=${lang}${since ? `&since=${encodeURIComponent(since)}` : ""}`),
  setNotifications: (enabled: boolean) =>
    req<any>("/api/app/notifications", {
      method: "POST",
      body: JSON.stringify({ enabled }),
    }),
  testTelegram: () =>
    req<any>("/api/app/telegram/test", {
      method: "POST",
      body: "{}",
    }),
};

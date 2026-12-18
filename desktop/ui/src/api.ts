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

export const api = {
  baseUrl: API_BASE,
  getStatus: () => req<any>("/api/status"),
  getScanner: (budget: number, minRoi = 12) =>
    req<any>(`/api/scanner?budget=${encodeURIComponent(budget)}&min_roi=${encodeURIComponent(minRoi)}`),
  getSwings: (minVol = 300, minRoi = 20) =>
    req<any>(`/api/swings?min_vol=${encodeURIComponent(minVol)}&min_roi=${encodeURIComponent(minRoi)}`),
  getWatchlist: () => req<any>("/api/watchlist"),
  upsertWatchlist: (payload: {
    item_id: number;
    tag?: string;
    target_buy?: number | null;
    target_sell?: number | null;
    notes?: string;
  }) => req<any>("/api/watchlist", { method: "POST", body: JSON.stringify(payload) }),
  removeWatchlist: (itemId: number) =>
    req<any>(`/api/watchlist/${itemId}`, { method: "DELETE" }),
  getBlacklist: () => req<any>("/api/blacklist"),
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
  getItemInspector: (itemId: number, limit = 168, qty = 100, buyPrice?: number) => {
    const bp = buyPrice && buyPrice > 0 ? `&buy_price=${Math.round(buyPrice)}` : "";
    return req<any>(`/api/item/${itemId}?limit=${limit}&qty=${qty}${bp}`);
  },
  searchItems: (q: string) => req<any>(`/api/search?q=${encodeURIComponent(q)}`),
  launchWatchConsole: (minute = 4) =>
    req<any>("/api/console/launch-watch", {
      method: "POST",
      body: JSON.stringify({ minute }),
    }),
  collectNow: () => req<any>("/api/collect", { method: "POST", body: "{}" }),
};

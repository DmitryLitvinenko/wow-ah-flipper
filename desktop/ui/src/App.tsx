import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  Ban,
  Calendar,
  Check,
  Coins,
  Copy,
  Flame,
  Plus,
  Power,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  Star,
  Terminal,
  Trash2,
} from "lucide-react";
import { api } from "./api";
import { formatCopper, formatLocalTime, formatVol } from "./format";
import { dict, Lang } from "./i18n";
import { ItemInspector } from "./components/ItemInspector";
import { CommandPalette } from "./components/CommandPalette";
import { InfoTip } from "./components/InfoTip";

type Tab = "scanner" | "swings" | "watchlist" | "events" | "console";

function buildDateList(minDate: string, maxDate: string): string[] {
  if (!minDate || !maxDate) return [];
  const res: string[] = [];
  const cur = new Date(`${minDate}T00:00:00Z`);
  const end = new Date(`${maxDate}T00:00:00Z`);
  while (cur <= end && res.length < 365) {
    res.push(cur.toISOString().slice(0, 10));
    cur.setUTCDate(cur.getUTCDate() + 1);
  }
  return res;
}

export default function App() {
  const [lang, setLang] = useState<Lang>("ru");
  const t = dict[lang];

  const [tab, setTab] = useState<Tab>("scanner");
  const [status, setStatus] = useState<any>(null);
  const [scanner, setScanner] = useState<any>(null);
  const [swings, setSwings] = useState<any>(null);
  const [watchlist, setWatchlist] = useState<any>(null);
  const [blacklist, setBlacklist] = useState<any>(null);

  const [budget, setBudget] = useState<number>(83);
  const [minRoi, setMinRoi] = useState<number>(12);
  const [swingMinVol, setSwingMinVol] = useState<number>(100);
  const [swingOnlyDips, setSwingOnlyDips] = useState<boolean>(false);
  const [sinceIndex, setSinceIndex] = useState<number>(0);

  const [inspectItemId, setInspectItemId] = useState<number | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [collecting, setCollecting] = useState(false);
  const [sseConnected, setSseConnected] = useState(false);

  const availableDates = useMemo(
    () => buildDateList(status?.min_date || "", status?.max_date || ""),
    [status?.min_date, status?.max_date]
  );
  const sinceDate = sinceIndex > 0 && availableDates[sinceIndex] ? availableDates[sinceIndex] : "";

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 3000);
  };

  const refreshAll = useCallback(async () => {
    try {
      const [st, sc, sw, wl, bl] = await Promise.all([
        api.getStatus(),
        api.getScanner(budget, minRoi, lang, sinceDate),
        api.getSwings(swingMinVol, swingOnlyDips ? 20 : -100, lang, sinceDate),
        api.getWatchlist(lang, sinceDate),
        api.getBlacklist(lang),
      ]);
      setStatus(st);
      setScanner(sc);
      setSwings(sw);
      setWatchlist(wl);
      setBlacklist(bl);
    } catch (err: any) {
      notify(`API error: ${err?.message || err}`);
    }
  }, [budget, minRoi, swingMinVol, swingOnlyDips, lang, sinceDate]);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    const es = new EventSource(`${api.baseUrl}/api/events`);
    es.onopen = () => setSseConnected(true);
    es.onerror = () => setSseConnected(false);
    es.addEventListener("snapshot", () => {
      refreshAll();
    });
    return () => es.close();
  }, [refreshAll]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
      if (e.key === "Escape") {
        setPaletteOpen(false);
        setInspectItemId(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const handleLaunchConsole = async () => {
    try {
      const res = await api.launchWatchConsole(4);
      if (res.ok) {
        notify("Terminal: cli.py watch --analyze --minute 4");
        setTimeout(() => api.getStatus().then(setStatus), 1500);
      } else {
        notify(`Launch failed: ${res.error}`);
      }
    } catch (err: any) {
      notify(`Launch failed: ${err.message}`);
    }
  };

  const handleToggleAutoWatch = async () => {
    const next = !status?.auto_watch_enabled;
    const res = await api.setAutoWatch(next);
    setStatus((prev: any) => ({ ...prev, auto_watch_enabled: res.auto_watch_enabled }));
    notify(res.auto_watch_enabled ? t.autoWatchOn : t.autoWatchOff);
  };

  const handleCollectNow = async () => {
    setCollecting(true);
    try {
      const res = await api.collectNow();
      if (res.ok) {
        notify("Snapshot collected!");
        await refreshAll();
      } else {
        notify(res.error || "Collect error");
      }
    } catch (err: any) {
      notify(`Collect failed: ${err.message}`);
    } finally {
      setCollecting(false);
    }
  };

  const handleQuickTrack = async (itemId: number) => {
    await api.upsertWatchlist({ item_id: itemId });
    notify(`#${itemId} → ${t.navWatchlist}`);
    await refreshAll();
  };

  const handleQuickMute = async (itemId: number, hours = 72, reason = "Muted 72h") => {
    await api.muteItem({ item_id: itemId, hours, reason, event_tag: "manual" });
    notify(`Muted #${itemId} (${hours}h)`);
    await refreshAll();
  };

  const handleUnmute = async (itemId: number) => {
    await api.unmuteItem(itemId);
    notify(`Unmuted #${itemId}`);
    await refreshAll();
  };

  const handleMutePreset = async (preset: string, hours: number) => {
    const res = await api.mutePreset(preset, hours);
    notify(`Event Guard: -${res.muted_items} items (${hours}h)`);
    await refreshAll();
  };

  const copyAuctionator = () => {
    if (!scanner?.auctionator_string) return;
    navigator.clipboard.writeText(scanner.auctionator_string);
    notify(t.copyAuctionator);
  };

  const watchedIds = new Set((watchlist?.items || []).map((x: any) => x.item_id));
  const dbUsagePct = status?.db_usage_pct || 0;

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[#0b0d12] text-slate-100">
      {/* Sidebar */}
      <aside className="flex w-60 shrink-0 flex-col border-r border-[#1f2536] bg-[#0e1118]">
        <div className="flex items-center gap-2.5 border-b border-[#1f2536] px-4 py-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-emerald-500 font-bold text-white shadow-lg shadow-indigo-500/20">
            AH
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-white">{t.appTitle}</div>
            <div className="font-mono text-[10px] text-slate-400">
              v{status?.version || "2.0.0"} · EU #{status?.house_id || 113}
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {[
            { id: "scanner", label: t.navScanner, icon: Sparkles, count: scanner?.opportunities?.length },
            { id: "swings", label: t.navSwings, icon: Coins, count: swings?.count },
            { id: "watchlist", label: t.navWatchlist, icon: Star, count: watchlist?.count },
            { id: "events", label: t.navEvents, icon: ShieldAlert, count: blacklist?.count },
            {
              id: "console",
              label: t.navConsole,
              icon: Terminal,
              dot: status?.watch_running || status?.auto_watch_enabled,
            },
          ].map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setTab(item.id as Tab)}
                className={`flex w-full items-center justify-between rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                  active
                    ? "bg-indigo-500/15 text-indigo-200 border border-indigo-500/30"
                    : "text-slate-400 hover:bg-[#151925] hover:text-slate-200 border border-transparent"
                }`}
              >
                <span className="flex items-center gap-2.5 truncate">
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="truncate">{item.label}</span>
                </span>
                {item.dot !== undefined ? (
                  <span
                    className={`h-2 w-2 rounded-full ${
                      item.dot ? "bg-emerald-400 shadow-[0_0_8px_#34d399]" : "bg-slate-600"
                    }`}
                  />
                ) : item.count !== undefined ? (
                  <span className="rounded-md bg-[#1a2030] px-1.5 py-0.5 font-mono text-[11px] text-slate-300">
                    {item.count}
                  </span>
                ) : null}
              </button>
            );
          })}
        </nav>

        <div className="border-t border-[#1f2536] p-3 text-xs text-slate-400 space-y-2">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5">
              <span
                className={`h-2 w-2 rounded-full ${sseConnected ? "bg-emerald-400" : "bg-rose-400"}`}
              />
              {t.liveSync}
            </span>
            <span className="font-mono text-slate-300">
              {status?.total_snapshots || 0} {t.snaps}
            </span>
          </div>
          <div className="flex items-center justify-between text-[11px] text-slate-500">
            <span>{t.lastSnapshot}</span>
            <span className="font-mono">{formatLocalTime(status?.fetched_at)}</span>
          </div>
          <div>
            <div className="flex items-center justify-between text-[11px] text-slate-500 mb-1">
              <span className="flex items-center">
                {t.dbLimit}
                <InfoTip text={t.tipDbLimit} />
              </span>
              <span className="font-mono text-slate-300">
                {status?.db_size_mb || 0} / {status?.db_limit_mb || 2048} MB
              </span>
            </div>
            <div className="h-1.5 w-full rounded-full bg-[#1a2030] overflow-hidden">
              <div
                className={`h-full rounded-full ${
                  status?.db_warning ? "bg-rose-400" : "bg-indigo-400"
                }`}
                style={{ width: `${Math.max(2, dbUsagePct)}%` }}
              />
            </div>
          </div>
        </div>
      </aside>

      {/* Main Workspace */}
      <div className="flex flex-1 flex-col overflow-hidden">
        {/* Top Command Bar */}
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1f2536] bg-[#0e1118]/90 px-5 py-3 backdrop-blur">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setPaletteOpen(true)}
              className="flex w-64 items-center justify-between rounded-xl border border-[#242b3d] bg-[#131722] px-3 py-1.5 text-xs text-slate-400 hover:border-indigo-500/40 hover:text-slate-200"
            >
              <span className="flex items-center gap-2 truncate">
                <Search className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">{t.searchPlaceholder}</span>
              </span>
              <kbd className="rounded bg-[#1d2333] px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                ⌘K
              </kbd>
            </button>

            {/* Date Range Slider (History From) */}
            {availableDates.length > 1 && (
              <div className="flex items-center gap-2 rounded-xl border border-[#242b3d] bg-[#131722] px-3 py-1.5 text-xs">
                <Calendar className="h-3.5 w-3.5 text-indigo-400" />
                <span className="text-slate-400 flex items-center">
                  {t.sinceLabel}
                  <InfoTip text={t.tipSince} />
                </span>
                <input
                  type="range"
                  min={0}
                  max={availableDates.length - 1}
                  value={sinceIndex}
                  onChange={(e) => setSinceIndex(Number(e.target.value))}
                  className="w-24 accent-indigo-500"
                />
                <span className="font-mono text-[11px] text-indigo-200 min-w-[74px] text-right">
                  {sinceIndex === 0 ? t.sinceAll : sinceDate}
                </span>
              </div>
            )}
          </div>

          <div className="flex items-center gap-2">
            {/* RU / EN Switcher */}
            <div className="flex rounded-xl border border-[#262d40] bg-[#131722] p-0.5 text-xs font-medium">
              {(["ru", "en"] as Lang[]).map((l) => (
                <button
                  key={l}
                  onClick={() => setLang(l)}
                  className={`rounded-lg px-2.5 py-1 uppercase transition ${
                    lang === l ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-white"
                  }`}
                >
                  {l}
                </button>
              ))}
            </div>

            <button
              onClick={handleToggleAutoWatch}
              className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                status?.auto_watch_enabled
                  ? "border-emerald-500/40 bg-emerald-500/20 text-emerald-200"
                  : "border-[#262d40] bg-[#151a27] text-slate-300 hover:bg-[#1c2335]"
              }`}
              title={t.autoWatchExplain}
            >
              <Power className="h-3.5 w-3.5" />
              {status?.auto_watch_enabled ? t.autoWatchOn : t.autoWatchOff}
            </button>

            <button
              onClick={handleLaunchConsole}
              className="flex items-center gap-1.5 rounded-xl border border-emerald-500/35 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-200 hover:bg-emerald-500/25 transition"
            >
              <Terminal className="h-3.5 w-3.5" />
              {t.launchConsole}
            </button>

            <button
              onClick={handleCollectNow}
              disabled={collecting}
              className="flex items-center gap-1.5 rounded-xl border border-[#262d40] bg-[#151a27] px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-[#1c2335] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${collecting ? "animate-spin" : ""}`} />
              {t.collectNow}
            </button>
          </div>
        </header>

        {/* Content */}
        <main className="flex-1 overflow-y-auto p-6">
          {/* TAB 1: BUY SCANNER */}
          {tab === "scanner" && (
            <div className="space-y-6">
              <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#1f2536] bg-[#111520] p-4">
                <div className="flex flex-wrap items-center gap-6">
                  <div>
                    <div className="text-[11px] uppercase tracking-wider text-slate-400">
                      {t.budgetLabel}: <strong className="text-white">{budget}g</strong> ·{" "}
                      {t.maxPerItem} = {Math.round(budget * 0.2)}g
                    </div>
                    <input
                      type="range"
                      min={10}
                      max={300}
                      step={5}
                      value={budget}
                      onChange={(e) => setBudget(Number(e.target.value))}
                      className="mt-1.5 w-52 accent-indigo-500"
                    />
                  </div>
                  <div>
                    <div className="text-[11px] uppercase tracking-wider text-slate-400">
                      {t.minRoiLabel}: <strong className="text-emerald-300">{minRoi}%</strong>
                    </div>
                    <input
                      type="range"
                      min={8}
                      max={50}
                      step={2}
                      value={minRoi}
                      onChange={(e) => setMinRoi(Number(e.target.value))}
                      className="mt-1.5 w-36 accent-emerald-500"
                    />
                  </div>
                </div>
                <button
                  onClick={copyAuctionator}
                  className="flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-indigo-500"
                >
                  <Copy className="h-3.5 w-3.5" />
                  {t.copyAuctionator}
                </button>
              </div>

              <section className="rounded-2xl border border-[#1f2536] bg-[#111520] overflow-hidden">
                <div className="flex items-center justify-between border-b border-[#1f2536] px-5 py-3.5">
                  <h2 className="text-sm font-semibold text-white">
                    {t.buySignalsTitle} ({scanner?.opportunities?.length || 0})
                  </h2>
                  <span className="text-xs text-slate-400">{t.clickRowHint}</span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[#1f2536] bg-[#0e1118] text-[11px] uppercase text-slate-400">
                      <tr>
                        <th className="px-4 py-3">{t.colItem}</th>
                        <th className="px-3 py-3">
                          {t.colStrategy}
                          <InfoTip text={t.tipStrategy} />
                        </th>
                        <th className="px-3 py-3 text-right">
                          {t.colBuy}
                          <InfoTip text={t.tipBuy} />
                        </th>
                        <th className="px-3 py-3 text-right">
                          {t.colTarget}
                          <InfoTip text={t.tipTarget} />
                        </th>
                        <th className="px-3 py-3 text-right">
                          {t.colWall}
                          <InfoTip text={t.tipWall} />
                        </th>
                        <th className="px-3 py-3 text-right">
                          {t.colRoi}
                          <InfoTip text={t.tipRoi} />
                        </th>
                        <th className="px-3 py-3 text-right">
                          {t.colVol}
                          <InfoTip text={t.tipVol} />
                        </th>
                        <th className="px-3 py-3 text-right">{t.colRecQty}</th>
                        <th className="px-4 py-3 text-right">{t.colActions}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#1a2030]">
                      {(scanner?.opportunities || []).length === 0 ? (
                        <tr>
                          <td colSpan={9} className="px-4 py-10 text-center text-slate-500">
                            {t.noSignals}
                          </td>
                        </tr>
                      ) : (
                        scanner.opportunities.map((op: any) => (
                          <tr
                            key={op.item_id}
                            onClick={() => setInspectItemId(op.item_id)}
                            className="cursor-pointer hover:bg-[#171c2b] transition"
                          >
                            <td className="px-4 py-3 font-medium text-white">
                              <div className="flex items-center gap-1.5">
                                {op.localized_name || `Item #${op.item_id}`}
                                {(!op.vendor_price || op.vendor_price === 0) && (
                                  <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300">
                                    1c
                                  </span>
                                )}
                              </div>
                              <div className="font-mono text-[10px] text-slate-500">
                                #{op.item_id} · q={op.qty_at_min}
                              </div>
                            </td>
                            <td className="px-3 py-3">
                              <span
                                className={`rounded-md px-2 py-0.5 text-[10px] font-semibold ${
                                  op.confidence === "HIGH"
                                    ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                                    : "bg-amber-500/15 text-amber-300 border border-amber-500/30"
                                }`}
                              >
                                {op.confidence}
                              </span>
                              <div className="mt-0.5 font-mono text-[10px] text-slate-400">
                                {op.flip_type} ({Number(op.mad_z || 0).toFixed(1)})
                              </div>
                            </td>
                            <td className="px-3 py-3 text-right font-mono text-emerald-300">
                              {formatCopper(op.buy_unit)}
                            </td>
                            <td className="px-3 py-3 text-right font-mono text-white">
                              {formatCopper(op.target_sell_unit)}
                            </td>
                            <td className="px-3 py-3 text-right font-mono text-slate-300">
                              <div>{formatCopper(op.wall_cost)}</div>
                              <div className="text-[10px] text-slate-500">
                                {op.wall_qty} · ~{Number(op.wall_hours || 0).toFixed(1)}h
                              </div>
                            </td>
                            <td className="px-3 py-3 text-right font-mono font-semibold text-emerald-400">
                              +{Number(op.roi_pct || 0).toFixed(1)}%
                            </td>
                            <td className="px-3 py-3 text-right font-mono text-slate-300">
                              {formatVol(op.est_daily_vol)}
                            </td>
                            <td className="px-3 py-3 text-right font-mono text-slate-200">
                              {op.recommended_qty} ({formatCopper(op.total_cost)})
                            </td>
                            <td
                              className="px-4 py-3 text-right"
                              onClick={(e) => e.stopPropagation()}
                            >
                              <div className="flex justify-end gap-1.5">
                                <button
                                  onClick={() => handleQuickTrack(op.item_id)}
                                  className={`rounded-lg p-1.5 ${
                                    watchedIds.has(op.item_id)
                                      ? "bg-amber-500/20 text-amber-300"
                                      : "bg-[#191f2e] text-slate-400 hover:text-amber-300"
                                  }`}
                                >
                                  <Star className="h-3.5 w-3.5" />
                                </button>
                                <button
                                  onClick={() => handleQuickMute(op.item_id, 72, "Muted from Scanner")}
                                  className="rounded-lg bg-[#191f2e] p-1.5 text-slate-400 hover:bg-rose-500/20 hover:text-rose-300"
                                >
                                  <Ban className="h-3.5 w-3.5" />
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="rounded-2xl border border-[#1f2536] bg-[#111520] overflow-hidden">
                <div className="flex items-center gap-2 border-b border-[#1f2536] px-5 py-3.5">
                  <Flame className="h-4 w-4 text-rose-400" />
                  <h2 className="text-sm font-semibold text-white">{t.sellPeaksTitle}</h2>
                </div>
                <div className="grid grid-cols-1 gap-2 p-4 sm:grid-cols-2 lg:grid-cols-3">
                  {(scanner?.sell_peaks || []).slice(0, 9).map((p: any) => (
                    <button
                      key={p.item_id}
                      onClick={() => setInspectItemId(p.item_id)}
                      className="flex items-center justify-between rounded-xl border border-[#1e2436] bg-[#141825] p-3 text-left hover:border-rose-500/40"
                    >
                      <div className="min-w-0 pr-2">
                        <div className="truncate text-xs font-medium text-white">
                          {p.localized_name || `Item #${p.item_id}`}
                        </div>
                        <div className="mt-0.5 font-mono text-[11px] text-slate-400">
                          {formatCopper(p.current_min)} · Med {formatCopper(p.hist_median)}
                        </div>
                      </div>
                      <span className="shrink-0 rounded-lg bg-rose-500/15 px-2 py-1 font-mono text-xs font-semibold text-rose-300">
                        +{Number(p.premium_pct || 0).toFixed(0)}%
                      </span>
                    </button>
                  ))}
                </div>
              </section>
            </div>
          )}

          {/* TAB 2: 1C-DEPOSIT SWINGS */}
          {tab === "swings" && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#1f2536] bg-[#111520] p-4">
                <div>
                  <h2 className="text-base font-semibold text-white">
                    {t.swingsTitle} ({swings?.count || 0})
                  </h2>
                  <p className="text-xs text-slate-400">{t.swingsSub}</p>
                </div>
                <div className="flex flex-wrap items-center gap-3 text-xs">
                  <button
                    onClick={() => setSwingOnlyDips((v) => !v)}
                    className={`rounded-xl border px-3 py-1.5 font-medium transition ${
                      swingOnlyDips
                        ? "border-emerald-500/40 bg-emerald-500/20 text-emerald-200"
                        : "border-[#262d40] bg-[#151a27] text-slate-300"
                    }`}
                  >
                    {swingOnlyDips ? t.onlyDips : t.all1cItems}
                  </button>
                  <label className="flex items-center gap-2 text-slate-300">
                    {t.minVolLabel}
                    <input
                      type="number"
                      value={swingMinVol}
                      onChange={(e) => setSwingMinVol(Number(e.target.value) || 0)}
                      className="w-20 rounded-lg border border-[#262d40] bg-[#0b0d12] px-2 py-1 font-mono text-white"
                    />
                  </label>
                </div>
              </div>

              <div className="rounded-2xl border border-[#1f2536] bg-[#111520] overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[#1f2536] bg-[#0e1118] text-[11px] uppercase text-slate-400">
                    <tr>
                      <th className="px-4 py-3">{t.colItem}</th>
                      <th className="px-3 py-3 text-right">{t.colNowMin}</th>
                      <th className="px-3 py-3 text-right">
                        {t.colMinP05}
                        <InfoTip text={t.tipMinP05} />
                      </th>
                      <th className="px-3 py-3 text-right">
                        {t.colMedian}
                        <InfoTip text={t.tipMedian} />
                      </th>
                      <th className="px-3 py-3 text-right">
                        {t.colMaxP95}
                        <InfoTip text={t.tipMaxP95} />
                      </th>
                      <th className="px-3 py-3 w-44">
                        {t.colBandPos}
                        <InfoTip text={t.tipBandPos} />
                      </th>
                      <th className="px-3 py-3 text-right">{t.colRoiMed}</th>
                      <th className="px-3 py-3 text-right">{t.colVol}</th>
                      <th className="px-4 py-3 text-right">{t.colActions}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1a2030]">
                    {(swings?.items || []).map((item: any) => (
                      <tr
                        key={item.item_id}
                        onClick={() => setInspectItemId(item.item_id)}
                        className="cursor-pointer hover:bg-[#171c2b]"
                      >
                        <td className="px-4 py-3 font-medium text-white">
                          <div>{item.name}</div>
                          <div className="font-mono text-[10px] text-slate-500">
                            ≤ {formatCopper(item.buy_ceiling)} · q={item.current_qty_at_min}
                          </div>
                        </td>
                        <td className="px-3 py-3 text-right font-mono font-semibold text-emerald-300">
                          {formatCopper(item.current_min)}
                        </td>
                        <td className="px-3 py-3 text-right font-mono text-slate-300">
                          {formatCopper(item.min_p05)}
                        </td>
                        <td className="px-3 py-3 text-right font-mono text-indigo-300">
                          {formatCopper(item.median_hist)}
                        </td>
                        <td className="px-3 py-3 text-right font-mono text-amber-300">
                          {formatCopper(item.max_p95)}
                        </td>
                        <td className="px-3 py-3">
                          <div className="flex items-center justify-between text-[10px] mb-1">
                            <span
                              className={
                                item.zone === "ACCUMULATE"
                                  ? "text-emerald-300 font-semibold"
                                  : item.zone === "SELL_ZONE"
                                    ? "text-rose-300 font-semibold"
                                    : "text-slate-400"
                              }
                            >
                              {item.zone}
                            </span>
                            <span className="font-mono text-slate-400">
                              {item.range_position_pct}%
                            </span>
                          </div>
                          <div className="h-1.5 w-full rounded-full bg-[#1e2436] overflow-hidden">
                            <div
                              className={`h-full rounded-full ${
                                item.zone === "ACCUMULATE"
                                  ? "bg-emerald-400"
                                  : item.zone === "SELL_ZONE"
                                    ? "bg-rose-400"
                                    : "bg-indigo-400"
                              }`}
                              style={{ width: `${Math.max(4, item.range_position_pct)}%` }}
                            />
                          </div>
                        </td>
                        <td
                          className={`px-3 py-3 text-right font-mono font-semibold ${
                            item.roi_to_med_pct >= 20
                              ? "text-emerald-400"
                              : item.roi_to_med_pct < 0
                                ? "text-rose-400"
                                : "text-slate-300"
                          }`}
                        >
                          {item.roi_to_med_pct > 0 ? `+${item.roi_to_med_pct}%` : `${item.roi_to_med_pct}%`}
                        </td>
                        <td className="px-3 py-3 text-right font-mono text-slate-300">
                          {formatVol(item.est_daily_vol)}
                        </td>
                        <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                          <div className="flex justify-end gap-1.5">
                            <button
                              onClick={() => handleQuickTrack(item.item_id)}
                              className="rounded-lg bg-[#191f2e] p-1.5 text-slate-400 hover:text-amber-300"
                            >
                              <Star className="h-3.5 w-3.5" />
                            </button>
                            <button
                              onClick={() => handleQuickMute(item.item_id, 72, "Muted from 1c Swings")}
                              className="rounded-lg bg-[#191f2e] p-1.5 text-slate-400 hover:text-rose-300"
                            >
                              <Ban className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* TAB 3: WATCHLIST */}
          {tab === "watchlist" && (
            <div className="space-y-4">
              <div className="flex items-center justify-between rounded-2xl border border-[#1f2536] bg-[#111520] p-4">
                <div>
                  <h2 className="text-base font-semibold text-white">{t.watchlistTitle}</h2>
                  <p className="text-xs text-slate-400">{t.watchlistSub}</p>
                </div>
                <button
                  onClick={() => setPaletteOpen(true)}
                  className="flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-indigo-500"
                >
                  <Plus className="h-3.5 w-3.5" />
                  {t.addItemBtn}
                </button>
              </div>

              {(watchlist?.items || []).length === 0 ? (
                <div className="rounded-2xl border border-dashed border-[#262d40] bg-[#111520] p-12 text-center">
                  <p className="text-sm text-slate-300">{t.noWatchlist}</p>
                  <p className="mt-1 text-xs text-slate-500">{t.noWatchlistSub}</p>
                </div>
              ) : (
                <div className="rounded-2xl border border-[#1f2536] bg-[#111520] overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[#1f2536] bg-[#0e1118] text-[11px] uppercase text-slate-400">
                      <tr>
                        <th className="px-4 py-3">{t.colItem}</th>
                        <th className="px-3 py-3 text-right">{t.colNowMin}</th>
                        <th className="px-3 py-3 text-right">
                          {t.colMinP05}
                          <InfoTip text={t.tipMinP05} />
                        </th>
                        <th className="px-3 py-3 text-right">
                          {t.colMedian}
                          <InfoTip text={t.tipMedian} />
                        </th>
                        <th className="px-3 py-3 text-right">
                          {t.colMaxP95}
                          <InfoTip text={t.tipMaxP95} />
                        </th>
                        <th className="px-3 py-3 text-right">
                          {t.colRealSale}
                          <InfoTip text={t.tipRealSale} />
                        </th>
                        <th className="px-3 py-3 text-right">{t.colVol}</th>
                        <th className="px-3 py-3">{t.colStatus}</th>
                        <th className="px-4 py-3 text-right">{t.colRemove}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#1a2030]">
                      {watchlist.items.map((w: any) => (
                        <tr
                          key={w.item_id}
                          onClick={() => setInspectItemId(w.item_id)}
                          className="cursor-pointer hover:bg-[#171c2b]"
                        >
                          <td className="px-4 py-3 font-medium text-white">
                            <div className="flex items-center gap-2">
                              {w.name}
                              {w.is_1c_deposit && (
                                <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300">
                                  1c
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="px-3 py-3 text-right font-mono font-semibold text-white">
                            {formatCopper(w.current_min)}
                          </td>
                          <td className="px-3 py-3 text-right font-mono text-emerald-300">
                            {formatCopper(w.min_p05)}
                          </td>
                          <td className="px-3 py-3 text-right font-mono text-indigo-300">
                            {formatCopper(w.median_hist)}
                          </td>
                          <td className="px-3 py-3 text-right font-mono text-amber-300">
                            {formatCopper(w.max_p95)}
                          </td>
                          <td className="px-3 py-3 text-right font-mono text-rose-300">
                            {formatCopper(w.max_real_sale)}
                          </td>
                          <td className="px-3 py-3 text-right font-mono text-slate-300">
                            {formatVol(w.est_daily_vol)}
                          </td>
                          <td className="px-3 py-3">
                            {w.buy_hit ? (
                              <span className="rounded-md bg-emerald-500/20 px-2 py-0.5 font-semibold text-emerald-300">
                                BUY HIT!
                              </span>
                            ) : w.sell_hit ? (
                              <span className="rounded-md bg-rose-500/20 px-2 py-0.5 font-semibold text-rose-300">
                                SELL HIT!
                              </span>
                            ) : (
                              <span className="text-slate-400">{w.zone}</span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                            <button
                              onClick={async () => {
                                await api.removeWatchlist(w.item_id);
                                refreshAll();
                              }}
                              className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-500/15 hover:text-rose-300"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* TAB 4: EVENT GUARD */}
          {tab === "events" && (
            <div className="space-y-5">
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded-2xl border border-amber-500/30 bg-[#141722] p-5">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-amber-200">{t.dmfTitle}</h3>
                    <button
                      onClick={() => handleMutePreset("darkmoon_faire", 72)}
                      className="rounded-xl bg-amber-500/20 px-3 py-1.5 text-xs font-semibold text-amber-200 border border-amber-500/40 hover:bg-amber-500/30"
                    >
                      {t.mute72h}
                    </button>
                  </div>
                  <p className="mt-1.5 text-xs text-slate-400">{t.dmfSub}</p>
                </div>

                <div className="rounded-2xl border border-sky-500/30 bg-[#141722] p-5">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-sky-200">{t.wvTitle}</h3>
                    <button
                      onClick={() => handleMutePreset("winter_veil", 336)}
                      className="rounded-xl bg-sky-500/20 px-3 py-1.5 text-xs font-semibold text-sky-200 border border-sky-500/40 hover:bg-sky-500/30"
                    >
                      {t.mute14d}
                    </button>
                  </div>
                  <p className="mt-1.5 text-xs text-slate-400">{t.wvSub}</p>
                </div>
              </div>

              <div className="rounded-2xl border border-[#1f2536] bg-[#111520] overflow-hidden">
                <div className="border-b border-[#1f2536] px-5 py-3.5 text-sm font-semibold text-white">
                  {t.activeMuted} ({blacklist?.count || 0})
                </div>
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[#1f2536] bg-[#0e1118] text-[11px] uppercase text-slate-400">
                    <tr>
                      <th className="px-4 py-3">{t.colItem}</th>
                      <th className="px-3 py-3">Tag</th>
                      <th className="px-3 py-3">Reason</th>
                      <th className="px-3 py-3">Expires</th>
                      <th className="px-4 py-3 text-right">{t.colActions}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1a2030]">
                    {(blacklist?.items || []).length === 0 ? (
                      <tr>
                        <td colSpan={5} className="px-4 py-8 text-center text-slate-500">
                          {t.noMuted}
                        </td>
                      </tr>
                    ) : (
                      blacklist.items.map((b: any) => (
                        <tr key={b.item_id} className="hover:bg-[#171c2b]">
                          <td className="px-4 py-3 font-medium text-white">
                            {b.name} <span className="font-mono text-slate-500">#{b.item_id}</span>
                          </td>
                          <td className="px-3 py-3 font-mono text-indigo-300">{b.event_tag}</td>
                          <td className="px-3 py-3 text-slate-300">{b.reason}</td>
                          <td className="px-3 py-3 font-mono text-slate-400">
                            {b.expires_at
                              ? new Date(b.expires_at).toLocaleString("ru-RU", { hour12: false })
                              : "Permanent"}
                          </td>
                          <td className="px-4 py-3 text-right">
                            <button
                              onClick={() => handleUnmute(b.item_id)}
                              className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-xs text-emerald-300 hover:bg-emerald-500/20"
                            >
                              {t.unmute}
                            </button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* TAB 5: CONSOLE & LOGS */}
          {tab === "console" && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#1f2536] bg-[#111520] p-5">
                <div className="flex items-center gap-3">
                  <Activity
                    className={`h-5 w-5 ${
                      status?.watch_running || status?.auto_watch_enabled
                        ? "text-emerald-400"
                        : "text-slate-500"
                    }`}
                  />
                  <div>
                    <div className="text-sm font-semibold text-white">
                      {t.consoleTitle}{" "}
                      {status?.watch_running ? (
                        <span className="text-emerald-400">{t.consoleRunning}</span>
                      ) : (
                        <span className="text-amber-300">{t.consoleStopped}</span>
                      )}
                    </div>
                    <div className="mt-0.5 text-xs text-slate-400">{t.autoWatchExplain}</div>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={handleToggleAutoWatch}
                    className={`flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold border ${
                      status?.auto_watch_enabled
                        ? "border-emerald-500/40 bg-emerald-600 text-white"
                        : "border-[#262d40] bg-[#171c2b] text-slate-200 hover:bg-[#1f263a]"
                    }`}
                  >
                    <Power className="h-4 w-4" />
                    {status?.auto_watch_enabled ? t.autoWatchOn : t.autoWatchOff}
                  </button>
                  <button
                    onClick={handleLaunchConsole}
                    className="flex items-center gap-2 rounded-xl bg-emerald-600/20 border border-emerald-500/40 px-4 py-2 text-xs font-semibold text-emerald-200 hover:bg-emerald-600/30"
                  >
                    <Terminal className="h-4 w-4" />
                    {t.openTerminalBtn}
                  </button>
                  <button
                    onClick={handleCollectNow}
                    disabled={collecting}
                    className="flex items-center gap-2 rounded-xl border border-[#262d40] bg-[#171c2b] px-4 py-2 text-xs font-medium text-slate-200 hover:bg-[#1f263a]"
                  >
                    <RefreshCw className={`h-4 w-4 ${collecting ? "animate-spin" : ""}`} />
                    {t.collectOnceBtn}
                  </button>
                </div>
              </div>

              <div className="rounded-2xl border border-[#1f2536] bg-[#090b10] p-4 font-mono text-xs text-slate-300">
                <div className="mb-2 text-[11px] uppercase tracking-wider text-slate-500">
                  data/watch.log (last 40 lines)
                </div>
                <pre className="max-h-[480px] overflow-y-auto whitespace-pre-wrap leading-relaxed">
                  {(status?.watch_log_tail || []).join("\n") || "Log file is empty."}
                </pre>
              </div>
            </div>
          )}
        </main>
      </div>

      <ItemInspector
        itemId={inspectItemId}
        lang={lang}
        since={sinceDate}
        onClose={() => setInspectItemId(null)}
        onChanged={refreshAll}
      />
      <CommandPalette
        open={paletteOpen}
        lang={lang}
        onClose={() => setPaletteOpen(false)}
        onSelectItem={(id) => setInspectItemId(id)}
        onAddWatchlist={handleQuickTrack}
      />

      {toast && (
        <div className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-xl border border-indigo-500/40 bg-[#141928] px-4 py-2.5 text-xs font-medium text-indigo-100 shadow-2xl">
          <Check className="h-4 w-4 text-emerald-400" />
          {toast}
        </div>
      )}
    </div>
  );
}

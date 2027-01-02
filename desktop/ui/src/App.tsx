import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Calendar,
  Check,
  CheckCircle2,
  Coins,
  Compass,
  Download,
  MoreHorizontal,
  Plus,
  Power,
  PowerOff,
  RefreshCw,
  Repeat,
  RotateCw,
  Search,
  Sparkles,
  Star,
  Terminal,
  Wallet,
  Zap,
} from "lucide-react";
import { api } from "./api";
import { formatLocalTime } from "./format";
import { dict, Lang } from "./i18n";
import { ActionCenterView } from "./components/ActionCenterView";
import { ItemInspector } from "./components/ItemInspector";
import { InfoTip } from "./components/InfoTip";
import { MarketTable } from "./components/MarketTable";
import { PatternsView } from "./components/PatternsView";
import { PortfolioView } from "./components/PortfolioView";
import { SearchChartsView } from "./components/SearchChartsView";
import { ConsoleDrawer } from "./components/ConsoleDrawer";

type Tab = "actions" | "signals" | "favorites" | "portfolio" | "search";
type SignalSubTab = "scanner" | "swings" | "anomalies" | "patterns";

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

  const [tab, setTab] = useState<Tab>("actions");
  const [signalSubTab, setSignalSubTab] = useState<SignalSubTab>("scanner");
  const [menuOpen, setMenuOpen] = useState<boolean>(false);
  const [actionsData, setActionsData] = useState<any>(null);
  const [status, setStatus] = useState<any>(null);
  const [scanner, setScanner] = useState<any>(null);
  const [swings, setSwings] = useState<any>(null);
  const [anomalies, setAnomalies] = useState<any>(null);
  const [patterns, setPatterns] = useState<any>(null);
  const [favorites, setFavorites] = useState<any>(null);
  const [portfolio, setPortfolio] = useState<any>(null);
  const [anomFilter, setAnomFilter] = useState<string>("");

  const [budget, setBudget] = useState<number>(83);
  const [minRoi, setMinRoi] = useState<number>(12);
  const [swingMinVol, setSwingMinVol] = useState<number>(100);
  const [swingOnlyDips, setSwingOnlyDips] = useState<boolean>(false);
  const [sinceIndex, setSinceIndex] = useState<number>(0);

  const [favQuery, setFavQuery] = useState("");
  const [favFocused, setFavFocused] = useState(false);
  const [favSearchResults, setFavSearchResults] = useState<any[]>([]);

  const [inspectItemId, setInspectItemId] = useState<number | null>(null);
  const [consoleOpen, setConsoleOpen] = useState<boolean>(true);
  const [toast, setToast] = useState<string | null>(null);
  const [collecting, setCollecting] = useState(false);
  const [togglingWatch, setTogglingWatch] = useState(false);
  const [sseConnected, setSseConnected] = useState(false);
  const [appState, setAppState] = useState<"running" | "restarting" | "stopped">("running");
  const [updateInfo, setUpdateInfo] = useState<any>(null);
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const [applyingUpdate, setApplyingUpdate] = useState(false);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const reqSeqRef = useRef(0);

  useEffect(() => {
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const handleCheckUpdate = useCallback(
    async (force = false, silent = false) => {
      setCheckingUpdate(true);
      try {
        const res = await api.checkUpdate(force);
        setUpdateInfo(res);
        if (!silent) {
          if (res.status === "update_available") {
            notify(
              lang === "ru"
                ? `Доступно обновление (+${res.behind_count})`
                : `Update available (+${res.behind_count})`
            );
          } else if (res.status === "up_to_date") {
            notify(lang === "ru" ? "Установлена последняя версия" : "App is up to date");
          } else if (res.error) {
            notify(`Update check: ${res.error}`);
          }
        }
      } catch (err: any) {
        setUpdateInfo({ status: "error", update_available: false, error: err?.message || String(err) });
        if (!silent) notify(`Update check error: ${err?.message || err}`);
      } finally {
        setCheckingUpdate(false);
      }
    },
    [lang]
  );

  useEffect(() => {
    handleCheckUpdate(false, true);
  }, []);

  const nextCountdown = useMemo(() => {
    const targetIso = status?.next_snapshot_at;
    if (!targetIso) return "—";
    const diffSec = Math.floor((new Date(targetIso).getTime() - nowMs) / 1000);
    if (diffSec <= 0) return t.collectingSoon;
    const mins = Math.floor(diffSec / 60);
    const secs = diffSec % 60;
    const mStr = String(mins).padStart(2, "0");
    const sStr = String(secs).padStart(2, "0");
    return lang === "ru" ? `${mStr}м ${sStr}с` : `${mStr}m ${sStr}s`;
  }, [status?.next_snapshot_at, nowMs, lang, t.collectingSoon]);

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
    const seq = ++reqSeqRef.current;
    const handleErr = (err: any) => {
      if (seq !== reqSeqRef.current) return;
      if (appState === "running") {
        notify(`API error: ${err?.message || err}`);
      }
    };

    // Progressive non-blocking fetches: fast endpoints render in ~15ms without waiting on heavy scans
    api.getStatus().then((st) => seq === reqSeqRef.current && setStatus(st)).catch(handleErr);
    api.getActions(lang, sinceDate).then((ac) => seq === reqSeqRef.current && setActionsData(ac)).catch(() => {});
    api.getWatchlist(lang, sinceDate).then((fav) => seq === reqSeqRef.current && setFavorites(fav)).catch(() => {});
    api.portfolio(lang).then((pf) => seq === reqSeqRef.current && setPortfolio(pf)).catch(() => {});
    api.getScanner(budget, minRoi, lang, sinceDate).then((sc) => seq === reqSeqRef.current && setScanner(sc)).catch(handleErr);
    api.getSwings(swingMinVol, swingOnlyDips ? 20 : -100, lang, sinceDate).then((sw) => seq === reqSeqRef.current && setSwings(sw)).catch(() => {});
    api.getAnomalies(budget, lang, sinceDate).then((an) => seq === reqSeqRef.current && setAnomalies(an)).catch(() => {});
    api.getPatterns(lang, 150, sinceDate).then((pt) => seq === reqSeqRef.current && setPatterns(pt)).catch(() => {});
  }, [budget, minRoi, swingMinVol, swingOnlyDips, lang, sinceDate, appState]);

  const refreshRef = useRef(refreshAll);
  refreshRef.current = refreshAll;
  const lastSnapIdRef = useRef<number>(-1);

  useEffect(() => {
    const timer = setTimeout(() => {
      refreshAll();
    }, 100);
    return () => clearTimeout(timer);
  }, [refreshAll]);

  useEffect(() => {
    const es = new EventSource(`${api.baseUrl}/api/events`);
    es.onopen = () => setSseConnected(true);
    es.onerror = () => setSseConnected(false);
    es.addEventListener("snapshot", (ev: MessageEvent) => {
      try {
        const nextStatus = JSON.parse(ev.data);
        setStatus(nextStatus);
        const nextId = Number(nextStatus?.latest_id || 0);
        if (lastSnapIdRef.current !== -1 && nextId !== lastSnapIdRef.current) {
          refreshRef.current();
        }
        lastSnapIdRef.current = nextId;
      } catch {
        refreshRef.current();
      }
    });
    return () => es.close();
  }, []);

  // Favorites live search + popular suggestions on focus
  useEffect(() => {
    if (tab !== "favorites") return;
    if (!favFocused && !favQuery.trim()) {
      setFavSearchResults([]);
      return;
    }
    let active = true;
    const timer = setTimeout(async () => {
      try {
        const res = await api.searchItems(favQuery, lang);
        if (active) setFavSearchResults(res.items || []);
      } catch {
        if (active) setFavSearchResults([]);
      }
    }, favQuery.trim() ? 120 : 0);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [tab, favQuery, favFocused, lang]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setInspectItemId(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const favoriteIds = useMemo(
    () => new Set<number>((favorites?.items || []).map((x: any) => Number(x.item_id))),
    [favorites?.items]
  );

  const handleToggleFavorite = async (itemId: number) => {
    if (favoriteIds.has(itemId)) {
      await api.removeWatchlist(itemId);
      notify(t.favoritesRemoved);
    } else {
      await api.upsertWatchlist({ item_id: itemId });
      notify(t.favoritesAdded);
    }
    const freshFav = await api.getWatchlist(lang, sinceDate);
    setFavorites(freshFav);
  };

  const handleToggleConsole = async () => {
    setTogglingWatch(true);
    try {
      if (status?.watch_running) {
        const res = await api.stopWatchConsole();
        notify(res.ok ? t.toastConsoleStopped : `Error: ${res.error}`);
      } else {
        const res = await api.launchWatchConsole(4);
        notify(res.ok ? t.toastConsoleStarted : `Error: ${res.error}`);
      }
      setTimeout(async () => {
        try {
          const fresh = await api.getStatus();
          setStatus(fresh);
        } finally {
          setTogglingWatch(false);
        }
      }, 1200);
    } catch (err: any) {
      notify(`Error: ${err.message}`);
      setTogglingWatch(false);
    }
  };

  const handleCollectNow = async () => {
    setCollecting(true);
    try {
      const res = await api.collectNow();
      if (res.ok) {
        notify(t.toastCollected);
        await refreshAll();
      } else {
        notify(res.error || "Collect error");
      }
    } catch (err: any) {
      notify(`Error: ${err.message}`);
    } finally {
      setCollecting(false);
    }
  };

  const handleRestartApp = async () => {
    setAppState("restarting");
    try {
      await api.restartApp();
    } catch {
      // Expected during in-place execv restart
    }
    const start = Date.now();
    const poll = setInterval(async () => {
      if (Date.now() - start > 15000) {
        clearInterval(poll);
        setAppState("stopped");
        return;
      }
      try {
        const h = await api.getHealth();
        if (h?.ok) {
          clearInterval(poll);
          window.location.reload();
        }
      } catch {
        // Wait for server to come back up
      }
    }, 400);
  };

  const handleApplyUpdate = async () => {
    if (applyingUpdate) return;
    setApplyingUpdate(true);
    try {
      const res = await api.applyUpdate();
      if (!res?.ok) {
        notify(res?.error || (lang === "ru" ? "Ошибка обновления" : "Update failed"));
        setApplyingUpdate(false);
        return;
      }
      if (res.status === "up_to_date") {
        setUpdateInfo(res.info || { status: "up_to_date", update_available: false });
        notify(lang === "ru" ? "Уже актуальная версия" : "Already up to date");
        setApplyingUpdate(false);
        return;
      }
      // Server is restarting with the newly pulled code & rebuilt UI
      setAppState("restarting");
      const start = Date.now();
      const poll = setInterval(async () => {
        if (Date.now() - start > 25000) {
          clearInterval(poll);
          setAppState("stopped");
          return;
        }
        try {
          const h = await api.getHealth();
          if (h?.ok) {
            clearInterval(poll);
            window.location.reload();
          }
        } catch {
          // Wait for server to restart
        }
      }, 500);
    } catch (err: any) {
      notify(`Update error: ${err?.message || err}`);
      setApplyingUpdate(false);
    }
  };

  const handleShutdownApp = async () => {
    try {
      await api.shutdownApp();
    } catch {
      // Expected as server closes
    }
    setAppState("stopped");
  };

  const dbUsagePct = status?.db_usage_pct || 0;
  const watchOn = Boolean(status?.watch_running);
  const filteredOpps = useMemo(
    () => (scanner?.opportunities || []).filter((op: any) => Number(op.roi_pct || 0) >= minRoi),
    [scanner?.opportunities, minRoi]
  );

  const filteredAnomalies = useMemo(() => {
    const rows = anomalies?.items || [];
    return anomFilter ? rows.filter((r: any) => r.anomaly_type === anomFilter) : rows;
  }, [anomalies?.items, anomFilter]);

  if (appState === "stopped" || appState === "restarting") {
    return (
      <div className="flex h-screen w-screen flex-col items-center justify-center bg-[#0b0d12] text-slate-100 p-6 text-center">
        <div className="max-w-md rounded-2xl border border-[#23293a] bg-[#111520] p-8 shadow-2xl space-y-3">
          {appState === "restarting" ? (
            <>
              <RotateCw className="mx-auto h-8 w-8 animate-spin text-indigo-400" />
              <h1 className="text-lg font-semibold text-white">{t.appRestarting}</h1>
            </>
          ) : (
            <>
              <PowerOff className="mx-auto h-8 w-8 text-rose-400" />
              <h1 className="text-lg font-semibold text-white">{t.appStoppedTitle}</h1>
              <p className="text-xs text-slate-400 leading-relaxed">{t.appStoppedSub}</p>
            </>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-[#0b0d12] text-slate-100">
      {/* Sidebar: 3 Unified Tabs */}
      <aside className="flex w-60 shrink-0 flex-col border-r border-[#1f2536] bg-[#0e1118]">
        <div className="flex items-center gap-2.5 border-b border-[#1f2536] px-4 py-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-emerald-500 font-bold text-white shadow-lg shadow-indigo-500/20">
            AH
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-sm font-semibold tracking-tight text-white">{t.appTitle}</div>
            <div className="font-mono text-[10px] text-slate-400">
              v{status?.version || "3.6.0"} · EU #{status?.house_id || 113}
            </div>
            <div className="mt-1.5">
              {updateInfo?.update_available ? (
                <button
                  onClick={handleApplyUpdate}
                  disabled={applyingUpdate}
                  title={(updateInfo.commits || []).join("\n") || "Pull latest version & restart"}
                  className="inline-flex items-center gap-1 rounded-md border border-amber-400/50 bg-amber-500/20 px-2 py-0.5 text-[10px] font-semibold text-amber-200 hover:bg-amber-500/30 transition disabled:opacity-50"
                >
                  <Download className={`h-3 w-3 ${applyingUpdate ? "animate-bounce" : ""}`} />
                  {applyingUpdate
                    ? lang === "ru"
                      ? "Обновляю..."
                      : "Updating..."
                    : lang === "ru"
                    ? `Обновить (+${updateInfo.behind_count})`
                    : `Update (+${updateInfo.behind_count})`}
                </button>
              ) : (
                <button
                  onClick={() => handleCheckUpdate(true, false)}
                  disabled={checkingUpdate}
                  title={
                    updateInfo?.error
                      ? `Check failed: ${updateInfo.error}`
                      : lang === "ru"
                      ? "Нажми, чтобы проверить обновления на GitHub"
                      : "Click to check GitHub for updates"
                  }
                  className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10px] font-medium transition disabled:opacity-50 ${
                    !updateInfo || updateInfo?.status === "error"
                      ? "border-rose-500/30 bg-rose-500/10 text-rose-300 hover:bg-rose-500/20"
                      : "border-emerald-500/30 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20"
                  }`}
                >
                  {checkingUpdate ? (
                    <RefreshCw className="h-2.5 w-2.5 animate-spin" />
                  ) : (
                    <CheckCircle2 className="h-2.5 w-2.5" />
                  )}
                  {checkingUpdate
                    ? lang === "ru"
                      ? "Проверка..."
                      : "Checking..."
                    : !updateInfo || updateInfo?.status === "error"
                    ? lang === "ru"
                      ? "Проверить"
                      : "Retry check"
                    : "Up to date"}
                </button>
              )}
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {[
            {
              id: "actions",
              label: lang === "ru" ? "Что делать" : "Action Center",
              icon: Compass,
              count: (actionsData?.buy?.length || 0) + (actionsData?.my_lots?.filter((l: any) => l.action !== "OK").length || 0),
            },
            {
              id: "signals",
              label: lang === "ru" ? "Сигналы" : "Signals",
              icon: Sparkles,
              count: filteredOpps.length,
            },
            {
              id: "portfolio",
              label: t.navPortfolio,
              icon: Wallet,
              count: portfolio?.summary?.positions_count,
            },
            { id: "favorites", label: t.navFavorites, icon: Star, count: favorites?.count },
            {
              id: "search",
              label: t.navSearch,
              icon: Search,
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
                {item.count !== undefined && (
                  <span className="rounded-md bg-[#1a2030] px-1.5 py-0.5 font-mono text-[11px] text-slate-300">
                    {item.count}
                  </span>
                )}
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
          <div className="flex items-center justify-between text-[11px] text-slate-500">
            <span>{t.nextSnapshot}</span>
            <span
              className={`font-mono ${
                status?.watch_running ? "text-emerald-400" : "text-slate-500"
              }`}
            >
              {status?.watch_running
                ? nextCountdown
                : `${nextCountdown} (${t.watchOffShort})`}
            </span>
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
          {/* Date Range Slider */}
          <div className="flex items-center gap-2 rounded-xl border border-[#242b3d] bg-[#131722] px-3 py-1.5 text-xs">
            <Calendar className="h-3.5 w-3.5 text-indigo-400" />
            <span className="text-slate-400 flex items-center">
              {t.sinceLabel}
              <InfoTip text={t.tipSince} />
            </span>
            <input
              type="range"
              min={0}
              max={Math.max(0, availableDates.length - 1)}
              value={sinceIndex}
              onChange={(e) => setSinceIndex(Number(e.target.value))}
              className="w-28 accent-indigo-500"
            />
            <span className="font-mono text-[11px] text-indigo-200 min-w-[76px] text-right">
              {sinceIndex === 0 ? t.sinceAll : sinceDate}
            </span>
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

            {/* Single Start/Stop Watch Console Toggle */}
            <button
              onClick={handleToggleConsole}
              disabled={togglingWatch}
              className={`flex items-center gap-2 rounded-xl border px-3.5 py-1.5 text-xs font-semibold transition disabled:opacity-60 ${
                watchOn
                  ? "border-emerald-400 bg-emerald-500 text-slate-950 shadow-[0_0_16px_rgba(16,185,129,0.45)] hover:bg-emerald-400"
                  : "border-[#262d40] bg-[#151a27] text-slate-300 hover:bg-[#1c2335]"
              }`}
              title={t.consoleExplain}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  watchOn ? "bg-slate-950 animate-pulse" : "bg-slate-500"
                }`}
              />
              <Power className="h-3.5 w-3.5" />
              {watchOn ? t.stopConsole : t.launchConsole}
            </button>

            <button
              onClick={() => setConsoleOpen((v) => !v)}
              className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                consoleOpen
                  ? "border-indigo-500/50 bg-indigo-500/20 text-indigo-200"
                  : "border-[#262d40] bg-[#151a27] text-slate-300 hover:text-white"
              }`}
            >
              <Terminal className="h-3.5 w-3.5" />
              {lang === "ru" ? "Логи" : "Logs"}
            </button>

            <button
              onClick={handleCollectNow}
              disabled={collecting}
              className="flex items-center gap-1.5 rounded-xl border border-[#262d40] bg-[#151a27] px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-[#1c2335] disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${collecting ? "animate-spin" : ""}`} />
              {t.collectNow}
            </button>

            <div className="relative">
              <button
                onClick={() => setMenuOpen((v) => !v)}
                className="flex items-center gap-1 rounded-xl border border-[#262d40] bg-[#151a27] px-2.5 py-1.5 text-xs font-medium text-slate-300 hover:bg-[#1c2335] hover:text-white"
                title={lang === "ru" ? "Управление приложением" : "App controls"}
              >
                <MoreHorizontal className="h-4 w-4" />
              </button>
              {menuOpen && (
                <div
                  onMouseLeave={() => setMenuOpen(false)}
                  className="absolute right-0 mt-1.5 w-48 rounded-xl border border-[#262d40] bg-[#111520] p-1.5 shadow-2xl z-50 space-y-1 text-xs"
                >
                  <button
                    onClick={() => {
                      setMenuOpen(false);
                      handleCheckUpdate(true, false);
                    }}
                    className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-slate-200 hover:bg-[#1c2335]"
                  >
                    <Download className="h-3.5 w-3.5 text-emerald-400" />
                    {lang === "ru" ? "Проверить обновления" : "Check updates"}
                  </button>
                  <button
                    onClick={() => {
                      setMenuOpen(false);
                      handleRestartApp();
                    }}
                    className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-indigo-200 hover:bg-indigo-500/15"
                  >
                    <RotateCw className="h-3.5 w-3.5" />
                    {t.restartApp}
                  </button>
                  <button
                    onClick={() => {
                      setMenuOpen(false);
                      handleShutdownApp();
                    }}
                    className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-rose-200 hover:bg-rose-500/15"
                  >
                    <PowerOff className="h-3.5 w-3.5" />
                    {t.shutdownApp}
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* Content */}
        <main className="flex-1 overflow-y-auto p-6">
          {/* TAB 0: ACTION CENTER ("Что делать сейчас") */}
          {tab === "actions" && (
            <ActionCenterView
              data={actionsData}
              lang={lang}
              onInspect={setInspectItemId}
              onGoPortfolio={() => setTab("portfolio")}
              onRefresh={refreshAll}
              onTestTelegram={async () => {
                try {
                  const r = await api.testTelegram();
                  if (r?.ok) {
                    setActionsData((prev: any) =>
                      prev ? { ...prev, telegram_linked: true } : prev
                    );
                    notify(lang === "ru" ? "Тест отправлен в Telegram!" : "Telegram test sent!");
                  } else {
                    notify(r?.error || "Telegram error");
                  }
                } catch (err: any) {
                  notify(`Telegram error: ${err?.message || err}`);
                }
              }}
              onToggleNotifications={async (enabled) => {
                await api.setNotifications(enabled);
                setActionsData((prev: any) =>
                  prev ? { ...prev, notifications_enabled: enabled } : prev
                );
                notify(
                  enabled
                    ? lang === "ru"
                      ? "Уведомления macOS включены"
                      : "macOS alerts enabled"
                    : lang === "ru"
                    ? "Уведомления macOS выключены"
                    : "macOS alerts disabled"
                );
              }}
            />
          )}

          {/* TAB 1: UNIFIED SIGNALS SUB-TABS */}
          {tab === "signals" && (
            <div className="mb-4 flex flex-wrap items-center gap-1.5 rounded-xl border border-[#1f2536] bg-[#111520] p-1.5 text-xs">
              {[
                { id: "scanner", label: t.navScanner, icon: Sparkles, count: filteredOpps.length },
                { id: "swings", label: t.navSwings, icon: Coins, count: swings?.count },
                { id: "anomalies", label: t.navAnomalies, icon: Zap, count: anomalies?.count },
                { id: "patterns", label: t.navPatterns, icon: Repeat, count: patterns?.count },
              ].map((st) => {
                const Icon = st.icon;
                const active = signalSubTab === st.id;
                return (
                  <button
                    key={st.id}
                    onClick={() => setSignalSubTab(st.id as SignalSubTab)}
                    className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition ${
                      active
                        ? "bg-indigo-500/20 text-indigo-200 border border-indigo-500/35"
                        : "text-slate-400 hover:bg-[#181e2c] hover:text-slate-200 border border-transparent"
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    <span>{st.label}</span>
                    {st.count !== undefined && (
                      <span className="rounded bg-[#1a2030] px-1.5 py-0.2 font-mono text-[10px]">
                        {st.count}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          )}

          {/* SUB-TAB 1: BUY SCANNER */}
          {tab === "signals" && signalSubTab === "scanner" && (
            <div className="space-y-4">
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
                <span className="text-xs text-slate-400">{t.clickRowHint}</span>
              </div>

              <MarketTable
                rows={filteredOpps}
                lang={lang}
                emptyText={t.noSignals}
                favoriteIds={favoriteIds}
                onSelectItem={setInspectItemId}
                onToggleFavorite={handleToggleFavorite}
                onCopyName={(name) => notify(`${t.toastCopiedItem} ${name}`)}
              />
            </div>
          )}

          {/* TAB 2: 1C-DEPOSIT SWINGS */}
          {tab === "signals" && signalSubTab === "swings" && (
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

              <MarketTable
                rows={swings?.items || []}
                lang={lang}
                emptyText={t.noSignals}
                favoriteIds={favoriteIds}
                onSelectItem={setInspectItemId}
                onToggleFavorite={handleToggleFavorite}
                onCopyName={(name) => notify(`${t.toastCopiedItem} ${name}`)}
              />
            </div>
          )}

          {/* TAB 3: ANOMALIES */}
          {tab === "signals" && signalSubTab === "anomalies" && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-[#1f2536] bg-[#111520] p-4">
                <div>
                  <h2 className="text-base font-semibold text-white">
                    {t.anomaliesTitle} ({filteredAnomalies.length})
                  </h2>
                  <p className="text-xs text-slate-400">{t.anomaliesSub}</p>
                </div>
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  {[
                    { id: "", label: t.anomAll, count: anomalies?.count || 0 },
                    { id: "BELOW_VENDOR", label: t.anomBelowVendor, count: anomalies?.counts?.BELOW_VENDOR || 0 },
                    { id: "SUPPLY_DRAIN", label: t.anomSupplyDrain, count: anomalies?.counts?.SUPPLY_DRAIN || 0 },
                    { id: "AIR_POCKET", label: t.anomAirPocket, count: anomalies?.counts?.AIR_POCKET || 0 },
                    { id: "PUMP", label: t.anomPump, count: anomalies?.counts?.PUMP || 0 },
                  ].map((chip) => (
                    <button
                      key={chip.id || "all"}
                      onClick={() => setAnomFilter(chip.id)}
                      className={`rounded-xl border px-3 py-1.5 font-medium transition ${
                        anomFilter === chip.id
                          ? "border-indigo-500/40 bg-indigo-500/20 text-indigo-200"
                          : "border-[#262d40] bg-[#151a27] text-slate-300 hover:text-white"
                      }`}
                    >
                      {chip.label} ({chip.count})
                    </button>
                  ))}
                </div>
              </div>

              <MarketTable
                rows={filteredAnomalies}
                lang={lang}
                emptyText={t.anomaliesEmpty}
                favoriteIds={favoriteIds}
                onSelectItem={setInspectItemId}
                onToggleFavorite={handleToggleFavorite}
                onCopyName={(name) => notify(`${t.toastCopiedItem} ${name}`)}
              />
            </div>
          )}

          {tab === "signals" && signalSubTab === "patterns" && (
            <PatternsView
              data={patterns}
              lang={lang}
              favoriteIds={favoriteIds}
              onSelectItem={setInspectItemId}
              onToggleFavorite={handleToggleFavorite}
              onCopyName={(name) => notify(`${t.toastCopiedItem} ${name}`)}
            />
          )}

          {/* TAB 4: FAVORITES WITH SEARCH */}
          {tab === "favorites" && (
            <div className="space-y-4">
              <div className="rounded-2xl border border-[#1f2536] bg-[#111520] p-4 space-y-3">
                <div>
                  <h2 className="text-base font-semibold text-white">
                    {t.favoritesTitle} ({favorites?.count || 0})
                  </h2>
                  <p className="text-xs text-slate-400">{t.favoritesSub}</p>
                </div>

                {/* Inline Search Box with Suggestions */}
                <div className="relative">
                  <div className="flex items-center gap-2.5 rounded-xl border border-[#262d40] bg-[#0b0d12] px-3 py-2 focus-within:border-indigo-500/50">
                    <Search className="h-4 w-4 text-slate-400" />
                    <input
                      value={favQuery}
                      onFocus={() => setFavFocused(true)}
                      onBlur={() => setTimeout(() => setFavFocused(false), 180)}
                      onChange={(e) => setFavQuery(e.target.value)}
                      placeholder={t.favoritesSearchPlaceholder}
                      className="flex-1 bg-transparent text-xs text-white placeholder-slate-500 outline-none"
                    />
                  </div>
                  {(favFocused || favQuery.trim()) && (
                    <div className="mt-2 max-h-64 overflow-y-auto rounded-xl border border-[#262d40] bg-[#0e1118] divide-y divide-[#1a2030]">
                      {!favQuery.trim() && favSearchResults.length > 0 && (
                        <div className="px-3 py-1.5 text-[10px] uppercase tracking-wider text-slate-500 bg-[#0b0e15]">
                          {t.favoritesSuggestions}
                        </div>
                      )}
                      {favSearchResults.length === 0 ? (
                        <div className="p-3 text-center text-xs text-slate-500">
                          {t.noSearchMatches}
                        </div>
                      ) : (
                        favSearchResults.map((item) => {
                          const isFav = favoriteIds.has(item.item_id);
                          return (
                            <div
                              key={item.item_id}
                              onMouseDown={(e) => e.preventDefault()}
                              className="flex items-center justify-between px-3 py-2 text-xs hover:bg-[#171c2b]"
                            >
                              <button
                                onClick={() => setInspectItemId(item.item_id)}
                                className="flex items-center gap-2 text-left text-slate-100 min-w-0"
                              >
                                {item.icon_url && (
                                  <img
                                    src={item.icon_url}
                                    alt=""
                                    className="h-5 w-5 shrink-0 rounded border border-slate-600/50 object-cover"
                                  />
                                )}
                                <span className="font-medium truncate">{item.name}</span>
                                <span className="font-mono text-[11px] text-slate-500 shrink-0">
                                  #{item.item_id}
                                </span>
                                {(!item.vendor_price || item.vendor_price === 0) && (
                                  <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300 shrink-0">
                                    {t.badge1c}
                                  </span>
                                )}
                              </button>
                              <button
                                onClick={() => handleToggleFavorite(item.item_id)}
                                className={`flex items-center gap-1 rounded-lg px-2.5 py-1 font-medium shrink-0 ${
                                  isFav
                                    ? "bg-amber-500/20 text-amber-300"
                                    : "bg-indigo-600 text-white hover:bg-indigo-500"
                                }`}
                              >
                                {isFav ? (
                                  <>
                                    <Star className="h-3 w-3" fill="currentColor" />
                                    {t.inspInFav}
                                  </>
                                ) : (
                                  <>
                                    <Plus className="h-3 w-3" />
                                    {t.favoritesAdd}
                                  </>
                                )}
                              </button>
                            </div>
                          );
                        })
                      )}
                    </div>
                  )}
                </div>
              </div>

              <MarketTable
                rows={favorites?.items || []}
                lang={lang}
                emptyText={t.favoritesEmpty}
                favoriteIds={favoriteIds}
                onSelectItem={setInspectItemId}
                onToggleFavorite={handleToggleFavorite}
                onCopyName={(name) => notify(`${t.toastCopiedItem} ${name}`)}
              />
            </div>
          )}

          {tab === "portfolio" && (
            <PortfolioView
              data={portfolio}
              lang={lang}
              favoriteIds={favoriteIds}
              onRefresh={async () => {
                const pf = await api.portfolio(lang);
                setPortfolio(pf);
              }}
              onSelectItem={setInspectItemId}
              onCopyName={(name) => {
                navigator.clipboard?.writeText(name).catch(() => {});
                notify(`${t.toastCopiedItem} ${name}`);
              }}
              onToast={notify}
            />
          )}

          {tab === "search" && (
            <SearchChartsView
              lang={lang}
              since={sinceDate}
              favoriteIds={favoriteIds}
              onToggleFavorite={handleToggleFavorite}
              onToast={notify}
            />
          )}
        </main>

        <ConsoleDrawer
          lang={lang}
          open={consoleOpen}
          onToggleOpen={() => setConsoleOpen((v) => !v)}
          watchRunning={Boolean(status?.watch_running)}
          togglingWatch={togglingWatch}
          onToggleWatch={handleToggleConsole}
          onOpenExternalTerminal={async () => {
            try {
              const res = await api.launchWatchConsole(4, false);
              notify(res.message || t.toastConsoleStarted);
              refreshAll();
            } catch (err: any) {
              notify(err?.message || "Failed to open Terminal");
            }
          }}
        />
      </div>

      <ItemInspector
        itemId={inspectItemId}
        lang={lang}
        since={sinceDate}
        isFavorite={inspectItemId ? favoriteIds.has(inspectItemId) : false}
        onToggleFavorite={handleToggleFavorite}
        onClose={() => setInspectItemId(null)}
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

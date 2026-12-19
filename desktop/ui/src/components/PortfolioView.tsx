import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  Download,
  Edit3,
  History,
  Mail,
  Package,
  RefreshCw,
  Search,
  Settings,
  Wallet,
  X,
} from "lucide-react";
import { api } from "../api";
import { formatCopper, formatLocalShortDateTime, formatLocalTime } from "../format";
import { dict, Lang } from "../i18n";

interface Props {
  data: any;
  lang: Lang;
  favoriteIds: Set<number>;
  onRefresh: () => Promise<void>;
  onSelectItem: (itemId: number) => void;
  onCopyName: (name: string) => void;
  onToast: (msg: string) => void;
}

type PortfolioTab = "ah" | "trading" | "mail" | "bags" | "history" | "all";
type HistFilter = "all" | "buy" | "sell";

const QUALITY_COLORS: Record<string, string> = {
  POOR: "text-slate-400",
  COMMON: "text-slate-100",
  UNCOMMON: "text-emerald-400",
  RARE: "text-sky-400",
  EPIC: "text-purple-400",
  LEGENDARY: "text-amber-400",
};

function parseCopperInput(raw: string): number {
  const s = raw.trim().toLowerCase().replace(",", ".");
  if (!s) return 0;
  const gMatch = s.match(/(\d+(?:\.\d+)?)\s*[gг]/);
  const sMatch = s.match(/(\d+(?:\.\d+)?)\s*[sс]/);
  const cMatch = s.match(/(\d+(?:\.\d+)?)\s*[cм]/);
  if (gMatch || sMatch || cMatch) {
    const g = gMatch ? parseFloat(gMatch[1]) * 10000 : 0;
    const sv = sMatch ? parseFloat(sMatch[1]) * 100 : 0;
    const c = cMatch ? parseFloat(cMatch[1]) : 0;
    return Math.max(0, Math.round(g + sv + c));
  }
  const num = parseInt(s, 10);
  return Number.isFinite(num) && num > 0 ? num : 0;
}

function formatCopperPlain(copper: number): string {
  if (!copper || copper <= 0) return "";
  const g = Math.floor(copper / 10000);
  const s = Math.floor((copper % 10000) / 100);
  const c = copper % 100;
  const parts: string[] = [];
  if (g > 0) parts.push(`${g}g`);
  if (s > 0) parts.push(`${s}s`);
  if (c > 0 || parts.length === 0) parts.push(`${c}c`);
  return parts.join(" ");
}

export const PortfolioView: React.FC<Props> = ({
  data,
  lang,
  favoriteIds,
  onRefresh,
  onSelectItem,
  onCopyName,
  onToast,
}) => {
  const tr = dict[lang];
  const [wowDir, setWowDir] = useState<string>(
    data?.wow_dir || "/Applications/World of Warcraft/_forever_"
  );
  const [showSettings, setShowSettings] = useState<boolean>(!data?.has_saved_vars);
  const [installing, setInstalling] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editVal, setEditVal] = useState("");
  const [copiedId, setCopiedId] = useState<number | null>(null);

  // Default tab: "ah" (On Auction House)
  const [subTab, setSubTab] = useState<PortfolioTab>("ah");
  const [onlyUndercut, setOnlyUndercut] = useState(false);
  const [histFilter, setHistFilter] = useState<HistFilter>("all");
  const [histQuery, setHistQuery] = useState("");

  const summary = data?.summary || {
    cash_copper: 0,
    ah_value_copper: 0,
    inventory_value_copper: 0,
    total_net_worth_copper: 0,
    goal_copper: 2_000_000,
    goal_progress_pct: 0,
    undercut_count: 0,
    positions_count: 0,
  };

  const allPositions: any[] = data?.positions || [];
  const history = data?.history || {
    total_count: 0,
    max_limit: 2000,
    stats_24h: { bought_copper: 0, sold_copper: 0, realized_profit_copper: 0, count: 0 },
    stats_7d: { bought_copper: 0, sold_copper: 0, realized_profit_copper: 0, count: 0 },
    items: [],
  };

  const isTradingItem = (p: any) =>
    p.qty_ah > 0 || p.total_qty >= 5 || p.avg_buy_unit > 0 || favoriteIds.has(p.item_id);

  const counts = useMemo(
    () => ({
      ah: allPositions.filter((p) => p.qty_ah > 0).length,
      trading: allPositions.filter(isTradingItem).length,
      mail: allPositions.filter((p) => p.qty_mail > 0).length,
      bags: allPositions.filter((p) => p.qty_bags + p.qty_bank > 0).length,
      history: history.total_count || 0,
      all: allPositions.length,
    }),
    [allPositions, history.total_count, favoriteIds]
  );

  const positions = useMemo(() => {
    return allPositions.filter((p) => {
      if (subTab === "ah") {
        if (p.qty_ah <= 0) return false;
        if (onlyUndercut && !p.is_undercut) return false;
        return true;
      }
      if (subTab === "trading") return isTradingItem(p);
      if (subTab === "mail") return p.qty_mail > 0;
      if (subTab === "bags") return p.qty_bags + p.qty_bank > 0;
      return true;
    });
  }, [allPositions, subTab, onlyUndercut, favoriteIds]);

  const filteredHistory = useMemo(() => {
    const q = histQuery.trim().toLowerCase();
    return (history.items || []).filter((h: any) => {
      if (histFilter !== "all" && h.side !== histFilter) return false;
      if (q && !(h.name || "").toLowerCase().includes(q) && !String(h.item_id).includes(q)) {
        return false;
      }
      return true;
    });
  }, [history.items, histFilter, histQuery]);

  const handleInstall = async () => {
    setInstalling(true);
    try {
      const res = await api.installAddon(wowDir);
      if (res.ok) {
        onToast(`${tr.portAddonInstalledToast} (Interface: ${res.interface_version})`);
        await onRefresh();
      } else {
        onToast(res.error || "Install failed");
      }
    } catch (e: any) {
      onToast(e.message);
    } finally {
      setInstalling(false);
    }
  };

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      if (wowDir && wowDir !== data?.wow_dir) {
        await api.updatePortfolioSettings({ wow_dir: wowDir });
      }
      await onRefresh();
    } finally {
      setRefreshing(false);
    }
  };

  const saveCostBasis = async (itemId: number, rawVal?: string) => {
    const copper = parseCopperInput(rawVal !== undefined ? rawVal : editVal);
    await api.setCostBasis(itemId, copper);
    setEditingId(null);
    setEditVal("");
    onToast(tr.portSaved);
    await onRefresh();
  };

  const lastSyncStr = data?.last_sync_ts
    ? formatLocalTime(new Date(data.last_sync_ts * 1000).toISOString())
    : "—";

  const showAhCol = subTab === "ah" || subTab === "trading" || subTab === "all";
  const capPct = Math.min(100, Math.round(((history.total_count || 0) / (history.max_limit || 2000)) * 100));

  return (
    <div className="space-y-4">
      {/* Top Net Worth Summary Cards (Clickable!) */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
        <div className="bg-[#111520] border border-[#1f2536] rounded-xl p-4">
          <div className="text-[11px] uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Wallet className="w-3.5 h-3.5 text-emerald-400" />
            {tr.portCash}
          </div>
          <div className="text-xl font-mono font-bold text-emerald-400 mt-1">
            {formatCopper(summary.cash_copper)}
          </div>
        </div>

        <div
          onClick={() => {
            setSubTab("ah");
            if (summary.undercut_count > 0) setOnlyUndercut((prev) => !prev);
          }}
          className="bg-[#111520] border border-[#1f2536] hover:border-indigo-500/50 rounded-xl p-4 cursor-pointer transition"
        >
          <div className="text-[11px] uppercase tracking-wider text-slate-400 flex items-center justify-between">
            <span>{tr.portOnAh}</span>
            {summary.undercut_count > 0 && (
              <span className="px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-400 text-[10px] font-bold flex items-center gap-1">
                <AlertTriangle className="w-3 h-3" />
                {summary.undercut_count}
              </span>
            )}
          </div>
          <div className="text-xl font-mono font-bold text-indigo-300 mt-1">
            {formatCopper(summary.ah_value_copper)}
          </div>
        </div>

        <div
          onClick={() => setSubTab("bags")}
          className="bg-[#111520] border border-[#1f2536] hover:border-indigo-500/50 rounded-xl p-4 cursor-pointer transition"
        >
          <div className="text-[11px] uppercase tracking-wider text-slate-400 flex items-center justify-between">
            <span className="flex items-center gap-1.5">
              <Package className="w-3.5 h-3.5 text-amber-400" />
              {tr.portInBags}
            </span>
            {counts.mail > 0 && (
              <span
                onClick={(e) => {
                  e.stopPropagation();
                  setSubTab("mail");
                }}
                className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px] font-bold flex items-center gap-1"
              >
                <Mail className="w-3 h-3" />
                {counts.mail}
              </span>
            )}
          </div>
          <div className="text-xl font-mono font-bold text-amber-300 mt-1">
            {formatCopper(summary.inventory_value_copper)}
          </div>
        </div>

        <div className="bg-[#111520] border border-[#1f2536] rounded-xl p-4">
          <div className="text-[11px] uppercase tracking-wider text-slate-400 flex items-center justify-between">
            <span>{tr.portNetWorth}</span>
            <span className="font-mono text-indigo-300">
              {summary.goal_progress_pct}% / {formatCopper(summary.goal_copper)}
            </span>
          </div>
          <div className="text-xl font-mono font-bold text-white mt-1">
            {formatCopper(summary.total_net_worth_copper)}
          </div>
          <div className="w-full h-1.5 bg-[#1a2030] rounded-full overflow-hidden mt-2">
            <div
              className="h-full bg-gradient-to-r from-emerald-500 to-indigo-500 transition-all"
              style={{ width: `${Math.min(100, summary.goal_progress_pct)}%` }}
            />
          </div>
        </div>
      </div>

      {/* Collapsible Addon Sync Bar */}
      <div className="bg-[#111520] border border-[#1f2536] rounded-xl px-4 py-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span
              className={`w-2 h-2 rounded-full ${
                data?.has_saved_vars
                  ? "bg-emerald-400"
                  : data?.addon_installed
                  ? "bg-amber-400"
                  : "bg-slate-500"
              }`}
            />
            <span className="text-xs font-medium text-slate-200">
              {data?.has_saved_vars
                ? `${tr.portSyncOk}: ${lastSyncStr} (${(data.characters || []).join(", ")})`
                : data?.addon_installed
                ? tr.portWaitingReload
                : tr.portNotInstalled}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handleRefresh}
              disabled={refreshing}
              className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium bg-[#151925] border border-[#1f2536] hover:border-slate-500 text-slate-200 transition"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
              {tr.portRefresh}
            </button>
            <button
              onClick={() => setShowSettings((s) => !s)}
              title={tr.portSettings}
              className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium border transition ${
                showSettings
                  ? "bg-indigo-500/20 border-indigo-500/40 text-indigo-200"
                  : "bg-[#151925] border-[#1f2536] text-slate-400 hover:text-slate-200"
              }`}
            >
              <Settings className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {(showSettings || !data?.has_saved_vars) && (
          <div className="mt-2.5 pt-2.5 border-t border-[#1f2536] flex flex-wrap items-center gap-2">
            <span className="text-[11px] text-slate-400 whitespace-nowrap">{tr.portWowPath}:</span>
            <input
              type="text"
              value={wowDir}
              onChange={(e) => setWowDir(e.target.value)}
              className="flex-1 min-w-[240px] bg-[#151925] border border-[#1f2536] rounded-lg px-2.5 py-1 text-xs font-mono text-slate-200 focus:outline-none focus:border-indigo-500"
            />
            <button
              onClick={handleInstall}
              disabled={installing}
              className="flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-medium bg-indigo-500 hover:bg-indigo-400 text-white transition disabled:opacity-50"
            >
              <Download className="w-3.5 h-3.5" />
              {data?.addon_installed ? tr.portReinstallAddon : tr.portInstallAddon}
            </button>
          </div>
        )}
      </div>

      {/* Main Card with 6 UX Sub-tabs */}
      <div className="bg-[#111520] border border-[#1f2536] rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-[#1f2536] flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: "ah", label: tr.portFilterAh, count: counts.ah, undercut: summary.undercut_count },
                { id: "trading", label: tr.portFilterTrading, count: counts.trading },
                { id: "mail", label: tr.portFilterMail, count: counts.mail, amber: counts.mail > 0 },
                { id: "bags", label: tr.portFilterBags, count: counts.bags },
                { id: "history", label: tr.portFilterHistory, count: counts.history, icon: History },
                { id: "all", label: tr.portFilterAll, count: counts.all },
              ] as any[]
            ).map((btn) => {
              const active = subTab === btn.id;
              return (
                <button
                  key={btn.id}
                  onClick={() => {
                    setSubTab(btn.id as PortfolioTab);
                    if (btn.id !== "ah") setOnlyUndercut(false);
                  }}
                  className={`px-2.5 py-1.5 rounded-lg text-xs font-medium transition flex items-center gap-1.5 ${
                    active
                      ? "bg-indigo-500/20 text-indigo-200 border border-indigo-500/40"
                      : "bg-[#151925] text-slate-400 border border-[#1f2536] hover:text-slate-200"
                  }`}
                >
                  {btn.icon && <btn.icon className="w-3.5 h-3.5" />}
                  <span>{btn.label}</span>
                  <span
                    className={`font-mono text-[10px] px-1 rounded ${
                      btn.amber ? "bg-amber-500/20 text-amber-300" : "opacity-80"
                    }`}
                  >
                    {btn.count}
                  </span>
                  {btn.undercut > 0 && (
                    <span className="px-1 py-0.5 rounded bg-rose-500/20 text-rose-300 text-[10px] font-bold flex items-center gap-0.5">
                      <AlertTriangle className="w-2.5 h-2.5" />
                      {btn.undercut}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          {subTab === "ah" && summary.undercut_count > 0 && (
            <button
              onClick={() => setOnlyUndercut((v) => !v)}
              className={`px-2.5 py-1 rounded-lg text-xs font-medium border transition flex items-center gap-1.5 ${
                onlyUndercut
                  ? "bg-rose-500/20 text-rose-300 border-rose-500/40"
                  : "bg-[#151925] text-slate-400 border-[#1f2536] hover:text-rose-300"
              }`}
            >
              <AlertTriangle className="w-3 h-3" />
              {tr.portFilterUndercut} ({summary.undercut_count})
            </button>
          )}
        </div>

        {/* HISTORY TAB */}
        {subTab === "history" ? (
          <div>
            {/* 24h / 7d Realized Profit Strip + Memory Cap */}
            <div className="px-4 py-2.5 bg-[#151925]/70 border-b border-[#1f2536] flex flex-wrap items-center justify-between gap-3 text-xs">
              <div className="flex flex-wrap items-center gap-4 font-mono">
                <div className="flex items-center gap-2">
                  <span className="text-slate-400 font-sans font-semibold">24h:</span>
                  <span className="text-sky-300">
                    {tr.portHistBought}: {formatCopper(history.stats_24h.bought_copper)}
                  </span>
                  <span className="text-slate-600">·</span>
                  <span className="text-slate-200">
                    {tr.portHistSold}: {formatCopper(history.stats_24h.sold_copper)}
                  </span>
                  <span className="text-slate-600">·</span>
                  <span
                    className={
                      history.stats_24h.realized_profit_copper >= 0
                        ? "text-emerald-400 font-semibold"
                        : "text-rose-400 font-semibold"
                    }
                  >
                    {tr.portHistProfit}:{" "}
                    {history.stats_24h.realized_profit_copper >= 0 ? "+" : "-"}
                    {formatCopper(Math.abs(history.stats_24h.realized_profit_copper))}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-slate-400 font-sans font-semibold">7d:</span>
                  <span
                    className={
                      history.stats_7d.realized_profit_copper >= 0
                        ? "text-emerald-400 font-semibold"
                        : "text-rose-400 font-semibold"
                    }
                  >
                    {history.stats_7d.realized_profit_copper >= 0 ? "+" : "-"}
                    {formatCopper(Math.abs(history.stats_7d.realized_profit_copper))}
                  </span>
                </div>
              </div>

              <div
                title={tr.portHistLimitTip}
                className="flex items-center gap-2 text-[11px] font-mono text-slate-400"
              >
                <span className={capPct >= 90 ? "text-amber-400" : ""}>
                  {history.total_count} / {history.max_limit}
                </span>
                <div className="w-14 h-1.5 bg-[#1a2030] rounded-full overflow-hidden">
                  <div
                    className={`h-full ${capPct >= 90 ? "bg-amber-400" : "bg-indigo-400"}`}
                    style={{ width: `${Math.max(2, capPct)}%` }}
                  />
                </div>
              </div>
            </div>

            {/* History Filters */}
            <div className="px-4 py-2.5 border-b border-[#1f2536] flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5">
                {(
                  [
                    { id: "all", label: tr.portHistAll },
                    { id: "buy", label: tr.portHistBuy },
                    { id: "sell", label: tr.portHistSell },
                  ] as const
                ).map((f) => (
                  <button
                    key={f.id}
                    onClick={() => setHistFilter(f.id)}
                    className={`px-2.5 py-1 rounded-lg text-xs font-medium border transition ${
                      histFilter === f.id
                        ? f.id === "buy"
                          ? "bg-sky-500/20 text-sky-300 border-sky-500/40"
                          : f.id === "sell"
                          ? "bg-emerald-500/20 text-emerald-300 border-emerald-500/40"
                          : "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                        : "bg-[#151925] text-slate-400 border-[#1f2536] hover:text-slate-200"
                    }`}
                  >
                    {f.label}
                  </button>
                ))}
              </div>

              <div className="relative min-w-[200px]">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-2" />
                <input
                  type="text"
                  value={histQuery}
                  onChange={(e) => setHistQuery(e.target.value)}
                  placeholder={tr.portHistSearch}
                  className="w-full bg-[#151925] border border-[#1f2536] rounded-lg pl-8 pr-3 py-1 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                />
              </div>
            </div>

            {filteredHistory.length === 0 ? (
              <div className="p-8 text-center text-sm text-slate-400">{tr.portHistEmpty}</div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-[#1f2536] text-[11px] uppercase tracking-wider text-slate-400 bg-[#151925]/50">
                      <th className="py-2.5 px-4">{tr.portHistColTime}</th>
                      <th className="py-2.5 px-3">{tr.portHistColSide}</th>
                      <th className="py-2.5 px-3">{tr.colItem}</th>
                      <th className="py-2.5 px-3 text-right">{tr.portColQty}</th>
                      <th className="py-2.5 px-3 text-right">{tr.portHistColPrice}</th>
                      <th className="py-2.5 px-4 text-right">{tr.portHistColProfit}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1f2536]/60 text-xs">
                    {filteredHistory.map((h: any) => {
                      const qColor = QUALITY_COLORS[h.quality] || "text-slate-100";
                      const isBuy = h.side === "buy";
                      const dtStr = h.ts
                        ? formatLocalShortDateTime(new Date(h.ts * 1000).toISOString())
                        : "—";
                      return (
                        <tr
                          key={h.id}
                          onClick={() => h.item_id > 0 && onSelectItem(h.item_id)}
                          className="hover:bg-[#151925]/70 cursor-pointer transition"
                        >
                          <td className="py-2 px-4 font-mono text-slate-400 whitespace-nowrap">
                            {dtStr}
                          </td>
                          <td className="py-2 px-3">
                            <span
                              className={`px-2 py-0.5 rounded text-[10px] font-bold border ${
                                isBuy
                                  ? "bg-sky-500/15 text-sky-300 border-sky-500/30"
                                  : "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                              }`}
                            >
                              {isBuy ? tr.portHistBuy : tr.portHistSell}
                            </span>
                          </td>
                          <td className="py-2 px-3">
                            <div className="flex items-center gap-2">
                              {h.icon_url ? (
                                <img
                                  src={h.icon_url}
                                  alt=""
                                  className="w-6 h-6 rounded border border-[#1f2536] shrink-0"
                                  loading="lazy"
                                />
                              ) : (
                                <div className="w-6 h-6 rounded bg-[#1a2030] shrink-0" />
                              )}
                              <div className="min-w-0">
                                <div className={`font-medium truncate max-w-[220px] ${qColor}`}>
                                  {h.name}
                                </div>
                                <div className="text-[10px] text-slate-500">{h.character}</div>
                              </div>
                            </div>
                          </td>
                          <td className="py-2 px-3 text-right font-mono text-slate-200">
                            ×{h.qty}
                          </td>
                          <td className="py-2 px-3 text-right font-mono">
                            <div className="text-slate-100">{formatCopper(h.unit_price)}</div>
                            <div className="text-[10px] text-slate-500">
                              {formatCopper(h.total_copper)}
                            </div>
                          </td>
                          <td className="py-2 px-4 text-right font-mono">
                            {h.realized_profit_copper !== null &&
                            h.realized_profit_copper !== undefined ? (
                              <div>
                                <div
                                  className={`font-semibold ${
                                    h.realized_profit_copper >= 0
                                      ? "text-emerald-400"
                                      : "text-rose-400"
                                  }`}
                                >
                                  {h.realized_profit_copper >= 0 ? "+" : "-"}
                                  {formatCopper(Math.abs(h.realized_profit_copper))}
                                </div>
                                {h.realized_roi_pct !== null && (
                                  <div className="text-[10px] text-slate-400">
                                    {h.realized_roi_pct >= 0 ? "+" : ""}
                                    {h.realized_roi_pct.toFixed(1)}%
                                  </div>
                                )}
                              </div>
                            ) : (
                              <span className="text-slate-600">—</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : positions.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">{tr.portEmpty}</div>
        ) : (
          /* POSITIONS TABLE (6 clean columns — no horizontal scroll) */
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#1f2536] text-[11px] uppercase tracking-wider text-slate-400 bg-[#151925]/50">
                  <th className="py-2.5 px-4">{tr.colItem}</th>
                  <th className="py-2.5 px-3 text-right">{tr.portColQty}</th>
                  <th className="py-2.5 px-3 text-right">{tr.portColBought}</th>
                  <th className="py-2.5 px-3 text-right">{tr.portColSold}</th>
                  <th className="py-2.5 px-3 text-right">
                    {showAhCol ? tr.portColMyAh : tr.portColMarket}
                  </th>
                  <th className="py-2.5 px-4 text-right">{tr.portColPnl}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1f2536]/60 text-xs">
                {positions.map((pos) => {
                  const qColor = QUALITY_COLORS[pos.quality] || "text-slate-100";
                  const isEditing = editingId === pos.item_id;
                  const pnlPos = pos.unrealized_profit_copper >= 0;

                  // Contextual primary qty for the active tab
                  const primaryQty =
                    subTab === "ah"
                      ? pos.qty_ah
                      : subTab === "mail"
                      ? pos.qty_mail
                      : subTab === "bags"
                      ? pos.qty_bags + pos.qty_bank
                      : pos.total_qty;

                  return (
                    <tr
                      key={pos.item_id}
                      onClick={() => onSelectItem(pos.item_id)}
                      className={`hover:bg-[#151925]/70 cursor-pointer transition ${
                        pos.is_undercut && showAhCol ? "bg-rose-500/5" : ""
                      }`}
                    >
                      {/* 1. Item */}
                      <td className="py-2.5 px-4">
                        <div className="flex items-center gap-2.5">
                          {pos.icon_url ? (
                            <img
                              src={pos.icon_url}
                              alt=""
                              className="w-7 h-7 rounded border border-[#1f2536] shrink-0"
                              loading="lazy"
                            />
                          ) : (
                            <div className="w-7 h-7 rounded bg-[#1a2030] border border-[#1f2536] shrink-0" />
                          )}
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              <span className={`font-medium truncate max-w-[220px] ${qColor}`}>
                                {pos.name}
                              </span>
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onCopyName(pos.name);
                                  setCopiedId(pos.item_id);
                                  setTimeout(() => setCopiedId(null), 1200);
                                }}
                                title={tr.tipCopyName}
                                className="p-0.5 rounded text-slate-500 hover:text-indigo-300 transition"
                              >
                                {copiedId === pos.item_id ? (
                                  <Check className="w-3 h-3 text-emerald-400" />
                                ) : (
                                  <Copy className="w-3 h-3" />
                                )}
                              </button>
                              {pos.is_1c_deposit && (
                                <span className="px-1 py-0.5 text-[10px] rounded bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 font-mono">
                                  {tr.badge1c}
                                </span>
                              )}
                            </div>
                            <div className="text-[10px] text-slate-500 font-mono">
                              #{pos.item_id}
                              {pos.category ? ` · ${pos.category}` : ""}
                            </div>
                          </div>
                        </div>
                      </td>

                      {/* 2. Contextual Qty */}
                      <td className="py-2.5 px-3 text-right font-mono">
                        <div className="text-white font-semibold">{primaryQty}</div>
                        <div className="text-[10px] text-slate-400">
                          {pos.total_qty > primaryQty && (
                            <span className="text-slate-300 mr-1">
                              {lang === "ru" ? "Всего:" : "Tot:"}
                              {pos.total_qty} ·
                            </span>
                          )}
                          {subTab !== "ah" && pos.qty_ah > 0 && `AH:${pos.qty_ah} `}
                          {subTab !== "bags" && pos.qty_bags > 0 && `Bag:${pos.qty_bags} `}
                          {pos.qty_bank > 0 && `Bank:${pos.qty_bank} `}
                          {subTab !== "mail" && pos.qty_mail > 0 && `Mail:${pos.qty_mail}`}
                        </div>
                      </td>

                      {/* 3. Bought (+ Breakeven subline + ergonomic inline edit) */}
                      <td
                        className="py-2.5 px-3 text-right font-mono"
                        onClick={(e) => e.stopPropagation()}
                      >
                        {isEditing ? (
                          <div className="flex items-center justify-end gap-1">
                            <input
                              type="text"
                              autoFocus
                              value={editVal}
                              placeholder="1s 20c"
                              onFocus={(e) => e.target.select()}
                              onChange={(e) => setEditVal(e.target.value)}
                              onBlur={() => saveCostBasis(pos.item_id)}
                              onKeyDown={(e) => {
                                if (e.key === "Enter") saveCostBasis(pos.item_id);
                                if (e.key === "Escape") setEditingId(null);
                              }}
                              className="w-20 bg-[#151925] border border-indigo-500 rounded px-1.5 py-0.5 text-xs text-right text-white focus:outline-none"
                            />
                          </div>
                        ) : (
                          <div>
                            <div className="inline-flex items-center justify-end gap-1">
                              <button
                                onClick={() => {
                                  setEditingId(pos.item_id);
                                  setEditVal(formatCopperPlain(pos.avg_buy_unit));
                                }}
                                title={tr.portEditCost}
                                className="inline-flex items-center gap-1 text-slate-200 hover:text-indigo-300 transition"
                              >
                                <span>
                                  {pos.avg_buy_unit > 0 ? formatCopper(pos.avg_buy_unit) : "—"}
                                </span>
                                <Edit3 className="w-3 h-3 text-slate-500" />
                              </button>
                              {pos.cost_source === "manual" && (
                                <button
                                  onClick={() => saveCostBasis(pos.item_id, "0")}
                                  title={tr.portResetManual}
                                  className="text-slate-500 hover:text-rose-400 transition"
                                >
                                  <X className="w-3 h-3" />
                                </button>
                              )}
                            </div>
                            {pos.breakeven_unit > 0 && (
                              <div className="text-[10px] text-slate-500">
                                {tr.portBreakevenShort}: {formatCopper(pos.breakeven_unit)}
                              </div>
                            )}
                          </div>
                        )}
                      </td>

                      {/* 4. Sold (last sell + avg N×) */}
                      <td className="py-2.5 px-3 text-right font-mono">
                        {pos.last_sell_unit > 0 ? (
                          <div>
                            <div className="text-emerald-300">
                              {formatCopper(pos.last_sell_unit)}
                            </div>
                            {pos.sell_count >= 2 && (
                              <div className="text-[10px] text-slate-400">
                                {tr.portAvgShort} {formatCopper(pos.avg_sell_unit)} ({pos.sell_count}×)
                              </div>
                            )}
                          </div>
                        ) : (
                          <span className="text-slate-600">—</span>
                        )}
                      </td>

                      {/* 5. My Lot / Market */}
                      <td className="py-2.5 px-3 text-right font-mono">
                        <div className="flex items-center justify-end gap-1.5">
                          {showAhCol &&
                            (pos.is_undercut ? (
                              <span className="px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-400 text-[10px] font-bold">
                                {tr.portUndercutBadge}
                              </span>
                            ) : pos.qty_ah > 0 ? (
                              <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-400 text-[10px] font-bold">
                                {tr.portTopBadge}
                              </span>
                            ) : null)}
                          <span className="text-slate-100">
                            {pos.market_min_unit > 0 ? formatCopper(pos.market_min_unit) : "—"}
                          </span>
                        </div>
                        {showAhCol && pos.my_ah_min_unit > 0 && (
                          <div className="text-[10px] text-slate-400">
                            {lang === "ru" ? "Мой:" : "Mine:"} {formatCopper(pos.my_ah_min_unit)}
                            {pos.is_undercut && pos.undercut_diff_copper > 0 && (
                              <span className="text-rose-400 ml-1">
                                (+{formatCopper(pos.undercut_diff_copper)})
                              </span>
                            )}
                          </div>
                        )}
                      </td>

                      {/* 6. Profit / ROI */}
                      <td className="py-2.5 px-4 text-right font-mono">
                        {pos.avg_buy_unit > 0 && pos.market_min_unit > 0 ? (
                          <div>
                            <div
                              className={`font-semibold ${
                                pnlPos ? "text-emerald-400" : "text-rose-400"
                              }`}
                            >
                              {pnlPos ? "+" : "-"}
                              {formatCopper(Math.abs(pos.unrealized_profit_copper))}
                            </div>
                            <div
                              className={`text-[10px] ${
                                pnlPos ? "text-emerald-400/80" : "text-rose-400/80"
                              }`}
                            >
                              {pnlPos ? "+" : ""}
                              {pos.unrealized_roi_pct.toFixed(1)}%
                            </div>
                          </div>
                        ) : (
                          <span className="text-slate-500">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};

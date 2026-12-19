import React, { useState } from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  Download,
  Edit3,
  Package,
  RefreshCw,
  Wallet,
} from "lucide-react";
import { api } from "../api";
import { formatCopper, formatLocalTime } from "../format";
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

type PortfolioFilter = "trading" | "ah" | "undercut" | "stock" | "all";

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
  // Support "1g 20s 5c", "1s 20c", "2.5s", or plain integer copper "120"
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
  const [wowDir, setWowDir] = useState<string>(data?.wow_dir || "/Applications/World of Warcraft/_forever_");
  const [installing, setInstalling] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editVal, setEditVal] = useState("");
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [filter, setFilter] = useState<PortfolioFilter>("trading");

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
  const isTradingItem = (p: any) =>
    p.qty_ah > 0 || p.total_qty >= 5 || p.avg_buy_unit > 0 || favoriteIds.has(p.item_id);

  const filterCounts = {
    trading: allPositions.filter(isTradingItem).length,
    ah: allPositions.filter((p) => p.qty_ah > 0).length,
    undercut: allPositions.filter((p) => p.is_undercut).length,
    stock: allPositions.filter((p) => p.qty_bags + p.qty_bank + p.qty_mail > 0).length,
    all: allPositions.length,
  };

  const positions = allPositions.filter((p) => {
    if (filter === "trading") return isTradingItem(p);
    if (filter === "ah") return p.qty_ah > 0;
    if (filter === "undercut") return Boolean(p.is_undercut);
    if (filter === "stock") return p.qty_bags + p.qty_bank + p.qty_mail > 0;
    return true;
  });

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

  const saveCostBasis = async (itemId: number) => {
    const copper = parseCopperInput(editVal);
    await api.setCostBasis(itemId, copper);
    setEditingId(null);
    setEditVal("");
    onToast(tr.portSaved);
    await onRefresh();
  };

  const lastSyncStr = data?.last_sync_ts
    ? formatLocalTime(new Date(data.last_sync_ts * 1000).toISOString())
    : "—";

  return (
    <div className="space-y-4">
      {/* Top Net Worth Summary Cards */}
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

        <div className="bg-[#111520] border border-[#1f2536] rounded-xl p-4">
          <div className="text-[11px] uppercase tracking-wider text-slate-400 flex items-center justify-between">
            <span>{tr.portOnAh}</span>
            {summary.undercut_count > 0 && (
              <span className="px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-400 text-[10px] font-bold flex items-center gap-1">
                <AlertTriangle className="w-3 h-3" />
                {tr.portUndercuts}: {summary.undercut_count}
              </span>
            )}
          </div>
          <div className="text-xl font-mono font-bold text-indigo-300 mt-1">
            {formatCopper(summary.ah_value_copper)}
          </div>
        </div>

        <div className="bg-[#111520] border border-[#1f2536] rounded-xl p-4">
          <div className="text-[11px] uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Package className="w-3.5 h-3.5 text-amber-400" />
            {tr.portInBags}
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

      {/* Addon Setup & Sync Control Bar */}
      <div className="bg-[#111520] border border-[#1f2536] rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex-1 min-w-[260px]">
          <div className="flex items-center gap-2 mb-1.5">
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
            <span className="text-[11px] text-slate-400 whitespace-nowrap">{tr.portWowPath}:</span>
            <input
              type="text"
              value={wowDir}
              onChange={(e) => setWowDir(e.target.value)}
              className="flex-1 bg-[#151925] border border-[#1f2536] rounded-lg px-2.5 py-1 text-xs font-mono text-slate-200 focus:outline-none focus:border-indigo-500"
            />
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={handleInstall}
            disabled={installing}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-indigo-500 hover:bg-indigo-400 text-white transition disabled:opacity-50"
          >
            <Download className="w-3.5 h-3.5" />
            {data?.addon_installed ? tr.portReinstallAddon : tr.portInstallAddon}
          </button>
          <button
            onClick={handleRefresh}
            disabled={refreshing}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-[#151925] border border-[#1f2536] hover:border-slate-500 text-slate-200 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
            {tr.portRefresh}
          </button>
        </div>
      </div>

      {/* Positions Table */}
      <div className="bg-[#111520] border border-[#1f2536] rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-[#1f2536] flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-white">
              {tr.portTitle} ({positions.length})
            </h2>
            <p className="text-xs text-slate-400">{tr.portSub}</p>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {(
              [
                { id: "trading", label: tr.portFilterTrading, count: filterCounts.trading },
                { id: "ah", label: tr.portFilterAh, count: filterCounts.ah },
                { id: "undercut", label: tr.portFilterUndercut, count: filterCounts.undercut },
                { id: "stock", label: tr.portFilterStock, count: filterCounts.stock },
                { id: "all", label: tr.portFilterAll, count: filterCounts.all },
              ] as const
            ).map((btn) => {
              const active = filter === btn.id;
              return (
                <button
                  key={btn.id}
                  onClick={() => setFilter(btn.id)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-medium transition flex items-center gap-1.5 ${
                    active
                      ? btn.id === "undercut"
                        ? "bg-rose-500/20 text-rose-300 border border-rose-500/40"
                        : "bg-indigo-500/20 text-indigo-200 border border-indigo-500/40"
                      : "bg-[#151925] text-slate-400 border border-[#1f2536] hover:text-slate-200"
                  }`}
                >
                  <span>{btn.label}</span>
                  <span className="font-mono text-[10px] opacity-80">{btn.count}</span>
                </button>
              );
            })}
          </div>
        </div>

        {positions.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">{tr.portEmpty}</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[#1f2536] text-[11px] uppercase tracking-wider text-slate-400 bg-[#151925]/50">
                  <th className="py-2.5 px-4">{tr.colItem}</th>
                  <th className="py-2.5 px-3 text-right">{tr.portColQty}</th>
                  <th className="py-2.5 px-3 text-right">{tr.portColAvgBuy}</th>
                  <th className="py-2.5 px-3 text-right">{tr.portColMyAh}</th>
                  <th className="py-2.5 px-3 text-right">{tr.portColBreakeven}</th>
                  <th className="py-2.5 px-4 text-right">{tr.portColPnl}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60 text-xs">
                {positions.map((pos) => {
                  const qColor = QUALITY_COLORS[pos.quality] || "text-slate-100";
                  const isEditing = editingId === pos.item_id;
                  const pnlPos = pos.unrealized_profit_copper >= 0;
                  return (
                    <tr
                      key={pos.item_id}
                      onClick={() => onSelectItem(pos.item_id)}
                      className={`hover:bg-[#151925]/70 cursor-pointer transition ${
                        pos.is_undercut ? "bg-rose-500/5" : ""
                      }`}
                    >
                      <td className="py-2.5 px-4">
                        <div className="flex items-center gap-2.5">
                          {pos.icon_url ? (
                            <img
                              src={pos.icon_url}
                              alt=""
                              className="w-7 h-7 rounded border border-[#1f2536]/80 shrink-0"
                              loading="lazy"
                            />
                          ) : (
                            <div className="w-7 h-7 rounded bg-[#1a2030] border border-[#1f2536]/60 shrink-0" />
                          )}
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              <span className={`font-medium truncate max-w-[240px] ${qColor}`}>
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
                            <div className="text-[11px] text-slate-500 font-mono">
                              #{pos.item_id}
                              {pos.category ? ` · ${pos.category}` : ""}
                            </div>
                          </div>
                        </div>
                      </td>

                      <td className="py-2.5 px-3 text-right font-mono">
                        <div className="text-white font-semibold">{pos.total_qty}</div>
                        <div className="text-[10px] text-slate-400">
                          {pos.qty_ah > 0 && `AH:${pos.qty_ah} `}
                          {pos.qty_bags > 0 && `Bag:${pos.qty_bags} `}
                          {pos.qty_bank > 0 && `Bank:${pos.qty_bank} `}
                          {pos.qty_mail > 0 && `Mail:${pos.qty_mail}`}
                        </div>
                      </td>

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
                              onChange={(e) => setEditVal(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === "Enter") saveCostBasis(pos.item_id);
                                if (e.key === "Escape") setEditingId(null);
                              }}
                              className="w-20 bg-[#151925] border border-indigo-500 rounded px-1.5 py-0.5 text-xs text-right text-white focus:outline-none"
                            />
                            <button
                              onClick={() => saveCostBasis(pos.item_id)}
                              className="p-1 rounded bg-indigo-500 text-white"
                            >
                              <Check className="w-3 h-3" />
                            </button>
                          </div>
                        ) : (
                          <button
                            onClick={() => {
                              setEditingId(pos.item_id);
                              setEditVal(pos.avg_buy_unit > 0 ? String(pos.avg_buy_unit) : "");
                            }}
                            title={tr.portEditCost}
                            className="inline-flex items-center gap-1 text-slate-200 hover:text-indigo-300 transition"
                          >
                            <span>{pos.avg_buy_unit > 0 ? formatCopper(pos.avg_buy_unit) : "—"}</span>
                            <Edit3 className="w-3 h-3 text-slate-500" />
                          </button>
                        )}
                      </td>

                      <td className="py-2.5 px-3 text-right font-mono">
                        <div className="flex items-center justify-end gap-1.5">
                          {pos.is_undercut ? (
                            <span className="px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-400 text-[10px] font-bold">
                              {tr.portUndercutBadge}
                            </span>
                          ) : pos.qty_ah > 0 ? (
                            <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-400 text-[10px] font-bold">
                              {tr.portTopBadge}
                            </span>
                          ) : null}
                          <span className="text-slate-100">
                            {pos.market_min_unit > 0 ? formatCopper(pos.market_min_unit) : "—"}
                          </span>
                        </div>
                        {pos.my_ah_min_unit > 0 && (
                          <div className="text-[10px] text-slate-400">
                            {lang === "ru" ? "Мой:" : "Mine:"} {formatCopper(pos.my_ah_min_unit)}
                          </div>
                        )}
                      </td>

                      <td className="py-2.5 px-3 text-right font-mono text-slate-300">
                        {pos.breakeven_unit > 0 ? formatCopper(pos.breakeven_unit) : "—"}
                      </td>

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

import React, { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, Check, Copy, Star } from "lucide-react";
import { formatCopper, formatVol } from "../format";
import { dict, Lang } from "../i18n";
import { InfoTip } from "./InfoTip";

export interface UnifiedRow {
  item_id: number;
  name: string;
  icon_url?: string;
  quality?: string;
  category?: string;
  is_1c_deposit: boolean;
  current_min: number;
  qty_at_min?: number;
  target_price: number;
  min_p05: number;
  median_hist: number;
  max_p95: number;
  range_position_pct: number;
  zone: string;
  wall_cost: number;
  wall_qty: number;
  wall_hours: number;
  roi_pct: number;
  est_daily_vol: number;
  confidence?: string;
  flip_type?: string;
  recommended_qty?: number;
  total_cost?: number;
  anomaly_type?: string;
  anomaly_metric?: string;
}

const QUALITY_TEXT: Record<string, string> = {
  POOR: "text-slate-400",
  COMMON: "text-white",
  UNCOMMON: "text-emerald-400",
  RARE: "text-sky-400",
  EPIC: "text-purple-400",
  LEGENDARY: "text-amber-400",
};

const QUALITY_BORDER: Record<string, string> = {
  POOR: "border-slate-500/40",
  COMMON: "border-slate-500/40",
  UNCOMMON: "border-emerald-500/60",
  RARE: "border-sky-500/60",
  EPIC: "border-purple-500/60",
  LEGENDARY: "border-amber-500/70",
};

type SortKey =
  | "name"
  | "current_min"
  | "target_price"
  | "median_hist"
  | "range_position_pct"
  | "wall_cost"
  | "roi_pct"
  | "est_daily_vol"
  | "favorite";

type SortDir = "asc" | "desc";

const DEFAULT_DIR: Record<SortKey, SortDir> = {
  name: "asc",
  current_min: "asc",
  target_price: "desc",
  median_hist: "desc",
  range_position_pct: "asc",
  wall_cost: "asc",
  roi_pct: "desc",
  est_daily_vol: "desc",
  favorite: "desc",
};

interface Props {
  rows: UnifiedRow[];
  lang: Lang;
  emptyText: string;
  favoriteIds: Set<number>;
  onSelectItem: (itemId: number) => void;
  onToggleFavorite: (itemId: number) => void;
  onCopyName?: (name: string) => void;
}

export const MarketTable: React.FC<Props> = ({
  rows,
  lang,
  emptyText,
  favoriteIds,
  onSelectItem,
  onToggleFavorite,
  onCopyName,
}) => {
  const t = dict[lang];
  const [sortKey, setSortKey] = useState<SortKey | null>(null);
  const [sortDir, setSortDir] = useState<SortDir>("desc");
  const [activeCategory, setActiveCategory] = useState<string>("");
  const [copiedId, setCopiedId] = useState<number | null>(null);

  const categories = useMemo(() => {
    const counts = new Map<string, number>();
    for (const r of rows) {
      if (r.category) {
        counts.set(r.category, (counts.get(r.category) || 0) + 1);
      }
    }
    return Array.from(counts.entries()).sort((a, b) => b[1] - a[1]);
  }, [rows]);

  const handleSort = (key: SortKey) => {
    if (sortKey !== key) {
      setSortKey(key);
      setSortDir(DEFAULT_DIR[key]);
      return;
    }
    const firstDir = DEFAULT_DIR[key];
    if (sortDir === firstDir) {
      setSortDir(firstDir === "asc" ? "desc" : "asc");
    } else {
      setSortKey(null);
    }
  };

  const handleCopy = (e: React.MouseEvent, item: UnifiedRow) => {
    e.stopPropagation();
    navigator.clipboard.writeText(item.name);
    setCopiedId(item.item_id);
    setTimeout(() => setCopiedId((prev) => (prev === item.item_id ? null : prev)), 1200);
    onCopyName?.(item.name);
  };

  const filteredAndSorted = useMemo(() => {
    const base = activeCategory
      ? rows.filter((r) => r.category === activeCategory)
      : rows;
    if (!sortKey) return base;
    const copy = [...base];
    const mult = sortDir === "asc" ? 1 : -1;
    copy.sort((a, b) => {
      if (sortKey === "name") {
        return a.name.localeCompare(b.name, lang === "ru" ? "ru" : "en") * mult;
      }
      if (sortKey === "favorite") {
        const fa = favoriteIds.has(a.item_id) ? 1 : 0;
        const fb = favoriteIds.has(b.item_id) ? 1 : 0;
        return (fa - fb) * mult;
      }
      const va = Number(a[sortKey] ?? 0);
      const vb = Number(b[sortKey] ?? 0);
      return (va - vb) * mult;
    });
    return copy;
  }, [rows, activeCategory, sortKey, sortDir, lang, favoriteIds]);

  const zoneLabel = (zone: string) => {
    if (zone === "ACCUMULATE") return t.zoneAccumulate;
    if (zone === "SELL_ZONE") return t.zoneSell;
    return t.zoneFair;
  };

  const renderSortHeader = (
    key: SortKey,
    label: string,
    align: "left" | "right" | "center",
    tip?: string
  ) => {
    const active = sortKey === key;
    const justify =
      align === "right" ? "justify-end" : align === "center" ? "justify-center" : "justify-start";
    return (
      <div className={`inline-flex items-center gap-1 ${justify}`}>
        <button
          type="button"
          onClick={() => handleSort(key)}
          className={`inline-flex items-center gap-1 uppercase transition hover:text-indigo-200 ${
            active ? "text-indigo-300 font-semibold" : "text-slate-400"
          }`}
        >
          <span>{label}</span>
          {active ? (
            sortDir === "asc" ? (
              <ArrowUp className="h-3 w-3 text-indigo-400" />
            ) : (
              <ArrowDown className="h-3 w-3 text-indigo-400" />
            )
          ) : (
            <ArrowUpDown className="h-3 w-3 opacity-35" />
          )}
        </button>
        {tip && <InfoTip text={tip} />}
      </div>
    );
  };

  return (
    <div className="space-y-3">
      {/* Category Filter Chips (auto-shown when 2+ Blizzard categories exist) */}
      {categories.length >= 2 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <button
            onClick={() => setActiveCategory("")}
            className={`rounded-lg border px-2.5 py-1 font-medium transition ${
              activeCategory === ""
                ? "border-indigo-500/40 bg-indigo-500/20 text-indigo-200"
                : "border-[#23293a] bg-[#111520] text-slate-400 hover:text-slate-200"
            }`}
          >
            {t.catAll} ({rows.length})
          </button>
          {categories.map(([cat, count]) => (
            <button
              key={cat}
              onClick={() => setActiveCategory((prev) => (prev === cat ? "" : cat))}
              className={`rounded-lg border px-2.5 py-1 font-medium transition ${
                activeCategory === cat
                  ? "border-indigo-500/40 bg-indigo-500/20 text-indigo-200"
                  : "border-[#23293a] bg-[#111520] text-slate-400 hover:text-slate-200"
              }`}
            >
              {cat} ({count})
            </button>
          ))}
        </div>
      )}

      <div className="rounded-2xl border border-[#1f2536] bg-[#111520] overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-[#1f2536] bg-[#0e1118] text-[11px] uppercase text-slate-400 select-none">
            <tr>
              <th className="px-4 py-3">{renderSortHeader("name", t.colItem, "left")}</th>
              <th className="px-3 py-3 text-right">
                {renderSortHeader("current_min", t.colNowMin, "right", t.tipBuy)}
              </th>
              <th className="px-3 py-3 text-right">
                {renderSortHeader("target_price", t.colTarget, "right", t.tipTarget)}
              </th>
              <th className="px-3 py-3 text-right">
                {renderSortHeader("median_hist", t.colRange, "right", t.tipRange)}
              </th>
              <th className="px-3 py-3 w-36">
                {renderSortHeader("range_position_pct", t.colBandPos, "left", t.tipBandPos)}
              </th>
              <th className="px-3 py-3 text-right">
                {renderSortHeader("wall_cost", t.colWall, "right", t.tipWall)}
              </th>
              <th className="px-3 py-3 text-right">
                {renderSortHeader("roi_pct", t.colRoi, "right", t.tipRoi)}
              </th>
              <th className="px-3 py-3 text-right">
                {renderSortHeader("est_daily_vol", t.colVol, "right", t.tipVol)}
              </th>
              <th className="px-3 py-3 text-center">
                {renderSortHeader("favorite", t.colFav, "center", t.tipFav)}
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1a2030]">
            {filteredAndSorted.length === 0 ? (
              <tr>
                <td colSpan={9} className="px-4 py-10 text-center text-slate-500">
                  {emptyText}
                </td>
              </tr>
            ) : (
              filteredAndSorted.map((item) => {
                const isFav = favoriteIds.has(item.item_id);
                const roi = Number(item.roi_pct || 0);
                const qKey = (item.quality || "COMMON").toUpperCase();
                const nameColor = QUALITY_TEXT[qKey] || "text-white";
                const borderColor = QUALITY_BORDER[qKey] || "border-slate-600/40";
                const isCopied = copiedId === item.item_id;

                return (
                  <tr
                    key={item.item_id}
                    onClick={() => onSelectItem(item.item_id)}
                    className="group cursor-pointer hover:bg-[#171c2b] transition"
                  >
                    <td className="px-4 py-2.5 font-medium">
                      <div className="flex items-center gap-2.5">
                        {item.icon_url ? (
                          <img
                            src={item.icon_url}
                            alt=""
                            loading="lazy"
                            className={`h-7 w-7 shrink-0 rounded-md border ${borderColor} bg-[#0b0d12] object-cover`}
                          />
                        ) : (
                          <div
                            className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-md border ${borderColor} bg-[#181d2c] font-mono text-[9px] text-slate-500`}
                          >
                            AH
                          </div>
                        )}
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className={`truncate max-w-[210px] ${nameColor}`}>
                              {item.name}
                            </span>
                            <button
                              type="button"
                              onClick={(e) => handleCopy(e, item)}
                              className={`shrink-0 rounded p-1 transition ${
                                isCopied
                                  ? "bg-emerald-500/20 text-emerald-300"
                                  : "text-slate-500 opacity-60 hover:bg-[#232a3e] hover:text-white group-hover:opacity-100"
                              }`}
                              title={t.tipCopyName}
                            >
                              {isCopied ? (
                                <Check className="h-3 w-3" />
                              ) : (
                                <Copy className="h-3 w-3" />
                              )}
                            </button>
                            {item.is_1c_deposit && (
                              <span className="shrink-0 rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300 border border-emerald-500/25">
                                {t.badge1c}
                              </span>
                            )}
                            {item.confidence && (
                              <span
                                className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                                  item.confidence === "HIGH"
                                    ? "bg-emerald-500/20 text-emerald-300"
                                    : "bg-amber-500/20 text-amber-300"
                                }`}
                              >
                                {item.confidence}
                              </span>
                            )}
                            {item.anomaly_type && (
                              <span
                                className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold border ${
                                  item.anomaly_type === "BELOW_VENDOR"
                                    ? "bg-emerald-500/20 text-emerald-200 border-emerald-500/40"
                                    : item.anomaly_type === "SUPPLY_DRAIN"
                                      ? "bg-amber-500/20 text-amber-200 border-amber-500/40"
                                      : item.anomaly_type === "AIR_POCKET"
                                        ? "bg-sky-500/20 text-sky-200 border-sky-500/40"
                                        : "bg-rose-500/20 text-rose-200 border-rose-500/40"
                                }`}
                              >
                                {item.anomaly_type === "BELOW_VENDOR"
                                  ? t.anomBelowVendor
                                  : item.anomaly_type === "SUPPLY_DRAIN"
                                    ? t.anomSupplyDrain
                                    : item.anomaly_type === "AIR_POCKET"
                                      ? t.anomAirPocket
                                      : t.anomPump}
                                {item.anomaly_metric ? ` ${item.anomaly_metric}` : ""}
                              </span>
                            )}
                          </div>
                          <div className="mt-0.5 font-mono text-[10px] text-slate-500">
                            #{item.item_id} · {item.qty_at_min ?? 0} {t.qtyShort}
                            {item.category ? ` · ${item.category}` : ""}
                          </div>
                        </div>
                      </div>
                    </td>

                    <td className="px-3 py-2.5 text-right font-mono font-semibold text-emerald-300">
                      {formatCopper(item.current_min)}
                    </td>

                    <td className="px-3 py-2.5 text-right font-mono font-semibold text-white">
                      {formatCopper(item.target_price)}
                    </td>

                    <td className="px-3 py-2.5 text-right font-mono text-[11px] whitespace-nowrap">
                      <span className="text-slate-400">{formatCopper(item.min_p05)}</span>
                      <span className="mx-1 text-slate-600">/</span>
                      <span className="text-indigo-300">{formatCopper(item.median_hist)}</span>
                      <span className="mx-1 text-slate-600">/</span>
                      <span className="text-amber-300">{formatCopper(item.max_p95)}</span>
                    </td>

                    <td className="px-3 py-2.5">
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
                          {zoneLabel(item.zone)}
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

                    <td className="px-3 py-2.5 text-right font-mono text-slate-300 whitespace-nowrap">
                      <div>{formatCopper(item.wall_cost)}</div>
                      <div className="text-[10px] text-slate-500">
                        {item.wall_qty} · ~{Number(item.wall_hours || 0).toFixed(1)}
                        {t.hoursUnit}
                      </div>
                    </td>

                    <td
                      className={`px-3 py-2.5 text-right font-mono font-semibold whitespace-nowrap ${
                        roi >= 20
                          ? "text-emerald-400"
                          : roi < 0
                            ? "text-rose-400"
                            : "text-slate-300"
                      }`}
                    >
                      {roi > 0 ? `+${roi.toFixed(1)}%` : `${roi.toFixed(1)}%`}
                    </td>

                    <td className="px-3 py-2.5 text-right font-mono text-slate-300 whitespace-nowrap">
                      {formatVol(item.est_daily_vol, lang)}
                    </td>

                    <td
                      className="px-3 py-2.5 text-center"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <button
                        onClick={() => onToggleFavorite(item.item_id)}
                        className={`rounded-lg p-1.5 transition ${
                          isFav
                            ? "bg-amber-500/20 text-amber-300 hover:bg-amber-500/30"
                            : "bg-[#191f2e] text-slate-500 hover:text-amber-300"
                        }`}
                        title={t.tipFav}
                      >
                        <Star className="h-3.5 w-3.5" fill={isFav ? "currentColor" : "none"} />
                      </button>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};

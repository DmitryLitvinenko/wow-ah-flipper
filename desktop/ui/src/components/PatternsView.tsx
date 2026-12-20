import React, { useMemo, useState } from "react";
import { Check, Clock, Copy, Repeat, Sparkles, Star } from "lucide-react";
import { formatCopper, formatVol } from "../format";
import { dict, Lang } from "../i18n";
import { ItemIcon } from "./ItemIcon";

interface Props {
  data: any;
  lang: Lang;
  favoriteIds: Set<number>;
  onSelectItem: (itemId: number) => void;
  onToggleFavorite: (itemId: number) => void;
  onCopyName: (name: string) => void;
}

const QUALITY_COLORS: Record<string, string> = {
  POOR: "text-slate-400",
  COMMON: "text-slate-100",
  UNCOMMON: "text-emerald-400",
  RARE: "text-sky-400",
  EPIC: "text-purple-400",
  LEGENDARY: "text-amber-400",
};

export const PatternsView: React.FC<Props> = ({
  data,
  lang,
  favoriteIds,
  onSelectItem,
  onToggleFavorite,
  onCopyName,
}) => {
  const tr = dict[lang];
  const [typeFilter, setTypeFilter] = useState<string>("");
  const [buyNowOnly, setBuyNowOnly] = useState<boolean>(false);
  const [copiedId, setCopiedId] = useState<number | null>(null);

  const rawItems: any[] = data?.items || [];
  const counts = data?.counts || { INTRADAY: 0, RESET_CYCLE: 0, WEEKDAY_PEAK: 0, BUY_NOW: 0 };

  const items = useMemo(() => {
    return rawItems.filter((r) => {
      if (typeFilter && r.pattern_type !== typeFilter) return false;
      if (buyNowOnly && !r.buy_now) return false;
      return true;
    });
  }, [rawItems, typeFilter, buyNowOnly]);

  const patternBadge = (pt: string) => {
    if (pt === "INTRADAY") {
      return {
        label: tr.patIntraday,
        cls: "bg-sky-500/15 text-sky-300 border-sky-500/30",
      };
    }
    if (pt === "RESET_CYCLE") {
      return {
        label: tr.patReset,
        cls: "bg-purple-500/15 text-purple-300 border-purple-500/30",
      };
    }
    return {
      label: tr.patWeekday,
      cls: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    };
  };

  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-[#1f2536] bg-[#111520] p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-white flex items-center gap-2">
            <Repeat className="w-4 h-4 text-indigo-400" />
            {tr.patTitle} ({items.length})
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">{tr.patSub}</p>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {[
            { id: "", label: tr.patAll, count: rawItems.length },
            { id: "INTRADAY", label: tr.patIntraday, count: counts.INTRADAY },
            { id: "RESET_CYCLE", label: tr.patReset, count: counts.RESET_CYCLE },
            { id: "WEEKDAY_PEAK", label: tr.patWeekday, count: counts.WEEKDAY_PEAK },
          ].map((btn) => (
            <button
              key={btn.id || "all"}
              onClick={() => setTypeFilter(btn.id)}
              className={`px-2.5 py-1.5 rounded-lg text-xs font-medium border transition flex items-center gap-1.5 ${
                typeFilter === btn.id
                  ? "bg-indigo-500/20 text-indigo-200 border-indigo-500/40"
                  : "bg-[#151925] text-slate-400 border-[#1f2536] hover:text-slate-200"
              }`}
            >
              <span>{btn.label}</span>
              <span className="font-mono text-[10px] opacity-80">{btn.count}</span>
            </button>
          ))}

          <button
            onClick={() => setBuyNowOnly((v) => !v)}
            className={`px-2.5 py-1.5 rounded-lg text-xs font-medium border transition flex items-center gap-1.5 ${
              buyNowOnly
                ? "bg-emerald-500/20 text-emerald-300 border-emerald-500/40"
                : "bg-[#151925] text-slate-400 border-[#1f2536] hover:text-emerald-300"
            }`}
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>{tr.patBuyNowOnly}</span>
            <span className="font-mono text-[10px]">{counts.BUY_NOW}</span>
          </button>
        </div>
      </div>

      <div className="rounded-2xl border border-[#1f2536] bg-[#111520] overflow-x-auto">
        {items.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">{tr.patEmpty}</div>
        ) : (
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-[#1f2536] bg-[#0e1118] text-[11px] uppercase text-slate-400">
                <th className="px-4 py-3">{tr.colItem}</th>
                <th className="px-3 py-3">{tr.patColPattern}</th>
                <th className="px-3 py-3">{tr.patColWindows}</th>
                <th className="px-3 py-3 text-right">{tr.colNowMin}</th>
                <th className="px-3 py-3 text-right">{tr.patColPrices}</th>
                <th className="px-3 py-3 text-right">{tr.patColWinRate}</th>
                <th className="px-3 py-3 text-right">{tr.patColAvgRoi}</th>
                <th className="px-3 py-3 text-right">{tr.colVol}</th>
                <th className="px-3 py-3 text-center">{tr.colFav}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1f2536]/60">
              {items.map((r, idx) => {
                const badge = patternBadge(r.pattern_type);
                const qColor = QUALITY_COLORS[r.quality] || "text-slate-100";
                const isFav = favoriteIds.has(r.item_id);
                return (
                  <tr
                    key={`${r.item_id}-${r.pattern_type}-${idx}`}
                    onClick={() => onSelectItem(r.item_id)}
                    className={`cursor-pointer hover:bg-[#171c2b] transition ${
                      r.buy_now ? "bg-emerald-500/[0.04]" : ""
                    }`}
                  >
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-2.5">
                        <ItemIcon item={r} lang={lang} size="md" />
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className={`font-medium truncate max-w-[200px] ${qColor}`}>
                              {r.name}
                            </span>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                navigator.clipboard?.writeText(r.name).catch(() => {});
                                onCopyName(r.name);
                                setCopiedId(r.item_id);
                                setTimeout(() => setCopiedId(null), 1200);
                              }}
                              title={tr.tipCopyName}
                              className="p-0.5 rounded text-slate-500 hover:text-indigo-300"
                            >
                              {copiedId === r.item_id ? (
                                <Check className="w-3 h-3 text-emerald-400" />
                              ) : (
                                <Copy className="w-3 h-3" />
                              )}
                            </button>
                            {r.is_1c_deposit && (
                              <span className="px-1 py-0.5 text-[10px] rounded bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 font-mono">
                                {tr.badge1c}
                              </span>
                            )}
                          </div>
                          <div className="text-[10px] text-slate-500 font-mono">
                            #{r.item_id}
                            {r.category ? ` · ${r.category}` : ""}
                          </div>
                        </div>
                      </div>
                    </td>

                    <td className="px-3 py-2.5">
                      <div className="flex flex-col items-start gap-1">
                        <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold ${badge.cls}`}>
                          {badge.label}
                        </span>
                        {r.buy_now && (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-500/20 text-emerald-300 text-[9px] font-bold">
                            {tr.patBuyNowBadge}
                          </span>
                        )}
                      </div>
                    </td>

                    <td className="px-3 py-2.5 font-mono text-slate-200 whitespace-nowrap">
                      <div className="flex items-center gap-1">
                        <Clock className="w-3 h-3 text-slate-500" />
                        <span>
                          {r.pattern_type === "RESET_CYCLE"
                            ? `${lang === "ru" ? "цикл" : "cycle"} ~${r.cycle_days}${lang === "ru" ? "д" : "d"}`
                            : `${r.buy_window} → ${r.sell_window}`}
                        </span>
                      </div>
                      {r.pattern_type === "RESET_CYCLE" && (
                        <div className="text-[10px] text-slate-400">
                          {lang === "ru" ? "Прошло:" : "Elapsed:"} {r.days_since_last}
                          {lang === "ru" ? "д" : "d"}
                        </div>
                      )}
                    </td>

                    <td className="px-3 py-2.5 text-right font-mono font-semibold text-white">
                      {formatCopper(r.current_min)}
                    </td>

                    <td className="px-3 py-2.5 text-right font-mono whitespace-nowrap">
                      <span className="text-emerald-300">{formatCopper(r.typical_buy)}</span>
                      <span className="text-slate-500 mx-1">→</span>
                      <span className="text-amber-300">{formatCopper(r.typical_sell)}</span>
                    </td>

                    <td className="px-3 py-2.5 text-right font-mono">
                      <div className="text-slate-100 font-semibold">{r.win_rate_pct.toFixed(0)}%</div>
                      <div className="text-[10px] text-slate-400">
                        {r.pattern_type === "INTRADAY"
                          ? `${r.wins}/${r.samples} ${lang === "ru" ? "дн." : "d"}`
                          : `${r.samples}×`}
                      </div>
                    </td>

                    <td className="px-3 py-2.5 text-right font-mono font-semibold text-emerald-400">
                      +{r.avg_roi_pct.toFixed(1)}%
                    </td>

                    <td className="px-3 py-2.5 text-right font-mono text-slate-300">
                      {formatVol(r.est_daily_vol, lang)}
                    </td>

                    <td className="px-3 py-2.5 text-center">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onToggleFavorite(r.item_id);
                        }}
                        className={`p-1 rounded transition ${
                          isFav ? "text-amber-400" : "text-slate-600 hover:text-amber-300"
                        }`}
                      >
                        <Star className="w-3.5 h-3.5" fill={isFav ? "currentColor" : "none"} />
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};

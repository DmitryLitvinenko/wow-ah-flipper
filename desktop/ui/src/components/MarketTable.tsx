import React from "react";
import { Star } from "lucide-react";
import { formatCopper, formatVol } from "../format";
import { dict, Lang } from "../i18n";
import { InfoTip } from "./InfoTip";

export interface UnifiedRow {
  item_id: number;
  name: string;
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
}

interface Props {
  rows: UnifiedRow[];
  lang: Lang;
  emptyText: string;
  favoriteIds: Set<number>;
  onSelectItem: (itemId: number) => void;
  onToggleFavorite: (itemId: number) => void;
}

export const MarketTable: React.FC<Props> = ({
  rows,
  lang,
  emptyText,
  favoriteIds,
  onSelectItem,
  onToggleFavorite,
}) => {
  const t = dict[lang];

  const zoneLabel = (zone: string) => {
    if (zone === "ACCUMULATE") return t.zoneAccumulate;
    if (zone === "SELL_ZONE") return t.zoneSell;
    return t.zoneFair;
  };

  return (
    <div className="rounded-2xl border border-[#1f2536] bg-[#111520] overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead className="border-b border-[#1f2536] bg-[#0e1118] text-[11px] uppercase text-slate-400">
          <tr>
            <th className="px-4 py-3">{t.colItem}</th>
            <th className="px-3 py-3 text-right">
              {t.colNowMin}
              <InfoTip text={t.tipBuy} />
            </th>
            <th className="px-3 py-3 text-right">
              {t.colTarget}
              <InfoTip text={t.tipTarget} />
            </th>
            <th className="px-3 py-3 text-right">
              {t.colRange}
              <InfoTip text={t.tipRange} />
            </th>
            <th className="px-3 py-3 w-36">
              {t.colBandPos}
              <InfoTip text={t.tipBandPos} />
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
            <th className="px-3 py-3 text-center">
              {t.colFav}
              <InfoTip text={t.tipFav} />
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#1a2030]">
          {rows.length === 0 ? (
            <tr>
              <td colSpan={9} className="px-4 py-10 text-center text-slate-500">
                {emptyText}
              </td>
            </tr>
          ) : (
            rows.map((item) => {
              const isFav = favoriteIds.has(item.item_id);
              const roi = Number(item.roi_pct || 0);
              return (
                <tr
                  key={item.item_id}
                  onClick={() => onSelectItem(item.item_id)}
                  className="cursor-pointer hover:bg-[#171c2b] transition"
                >
                  <td className="px-4 py-3 font-medium text-white">
                    <div className="flex items-center gap-1.5">
                      <span className="truncate max-w-[230px]">{item.name}</span>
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
                    </div>
                    <div className="mt-0.5 font-mono text-[10px] text-slate-500">
                      #{item.item_id} · {item.qty_at_min ?? 0} {t.qtyShort}
                      {item.recommended_qty ? ` · рек ${item.recommended_qty}` : ""}
                    </div>
                  </td>

                  <td className="px-3 py-3 text-right font-mono font-semibold text-emerald-300">
                    {formatCopper(item.current_min)}
                  </td>

                  <td className="px-3 py-3 text-right font-mono font-semibold text-white">
                    {formatCopper(item.target_price)}
                  </td>

                  <td className="px-3 py-3 text-right font-mono text-[11px] whitespace-nowrap">
                    <span className="text-slate-400">{formatCopper(item.min_p05)}</span>
                    <span className="mx-1 text-slate-600">/</span>
                    <span className="text-indigo-300">{formatCopper(item.median_hist)}</span>
                    <span className="mx-1 text-slate-600">/</span>
                    <span className="text-amber-300">{formatCopper(item.max_p95)}</span>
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

                  <td className="px-3 py-3 text-right font-mono text-slate-300 whitespace-nowrap">
                    <div>{formatCopper(item.wall_cost)}</div>
                    <div className="text-[10px] text-slate-500">
                      {item.wall_qty} · ~{Number(item.wall_hours || 0).toFixed(1)}
                      {t.hoursUnit}
                    </div>
                  </td>

                  <td
                    className={`px-3 py-3 text-right font-mono font-semibold whitespace-nowrap ${
                      roi >= 20
                        ? "text-emerald-400"
                        : roi < 0
                          ? "text-rose-400"
                          : "text-slate-300"
                    }`}
                  >
                    {roi > 0 ? `+${roi.toFixed(1)}%` : `${roi.toFixed(1)}%`}
                  </td>

                  <td className="px-3 py-3 text-right font-mono text-slate-300 whitespace-nowrap">
                    {formatVol(item.est_daily_vol, lang)}
                  </td>

                  <td
                    className="px-3 py-3 text-center"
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
  );
};

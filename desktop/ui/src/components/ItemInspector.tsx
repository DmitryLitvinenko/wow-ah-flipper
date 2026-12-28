import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ReferenceDot,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, Calculator, Clock, Copy, Layers, Star, TrendingUp, X } from "lucide-react";
import { api } from "../api";
import { computeChartScale, ScaleMode } from "../chartScale";
import { formatCopper, formatLocalShortDateTime, formatVol } from "../format";
import { dict, Lang, WEEKDAYS_RU } from "../i18n";
import { InfoTip } from "./InfoTip";
import { ItemIcon } from "./ItemIcon";

interface Props {
  itemId: number | null;
  lang: Lang;
  since: string;
  isFavorite: boolean;
  onToggleFavorite: (itemId: number) => void;
  onClose?: () => void;
  inline?: boolean;
}

export const ItemInspector: React.FC<Props> = ({
  itemId,
  lang,
  since,
  isFavorite,
  onToggleFavorite,
  onClose,
  inline = false,
}) => {
  const t = dict[lang];
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [limit, setLimit] = useState(168);
  const [scaleMode, setScaleMode] = useState<ScaleMode>("smart");
  const [qty, setQty] = useState(100);
  const [buyPriceInput, setBuyPriceInput] = useState<string>("");
  const [copied, setCopied] = useState(false);

  const load = async (id: number, lim: number, q: number, bp?: number) => {
    setLoading(true);
    try {
      const res = await api.getItemInspector(id, lang, since, lim, q, bp);
      setData(res);
      if (bp === undefined) {
        const mp = res?.my_position;
        if (mp?.avg_buy_unit > 0) {
          setBuyPriceInput(String(mp.avg_buy_unit));
        } else if (res?.stats?.current_min) {
          setBuyPriceInput(String(res.stats.current_min));
        }
        if (mp?.total_qty > 0 && q === 100) {
          setQty(mp.total_qty);
        }
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (itemId) {
      setBuyPriceInput("");
      load(itemId, limit, qty);
    } else {
      setData(null);
    }
  }, [itemId, limit, lang, since]);

  useEffect(() => {
    if (!itemId || inline || !onClose) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [itemId, inline, onClose]);

  if (!itemId) return null;

  const stats = data?.stats;
  const heatmap = data?.heatmap;
  const ladder = data?.ladder;
  const myPos = data?.my_position;
  const demandFlow = data?.demand_flow;
  const demandSummary = demandFlow?.summary;
  const demandChartData = (demandFlow?.points || []).map((pt: any) => ({
    ts: formatLocalShortDateTime(pt.fetched_at, lang),
    flow: pt.bought_qty > 0 ? pt.bought_qty : -pt.listed_qty,
    bought_qty: pt.bought_qty,
    listed_qty: pt.listed_qty,
    min_unit: pt.min_unit,
    price_change_pct: pt.price_change_pct,
    is_bulk: Boolean(pt.is_bulk),
    is_whale_reset: Boolean(pt.is_whale_reset),
  }));

  const chartData = (data?.series || []).map((r: any) => ({
    ts: formatLocalShortDateTime(r.fetched_at, lang),
    epochSec: Math.floor(new Date(r.fetched_at).getTime() / 1000),
    min: Math.max(scaleMode === "log" ? 1 : 0, r.min_unit || 0),
    p10: Math.max(scaleMode === "log" ? 1 : 0, r.p10_unit || 0),
    p25: Math.max(scaleMode === "log" ? 1 : 0, r.p25_unit || r.p10_unit || 0),
    median: Math.max(scaleMode === "log" ? 1 : 0, r.median_unit || 0),
    qty: r.total_qty,
  }));

  const scaleCfg = computeChartScale(
    chartData,
    scaleMode,
    myPos?.avg_buy_unit,
    myPos?.my_ah_min_unit
  );

  const tradeDots: Array<{ ts: string; price: number; side: string; qty: number }> = [];
  if (myPos?.trades?.length && chartData.length) {
    const firstEp = chartData[0].epochSec;
    const lastEp = chartData[chartData.length - 1].epochSec;
    for (const tr of myPos.trades) {
      if (!tr.ts || !tr.unit_price) continue;
      if (tr.ts < firstEp - 5400 || tr.ts > lastEp + 5400) continue;
      let best = chartData[0];
      let bestDiff = Math.abs(chartData[0].epochSec - tr.ts);
      for (const pt of chartData) {
        const d = Math.abs(pt.epochSec - tr.ts);
        if (d < bestDiff) {
          best = pt;
          bestDiff = d;
        }
      }
      tradeDots.push({
        ts: best.ts,
        price: tr.unit_price,
        side: tr.side,
        qty: tr.qty,
      });
    }
  }

  const allCellPrices: number[] = [];
  if (heatmap?.matrix) {
    for (const row of heatmap.matrix) {
      for (const cell of row.cells) {
        if (cell.median_min > 0) allCellPrices.push(cell.median_min);
      }
    }
  }
  const hmMin = allCellPrices.length ? Math.min(...allCellPrices) : 0;
  const hmMax = allCellPrices.length ? Math.max(...allCellPrices) : 1;

  const cellColor = (val: number) => {
    if (!val) return "bg-[#12151e] text-slate-600";
    const ratio = (val - hmMin) / Math.max(1, hmMax - hmMin);
    if (ratio <= 0.25) return "bg-emerald-500/25 text-emerald-300 border-emerald-500/30";
    if (ratio <= 0.55) return "bg-sky-500/15 text-sky-300 border-sky-500/20";
    if (ratio <= 0.8) return "bg-amber-500/20 text-amber-300 border-amber-500/30";
    return "bg-rose-500/25 text-rose-300 border-rose-500/30";
  };

  const tierName = (idx: number) => {
    if (idx === 0) return t.inspTier1;
    if (idx === 1) return t.inspTier2;
    return t.inspTier3;
  };

  const copyName = () => {
    if (!data?.name) return;
    navigator.clipboard.writeText(data.name);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  const recalcLadder = () => {
    if (!itemId) return;
    load(itemId, limit, qty, Number(buyPriceInput) || undefined);
  };

  return (
    <div
      onClick={!inline && onClose ? onClose : undefined}
      className={
        inline
          ? "rounded-2xl border border-[#1f2536] bg-[#0e1118] overflow-hidden"
          : "fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm"
      }
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className={
          inline
            ? "flex w-full flex-col bg-[#0e1118]"
            : "flex h-full w-full max-w-4xl flex-col border-l border-[#23293a] bg-[#0e1118] shadow-2xl"
        }
      >
        <div className="flex items-center justify-between border-b border-[#23293a] px-6 py-4">
          <div className="flex items-center gap-3 min-w-0">
            {data && <ItemIcon item={data} lang={lang} size="lg" />}
            <h2 className="truncate text-lg font-semibold text-white">
              {data?.name || `#${itemId}`}
            </h2>
            <span className="rounded bg-[#1a1f2e] px-2 py-0.5 font-mono text-xs text-slate-400">
              #{itemId}
            </span>
            {data?.category && (
              <span className="rounded bg-[#1a1f2e] px-2 py-0.5 text-xs text-slate-300">
                {data.category}
              </span>
            )}
            {data?.is_1c_deposit && (
              <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-300 border border-emerald-500/30">
                {t.badge1cFull}
              </span>
            )}
            {data?.regime?.regime && (
              <span
                className={`rounded-full px-2.5 py-0.5 text-xs font-semibold border ${
                  data.regime.regime === "CRASH" || data.regime.regime === "DOWNTREND"
                    ? "border-rose-500/50 bg-rose-500/20 text-rose-200"
                    : data.regime.regime === "UPTREND"
                    ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                    : data.regime.regime === "RECOVERING"
                    ? "border-sky-500/40 bg-sky-500/15 text-sky-300"
                    : "border-slate-500/30 bg-slate-500/10 text-slate-300"
                }`}
              >
                {data.regime.regime} ({data.regime.slope_pct_per_day > 0 ? "+" : ""}
                {data.regime.slope_pct_per_day}%/д)
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => onToggleFavorite(itemId)}
              className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
                isFavorite
                  ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
                  : "border-[#262d40] bg-[#161a26] text-slate-300 hover:bg-[#1e2436]"
              }`}
            >
              <Star className="h-3.5 w-3.5" fill={isFavorite ? "currentColor" : "none"} />
              {isFavorite ? t.inspInFav : t.inspAddFav}
            </button>
            <button
              onClick={copyName}
              className="flex items-center gap-1.5 rounded-lg border border-[#262d40] bg-[#161a26] px-2.5 py-1.5 text-xs text-slate-300 hover:bg-[#1e2436]"
            >
              <Copy className="h-3.5 w-3.5" />
              {copied ? t.inspCopied : t.inspCopy}
            </button>
            {!inline && onClose && (
              <button
                onClick={onClose}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-[#1a1f2e] hover:text-white"
              >
                <X className="h-5 w-5" />
              </button>
            )}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {loading && !data ? (
            <div className="py-20 text-center text-sm text-slate-400">{t.inspLoading}</div>
          ) : stats ? (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                {[
                  {
                    label: t.inspCurrentMin,
                    val: formatCopper(stats.current_min),
                    sub: `${stats.current_qty_at_min} ${t.qtyShort}`,
                    tip: t.tipBuy,
                  },
                  {
                    label: t.inspMinP05,
                    val: formatCopper(stats.min_p05),
                    sub: "p05",
                    accent: "text-emerald-300",
                    tip: t.tipMinP05,
                  },
                  {
                    label: t.inspMedian,
                    val: formatCopper(stats.median_hist),
                    sub: `ROI ${stats.roi_to_med_pct}%`,
                    accent: "text-indigo-300",
                    tip: t.tipMedian,
                  },
                  {
                    label: t.inspMaxP95,
                    val: formatCopper(stats.max_p95),
                    sub: `${t.inspSwing} ${stats.swing_pct}%`,
                    accent: "text-amber-300",
                    tip: t.tipMaxP95,
                  },
                  {
                    label: t.inspRealSale,
                    val: formatCopper(stats.max_real_sale),
                    sub: t.inspVolVerified,
                    accent: "text-rose-300",
                    tip: t.tipRealSale,
                  },
                  {
                    label: t.inspTurnover,
                    val: formatVol(stats.est_daily_vol, lang),
                    sub: `${t.inspNowSupply}: ${stats.current_qty}`,
                    tip: t.tipVol,
                  },
                ].map((k) => (
                  <div key={k.label} className="rounded-xl border border-[#23293a] bg-[#131722] p-3">
                    <div className="text-[11px] text-slate-400 flex items-center">
                      {k.label}
                      <InfoTip text={k.tip} />
                    </div>
                    <div className={`mt-1 font-mono text-base font-semibold ${k.accent || "text-white"}`}>
                      {k.val}
                    </div>
                    <div className="text-[11px] text-slate-500">{k.sub}</div>
                  </div>
                ))}
              </div>

              {myPos && (
                <div className="rounded-xl border border-sky-500/30 bg-sky-500/5 px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs">
                  <div className="flex flex-wrap items-center gap-4 font-mono">
                    {myPos.avg_buy_unit > 0 && (
                      <div className="flex items-center gap-1.5">
                        <span className="h-2 w-2 rounded-full bg-sky-400" />
                        <span className="font-sans text-slate-400">
                          {lang === "ru" ? "Закуплено:" : "Bought:"}
                        </span>
                        <span className="font-semibold text-sky-300">
                          {myPos.bought_qty} {t.qtyShort} @ {formatCopper(myPos.avg_buy_unit)}
                        </span>
                        {myPos.breakeven_unit > 0 && (
                          <span className="text-[11px] text-slate-400">
                            ({lang === "ru" ? "Б/у:" : "B/E:"} {formatCopper(myPos.breakeven_unit)})
                          </span>
                        )}
                      </div>
                    )}
                    {myPos.qty_ah > 0 && myPos.my_ah_min_unit > 0 && (
                      <div className="flex items-center gap-1.5">
                        <span className="h-2 w-2 rounded-full bg-amber-400" />
                        <span className="font-sans text-slate-400">
                          {lang === "ru" ? "На ауке:" : "On AH:"}
                        </span>
                        <span className="font-semibold text-amber-300">
                          {myPos.qty_ah} {t.qtyShort} @ {formatCopper(myPos.my_ah_min_unit)}
                        </span>
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-bold font-sans ${
                            myPos.is_undercut
                              ? "bg-rose-500/20 text-rose-300"
                              : "bg-emerald-500/15 text-emerald-300"
                          }`}
                        >
                          {myPos.is_undercut
                            ? lang === "ru"
                              ? "ПЕРЕБИЛИ"
                              : "UNDERCUT"
                            : lang === "ru"
                            ? "ТОП"
                            : "TOP"}
                        </span>
                      </div>
                    )}
                  </div>
                  {myPos.total_qty > 0 && (
                    <div className="font-mono text-[11px] text-slate-400">
                      {lang === "ru" ? "Всего на руках:" : "Total held:"}{" "}
                      <span className="text-white font-semibold">
                        {myPos.total_qty} {t.qtyShort}
                      </span>
                    </div>
                  )}
                </div>
              )}

              <div className="rounded-xl border border-[#23293a] bg-[#131722] p-4">
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-sm font-medium text-white">
                    <TrendingUp className="h-4 w-4 text-indigo-400" />
                    <span>{t.inspPriceChart}</span>
                    <InfoTip
                      text={
                        lang === "ru"
                          ? "Мин (зелёная) — самая дешёвая цена выкупа в этот час. P10 (синяя) — цена нижних 10% объёма стакана (отсекает 1-шт наживки). P25 (фиолетовая) — цена нижней четверти стакана. Медиана (жёлтый пунктир) — середина рынка (50% дешевле, 50% дороже). «Без спайков» обрезает разовые аномальные пики, чтобы был чётко виден рабочий минимум."
                          : "Min (green) — lowest buyout price. P10 (blue) — 10th volume percentile (filters 1-unit baits). P25 (purple) — 25th volume percentile. Median (amber dashed) — 50th volume percentile. 'No spikes' clips one-off outlier spikes so the real floor is clearly visible."
                      }
                    />
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="flex gap-1 rounded-lg bg-[#0b0d12] p-1 text-xs">
                      {(
                        [
                          { id: "smart", label: lang === "ru" ? "Без спайков" : "No spikes" },
                          { id: "log", label: lang === "ru" ? "Лог" : "Log" },
                          { id: "full", label: lang === "ru" ? "Полный" : "Full" },
                        ] as Array<{ id: ScaleMode; label: string }>
                      ).map((m) => (
                        <button
                          key={m.id}
                          onClick={() => setScaleMode(m.id)}
                          className={`rounded px-2 py-1 font-medium transition ${
                            scaleMode === m.id
                              ? "bg-emerald-500/20 text-emerald-300"
                              : "text-slate-400 hover:text-slate-200"
                          }`}
                        >
                          {m.label}
                        </button>
                      ))}
                    </div>
                    <div className="flex gap-1 rounded-lg bg-[#0b0d12] p-1 text-xs">
                      {[
                        { label: t.tf24h, val: 24 },
                        { label: t.tf72h, val: 72 },
                        { label: t.tf7d, val: 168 },
                        { label: t.tfAll, val: 336 },
                      ].map((tf) => (
                        <button
                          key={tf.val}
                          onClick={() => setLimit(tf.val)}
                          className={`rounded px-2.5 py-1 font-medium ${
                            limit === tf.val
                              ? "bg-indigo-500/25 text-indigo-300"
                              : "text-slate-400 hover:text-slate-200"
                          }`}
                        >
                          {tf.label}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>

                {scaleCfg.clipped && (
                  <div className="mb-2 flex items-center justify-between rounded-lg border border-amber-500/25 bg-amber-500/10 px-3 py-1.5 text-[11px] text-amber-200">
                    <span>
                      {lang === "ru"
                        ? `Спайки выше ${formatCopper(scaleCfg.clippedMax)} обрезаны (пик ${formatCopper(scaleCfg.peakValue)}) — реальная цена видна при наведении`
                        : `Spikes above ${formatCopper(scaleCfg.clippedMax)} clipped (peak ${formatCopper(scaleCfg.peakValue)}) — hover for exact values`}
                    </span>
                    <button
                      onClick={() => setScaleMode("full")}
                      className="ml-3 shrink-0 font-semibold text-amber-300 underline hover:text-white"
                    >
                      {lang === "ru" ? "Показать полный" : "Show full"}
                    </button>
                  </div>
                )}

                <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-400">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-emerald-400" />
                    {t.colNowMin}
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-blue-400" />
                    P10
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full bg-violet-400" />
                    P25
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="h-0.5 w-3 border-t-2 border-dashed border-amber-400" />
                    {t.inspMedian}
                  </span>
                </div>

                <div className="h-56 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData}>
                      <CartesianGrid stroke="#1e2436" strokeDasharray="3 3" />
                      <XAxis dataKey="ts" tick={{ fill: "#64748b", fontSize: 10 }} minTickGap={30} />
                      <YAxis
                        scale={scaleCfg.scale}
                        domain={scaleCfg.domain}
                        allowDataOverflow={true}
                        tick={{ fill: "#64748b", fontSize: 10 }}
                        tickFormatter={(v) => formatCopper(v)}
                        width={64}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#0e1118",
                          borderColor: "#262d40",
                          borderRadius: 8,
                          fontSize: 12,
                        }}
                        formatter={(val: any) => formatCopper(Number(val))}
                      />
                      <Line type="monotone" dataKey="min" name={t.colNowMin} stroke="#34d399" strokeWidth={2} dot={false} />
                      <Line type="monotone" dataKey="p10" name="P10" stroke="#60a5fa" strokeWidth={1.5} dot={false} />
                      <Line type="monotone" dataKey="p25" name="P25" stroke="#a78bfa" strokeWidth={1.5} dot={false} />
                      <Line type="monotone" dataKey="median" name={t.inspMedian} stroke="#f59e0b" strokeWidth={1.2} strokeDasharray="4 4" dot={false} />
                      {myPos?.avg_buy_unit > 0 && (
                        <ReferenceLine
                          y={myPos.avg_buy_unit}
                          stroke="#38bdf8"
                          strokeDasharray="5 4"
                          strokeWidth={1.5}
                          label={{
                            value: `${lang === "ru" ? "Купил" : "Buy"}: ${formatCopper(myPos.avg_buy_unit)} (×${myPos.bought_qty})`,
                            position: "insideTopRight",
                            fill: "#38bdf8",
                            fontSize: 10,
                          }}
                        />
                      )}
                      {myPos?.qty_ah > 0 && myPos?.my_ah_min_unit > 0 && (
                        <ReferenceLine
                          y={myPos.my_ah_min_unit}
                          stroke="#fbbf24"
                          strokeDasharray="3 3"
                          strokeWidth={1.5}
                          label={{
                            value: `${lang === "ru" ? "Мой лот" : "My lot"}: ${formatCopper(myPos.my_ah_min_unit)} (×${myPos.qty_ah})`,
                            position: "insideBottomRight",
                            fill: "#fbbf24",
                            fontSize: 10,
                          }}
                        />
                      )}
                      {tradeDots.map((dot, idx) => (
                        <ReferenceDot
                          key={`${dot.side}-${dot.ts}-${idx}`}
                          x={dot.ts}
                          y={dot.price}
                          r={5}
                          fill={dot.side === "buy" ? "#38bdf8" : "#34d399"}
                          stroke="#ffffff"
                          strokeWidth={1.5}
                        />
                      ))}
                    </LineChart>
                  </ResponsiveContainer>
                </div>

                <div className="mt-2 h-24 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData}>
                      <XAxis dataKey="ts" hide />
                      <YAxis tick={{ fill: "#64748b", fontSize: 10 }} width={64} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#0e1118",
                          borderColor: "#262d40",
                          borderRadius: 8,
                          fontSize: 12,
                        }}
                      />
                      <Bar dataKey="qty" name={t.inspNowSupply} fill="#3b82f6" fillOpacity={0.35} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {demandSummary && demandChartData.length > 0 && (
                <div className="rounded-xl border border-[#23293a] bg-[#131722] p-4">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-sm font-medium text-white">
                      <Activity className="h-4 w-4 text-emerald-400" />
                      <span>
                        {lang === "ru"
                          ? "Поток продаж и скупка пачками (≈ оценка Δ объёма / час)"
                          : "Buyout Flow & Bulk Buyers (est. hourly Δ Qty)"}
                      </span>
                      <InfoTip
                        text={
                          lang === "ru"
                            ? "Оценка реального спроса по разнице количества на ауке между часовыми срезами. Зелёные столбики вверх — выкупили (шт/ч). Золотые вверх — резкая скупка пачкой (в 3×+ больше обычного). Фиолетовые вверх — «Кит-ресет» (выкупили пачкой и цена взлетела на +15%+). Красные вниз — залили новые лоты."
                            : "Estimated hourly demand from orderbook quantity delta. Green up = bought units/hr. Amber up = bulk buyout (3x+ typical). Purple up = whale reset (bulk buyout + 15%+ price jump). Red down = newly listed supply."
                        }
                      />
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                      <span className="rounded-md border border-[#262d40] bg-[#0e1118] px-2 py-0.5 text-slate-300">
                        {lang === "ru" ? "Обычно:" : "Typical:"}{" "}
                        <strong className="text-emerald-300">
                          ~{demandSummary.median_hourly_buy} {t.qtyShort}/{lang === "ru" ? "ч" : "h"}
                        </strong>
                      </span>
                      <span className="rounded-md border border-[#262d40] bg-[#0e1118] px-2 py-0.5 text-slate-300">
                        {lang === "ru" ? "Макс/ч:" : "Max/h:"}{" "}
                        <strong className="text-white">
                          {demandSummary.max_hourly_buy} {t.qtyShort}
                        </strong>
                      </span>
                      <span
                        className={`rounded-md border px-2 py-0.5 ${
                          demandSummary.bulk_events_count > 0
                            ? "border-amber-500/35 bg-amber-500/15 text-amber-200"
                            : "border-[#262d40] bg-[#0e1118] text-slate-400"
                        }`}
                      >
                        {lang === "ru" ? "Пачками" : "Bulk"} (≥{demandSummary.bulk_threshold}):{" "}
                        <strong>{demandSummary.bulk_events_count}</strong>
                        {demandSummary.whale_resets_count > 0 && (
                          <span className="ml-1 text-fuchsia-300">
                            · {lang === "ru" ? "Ресет" : "Reset"}: {demandSummary.whale_resets_count}
                          </span>
                        )}
                      </span>
                      <span
                        className={`rounded-md border px-2 py-0.5 font-sans font-semibold ${
                          demandSummary.pressure === "buying"
                            ? "border-emerald-500/35 bg-emerald-500/15 text-emerald-300"
                            : demandSummary.pressure === "flooding"
                            ? "border-rose-500/35 bg-rose-500/15 text-rose-300"
                            : "border-[#262d40] bg-[#0e1118] text-slate-400"
                        }`}
                      >
                        {demandSummary.pressure === "buying"
                          ? lang === "ru"
                            ? "Скупают"
                            : "Buying"
                          : demandSummary.pressure === "flooding"
                          ? lang === "ru"
                            ? "Заливают"
                            : "Flooding"
                          : lang === "ru"
                          ? "Баланс"
                          : "Balanced"}
                      </span>
                    </div>
                  </div>

                  <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-400">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-sm bg-emerald-500" />
                      {lang === "ru" ? "Выкупили" : "Bought"}
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-sm bg-amber-400" />
                      {lang === "ru" ? "Скупка пачкой (3×+)" : "Bulk buyout (3x+)"}
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-sm bg-fuchsia-400" />
                      {lang === "ru" ? "Кит-ресет (+15% цена)" : "Whale reset (+15% price)"}
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-2 w-2 rounded-sm bg-rose-500/60" />
                      {lang === "ru" ? "Залили на аук" : "Listed"}
                    </span>
                  </div>

                  <div className="h-36 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={demandChartData}>
                        <CartesianGrid stroke="#1e2436" strokeDasharray="3 3" />
                        <XAxis dataKey="ts" tick={{ fill: "#64748b", fontSize: 10 }} minTickGap={30} />
                        <YAxis tick={{ fill: "#64748b", fontSize: 10 }} width={64} />
                        <ReferenceLine y={0} stroke="#334155" />
                        <Tooltip
                          content={({ active, payload }) => {
                            if (!active || !payload || !payload.length) return null;
                            const pt = payload[0]?.payload;
                            if (!pt) return null;
                            return (
                              <div className="rounded-lg border border-[#262d40] bg-[#0e1118] px-3 py-2 text-xs shadow-xl space-y-1">
                                <div className="font-mono text-[11px] text-slate-400">{pt.ts}</div>
                                {pt.bought_qty > 0 ? (
                                  <div className="font-mono font-semibold text-emerald-300">
                                    {lang === "ru" ? "Выкупили:" : "Bought:"} +{pt.bought_qty} {t.qtyShort}
                                  </div>
                                ) : (
                                  <div className="font-mono font-semibold text-rose-300">
                                    {lang === "ru" ? "Залили:" : "Listed:"} +{pt.listed_qty} {t.qtyShort}
                                  </div>
                                )}
                                <div className="font-mono text-[11px] text-slate-300">
                                  {lang === "ru" ? "Цена:" : "Price:"} {formatCopper(pt.min_unit)}{" "}
                                  {pt.price_change_pct !== 0 && (
                                    <span
                                      className={
                                        pt.price_change_pct > 0 ? "text-emerald-400" : "text-rose-400"
                                      }
                                    >
                                      ({pt.price_change_pct > 0 ? "+" : ""}
                                      {pt.price_change_pct}%)
                                    </span>
                                  )}
                                </div>
                                {pt.is_whale_reset ? (
                                  <div className="text-[11px] font-semibold text-fuchsia-300">
                                    {lang === "ru"
                                      ? "Кит-ресет: выкуп пачкой поднял цену!"
                                      : "Whale reset: bulk buyout spiked price!"}
                                  </div>
                                ) : pt.is_bulk ? (
                                  <div className="text-[11px] font-semibold text-amber-300">
                                    {lang === "ru" ? "Закупка пачкой (3×+ от нормы)" : "Bulk buyout (3x+ typical)"}
                                  </div>
                                ) : null}
                              </div>
                            );
                          }}
                        />
                        <Bar dataKey="flow" radius={[2, 2, 0, 0]}>
                          {demandChartData.map((entry: any, idx: number) => {
                            let fill = "rgba(244, 63, 94, 0.45)"; // rose for listings
                            if (entry.flow >= 0) {
                              if (entry.is_whale_reset) fill = "#e879f9"; // fuchsia whale reset
                              else if (entry.is_bulk) fill = "#f59e0b"; // amber bulk buy
                              else fill = "#10b981"; // emerald normal buy
                            }
                            return <Cell key={`cell-${idx}`} fill={fill} />;
                          })}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              <div className="rounded-xl border border-[#23293a] bg-[#131722] p-4">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 text-sm font-medium text-white">
                    <Clock className="h-4 w-4 text-emerald-400" />
                    {t.inspHeatmap}
                  </div>
                  <div className="flex gap-2 text-xs">
                    {heatmap?.best_buy_window && (
                      <span className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-emerald-300">
                        {t.inspBestBuy}: <strong>{heatmap.best_buy_window.window}</strong> (
                        {formatCopper(heatmap.best_buy_window.median_min)})
                      </span>
                    )}
                    {heatmap?.best_sell_window && (
                      <span className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-2.5 py-1 text-rose-300">
                        {t.inspBestSell}: <strong>{heatmap.best_sell_window.window}</strong> (
                        {formatCopper(heatmap.best_sell_window.median_min)})
                      </span>
                    )}
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full border-separate border-spacing-1 text-center font-mono text-xs">
                    <thead>
                      <tr className="text-[11px] text-slate-400">
                        <th className="w-12 text-left font-sans">{t.inspDay}</th>
                        {["00-03", "04-07", "08-11", "12-15", "16-19", "20-23"].map((b) => (
                          <th key={b} className="py-1 font-normal">
                            {b}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {(heatmap?.matrix || []).map((row: any) => (
                        <tr key={row.weekday}>
                          <td className="text-left font-sans text-xs font-medium text-slate-400">
                            {lang === "ru" ? WEEKDAYS_RU[row.weekday] || row.weekday : row.weekday}
                          </td>
                          {row.cells.map((cell: any) => (
                            <td
                              key={cell.block}
                              className={`rounded border px-2 py-1.5 ${cellColor(cell.median_min)}`}
                              title={`${cell.block} (${cell.samples} ${t.snaps})`}
                            >
                              {cell.median_min ? formatCopper(cell.median_min) : "—"}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {ladder && (
                <div className="rounded-xl border border-[#23293a] bg-[#131722] p-4">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2 text-sm font-medium text-white">
                      <Calculator className="h-4 w-4 text-amber-400" />
                      {t.inspLadder}
                    </div>
                    <div className="flex items-center gap-2 text-xs">
                      <label className="text-slate-400">{t.inspQty}</label>
                      <input
                        type="number"
                        value={qty}
                        onChange={(e) => setQty(Math.max(1, Number(e.target.value) || 1))}
                        className="w-20 rounded border border-[#262d40] bg-[#0b0d12] px-2 py-1 font-mono text-white"
                      />
                      <label className="text-slate-400">{t.inspBuyCopper}</label>
                      <input
                        type="number"
                        value={buyPriceInput}
                        onChange={(e) => setBuyPriceInput(e.target.value)}
                        className="w-24 rounded border border-[#262d40] bg-[#0b0d12] px-2 py-1 font-mono text-white"
                      />
                      <button
                        onClick={recalcLadder}
                        className="rounded bg-indigo-600 px-2.5 py-1 font-medium text-white hover:bg-indigo-500"
                      >
                        {t.inspRecalc}
                      </button>
                    </div>
                  </div>

                  <div className="grid grid-cols-3 gap-3 mb-3 text-xs">
                    <div className="rounded-lg bg-[#0e1118] p-2.5 border border-[#1f2536]">
                      <div className="text-slate-400">{t.inspTotalCost}</div>
                      <div className="font-mono text-sm font-semibold text-white">
                        {formatCopper(ladder.total_cost)}
                      </div>
                    </div>
                    <div className="rounded-lg bg-[#0e1118] p-2.5 border border-[#1f2536]">
                      <div className="text-slate-400">{t.inspNetProfit}</div>
                      <div className="font-mono text-sm font-semibold text-emerald-300">
                        +{formatCopper(ladder.total_net_profit)} ({ladder.total_roi_pct}%)
                      </div>
                    </div>
                    <div className="rounded-lg bg-[#0e1118] p-2.5 border border-[#1f2536]">
                      <div className="text-slate-400">{t.inspDuration}</div>
                      <div className="font-mono text-sm font-semibold text-amber-300">
                        {ladder.recommended_duration_hours}
                        {t.hoursUnit}{" "}
                        <span className="text-[11px] text-slate-400">
                          ({t.inspDeposit}{" "}
                          {formatCopper(
                            ladder.recommended_duration_hours === 24
                              ? ladder.deposit_24h_total
                              : ladder.deposit_8h_total
                          )}
                          )
                        </span>
                      </div>
                    </div>
                  </div>

                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[#23293a] text-slate-400">
                      <tr>
                        <th className="py-1.5">{t.inspTier}</th>
                        <th className="py-1.5 text-right">{t.inspQty}</th>
                        <th className="py-1.5 text-right">{t.inspTierPrice}</th>
                        <th className="py-1.5 text-right">{t.inspTierRev}</th>
                        <th className="py-1.5 text-right">{t.inspTierProfit}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#1d2333] font-mono">
                      {ladder.tiers.map((tier: any, idx: number) => (
                        <tr key={tier.label}>
                          <td className="py-2 font-sans text-slate-200 flex items-center gap-1.5">
                            <Layers className="h-3.5 w-3.5 text-indigo-400" />
                            {tierName(idx)}
                          </td>
                          <td className="py-2 text-right text-slate-300">{tier.qty}</td>
                          <td className="py-2 text-right text-white font-semibold">
                            {formatCopper(tier.unit_price)}
                          </td>
                          <td className="py-2 text-right text-slate-300">
                            {formatCopper(tier.net_revenue)}
                          </td>
                          <td className="py-2 text-right text-emerald-300">
                            +{formatCopper(tier.net_profit)} ({tier.roi_pct}%)
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
};

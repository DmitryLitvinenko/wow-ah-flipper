import React, { useState } from "react";
import {
  AlertTriangle,
  Bell,
  BellOff,
  Check,
  Clock,
  Copy,
  Mail,
  Send,
  Sparkles,
  Target,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { formatCopper, formatVol } from "../format";
import { Lang } from "../i18n";
import { ItemIcon } from "./ItemIcon";

interface Props {
  data: any;
  lang: Lang;
  onInspect: (itemId: number) => void;
  onToggleNotifications: (enabled: boolean) => void;
  onTestTelegram: () => void;
  onGoPortfolio: () => void;
}

const REGIME_STYLES: Record<string, { labelRu: string; labelEn: string; cls: string }> = {
  UPTREND: {
    labelRu: "Рост",
    labelEn: "Uptrend",
    cls: "border-emerald-500/35 bg-emerald-500/15 text-emerald-300",
  },
  RECOVERING: {
    labelRu: "Разворот",
    labelEn: "Recovering",
    cls: "border-sky-500/35 bg-sky-500/15 text-sky-300",
  },
  RANGE: {
    labelRu: "Коридор",
    labelEn: "Range",
    cls: "border-slate-500/30 bg-slate-500/10 text-slate-300",
  },
  DOWNTREND: {
    labelRu: "Падение",
    labelEn: "Downtrend",
    cls: "border-rose-500/40 bg-rose-500/15 text-rose-300",
  },
  CRASH: {
    labelRu: "Обвал",
    labelEn: "Crash",
    cls: "border-rose-500/60 bg-rose-500/25 text-rose-200",
  },
};

const ACTION_BADGES: Record<string, { ru: string; en: string; cls: string }> = {
  CUT_LOSS: {
    ru: "РЕЗАТЬ УБЫТОК",
    en: "CUT LOSS",
    cls: "border-rose-500/50 bg-rose-500/20 text-rose-200",
  },
  REPRICE: {
    ru: "ПЕРЕСТАВИТЬ",
    en: "REPRICE",
    cls: "border-amber-500/50 bg-amber-500/20 text-amber-200",
  },
  HOLD: {
    ru: "ДЕРЖАТЬ",
    en: "HOLD",
    cls: "border-sky-500/40 bg-sky-500/15 text-sky-200",
  },
  OK: {
    ru: "ТОП",
    en: "TOP",
    cls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-300",
  },
};

export const ActionCenterView: React.FC<Props> = ({
  data,
  lang,
  onInspect,
  onToggleNotifications,
  onTestTelegram,
  onGoPortfolio,
}) => {
  const [copiedId, setCopiedId] = useState<string | null>(null);

  if (!data) {
    return (
      <div className="rounded-2xl border border-[#1f2536] bg-[#111520] p-12 text-center text-sm text-slate-400">
        {lang === "ru" ? "Анализируем рынок и твои лоты..." : "Analyzing market & your lots..."}
      </div>
    );
  }

  const summary = data.summary || {};
  const cashCopper = Number(summary.cash_copper || 0);
  const maxPerTrade = Math.floor(cashCopper * 0.22);
  const staleHours: number | null = data.addon_stale_hours ?? null;
  const isStale = staleHours !== null && staleHours >= 2.0;
  const winRates: Record<string, { wins: number; total: number; win_rate_pct: number }> =
    data.win_rates || {};
  const buys: any[] = data.buy || [];
  const myLots: any[] = data.my_lots || [];
  const mailItems: any[] = data.mail || [];
  const notifOn = Boolean(data.notifications_enabled);

  const copyText = (key: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(key);
    setTimeout(() => setCopiedId(null), 1500);
  };

  return (
    <div className="space-y-5">
      {/* Top KPI + Addon Freshness + Notifications */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-[#1f2536] bg-[#111520] p-4">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">
            {lang === "ru" ? "Наличка (лимит 22%)" : "Cash (22% cap)"}
          </div>
          <div className="mt-1 font-mono text-xl font-bold text-emerald-300">
            {formatCopper(cashCopper)}
          </div>
          <div className="mt-1 font-mono text-[11px] text-slate-500">
            {lang === "ru" ? "Макс на 1 лот:" : "Max/trade:"} {formatCopper(maxPerTrade)}
          </div>
        </div>

        <div className="rounded-2xl border border-[#1f2536] bg-[#111520] p-4">
          <div className="text-[11px] uppercase tracking-wider text-slate-400">
            {lang === "ru" ? "На аукционе" : "On Auction House"}
          </div>
          <div className="mt-1 font-mono text-xl font-bold text-indigo-300">
            {formatCopper(summary.ah_value_copper || 0)}
          </div>
          <div className="mt-1 text-[11px] text-slate-500">
            {lang === "ru" ? "Активных позиций:" : "Active lots:"}{" "}
            <span className="font-mono text-slate-300">{myLots.length}</span>
          </div>
        </div>

        <div className="rounded-2xl border border-[#1f2536] bg-[#111520] p-4">
          <div className="flex items-center justify-between text-[11px] uppercase tracking-wider text-slate-400">
            <span>{lang === "ru" ? "Цель 200g" : "200g Goal"}</span>
            <span className="font-mono text-indigo-300">{summary.goal_progress_pct || 0}%</span>
          </div>
          <div className="mt-1 font-mono text-xl font-bold text-white">
            {formatCopper(summary.total_net_worth_copper || 0)}
          </div>
          <div className="mt-2 h-1.5 w-full rounded-full bg-[#1a2030] overflow-hidden">
            <div
              className="h-full rounded-full bg-gradient-to-r from-emerald-400 to-indigo-400"
              style={{ width: `${Math.min(100, Math.max(2, summary.goal_progress_pct || 0))}%` }}
            />
          </div>
        </div>

        <div
          className={`rounded-2xl border p-4 flex flex-col justify-between ${
            isStale
              ? "border-rose-500/40 bg-rose-500/10"
              : "border-[#1f2536] bg-[#111520]"
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] uppercase tracking-wider text-slate-400 flex items-center gap-1">
              {isStale ? (
                <AlertTriangle className="h-3.5 w-3.5 text-rose-400" />
              ) : (
                <Clock className="h-3.5 w-3.5 text-emerald-400" />
              )}
              {lang === "ru" ? "Синк аддона" : "Addon Sync"}
            </span>
            <div className="flex items-center gap-1">
              {data.telegram_configured && (
                <button
                  onClick={onTestTelegram}
                  title={
                    data.telegram_linked
                      ? lang === "ru"
                        ? "Отправить тест в Telegram (@flamio_ah_bot)"
                        : "Send test message to Telegram"
                      : lang === "ru"
                      ? "Нажми /start в @flamio_ah_bot, затем нажми сюда для привязки"
                      : "Press /start in @flamio_ah_bot, then click to link"
                  }
                  className={`inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-[10px] font-semibold transition ${
                    data.telegram_linked
                      ? "border-sky-500/40 bg-sky-500/20 text-sky-200 hover:bg-sky-500/30"
                      : "border-amber-500/40 bg-amber-500/15 text-amber-200 hover:bg-amber-500/25"
                  }`}
                >
                  <Send className="h-2.5 w-2.5" />
                  TG
                </button>
              )}
              <button
                onClick={() => onToggleNotifications(!notifOn)}
                title={
                  lang === "ru"
                    ? "Уведомления macOS + Telegram (перебитые лоты, избранное, старый синк)"
                    : "macOS + Telegram alerts (undercuts, favorites, stale sync)"
                }
                className={`inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-[10px] font-semibold transition ${
                  notifOn
                    ? "border-emerald-500/40 bg-emerald-500/20 text-emerald-300"
                    : "border-[#262d40] bg-[#161a26] text-slate-400 hover:text-white"
                }`}
              >
                {notifOn ? <Bell className="h-3 w-3" /> : <BellOff className="h-3 w-3" />}
                {notifOn ? (lang === "ru" ? "ВКЛ" : "ON") : lang === "ru" ? "ВЫКЛ" : "OFF"}
              </button>
            </div>
          </div>
          <div className="mt-1">
            {staleHours === null ? (
              <div className="text-xs text-slate-400">
                {lang === "ru" ? "Нет данных аддона" : "No addon data"}
              </div>
            ) : isStale ? (
              <div className="text-xs font-semibold text-rose-200">
                {lang === "ru"
                  ? `Устарело (${staleHours}ч) — сделай /reload`
                  : `Stale (${staleHours}h ago) — /reload in WoW`}
              </div>
            ) : (
              <div className="text-xs font-medium text-emerald-300">
                {lang === "ru"
                  ? `Свежий (${staleHours}ч назад)`
                  : `Fresh (${staleHours}h ago)`}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Mail Alert Banner */}
      {mailItems.length > 0 && (
        <div className="flex items-center justify-between rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          <div className="flex items-center gap-2">
            <Mail className="h-4 w-4 text-amber-300" />
            <span>
              {lang === "ru"
                ? `В почте лежит ${mailItems.length} поз. на общую сумму ${formatCopper(
                    mailItems.reduce((s, m) => s + (m.market_value_copper || 0), 0)
                  )}`
                : `${mailItems.length} item(s) waiting in mail (${formatCopper(
                    mailItems.reduce((s, m) => s + (m.market_value_copper || 0), 0)
                  )})`}
            </span>
          </div>
          <button
            onClick={onGoPortfolio}
            className="font-semibold text-amber-300 underline hover:text-white"
          >
            {lang === "ru" ? "Открыть портфель" : "Open portfolio"}
          </button>
        </div>
      )}

      {/* BLOCK 1: Ranked Buy Table */}
      <div className="rounded-2xl border border-[#1f2536] bg-[#111520] overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1f2536] px-5 py-3.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Sparkles className="h-4 w-4 text-emerald-400" />
            {lang === "ru"
              ? "Что купить сейчас (проверено от падающих ножей · лимит 22% кэша)"
              : "What to buy now (anti-falling-knife · 22% cash cap)"}
          </div>
          <div className="flex flex-wrap gap-2 text-[11px] font-mono text-slate-400">
            {Object.entries(winRates).map(([strat, st]) => (
              <span
                key={strat}
                className="rounded-md border border-[#262d40] bg-[#0e1118] px-2 py-0.5"
              >
                {strat}: <strong className="text-emerald-300">{st.win_rate_pct}%</strong> (n={st.total})
              </span>
            ))}
          </div>
        </div>

        {buys.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-400">
            {lang === "ru"
              ? "Сейчас нет безопасных покупок (все кандидаты либо в падающем тренде, либо без запаса ROI). Лучше подождать следующий срез."
              : "No safe buys right now (all candidates are in downtrend or low ROI). Wait for the next snapshot."}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#1f2536] bg-[#0e1118] text-[11px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-4 py-2.5">{lang === "ru" ? "Предмет" : "Item"}</th>
                  <th className="px-3 py-2.5 text-right">{lang === "ru" ? "Купить" : "Buy"}</th>
                  <th className="px-3 py-2.5 text-right">{lang === "ru" ? "Продать" : "Sell"}</th>
                  <th className="px-3 py-2.5 text-right">{lang === "ru" ? "Профит / ROI" : "Profit / ROI"}</th>
                  <th className="px-3 py-2.5 text-right">{lang === "ru" ? "Оборот" : "Vol"}</th>
                  <th className="px-3 py-2.5">{lang === "ru" ? "Срок" : "Window"}</th>
                  <th className="px-4 py-2.5">{lang === "ru" ? "Коммент" : "Comment"}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1a2030]">
                {buys.map((b) => {
                  const reg = REGIME_STYLES[b.regime] || REGIME_STYLES.RANGE;
                  const wr = winRates[b.strategy];
                  return (
                    <tr
                      key={b.item_id}
                      onClick={() => onInspect(b.item_id)}
                      className="cursor-pointer transition hover:bg-[#171c2b]"
                    >
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2.5">
                          <ItemIcon item={b} lang={lang} size="sm" />
                          <div className="min-w-0">
                            <div className="font-medium text-white truncate max-w-[220px]">
                              {b.name}
                            </div>
                            <div className="mt-0.5 flex items-center gap-1.5 text-[10px]">
                              <span className={`rounded border px-1.5 py-0.2 ${reg.cls}`}>
                                {lang === "ru" ? reg.labelRu : reg.labelEn}
                              </span>
                              <span className="text-slate-500 font-mono">
                                {b.strategy}
                                {wr && wr.total >= 3 ? ` · WR ${wr.win_rate_pct}%` : ""}
                              </span>
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="px-3 py-3 text-right font-mono">
                        <div className="text-emerald-300 font-semibold">{formatCopper(b.buy_max)}</div>
                        <div className="text-[10px] text-slate-400">
                          ×{b.suggested_qty} ({formatCopper(b.suggested_budget)})
                        </div>
                      </td>
                      <td className="px-3 py-3 text-right font-mono text-indigo-200 font-semibold">
                        {formatCopper(b.sell_target)}
                      </td>
                      <td className="px-3 py-3 text-right font-mono">
                        <div className="text-emerald-300 font-semibold">
                          +{formatCopper(b.est_profit_copper)}
                        </div>
                        <div className="text-[10px] text-emerald-400/80">+{b.roi_pct}%</div>
                      </td>
                      <td className="px-3 py-3 text-right font-mono text-slate-300">
                        ≈{formatVol(b.est_daily_vol, lang)}
                      </td>
                      <td className="px-3 py-3 font-mono text-slate-300">{b.sell_window}</td>
                      <td className="px-4 py-3 text-[11px] text-slate-400 max-w-[220px] truncate">
                        {b.comment || (b.is_1c_deposit ? (lang === "ru" ? "Залог 1c" : "1c deposit") : "—")}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* BLOCK 2: My Lots Action List */}
      <div className="rounded-2xl border border-[#1f2536] bg-[#111520] overflow-hidden">
        <div className="flex items-center justify-between border-b border-[#1f2536] px-5 py-3.5">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Target className="h-4 w-4 text-amber-400" />
            {lang === "ru"
              ? `Мои лоты на аукционе (${myLots.length})`
              : `My Active AH Lots (${myLots.length})`}
          </div>
        </div>

        {myLots.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-400">
            {lang === "ru" ? "Нет активных лотов на аукционе." : "No active auctions."}
          </div>
        ) : (
          <div className="divide-y divide-[#1a2030]">
            {myLots.map((lot) => {
              const badge = ACTION_BADGES[lot.action] || ACTION_BADGES.OK;
              const reg = REGIME_STYLES[lot.regime] || REGIME_STYLES.RANGE;
              const copyKey = `lot-${lot.item_id}`;
              return (
                <div
                  key={lot.item_id}
                  onClick={() => onInspect(lot.item_id)}
                  className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 cursor-pointer transition hover:bg-[#171c2b]"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <ItemIcon item={lot} lang={lang} size="sm" />
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-white truncate">{lot.name}</span>
                        <span className="font-mono text-xs text-slate-400">×{lot.qty_ah}</span>
                        <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${badge.cls}`}>
                          {lang === "ru" ? badge.ru : badge.en}
                        </span>
                        <span className={`rounded border px-1.5 py-0.5 text-[10px] ${reg.cls}`}>
                          {lang === "ru" ? reg.labelRu : reg.labelEn}
                        </span>
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-400">{lot.reason}</div>
                    </div>
                  </div>

                  <div className="flex items-center gap-4 font-mono text-xs">
                    <div className="text-right">
                      <div className="text-slate-400 text-[10px]">
                        {lang === "ru" ? "Мой / Рынок" : "Mine / Mkt"}
                      </div>
                      <div>
                        <span className="text-amber-300">{formatCopper(lot.my_price)}</span>
                        <span className="text-slate-500"> / </span>
                        <span className="text-white">{formatCopper(lot.market_price)}</span>
                      </div>
                    </div>
                    {lot.action !== "OK" && lot.suggested_price > 0 && (
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          copyText(copyKey, formatCopper(lot.suggested_price));
                        }}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-2.5 py-1.5 text-[11px] font-semibold text-indigo-200 hover:bg-indigo-500/25"
                        title={lang === "ru" ? "Скопировать цену" : "Copy price"}
                      >
                        {copiedId === copyKey ? (
                          <Check className="h-3.5 w-3.5 text-emerald-300" />
                        ) : (
                          <Copy className="h-3.5 w-3.5" />
                        )}
                        {formatCopper(lot.suggested_price)}
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};

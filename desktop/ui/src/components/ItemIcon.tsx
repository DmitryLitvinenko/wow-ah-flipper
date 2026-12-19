import React, { useRef, useState } from "react";
import { createPortal } from "react-dom";
import { formatCopper } from "../format";
import { Lang } from "../i18n";

export interface ItemIconData {
  item_id: number;
  name?: string;
  icon_url?: string;
  quality?: string;
  category?: string;
  vendor_price?: number | null;
  is_1c_deposit?: boolean;
}

interface Props {
  item: ItemIconData;
  lang: Lang;
  size?: "sm" | "md" | "lg";
}

const QUALITY_TEXT: Record<string, string> = {
  POOR: "text-slate-400",
  COMMON: "text-slate-100",
  UNCOMMON: "text-emerald-400",
  RARE: "text-sky-400",
  EPIC: "text-purple-400",
  LEGENDARY: "text-amber-400",
};

const QUALITY_BORDER: Record<string, string> = {
  POOR: "border-slate-500/50",
  COMMON: "border-slate-500/40",
  UNCOMMON: "border-emerald-500/50",
  RARE: "border-sky-500/50",
  EPIC: "border-purple-500/50",
  LEGENDARY: "border-amber-500/60",
};

const SIZE_CLS: Record<"sm" | "md" | "lg", string> = {
  sm: "h-6 w-6 rounded",
  md: "h-7 w-7 rounded-md",
  lg: "h-8 w-8 rounded-lg",
};

export const ItemIcon: React.FC<Props> = ({ item, lang, size = "md" }) => {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ left: number; top: number } | null>(null);

  const quality = (item.quality || "COMMON").toUpperCase();
  const qText = QUALITY_TEXT[quality] || QUALITY_TEXT.COMMON;
  const qBorder = QUALITY_BORDER[quality] || QUALITY_BORDER.COMMON;

  const vp = item.vendor_price;
  const hasVendorPrice = vp !== null && vp !== undefined && Number(vp) > 0;
  const isFreeDeposit = item.is_1c_deposit || (vp !== null && vp !== undefined && Number(vp) <= 0);
  const dep8h = hasVendorPrice ? Math.max(1, Math.floor(Number(vp) * 0.15)) : 1;
  const dep24h = hasVendorPrice ? Math.max(1, Math.floor(Number(vp) * 0.45)) : 1;

  const handleEnter = () => {
    const el = ref.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const tooltipW = 260;
    const left = Math.min(
      window.innerWidth - tooltipW - 12,
      Math.max(12, rect.right + 10)
    );
    const top = Math.min(window.innerHeight - 140, Math.max(12, rect.top - 8));
    setPos({ left, top });
  };

  return (
    <div
      ref={ref}
      onMouseEnter={handleEnter}
      onMouseLeave={() => setPos(null)}
      className="relative inline-flex shrink-0"
    >
      {item.icon_url ? (
        <img
          src={item.icon_url}
          alt=""
          loading="lazy"
          className={`${SIZE_CLS[size]} border ${qBorder} bg-[#0b0d12] object-cover`}
        />
      ) : (
        <div className={`${SIZE_CLS[size]} border border-[#242b3d] bg-[#1a2030]`} />
      )}

      {pos &&
        createPortal(
          <div
            style={{
              position: "fixed",
              left: pos.left,
              top: pos.top,
              zIndex: 9999,
              width: 260,
            }}
            className={`pointer-events-none rounded-xl border ${qBorder} bg-[#0b0e17]/95 p-3 shadow-2xl backdrop-blur-md`}
          >
            <div className="flex items-start gap-2.5">
              {item.icon_url && (
                <img
                  src={item.icon_url}
                  alt=""
                  className={`h-10 w-10 shrink-0 rounded-lg border ${qBorder} bg-[#080a10] object-cover`}
                />
              )}
              <div className="min-w-0">
                <div className={`text-xs font-semibold leading-snug ${qText}`}>
                  {item.name || `Item #${item.item_id}`}
                </div>
                <div className="mt-0.5 text-[11px] text-slate-400">
                  {item.category ? `${item.category} · ` : ""}
                  <span className="font-mono text-slate-500">#{item.item_id}</span>
                </div>
              </div>
            </div>

            <div className="mt-2.5 space-y-1 border-t border-[#1f2536] pt-2 text-[11px]">
              <div className="flex items-center justify-between">
                <span className="text-slate-400">
                  {lang === "ru" ? "Цена у вендора:" : "Vendor sell price:"}
                </span>
                {hasVendorPrice ? (
                  <span className="font-mono font-semibold text-amber-300">
                    {formatCopper(Number(vp))}
                  </span>
                ) : isFreeDeposit ? (
                  <span className="font-medium text-emerald-400">
                    {lang === "ru" ? "Не продаётся" : "No sell price"}
                  </span>
                ) : (
                  <span className="font-mono text-slate-500">—</span>
                )}
              </div>

              <div className="flex items-center justify-between">
                <span className="text-slate-400">
                  {lang === "ru" ? "Депозит (8ч / 24ч):" : "AH Deposit (8h / 24h):"}
                </span>
                {isFreeDeposit ? (
                  <span className="font-mono font-semibold text-emerald-400">
                    1c {lang === "ru" ? "(бесплатно)" : "(free)"}
                  </span>
                ) : hasVendorPrice ? (
                  <span className="font-mono text-slate-200">
                    {formatCopper(dep8h)} / {formatCopper(dep24h)}
                  </span>
                ) : (
                  <span className="font-mono text-slate-500">—</span>
                )}
              </div>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
};

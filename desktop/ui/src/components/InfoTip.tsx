import React, { useRef, useState } from "react";
import { createPortal } from "react-dom";
import { HelpCircle } from "lucide-react";

interface Props {
  text: string;
}

export const InfoTip: React.FC<Props> = ({ text }) => {
  const triggerRef = useRef<HTMLSpanElement | null>(null);
  const [pos, setPos] = useState<{ top: number; left: number; below: boolean } | null>(null);

  const show = () => {
    const el = triggerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const below = rect.top < 90;
    const clampedLeft = Math.max(130, Math.min(window.innerWidth - 130, rect.left + rect.width / 2));
    setPos({
      top: below ? rect.bottom + 8 : rect.top - 8,
      left: clampedLeft,
      below,
    });
  };

  const hide = () => setPos(null);

  return (
    <>
      <span
        ref={triggerRef}
        onMouseEnter={show}
        onMouseLeave={hide}
        className="inline-flex items-center align-middle ml-1 cursor-help text-slate-500 hover:text-indigo-300"
      >
        <HelpCircle className="h-3.5 w-3.5" />
      </span>
      {pos &&
        createPortal(
          <div
            style={{
              position: "fixed",
              top: pos.top,
              left: pos.left,
              transform: pos.below ? "translate(-50%, 0)" : "translate(-50%, -100%)",
              zIndex: 9999,
            }}
            className="pointer-events-none w-64 rounded-xl border border-indigo-500/40 bg-[#0b0e16] px-3 py-2 text-left font-sans text-xs font-normal normal-case leading-snug text-slate-100 shadow-2xl"
          >
            {text}
          </div>,
          document.body
        )}
    </>
  );
};

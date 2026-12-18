import React from "react";
import { HelpCircle } from "lucide-react";

interface Props {
  text: string;
}

export const InfoTip: React.FC<Props> = ({ text }) => (
  <span
    className="group relative inline-flex items-center align-middle ml-1 cursor-help text-slate-500 hover:text-indigo-300"
    title={text}
  >
    <HelpCircle className="h-3 w-3" />
    <span className="pointer-events-none invisible absolute bottom-full left-1/2 z-50 mb-1.5 w-56 -translate-x-1/2 rounded-lg border border-[#2a3248] bg-[#0b0e15] px-2.5 py-1.5 text-left font-sans text-[11px] font-normal normal-case leading-snug text-slate-200 shadow-xl group-hover:visible">
      {text}
    </span>
  </span>
);

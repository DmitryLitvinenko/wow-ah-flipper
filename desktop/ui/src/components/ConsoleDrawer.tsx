import React, { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  ExternalLink,
  Maximize2,
  Minimize2,
  Power,
  Terminal,
  Trash2,
} from "lucide-react";
import { api } from "../api";
import { dict, Lang } from "../i18n";

interface Props {
  lang: Lang;
  open: boolean;
  onToggleOpen: () => void;
  watchRunning: boolean;
  togglingWatch: boolean;
  onToggleWatch: () => void;
  onOpenExternalTerminal: () => void;
}

const MAX_LINES = 400;

function lineColor(line: string): string {
  const low = line.toLowerCase();
  if (low.includes("error") || low.includes("traceback") || low.includes("stopped") || low.includes("failed")) {
    return "text-rose-400";
  }
  if (low.includes("started") || low.includes("saved") || low.includes("collected") || low.includes("snapshot #") || low.includes("ok")) {
    return "text-emerald-400";
  }
  if (low.includes("304") || low.includes("not modified") || low.includes("waiting") || low.includes("next")) {
    return "text-sky-300";
  }
  return "text-slate-300";
}

export const ConsoleDrawer: React.FC<Props> = ({
  lang,
  open,
  onToggleOpen,
  watchRunning,
  togglingWatch,
  onToggleWatch,
  onOpenExternalTerminal,
}) => {
  const tr = dict[lang];
  const [tall, setTall] = useState<boolean>(false);
  const [lines, setLines] = useState<string[]>([]);
  const [connected, setConnected] = useState<boolean>(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottomRef = useRef<boolean>(true);

  useEffect(() => {
    const es = new EventSource(`${api.baseUrl}/api/logs/stream`);
    es.onopen = () => setConnected(true);
    es.onerror = () => setConnected(false);
    es.addEventListener("init", (ev: MessageEvent) => {
      try {
        const data = JSON.parse(ev.data);
        if (Array.isArray(data.lines)) {
          setLines(data.lines.slice(-MAX_LINES));
        }
      } catch {
        // ignore
      }
    });
    es.addEventListener("lines", (ev: MessageEvent) => {
      try {
        const data = JSON.parse(ev.data);
        if (Array.isArray(data.lines) && data.lines.length > 0) {
          setLines((prev) => [...prev, ...data.lines].slice(-MAX_LINES));
        }
      } catch {
        // ignore
      }
    });
    return () => es.close();
  }, []);

  useEffect(() => {
    if (!open || !stickToBottomRef.current) return;
    const el = scrollRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [lines, open, tall]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const dist = el.scrollHeight - el.scrollTop - el.clientHeight;
    stickToBottomRef.current = dist < 32;
  };

  const handleClear = async (e: React.MouseEvent) => {
    e.stopPropagation();
    await api.clearLogs();
    setLines([]);
  };

  const lastLine = lines.length > 0 ? lines[lines.length - 1] : "";

  return (
    <div className="shrink-0 border-t-2 border-indigo-500/40 bg-[#111522] shadow-[0_-6px_24px_rgba(0,0,0,0.45)]">
      {/* Slim Header / Toggle Bar */}
      <div
        onClick={onToggleOpen}
        className="flex items-center justify-between gap-3 px-4 py-2 cursor-pointer hover:bg-[#171d2e] transition select-none"
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <Terminal className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
          <span className="text-xs font-semibold text-slate-200 whitespace-nowrap">
            {tr.consoleTitle}
          </span>
          <span
            className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-mono font-bold ${
              watchRunning
                ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/30"
                : "bg-[#151925] text-slate-400 border border-[#242b3d]"
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                watchRunning ? "bg-emerald-400 animate-pulse" : "bg-slate-500"
              }`}
            />
            {watchRunning ? tr.consoleRunning : tr.consoleStopped}
          </span>
          {!open && lastLine && (
            <span className={`truncate font-mono text-[11px] opacity-80 ${lineColor(lastLine)}`}>
              {lastLine}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5 shrink-0" onClick={(e) => e.stopPropagation()}>
          <button
            onClick={onToggleWatch}
            disabled={togglingWatch}
            className={`flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium transition ${
              watchRunning
                ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25"
                : "border-[#262d40] bg-[#151925] text-slate-300 hover:text-white"
            }`}
          >
            <Power className="w-3 h-3" />
            {watchRunning ? tr.consoleRunning : tr.consoleStopped}
          </button>

          {open && (
            <>
              <button
                onClick={onOpenExternalTerminal}
                title={tr.consoleOpenTerminal}
                className="flex items-center gap-1 rounded-md border border-[#262d40] bg-[#151925] px-2 py-0.5 text-[11px] text-slate-400 hover:text-slate-200 transition"
              >
                <ExternalLink className="w-3 h-3" />
                {tr.consoleOpenTerminal}
              </button>
              <button
                onClick={handleClear}
                title={tr.consoleClear}
                className="rounded-md border border-[#262d40] bg-[#151925] p-1 text-slate-400 hover:text-rose-300 transition"
              >
                <Trash2 className="w-3 h-3" />
              </button>
              <button
                onClick={() => setTall((v) => !v)}
                className="rounded-md border border-[#262d40] bg-[#151925] p-1 text-slate-400 hover:text-white transition"
              >
                {tall ? <Minimize2 className="w-3 h-3" /> : <Maximize2 className="w-3 h-3" />}
              </button>
            </>
          )}

          <button
            onClick={onToggleOpen}
            className="rounded-md p-1 text-slate-400 hover:text-white transition"
          >
            {open ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
          </button>
        </div>
      </div>

      {/* Live Log Viewport */}
      {open && (
        <div
          ref={scrollRef}
          onScroll={handleScroll}
          className={`${
            tall ? "h-[400px]" : "h-[210px]"
          } overflow-y-auto bg-[#07090e] border-t border-[#1a2030] px-4 py-2.5 font-mono text-[11px] leading-relaxed`}
        >
          {lines.length === 0 ? (
            <div className="text-slate-500 py-4">{tr.consoleEmpty}</div>
          ) : (
            lines.map((ln, i) => (
              <div key={i} className={`whitespace-pre-wrap break-all ${lineColor(ln)}`}>
                {ln}
              </div>
            ))
          )}
          {!connected && (
            <div className="text-[10px] text-amber-400/80 mt-1">
              • reconnecting log stream...
            </div>
          )}
        </div>
      )}
    </div>
  );
};

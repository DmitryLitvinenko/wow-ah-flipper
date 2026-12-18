import React, { useEffect, useState } from "react";
import { Search, Star, X } from "lucide-react";
import { api } from "../api";

interface Props {
  open: boolean;
  onClose: () => void;
  onSelectItem: (itemId: number) => void;
  onAddWatchlist: (itemId: number) => void;
}

export const CommandPalette: React.FC<Props> = ({
  open,
  onClose,
  onSelectItem,
  onAddWatchlist,
}) => {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<any[]>([]);

  useEffect(() => {
    if (!open) return;
    let active = true;
    const timer = setTimeout(async () => {
      try {
        const res = await api.searchItems(query);
        if (active) setResults(res.items || []);
      } catch {
        if (active) setResults([]);
      }
    }, 120);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [open, query]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/65 pt-24 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-xl overflow-hidden rounded-2xl border border-[#283044] bg-[#111520] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-3 border-b border-[#23293a] px-4 py-3">
          <Search className="h-4 w-4 text-slate-400" />
          <input
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search item by Russian/English name or ID (e.g. Э'ко, 262890)..."
            className="flex-1 bg-transparent text-sm text-white placeholder-slate-500 outline-none"
          />
          <button onClick={onClose} className="text-slate-400 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-96 overflow-y-auto divide-y divide-[#1b2030]">
          {results.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-500">
              No matching items in local cache.
            </div>
          ) : (
            results.map((item) => (
              <div
                key={item.item_id}
                className="flex items-center justify-between px-4 py-2.5 hover:bg-[#191f2e]"
              >
                <button
                  onClick={() => {
                    onSelectItem(item.item_id);
                    onClose();
                  }}
                  className="flex flex-1 items-center gap-3 text-left"
                >
                  <span className="text-sm font-medium text-slate-100">{item.name}</span>
                  <span className="font-mono text-xs text-slate-500">#{item.item_id}</span>
                  {(!item.vendor_price || item.vendor_price === 0) && (
                    <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300">
                      1c
                    </span>
                  )}
                </button>
                <button
                  onClick={() => onAddWatchlist(item.item_id)}
                  className="flex items-center gap-1 rounded-lg border border-[#262d40] bg-[#141824] px-2 py-1 text-xs text-amber-300 hover:bg-amber-500/15"
                  title="Add to My Trading Items"
                >
                  <Star className="h-3 w-3" />
                  Track
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};

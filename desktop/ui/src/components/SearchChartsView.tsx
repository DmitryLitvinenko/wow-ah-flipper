import React, { useEffect, useState } from "react";
import { Database, LineChart, Loader2, Search, Star } from "lucide-react";
import { api } from "../api";
import { dict, Lang } from "../i18n";
import { ItemInspector } from "./ItemInspector";

interface Props {
  lang: Lang;
  since: string;
  favoriteIds: Set<number>;
  onToggleFavorite: (itemId: number) => void;
  onToast: (msg: string) => void;
}

const QUALITY_COLORS: Record<string, string> = {
  POOR: "text-slate-400",
  COMMON: "text-slate-100",
  UNCOMMON: "text-emerald-400",
  RARE: "text-sky-400",
  EPIC: "text-purple-400",
  LEGENDARY: "text-amber-400",
};

export const SearchChartsView: React.FC<Props> = ({
  lang,
  since,
  favoriteIds,
  onToggleFavorite,
  onToast,
}) => {
  const tr = dict[lang];
  const [query, setQuery] = useState("");
  const [focused, setFocused] = useState(false);
  const [results, setResults] = useState<any[]>([]);
  const [searching, setSearching] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [catalog, setCatalog] = useState<{
    total_commodities: number;
    indexed_commodities: number;
    syncing: boolean;
  } | null>(null);

  const loadCatalogStatus = async () => {
    try {
      const st = await api.catalogStatus();
      setCatalog(st);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadCatalogStatus();
  }, []);

  useEffect(() => {
    if (!catalog?.syncing) return;
    const id = setInterval(loadCatalogStatus, 2500);
    return () => clearInterval(id);
  }, [catalog?.syncing]);

  useEffect(() => {
    const q = query.trim();
    if (!q && !focused && selectedId !== null) return;
    let cancelled = false;
    setSearching(true);
    const timer = setTimeout(async () => {
      try {
        const res = await api.searchItems(q, lang);
        if (!cancelled) setResults(res?.items || []);
      } catch {
        if (!cancelled) setResults([]);
      } finally {
        if (!cancelled) setSearching(false);
      }
    }, q ? 180 : 0);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [query, lang, focused]);

  const handleSyncCatalog = async () => {
    try {
      const res = await api.syncCatalog();
      if (res?.ok) {
        onToast(tr.searchCatalogStarted);
        await loadCatalogStatus();
      } else if (res?.error) {
        onToast(res.error);
      }
    } catch (e: any) {
      onToast(e.message);
    }
  };

  const missingCount = catalog
    ? Math.max(0, catalog.total_commodities - catalog.indexed_commodities)
    : 0;

  return (
    <div className="space-y-4">
      {/* Search Header Card */}
      <div className="rounded-2xl border border-[#1f2536] bg-[#111520] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <LineChart className="w-4 h-4 text-indigo-400" />
              {tr.searchTabTitle}
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">{tr.searchTabSub}</p>
          </div>

          {catalog && catalog.total_commodities > 0 && (
            <div className="flex items-center gap-2">
              <span className="text-[11px] font-mono text-slate-400 flex items-center gap-1.5 bg-[#151925] border border-[#1f2536] rounded-lg px-2.5 py-1">
                <Database className="w-3 h-3 text-indigo-400" />
                {tr.searchCatalogIndex}: {catalog.indexed_commodities} / {catalog.total_commodities}
              </span>
              {missingCount > 0 && (
                <button
                  onClick={handleSyncCatalog}
                  disabled={catalog.syncing}
                  className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium bg-indigo-500/20 text-indigo-200 border border-indigo-500/40 hover:bg-indigo-500/30 transition disabled:opacity-50"
                >
                  {catalog.syncing && <Loader2 className="w-3 h-3 animate-spin" />}
                  {catalog.syncing ? tr.searchCatalogSyncing : tr.searchCatalogSync}
                </button>
              )}
            </div>
          )}
        </div>

        {/* Search Input + Live Results */}
        <div className="relative">
          <Search className="w-4 h-4 text-slate-500 absolute left-3.5 top-3" />
          <input
            type="text"
            value={query}
            onFocus={() => setFocused(true)}
            onBlur={() => setTimeout(() => setFocused(false), 180)}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={tr.searchTabPlaceholder}
            className="w-full rounded-xl border border-[#242b3d] bg-[#0e1118] py-2.5 pl-10 pr-10 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
          {searching && (
            <Loader2 className="w-4 h-4 text-indigo-400 animate-spin absolute right-3.5 top-3" />
          )}

          {(focused || (query.trim().length > 0 && selectedId === null)) && (
            <div className="mt-2 max-h-72 overflow-y-auto rounded-xl border border-[#242b3d] bg-[#0e1118] divide-y divide-[#1a2030]">
              {!query.trim() && results.length > 0 && (
                <div className="px-3.5 py-1.5 text-[11px] font-medium text-slate-400 bg-[#131722]">
                  {tr.favoritesSuggestions}
                </div>
              )}
              {results.length === 0 && !searching ? (
                <div className="px-4 py-4 text-center text-xs text-slate-500">
                  {tr.noSearchMatches}
                </div>
              ) : (
                results.map((item) => {
                  const qColor = QUALITY_COLORS[item.quality] || "text-slate-100";
                  const isFav = favoriteIds.has(item.item_id);
                  return (
                    <div
                      key={item.item_id}
                      onMouseDown={(e) => {
                        e.preventDefault();
                        setSelectedId(item.item_id);
                        setFocused(false);
                      }}
                      className={`flex items-center justify-between px-3.5 py-2 cursor-pointer transition hover:bg-[#161c2b] ${
                        selectedId === item.item_id ? "bg-indigo-500/10" : ""
                      }`}
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        {item.icon_url ? (
                          <img
                            src={item.icon_url}
                            alt=""
                            className="w-7 h-7 rounded border border-[#242b3d] shrink-0"
                            loading="lazy"
                          />
                        ) : (
                          <div className="w-7 h-7 rounded bg-[#1a2030] border border-[#242b3d] shrink-0" />
                        )}
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className={`text-xs font-medium truncate ${qColor}`}>
                              {item.name}
                            </span>
                            {item.is_1c_deposit && (
                              <span className="px-1 py-0.5 text-[10px] rounded bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 font-mono">
                                {tr.badge1c}
                              </span>
                            )}
                          </div>
                          <div className="text-[10px] text-slate-500 font-mono">
                            #{item.item_id}
                            {item.category ? ` · ${item.category}` : ""}
                          </div>
                        </div>
                      </div>

                      <button
                        onMouseDown={(e) => {
                          e.preventDefault();
                          e.stopPropagation();
                          onToggleFavorite(item.item_id);
                        }}
                        className={`p-1.5 rounded-lg border text-xs transition ${
                          isFav
                            ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
                            : "border-[#242b3d] bg-[#151925] text-slate-400 hover:text-amber-300"
                        }`}
                      >
                        <Star className="w-3.5 h-3.5" fill={isFav ? "currentColor" : "none"} />
                      </button>
                    </div>
                  );
                })
              )}
            </div>
          )}
        </div>
      </div>

      {/* Inline Full Interactive Chart + Heatmap + Ladder */}
      {selectedId ? (
        <ItemInspector
          itemId={selectedId}
          lang={lang}
          since={since}
          isFavorite={favoriteIds.has(selectedId)}
          onToggleFavorite={onToggleFavorite}
          inline
        />
      ) : (
        <div className="rounded-2xl border border-dashed border-[#242b3d] bg-[#111520]/60 p-10 text-center text-sm text-slate-400">
          {tr.searchTabEmpty}
        </div>
      )}
    </div>
  );
};

import { useMemo, useState } from 'react';
import { BookOpen, Cpu, Plus, Search, Sparkles } from 'lucide-react';
import type { CategoryType, GraphSpec, ProcessorSpec } from '../types/graph';

const CATEGORY_ORDER: CategoryType[] = [
  'source',
  'separate',
  'enhance',
  'surgical',
  'master',
  'transform',
  'analyze',
];

const CATEGORY_LABELS: Record<CategoryType, string> = {
  source: 'Sources',
  separate: 'Separation',
  enhance: 'Enhancement & Repair',
  surgical: 'Surgical Masking',
  master: 'Mastering',
  transform: 'Transform & Mix',
  analyze: 'Diagnostics & X-Ray',
};

interface NodeLibraryProps {
  processors: ProcessorSpec[];
  recipes: GraphSpec[];
  activeRecipeId: string;
  onAddNode: (spec: ProcessorSpec) => void;
  onLoadRecipe: (recipe: GraphSpec) => void;
}

export function NodeLibrary({
  processors,
  recipes,
  activeRecipeId,
  onAddNode,
  onLoadRecipe,
}: NodeLibraryProps) {
  const [query, setQuery] = useState('');
  const [tab, setTab] = useState<'nodes' | 'recipes'>('nodes');

  const grouped = useMemo(() => {
    const q = query.trim().toLowerCase();
    const map = new Map<CategoryType, ProcessorSpec[]>();
    for (const c of CATEGORY_ORDER) map.set(c, []);
    for (const p of processors) {
      if (
        q &&
        !p.label.toLowerCase().includes(q) &&
        !p.description.toLowerCase().includes(q) &&
        !p.category.includes(q)
      ) {
        continue;
      }
      map.get(p.category)?.push(p);
    }
    return map;
  }, [processors, query]);

  return (
    <aside className="flex h-full w-[256px] shrink-0 flex-col border-r border-white/[0.08] bg-[#0d1424]">
      {/* Segmented Switcher */}
      <div className="p-2.5 pb-2">
        <div className="flex rounded-xl border border-white/[0.07] bg-[#080c16] p-1 gap-1">
          <button
            type="button"
            onClick={() => setTab('nodes')}
            className={`flex flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg py-1.5 text-[11.5px] font-semibold transition-ui ${
              tab === 'nodes'
                ? 'bg-[#7c3aed]/25 text-violet-200 ring-1 ring-inset ring-violet-400/35'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Cpu className="h-3.5 w-3.5 shrink-0" />
            Nodes
            <span className="mono text-[10px] opacity-75">{processors.length}</span>
          </button>
          <button
            type="button"
            onClick={() => setTab('recipes')}
            className={`flex flex-1 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg py-1.5 text-[11.5px] font-semibold transition-ui ${
              tab === 'recipes'
                ? 'bg-[#22c55e]/20 text-emerald-200 ring-1 ring-inset ring-emerald-400/35'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <BookOpen className="h-3.5 w-3.5 shrink-0" />
            Recipes
            <span className="mono text-[10px] opacity-75">{recipes.length}</span>
          </button>
        </div>
      </div>

      {tab === 'nodes' ? (
        <>
          <div className="px-2.5 pb-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-500" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search processors..."
                aria-label="Search processors"
                className="w-full rounded-lg border border-white/[0.08] bg-[#080c16] py-1.5 pl-8 pr-2.5 text-xs text-slate-100 placeholder:text-slate-500 transition-ui focus:border-violet-500/70"
              />
            </div>
          </div>

          <div className="studio-scroll flex-1 overflow-y-auto px-2.5 pb-4 space-y-4">
            {CATEGORY_ORDER.map((cat) => {
              const items = grouped.get(cat) || [];
              if (!items.length) return null;
              return (
                <div key={cat}>
                  <div className="mb-1.5 px-1 text-[10px] font-semibold uppercase tracking-[0.09em] text-slate-500">
                    {CATEGORY_LABELS[cat]}
                  </div>
                  <div className="space-y-1.5">
                    {items.map((spec) => (
                      <button
                        key={spec.type_id}
                        type="button"
                        onClick={() => onAddNode(spec)}
                        className="group flex w-full items-start gap-2.5 rounded-xl border border-white/[0.06] bg-[#131b2e]/90 p-2.5 text-left transition-ui hover:border-violet-400/35 hover:bg-[#19233c]"
                      >
                        <span
                          className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
                          style={{
                            background: spec.available ? spec.color : '#64748b',
                            boxShadow: spec.available ? `0 0 8px ${spec.color}88` : 'none',
                          }}
                        />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center justify-between gap-1.5">
                            <span className="truncate text-[11.5px] font-semibold text-slate-100">
                              {spec.label}
                            </span>
                            <Plus className="h-3.5 w-3.5 shrink-0 text-violet-300 opacity-0 transition-ui group-hover:opacity-100" />
                          </div>
                          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[9.5px] text-slate-400">
                            {spec.engine_kind === 'neural' ? (
                              <span className="inline-flex shrink-0 items-center gap-0.5 whitespace-nowrap rounded bg-violet-500/18 px-1.5 py-[1px] font-medium text-violet-200">
                                <Sparkles className="h-2.5 w-2.5 shrink-0" />
                                {spec.available ? 'AI Ready' : 'Optional'}
                              </span>
                            ) : (
                              <span className="whitespace-nowrap rounded bg-cyan-500/12 px-1.5 py-[1px] font-medium text-cyan-300">
                                DSP Fast
                              </span>
                            )}
                            <span className="truncate text-slate-500">{spec.license}</span>
                          </div>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        </>
      ) : (
        <div className="studio-scroll flex-1 overflow-y-auto p-2.5 space-y-2">
          {recipes.map((r) => {
            const active = r.id === activeRecipeId;
            return (
              <button
                key={r.id}
                type="button"
                onClick={() => onLoadRecipe(r)}
                className={`w-full rounded-xl border p-3 text-left transition-ui ${
                  active
                    ? 'border-violet-400/55 bg-violet-500/12 shadow-[0_0_20px_rgba(124,58,237,0.16)]'
                    : 'border-white/[0.07] bg-[#131b2e]/90 hover:border-white/[0.16] hover:bg-[#19233c]'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-white">{r.name}</span>
                </div>
                <p className="mt-1.5 line-clamp-3 text-[11px] leading-relaxed text-slate-400">
                  {r.description}
                </p>
                <div className="mt-2.5 flex items-center gap-2">
                  <span className="mono whitespace-nowrap rounded-md bg-black/30 px-1.5 py-0.5 text-[9.5px] font-medium text-violet-300">
                    {r.nodes.length} nodes
                  </span>
                  <span className="mono whitespace-nowrap rounded-md bg-black/30 px-1.5 py-0.5 text-[9.5px] font-medium text-emerald-300">
                    {r.edges.length} links
                  </span>
                </div>
              </button>
            );
          })}
        </div>
      )}
    </aside>
  );
}

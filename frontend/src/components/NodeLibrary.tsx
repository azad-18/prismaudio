import { useMemo, useState } from 'react';
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  Cpu,
  PanelLeftClose,
  Plus,
  Search,
  Sparkles,
  X,
} from 'lucide-react';
import {
  getCategoryAccent,
  type CategoryType,
  type GraphSpec,
  type ProcessorSpec,
} from '../types/graph';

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
  width: number;
  processors: ProcessorSpec[];
  recipes: GraphSpec[];
  activeRecipeId: string;
  onAddNode: (spec: ProcessorSpec) => void;
  onLoadRecipe: (recipe: GraphSpec) => void;
  onCollapse: () => void;
}

export function NodeLibrary({
  width,
  processors,
  recipes,
  activeRecipeId,
  onAddNode,
  onLoadRecipe,
  onCollapse,
}: NodeLibraryProps) {
  const [query, setQuery] = useState('');
  const [tab, setTab] = useState<'nodes' | 'recipes'>('nodes');
  const [collapsedCats, setCollapsedCats] = useState<Partial<Record<CategoryType, boolean>>>({});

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

  const matchCount = useMemo(() => {
    let n = 0;
    for (const list of grouped.values()) n += list.length;
    return n;
  }, [grouped]);

  const toggleCategory = (cat: CategoryType) => {
    setCollapsedCats((prev) => ({ ...prev, [cat]: !prev[cat] }));
  };

  return (
    <aside
      style={{ width }}
      aria-label="Processor and recipe library"
      className="flex h-full shrink-0 flex-col bg-[#16181c]"
    >
      {/* Library Tab Header */}
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-white/[0.07] bg-[#121417] px-2">
        <div
          role="tablist"
          aria-label="Library sections"
          className="flex h-full items-stretch gap-0.5"
        >
          <button
            type="button"
            role="tab"
            id="lib-tab-nodes"
            aria-selected={tab === 'nodes'}
            onClick={() => setTab('nodes')}
            className="hw-tab inline-flex items-center gap-1.5 whitespace-nowrap px-2.5 text-[11px] font-medium text-[#aab2bd] transition-ui hover:text-[#f1f3f5]"
          >
            <Cpu className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            Nodes
            <span className="mono text-[9.5px] text-[#b4bcc8]">{processors.length}</span>
          </button>
          <button
            type="button"
            role="tab"
            id="lib-tab-recipes"
            aria-selected={tab === 'recipes'}
            onClick={() => setTab('recipes')}
            className="hw-tab inline-flex items-center gap-1.5 whitespace-nowrap px-2.5 text-[11px] font-medium text-[#c0c7d1] transition-ui hover:text-[#f1f3f5]"
          >
            <BookOpen className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            Recipes
            <span className="mono text-[9.5px] text-[#b4bcc8]">{recipes.length}</span>
          </button>
        </div>

        <button
          type="button"
          onClick={onCollapse}
          aria-label="Collapse library panel"
          title="Collapse library"
          className="flex h-6 w-6 items-center justify-center rounded text-[#9aa3b0] transition-ui hover:bg-white/[0.07] hover:text-[#f1f3f5]"
        >
          <PanelLeftClose className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>

      {/* Nodes Tab Panel */}
      <div
        role="tabpanel"
        aria-labelledby="lib-tab-nodes"
        hidden={tab !== 'nodes'}
        className={tab === 'nodes' ? 'flex min-h-0 flex-1 flex-col' : undefined}
      >
        <div className="border-b border-white/[0.06] p-2">
          <div className="relative">
            <Search
              className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[#9aa3b0]"
              aria-hidden="true"
            />
            <input
              id="node-filter-input"
              name="node-filter"
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter processors..."
              aria-label="Filter processors"
              className="hw-lcd w-full rounded-md py-1.5 pl-8 pr-7 text-[11.5px] text-[#f1f3f5] placeholder:text-[#8f98a6] transition-ui focus:border-[#f0a020]/70"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery('')}
                aria-label="Clear filter"
                className="absolute right-1.5 top-1.5 flex h-4 w-4 items-center justify-center rounded text-[#9aa3b0] hover:bg-white/[0.08] hover:text-[#f1f3f5]"
              >
                <X className="h-3 w-3" aria-hidden="true" />
              </button>
            )}
          </div>
          {query && (
            <div className="mono mt-1.5 px-0.5 text-[9.5px] text-[#9aa3b0]">
              {matchCount} {matchCount === 1 ? 'module' : 'modules'} matching
            </div>
          )}
        </div>

        <div className="studio-scroll flex-1 overflow-y-auto px-2 py-2 space-y-2.5">
          {matchCount === 0 && (
            <div className="rounded-md border border-white/[0.06] bg-[#121417] px-3 py-5 text-center text-[11px] text-[#9aa3b0]">
              No processors match “{query}”.
            </div>
          )}

          {CATEGORY_ORDER.map((cat) => {
            const items = grouped.get(cat) || [];
            if (!items.length) return null;
            const isCollapsed = Boolean(collapsedCats[cat]) && !query.trim();
            const catAccent = getCategoryAccent(cat, true);
            return (
              <section key={cat}>
                <button
                  type="button"
                  onClick={() => toggleCategory(cat)}
                  aria-expanded={!isCollapsed}
                  className="mb-1 flex w-full items-center justify-between rounded px-1 py-0.5 text-left text-[10px] font-semibold uppercase tracking-[0.08em] text-[#9aa3b0] transition-ui hover:text-[#d0d5dd]"
                >
                  <span className="flex items-center gap-1.5">
                    {isCollapsed ? (
                      <ChevronRight className="h-3 w-3 shrink-0" aria-hidden="true" />
                    ) : (
                      <ChevronDown className="h-3 w-3 shrink-0" aria-hidden="true" />
                    )}
                    <span
                      className="h-1.5 w-1.5 rounded-full"
                      style={{ background: catAccent }}
                      aria-hidden="true"
                    />
                    {CATEGORY_LABELS[cat]}
                  </span>
                  <span className="mono text-[9.5px] font-normal text-[#9aa3b0]">{items.length}</span>
                </button>

                {!isCollapsed && (
                  <div className="space-y-1">
                    {items.map((spec) => {
                      const accent = getCategoryAccent(spec.category, spec.available);
                      return (
                        <button
                          key={spec.type_id}
                          type="button"
                          onClick={() => onAddNode(spec)}
                          title={spec.description}
                          className="group relative flex w-full items-start gap-2 overflow-hidden rounded-md border border-white/[0.06] bg-[#1c1f24] py-2 pl-3 pr-2 text-left transition-ui hover:border-white/[0.16] hover:bg-[#23272e]"
                        >
                          <span
                            className="absolute inset-y-0 left-0 w-[2px] opacity-85 group-hover:opacity-100"
                            style={{ background: accent }}
                            aria-hidden="true"
                          />
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center justify-between gap-1.5">
                              <span className="truncate text-[11.5px] font-medium text-[#f1f3f5]">
                                {spec.label}
                              </span>
                              <Plus
                                className="h-3.5 w-3.5 shrink-0 text-[#f0a020] opacity-0 transition-ui group-hover:opacity-100"
                                aria-hidden="true"
                              />
                            </div>
                            <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[9px] text-[#9aa3b0]">
                              {spec.engine_kind === 'neural' ? (
                                <span
                                  className="mono inline-flex shrink-0 items-center gap-0.5 whitespace-nowrap rounded-sm border border-[#f0a020]/30 bg-[#f0a020]/10 px-1 py-[1px] font-medium uppercase text-[#f5b84d]"
                                >
                                  <Sparkles className="h-2.5 w-2.5 shrink-0" aria-hidden="true" />
                                  {spec.available ? 'AI Ready' : 'Optional'}
                                </span>
                              ) : (
                                <span className="mono whitespace-nowrap rounded-sm border border-[#2ec4d6]/25 bg-[#2ec4d6]/10 px-1 py-[1px] font-medium uppercase text-[#5ad1df]">
                                  DSP
                                </span>
                              )}
                              <span className="truncate">{spec.license}</span>
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}
              </section>
            );
          })}
        </div>
      </div>

      {/* Recipes Tab Panel */}
      <div
        role="tabpanel"
        aria-labelledby="lib-tab-recipes"
        hidden={tab !== 'recipes'}
        className={tab === 'recipes' ? 'studio-scroll flex-1 overflow-y-auto p-2 space-y-1.5' : undefined}
      >
        {recipes.map((r) => {
          const active = r.id === activeRecipeId;
          return (
            <button
              key={r.id}
              type="button"
              onClick={() => onLoadRecipe(r)}
              className={`relative w-full overflow-hidden rounded-md border p-2.5 pl-3 text-left transition-ui ${
                active
                  ? 'border-[#f0a020]/45 bg-[#22262d]'
                  : 'border-white/[0.06] bg-[#1c1f24] hover:border-white/[0.15] hover:bg-[#23272e]'
              }`}
            >
              {active && (
                <span
                  className="absolute inset-y-0 left-0 w-[3px] bg-[#f0a020]"
                  aria-hidden="true"
                />
              )}
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11.5px] font-semibold text-[#f1f3f5]">{r.name}</span>
                {active && (
                  <span className="mono shrink-0 rounded-sm border border-[#f0a020]/35 bg-[#f0a020]/12 px-1 py-[1px] text-[8.5px] font-semibold uppercase text-[#f5b84d]">
                    Active
                  </span>
                )}
              </div>
              <p className="mt-1 line-clamp-3 text-[10.5px] leading-relaxed text-[#9ca4b0]">
                {r.description}
              </p>
              <div className="mt-2 flex items-center gap-1.5">
                <span className="mono hw-lcd rounded-sm px-1.5 py-0.5 text-[9px] text-[#aab2bd]">
                  {r.nodes.length} nodes
                </span>
                <span className="mono hw-lcd rounded-sm px-1.5 py-0.5 text-[9px] text-[#5ad1df]">
                  {r.edges.length} links
                </span>
              </div>
            </button>
          );
        })}
      </div>
    </aside>
  );
}

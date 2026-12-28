import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Background,
  BackgroundVariant,
  Controls,
  ReactFlow,
  addEdge,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
} from '@xyflow/react';
import {
  Download,
  Loader2,
  Play,
  RefreshCw,
  Sparkles,
  Upload,
  Zap,
} from 'lucide-react';
import {
  exportStemsZip,
  fetchModels,
  fetchProcessors,
  fetchRecipes,
  fetchSpectrogram,
  runGraphStream,
  uploadAudio,
} from './api/client';
import { PrismAudioEngine, type MonitorMode, type StemTrackState } from './audio/engine';
import { BleedXRayPanel, HealthPanel } from './components/HealthDrawer';
import { InspectorPanel } from './components/InspectorPanel';
import { StemMixerPanel, TransportBar } from './components/MixerDeck';
import { ModelManagerModal } from './components/ModelManagerModal';
import { NodeLibrary } from './components/NodeLibrary';
import { PrismNode, type PrismNodeData } from './components/PrismNode';
import { SpectrogramEditor } from './components/SpectrogramEditor';
import {
  PORT_COLORS,
  type AudioArtifact,
  type BleedXRayReport,
  type FixSuggestion,
  type GraphSpec,
  type HardwareInfo,
  type HealthReport,
  type MusicInfoReport,
  type NeuralPackInfo,
  type NodeExecutionResult,
  type PatchRegion,
  type ProcessorSpec,
  type SpectrogramData,
} from './types/graph';

const nodeTypes = { prism: PrismNode };

export default function App() {
  const [processors, setProcessors] = useState<ProcessorSpec[]>([]);
  const [recipes, setRecipes] = useState<GraphSpec[]>([]);
  const [hardware, setHardware] = useState<HardwareInfo | null>(null);
  const [neuralPacks, setNeuralPacks] = useState<NeuralPackInfo[]>([]);
  const [modelsOpen, setModelsOpen] = useState(false);

  const [graphId, setGraphId] = useState('vocal-peel-xray');
  const [graphName, setGraphName] = useState('PrismAudio Studio');
  const [graphDesc, setGraphDesc] = useState('');
  const [nodeParams, setNodeParams] = useState<Record<string, Record<string, any>>>({});
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  const [nodes, setNodes, onNodesChange] = useNodesState<Node<PrismNodeData>>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);

  const [results, setResults] = useState<Record<string, NodeExecutionResult>>({});
  const [runningNodeId, setRunningNodeId] = useState<string | null>(null);
  const [isRunning, setIsRunning] = useState(false);
  const [runSummary, setRunSummary] = useState<string>('');
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<'spectrogram' | 'health' | 'xray' | 'mixer'>('spectrogram');
  const [spectrogram, setSpectrogram] = useState<SpectrogramData | null>(null);
  const [spectrogramLabel, setSpectrogramLabel] = useState('');
  const [patchTargetNodeId, setPatchTargetNodeId] = useState<string | null>(null);

  // Audio playback & LUFS-matched A/B Null Test state
  const engineRef = useRef<PrismAudioEngine | null>(null);
  const [playing, setPlaying] = useState(false);
  const [playTime, setPlayTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [monitorMode, setMonitorMode] = useState<MonitorMode>('B');
  const [abMix, setAbMix] = useState(0.5);
  const [lufsMatch, setLufsMatch] = useState(true);
  const [stemStates, setStemStates] = useState<StemTrackState[]>([]);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const didAutoRun = useRef(false);

  const specMap = useMemo(() => {
    const m = new Map<string, ProcessorSpec>();
    for (const p of processors) m.set(p.type_id, p);
    return m;
  }, [processors]);

  useEffect(() => {
    engineRef.current = new PrismAudioEngine((t, d, p) => {
      setPlayTime(t);
      setDuration(d);
      setPlaying(p);
    });
    return () => engineRef.current?.stop();
  }, []);

  const buildGraphSpec = useCallback(
    (
      overrideNodes?: Node<PrismNodeData>[],
      overrideEdges?: Edge[],
      overrideParams?: Record<string, Record<string, any>>
    ): GraphSpec => {
      const nList = overrideNodes ?? nodes;
      const eList = overrideEdges ?? edges;
      const pMap = overrideParams ?? nodeParams;
      return {
        id: graphId,
        name: graphName,
        description: graphDesc,
        nodes: nList.map((n) => ({
          id: n.id,
          type: n.data.spec.type_id,
          label: n.data.label,
          position: { x: Math.round(n.position.x), y: Math.round(n.position.y) },
          params: pMap[n.id] ?? {},
        })),
        edges: eList.map((e) => ({
          id: e.id,
          source: e.source,
          source_port: e.sourceHandle || 'audio',
          target: e.target,
          target_port: e.targetHandle || 'audio',
        })),
      };
    },
    [nodes, edges, nodeParams, graphId, graphName, graphDesc]
  );

  // Derived reports from latest DAG results
  const { beforeHealth, afterHealth, healthNodeId, bleedXRay, musicInfo, artifactA, artifactB } =
    useMemo(() => {
      let bHealth: HealthReport | null = null;
      let aHealth: HealthReport | null = null;
      let hNodeId: string | null = null;
      let xray: BleedXRayReport | null = null;
      let music: MusicInfoReport | null = null;
      let artA: AudioArtifact | null = null;
      let artB: AudioArtifact | null = null;

      const healthList: Array<{ id: string; rep: HealthReport }> = [];
      for (const n of nodes) {
        const res = results[n.id];
        if (!res || res.status === 'error') continue;
        const outs = res.outputs || {};
        if (outs.report?.kind === 'health') {
          healthList.push({ id: n.id, rep: outs.report as HealthReport });
        }
        if (outs.report?.kind === 'bleed_xray' && !xray) {
          xray = outs.report as BleedXRayReport;
        }
        if (outs.report?.kind === 'music_info' && !music) {
          music = outs.report as MusicInfoReport;
        }
        if (!artA && (n.data.spec.category === 'source') && outs.audio?.kind === 'audio') {
          artA = outs.audio as AudioArtifact;
        }
        if (n.data.spec.category !== 'source') {
          const cand = outs.audio || outs.vocals || outs.center || outs.harmonic;
          if (cand && cand.kind === 'audio') {
            artB = cand as AudioArtifact;
          }
        }
      }
      if (healthList.length > 0) {
        bHealth = healthList[0].rep;
        hNodeId = healthList[0].id;
      }
      if (healthList.length > 1) {
        aHealth = healthList[healthList.length - 1].rep;
      }
      return {
        beforeHealth: bHealth,
        afterHealth: aHealth,
        healthNodeId: hNodeId,
        bleedXRay: xray,
        musicInfo: music,
        artifactA: artA,
        artifactB: artB,
      };
    }, [nodes, results]);

  // Synchronize node card visual data with execution status
  useEffect(() => {
    setNodes((prev) =>
      prev.map((n) => {
        const nextRes = results[n.id];
        const nextRunning = runningNodeId === n.id;
        if (n.data.result === nextRes && n.data.running === nextRunning) return n;
        return { ...n, data: { ...n.data, result: nextRes, running: nextRunning } };
      })
    );
  }, [results, runningNodeId, setNodes]);

  const executePipeline = useCallback(
    async (spec: GraphSpec, bypassCache = false) => {
      setIsRunning(true);
      setErrorBanner(null);
      setRunningNodeId(null);
      try {
        const res = await runGraphStream(
          spec,
          (evt) => {
            if (evt.event === 'node_start') {
              setRunningNodeId(evt.node_id);
            } else if (evt.event === 'node') {
              setRunningNodeId(null);
              setResults((prev) => ({ ...prev, [evt.node_id]: evt }));
            }
          },
          bypassCache
        );
        setResults(res.results);
        setRunSummary(
          `${res.executed_count} ran · ${res.cache_hits} cached · ${Math.round(res.total_elapsed_ms)} ms`
        );
        if (res.status === 'error') {
          setErrorBanner(res.error || 'Pipeline encountered an error.');
        } else {
          // Populate mixer stems from first stems bundle produced
          let foundStems: StemTrackState[] = [];
          for (const nodeRes of Object.values(res.results)) {
            const bundle = nodeRes.outputs?.stems;
            if (bundle?.kind === 'stems' && bundle.items) {
              foundStems = Object.entries(bundle.items).map(([k, v]: [string, any]) => ({
                id: `${nodeRes.node_id}_${k}`,
                label: k,
                artifactId: v.artifact_id,
                gain: 1.0,
                pan: 0.0,
                muted: false,
                solo: false,
                lufs: v.lufs,
              }));
              break;
            }
          }
          setStemStates(foundStems);

          // Auto-load spectrogram for first interesting output
          const firstAudio =
            res.results['patch']?.outputs?.audio ||
            res.results['peel']?.outputs?.vocals ||
            Object.values(res.results).find((r) => r.outputs?.audio)?.outputs?.audio;
          if (firstAudio?.artifact_id) {
            setSpectrogramLabel(`${firstAudio.label || 'Audio'}`);
            void fetchSpectrogram(firstAudio.artifact_id).then(setSpectrogram).catch(() => {});
          }
        }
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : 'Execution failed');
      } finally {
        setIsRunning(false);
        setRunningNodeId(null);
      }
    },
    []
  );

  const loadRecipe = useCallback(
    (recipe: GraphSpec, pMapOverride?: Map<string, ProcessorSpec>, autoRun = true) => {
      const lookup = pMapOverride ?? specMap;
      const newParams: Record<string, Record<string, any>> = {};
      const rfNodes: Node<PrismNodeData>[] = recipe.nodes
        .map((gn) => {
          const sp = lookup.get(gn.type);
          if (!sp) return null;
          newParams[gn.id] = { ...gn.params };
          return {
            id: gn.id,
            type: 'prism',
            position: gn.position,
            data: { label: gn.label || sp.label, spec: sp },
          } as Node<PrismNodeData>;
        })
        .filter(Boolean) as Node<PrismNodeData>[];

      const rfEdges: Edge[] = recipe.edges.map((ge) => {
        const srcSpec = lookup.get(recipe.nodes.find((n) => n.id === ge.source)?.type || '');
        const pType = srcSpec?.outputs.find((o) => o.name === ge.source_port)?.type || 'audio';
        return {
          id: ge.id,
          source: ge.source,
          sourceHandle: ge.source_port,
          target: ge.target,
          targetHandle: ge.target_port,
          animated: true,
          style: { stroke: PORT_COLORS[pType] },
        };
      });

      setGraphId(recipe.id);
      setGraphName(recipe.name);
      setGraphDesc(recipe.description);
      setNodeParams(newParams);
      setNodes(rfNodes);
      setEdges(rfEdges);
      setResults({});
      setRunSummary('');
      setErrorBanner(null);
      setSelectedNodeId(null);
      setPatchTargetNodeId(rfNodes.find((n) => n.data.spec.type_id === 'spectral_patch')?.id || null);

      if (autoRun) {
        void executePipeline(recipe);
      }
    },
    [specMap, setNodes, setEdges, executePipeline]
  );

  // Initial bootstrap load — run strictly once on mount
  const loadRecipeRef = useRef(loadRecipe);
  loadRecipeRef.current = loadRecipe;
  useEffect(() => {
    if (didAutoRun.current) return;
    didAutoRun.current = true;
    void (async () => {
      try {
        const [procs, recs, models] = await Promise.all([
          fetchProcessors(),
          fetchRecipes(),
          fetchModels(),
        ]);
        setProcessors(procs);
        setRecipes(recs);
        setHardware(models.hardware);
        setNeuralPacks(models.neural_packs);
        const map = new Map<string, ProcessorSpec>();
        for (const p of procs) map.set(p.type_id, p);
        if (recs.length > 0) {
          loadRecipeRef.current(recs[0], map, true);
        }
      } catch (err) {
        setErrorBanner(err instanceof Error ? err.message : 'Failed to connect to PrismAudio backend');
      }
    })();
  }, []);

  const onConnect = useCallback(
    (conn: Connection) => {
      if (!conn.source || !conn.target) return;
      const srcNode = nodes.find((n) => n.id === conn.source);
      const pType =
        srcNode?.data.spec.outputs.find((o) => o.name === conn.sourceHandle)?.type || 'audio';
      setEdges((eds) =>
        addEdge(
          {
            ...conn,
            id: `e-${conn.source}-${conn.target}-${Date.now()}`,
            animated: true,
            style: { stroke: PORT_COLORS[pType] },
          },
          eds
        )
      );
    },
    [nodes, setEdges]
  );

  const handleAddNode = useCallback(
    (spec: ProcessorSpec) => {
      const id = `${spec.type_id}_${Math.random().toString(36).slice(2, 6)}`;
      const defaults: Record<string, any> = {};
      for (const p of spec.params) defaults[p.name] = p.default;
      const offset = (nodes.length % 5) * 32;
      const newNode: Node<PrismNodeData> = {
        id,
        type: 'prism',
        position: { x: 260 + offset, y: 120 + offset },
        data: { label: spec.label, spec },
      };
      setNodes((prev) => [...prev, newNode]);
      setNodeParams((prev) => ({ ...prev, [id]: defaults }));
      setSelectedNodeId(id);
      if (spec.type_id === 'spectral_patch') {
        setPatchTargetNodeId(id);
        setActiveTab('spectrogram');
      }
    },
    [nodes.length, setNodes]
  );

  const handleChangeParam = useCallback((nodeId: string, name: string, value: any) => {
    setNodeParams((prev) => ({
      ...prev,
      [nodeId]: { ...(prev[nodeId] || {}), [name]: value },
    }));
  }, []);

  const handleDeleteNode = useCallback(
    (nodeId: string) => {
      setNodes((prev) => prev.filter((n) => n.id !== nodeId));
      setEdges((prev) => prev.filter((e) => e.source !== nodeId && e.target !== nodeId));
      if (selectedNodeId === nodeId) setSelectedNodeId(null);
      if (patchTargetNodeId === nodeId) setPatchTargetNodeId(null);
    },
    [setNodes, setEdges, selectedNodeId, patchTargetNodeId]
  );

  const handleApplyAutoFix = useCallback(
    (suggestion: FixSuggestion, hNodeId: string) => {
      const fixSpec = specMap.get(suggestion.recommended_node_type);
      if (!fixSpec) return;
      // Insert right after the node feeding the health check!
      const incoming = edges.find((e) => e.target === hNodeId);
      const upstreamId = incoming?.source || nodes[0]?.id;
      const upstreamNode = nodes.find((n) => n.id === upstreamId);
      if (!upstreamId || !upstreamNode) return;

      const fixId = `autofix_${suggestion.recommended_node_type}_${Math.random().toString(36).slice(2, 5)}`;
      const newNode: Node<PrismNodeData> = {
        id: fixId,
        type: 'prism',
        position: { x: upstreamNode.position.x + 250, y: upstreamNode.position.y + 80 },
        data: { label: `Auto: ${fixSpec.label}`, spec: fixSpec },
      };

      const nextNodes = [...nodes, newNode];
      const nextParams = { ...nodeParams, [fixId]: { ...suggestion.recommended_params } };
      const nextEdges: Edge[] = [
        ...edges.filter((e) => !(e.source === upstreamId && e.target === hNodeId)),
        {
          id: `e-fix-in-${fixId}`,
          source: upstreamId,
          sourceHandle: incoming?.sourceHandle || 'audio',
          target: fixId,
          targetHandle: 'audio',
          animated: true,
          style: { stroke: PORT_COLORS.audio },
        },
        {
          id: `e-fix-out-${fixId}`,
          source: fixId,
          sourceHandle: 'audio',
          target: hNodeId,
          targetHandle: 'audio',
          animated: true,
          style: { stroke: PORT_COLORS.audio },
        },
      ];

      setNodes(nextNodes);
      setEdges(nextEdges);
      setNodeParams(nextParams);
      setSelectedNodeId(fixId);
      void executePipeline(buildGraphSpec(nextNodes, nextEdges, nextParams));
    },
    [specMap, edges, nodes, nodeParams, setNodes, setEdges, buildGraphSpec, executePipeline]
  );

  const handleUpload = async (file: File) => {
    setErrorBanner(null);
    try {
      const uploaded = await uploadAudio(file);
      const srcSpec = specMap.get('audio_input');
      if (!srcSpec) return;
      const existingSrc = nodes.find((n) => n.data.spec.category === 'source');
      if (existingSrc) {
        const nextNodes = nodes.map((n) =>
          n.id === existingSrc.id
            ? { ...n, data: { ...n.data, label: uploaded.filename, spec: srcSpec } }
            : n
        );
        const nextParams = {
          ...nodeParams,
          [existingSrc.id]: {
            file_id: uploaded.file_id,
            file_hash: uploaded.file_hash,
            target_sr: 44100,
          },
        };
        setNodes(nextNodes);
        setNodeParams(nextParams);
        void executePipeline(buildGraphSpec(nextNodes, edges, nextParams));
      } else {
        handleAddNode(srcSpec);
      }
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Upload failed');
    }
  };

  const handleExportRecipe = () => {
    const spec = buildGraphSpec();
    const blob = new Blob([JSON.stringify(spec, null, 2)], { type: 'application/json' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `${spec.id || 'pipeline'}.prismaudio.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const handleExportZip = async () => {
    if (!stemStates.length) return;
    try {
      const ids = stemStates.map((s) => s.artifactId);
      const labels = Object.fromEntries(stemStates.map((s) => [s.artifactId, s.label]));
      const blob = await exportStemsZip(ids, labels);
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `${graphId}_stems.zip`;
      a.click();
      URL.revokeObjectURL(a.href);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Export failed');
    }
  };

  const selectedNode = nodes.find((n) => n.id === selectedNodeId) || null;
  const activePatches: PatchRegion[] =
    (patchTargetNodeId && (nodeParams[patchTargetNodeId]?.patches as PatchRegion[])) || [];

  const handleAddPatch = (patch: PatchRegion) => {
    if (!patchTargetNodeId) return;
    const nextList = [...activePatches, patch];
    const nextParams = {
      ...nodeParams,
      [patchTargetNodeId]: { ...(nodeParams[patchTargetNodeId] || {}), patches: nextList },
    };
    setNodeParams(nextParams);
    void executePipeline(buildGraphSpec(nodes, edges, nextParams));
  };

  // Global studio shortcuts: Cmd/Ctrl+Enter runs pipeline, Space toggles A/B playback
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
        e.preventDefault();
        if (!isRunning) void executePipeline(buildGraphSpec(), false);
      } else if (e.code === 'Space') {
        if (playing) {
          e.preventDefault();
          engineRef.current?.stop();
        } else if (artifactA && artifactB) {
          e.preventDefault();
          void engineRef.current?.playAB(
            artifactA.artifact_id,
            artifactB.artifact_id,
            monitorMode,
            abMix,
            lufsMatch,
            artifactA.lufs,
            artifactB.lufs,
            0
          );
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isRunning, playing, artifactA, artifactB, monitorMode, abMix, lufsMatch, buildGraphSpec, executePipeline]);

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-[#070a11] text-slate-50">
      {/* Frosted OLED Studio Command Bar */}
      <header className="flex h-[52px] shrink-0 items-center justify-between gap-3 border-b border-white/[0.08] bg-[#0b1120]/95 px-4 backdrop-blur-md">
        <div className="flex min-w-0 items-center gap-3">
          {/* PrismAudio Brand Mark */}
          <div className="flex shrink-0 items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-violet-400/30 bg-gradient-to-br from-violet-600/25 via-indigo-500/20 to-emerald-500/15 shadow-[0_0_16px_rgba(124,58,237,0.28)]">
              <svg viewBox="0 0 28 28" className="h-5 w-5" aria-hidden="true">
                <defs>
                  <linearGradient id="prismGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                    <stop offset="0%" stopColor="#a78bfa" />
                    <stop offset="52%" stopColor="#22d3ee" />
                    <stop offset="100%" stopColor="#22c55e" />
                  </linearGradient>
                </defs>
                <polygon
                  points="14,3 25,24 3,24"
                  fill="none"
                  stroke="url(#prismGrad)"
                  strokeWidth="2.4"
                  strokeLinejoin="round"
                />
                <line x1="1" y1="15" x2="11" y2="13" stroke="#f8fafc" strokeWidth="1.6" />
                <line x1="17" y1="12" x2="27" y2="9" stroke="#a78bfa" strokeWidth="1.6" />
                <line x1="18" y1="15" x2="27" y2="15" stroke="#22d3ee" strokeWidth="1.6" />
                <line x1="18" y1="18" x2="27" y2="21" stroke="#22c55e" strokeWidth="1.6" />
              </svg>
            </div>
            <div className="leading-none">
              <div className="flex items-center gap-1.5">
                <span className="text-[13.5px] font-bold tracking-tight text-white">PrismAudio</span>
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    isRunning
                      ? 'animate-pulse bg-violet-400 shadow-[0_0_8px_#a78bfa]'
                      : errorBanner
                      ? 'bg-rose-400'
                      : 'bg-[#22c55e] shadow-[0_0_8px_rgba(34,197,94,0.7)]'
                  }`}
                />
              </div>
              <div className="mt-0.5 text-[9.5px] font-medium uppercase tracking-[0.12em] text-violet-300/80">
                Open Audio DAG Studio
              </div>
            </div>
          </div>

          <div className="h-5 w-px bg-white/[0.1]" />
          <div className="truncate text-xs font-medium text-slate-200">{graphName}</div>
          {runSummary && (
            <span className="mono hidden shrink-0 items-center gap-1 whitespace-nowrap rounded-full border border-emerald-400/25 bg-emerald-500/10 px-2.5 py-0.5 text-[10px] font-medium text-emerald-300 md:inline-flex">
              <Zap className="h-2.5 w-2.5 shrink-0 text-amber-300" />
              {runSummary}
            </span>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          <input
            ref={fileInputRef}
            type="file"
            accept="audio/*,video/*"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void handleUpload(f);
              e.target.value = '';
            }}
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex whitespace-nowrap items-center gap-1.5 rounded-lg border border-white/[0.1] bg-[#151e31] px-2.5 py-1.5 text-xs font-medium text-slate-200 transition-ui hover:border-white/[0.2] hover:bg-[#1c273e]"
          >
            <Upload className="h-3.5 w-3.5" />
            Upload
          </button>

          <button
            type="button"
            onClick={handleExportRecipe}
            className="hidden whitespace-nowrap items-center gap-1.5 rounded-lg border border-white/[0.1] bg-[#151e31] px-2.5 py-1.5 text-xs font-medium text-slate-200 transition-ui hover:border-white/[0.2] hover:bg-[#1c273e] sm:inline-flex"
          >
            <Download className="h-3.5 w-3.5" />
            Recipe
          </button>

          <button
            type="button"
            onClick={() => setModelsOpen(true)}
            className="inline-flex whitespace-nowrap items-center gap-1.5 rounded-lg border border-violet-400/35 bg-[#7c3aed]/20 px-2.5 py-1.5 text-xs font-semibold text-violet-200 transition-ui hover:bg-[#7c3aed]/32"
          >
            <Sparkles className="h-3.5 w-3.5" />
            Models
          </button>

          <button
            type="button"
            disabled={isRunning}
            onClick={() => void executePipeline(buildGraphSpec(), true)}
            title="Force full re-run bypassing SHA-256 cache"
            aria-label="Force full re-run"
            className="rounded-lg border border-white/[0.1] bg-[#151e31] p-1.5 text-slate-300 transition-ui hover:border-white/[0.2] hover:text-white disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isRunning ? 'animate-spin' : ''}`} />
          </button>

          <button
            type="button"
            disabled={isRunning}
            onClick={() => void executePipeline(buildGraphSpec(), false)}
            className="inline-flex whitespace-nowrap items-center gap-1.5 rounded-lg bg-[#22c55e] px-3.5 py-1.5 text-xs font-bold text-[#052e16] shadow-[0_0_20px_rgba(34,197,94,0.32)] transition-ui hover:bg-emerald-400 disabled:opacity-60"
          >
            {isRunning ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5 fill-current" />}
            Run Pipeline
          </button>
        </div>
      </header>

      {errorBanner && (
        <div role="alert" className="flex items-center justify-between border-b border-rose-500/40 bg-rose-950/70 px-4 py-1.5 text-xs text-rose-200">
          <span>{errorBanner}</span>
          <button type="button" onClick={() => setErrorBanner(null)} className="text-rose-300 hover:text-white">
            Dismiss
          </button>
        </div>
      )}

      {/* Main Studio Grid */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <NodeLibrary
          processors={processors}
          recipes={recipes}
          activeRecipeId={graphId}
          onAddNode={handleAddNode}
          onLoadRecipe={(r) => loadRecipe(r)}
        />

        {/* Center: DAG Canvas + Dock */}
        <main className="flex min-w-0 flex-1 flex-col overflow-hidden">
          <div className="relative min-h-[260px] flex-1">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onNodeClick={(_, node) => setSelectedNodeId(node.id)}
              onPaneClick={() => setSelectedNodeId(null)}
              fitView
              fitViewOptions={{ padding: 0.16 }}
              colorMode="dark"
            >
              <Background variant={BackgroundVariant.Dots} gap={24} size={1.1} color="rgba(148,163,184,0.16)" />
              <Controls />
            </ReactFlow>
          </div>

          {/* Persistent LUFS-Matched A/B/Null Transport & Tab Bar */}
          <TransportBar
            stems={stemStates}
            artifactA={artifactA}
            artifactB={artifactB}
            playing={playing}
            playTime={playTime}
            duration={duration}
            monitorMode={monitorMode}
            abMix={abMix}
            lufsMatch={lufsMatch}
            activeTab={activeTab}
            onSetTab={setActiveTab}
            onPlayStems={() => void engineRef.current?.playStems(stemStates, 0)}
            onPlayAB={(m) => {
              if (!artifactA || !artifactB) return;
              void engineRef.current?.playAB(
                artifactA.artifact_id,
                artifactB.artifact_id,
                m || monitorMode,
                abMix,
                lufsMatch,
                artifactA.lufs,
                artifactB.lufs,
                0
              );
            }}
            onStop={() => engineRef.current?.stop()}
            onChangeMonitorMode={(m) => {
              setMonitorMode(m);
              engineRef.current?.updateAB(m, abMix, lufsMatch, artifactA?.lufs, artifactB?.lufs);
            }}
            onChangeAbMix={(v) => {
              setAbMix(v);
              engineRef.current?.updateAB(monitorMode, v, lufsMatch, artifactA?.lufs, artifactB?.lufs);
            }}
            onToggleLufsMatch={() => {
              const next = !lufsMatch;
              setLufsMatch(next);
              engineRef.current?.updateAB(monitorMode, abMix, next, artifactA?.lufs, artifactB?.lufs);
            }}
            onUpdateStem={() => {}}
            onExportZip={() => void handleExportZip()}
          />

          {/* Bottom Dock Body */}
          <section className="h-[225px] shrink-0 bg-[#0b1120]">
            {activeTab === 'spectrogram' && (
              <SpectrogramEditor
                spectrogram={spectrogram}
                spectrogramLabel={spectrogramLabel}
                bleedXRay={bleedXRay}
                patches={activePatches}
                canEditPatches={Boolean(patchTargetNodeId)}
                onAddPatch={handleAddPatch}
                onClearPatches={() => {
                  if (!patchTargetNodeId) return;
                  const nextParams = {
                    ...nodeParams,
                    [patchTargetNodeId]: { ...(nodeParams[patchTargetNodeId] || {}), patches: [] },
                  };
                  setNodeParams(nextParams);
                  void executePipeline(buildGraphSpec(nodes, edges, nextParams));
                }}
              />
            )}
            {activeTab === 'health' && (
              <HealthPanel
                beforeHealth={beforeHealth}
                afterHealth={afterHealth}
                musicInfo={musicInfo}
                healthNodeId={healthNodeId}
                onApplyAutoFix={handleApplyAutoFix}
              />
            )}
            {activeTab === 'xray' && <BleedXRayPanel xray={bleedXRay} />}
            {activeTab === 'mixer' && (
              <StemMixerPanel
                stems={stemStates}
                playing={playing}
                onPlayStems={() => void engineRef.current?.playStems(stemStates, 0)}
                onStop={() => engineRef.current?.stop()}
                onUpdateStem={(id, patch) => {
                  setStemStates((prev) => {
                    const next = prev.map((s) => (s.id === id ? { ...s, ...patch } : s));
                    engineRef.current?.updateStemMix(next);
                    return next;
                  });
                }}
                onExportZip={() => void handleExportZip()}
              />
            )}
          </section>
        </main>

        <InspectorPanel
          nodeId={selectedNodeId}
          nodeLabel={selectedNode?.data.label || ''}
          params={selectedNodeId ? nodeParams[selectedNodeId] || {} : {}}
          spec={selectedNode?.data.spec || null}
          result={selectedNodeId ? results[selectedNodeId] : undefined}
          onChangeParam={handleChangeParam}
          onDeleteNode={handleDeleteNode}
          onInspectAudio={(art, label, nid) => {
            setSpectrogramLabel(label);
            if (nodes.find((n) => n.id === nid)?.data.spec.type_id === 'spectral_patch') {
              setPatchTargetNodeId(nid);
            }
            setActiveTab('spectrogram');
            void fetchSpectrogram(art.artifact_id).then(setSpectrogram).catch(() => {});
          }}
          onPlayArtifact={(art) => {
            void engineRef.current?.playStems(
              [
                {
                  id: art.artifact_id,
                  label: art.label,
                  artifactId: art.artifact_id,
                  gain: 1,
                  pan: 0,
                  muted: false,
                  solo: false,
                  lufs: art.lufs,
                },
              ],
              0
            );
          }}
          onApplyAutoFix={handleApplyAutoFix}
          onOpenPatchEditor={(nid) => {
            setPatchTargetNodeId(nid);
            setActiveTab('spectrogram');
            const incoming = edges.find((e) => e.target === nid);
            const srcAudio = incoming ? results[incoming.source]?.outputs?.[incoming.sourceHandle || 'audio'] : null;
            if (srcAudio?.artifact_id) {
              setSpectrogramLabel(`Patch Input (${srcAudio.label})`);
              void fetchSpectrogram(srcAudio.artifact_id).then(setSpectrogram).catch(() => {});
            }
          }}
        />
      </div>

      <ModelManagerModal
        open={modelsOpen}
        onClose={() => setModelsOpen(false)}
        hardware={hardware}
        neuralPacks={neuralPacks}
      />
    </div>
  );
}

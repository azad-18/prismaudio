import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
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
  PanelBottom,
  PanelLeft,
  PanelRight,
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
import { StemMixerPanel, TransportBar, type DockTab } from './components/MixerDeck';
import { NodeLibrary } from './components/NodeLibrary';
import { PrismNode, type PrismNodeData } from './components/PrismNode';
import { SpectrogramEditor } from './components/SpectrogramEditor';
import {
  PORT_COLORS,
  getCategoryAccent,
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

const ModelManagerModal = lazy(() =>
  import('./components/ModelManagerModal').then((m) => ({ default: m.ModelManagerModal }))
);

const nodeTypes = { prism: PrismNode };

const LAYOUT_KEY = 'prismaudio.layout.v1';
const DEFAULT_LAYOUT = {
  libWidth: 252,
  insWidth: 292,
  dockHeight: 224,
  libOpen: true,
  insOpen: true,
  dockOpen: true,
};

type LayoutState = typeof DEFAULT_LAYOUT;

function clamp(val: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, val));
}

function loadLayout(): LayoutState {
  const isCompact = typeof window !== 'undefined' && window.innerWidth < 900;
  const fallback: LayoutState = isCompact
    ? { ...DEFAULT_LAYOUT, libOpen: false, insOpen: false }
    : DEFAULT_LAYOUT;
  try {
    const raw = window.localStorage.getItem(LAYOUT_KEY);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw);
    return {
      libWidth: clamp(Number(parsed.libWidth) || DEFAULT_LAYOUT.libWidth, 200, 380),
      insWidth: clamp(Number(parsed.insWidth) || DEFAULT_LAYOUT.insWidth, 240, 420),
      dockHeight: clamp(Number(parsed.dockHeight) || DEFAULT_LAYOUT.dockHeight, 140, 420),
      libOpen: typeof parsed.libOpen === 'boolean' ? parsed.libOpen : fallback.libOpen,
      insOpen: typeof parsed.insOpen === 'boolean' ? parsed.insOpen : fallback.insOpen,
      dockOpen: typeof parsed.dockOpen === 'boolean' ? parsed.dockOpen : fallback.dockOpen,
    };
  } catch {
    return fallback;
  }
}

export default function App() {
  const [processors, setProcessors] = useState<ProcessorSpec[]>([]);
  const [recipes, setRecipes] = useState<GraphSpec[]>([]);
  const [hardware, setHardware] = useState<HardwareInfo | null>(null);
  const [neuralPacks, setNeuralPacks] = useState<NeuralPackInfo[]>([]);
  const [modelsOpen, setModelsOpen] = useState(false);

  // Resizable/collapsible workspace layout
  const [layout, setLayout] = useState<LayoutState>(loadLayout);
  const [draggingPane, setDraggingPane] = useState<'lib' | 'ins' | 'dock' | null>(null);

  useEffect(() => {
    try {
      window.localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout));
    } catch {
      // Ignore storage quota errors
    }
  }, [layout]);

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
  const [liveStatus, setLiveStatus] = useState<string>('');

  const [activeTab, setActiveTab] = useState<DockTab>('spectrogram');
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

  // Split-pane drag handler
  const startResize = useCallback(
    (pane: 'lib' | 'ins' | 'dock', e: React.PointerEvent<HTMLDivElement>) => {
      e.preventDefault();
      const startX = e.clientX;
      const startY = e.clientY;
      const startLib = layout.libWidth;
      const startIns = layout.insWidth;
      const startDock = layout.dockHeight;
      setDraggingPane(pane);

      const onMove = (mv: PointerEvent) => {
        if (pane === 'lib') {
          setLayout((prev) => ({
            ...prev,
            libWidth: clamp(startLib + (mv.clientX - startX), 200, 380),
          }));
        } else if (pane === 'ins') {
          setLayout((prev) => ({
            ...prev,
            insWidth: clamp(startIns - (mv.clientX - startX), 240, 420),
          }));
        } else {
          setLayout((prev) => ({
            ...prev,
            dockHeight: clamp(startDock - (mv.clientY - startY), 140, 420),
          }));
        }
      };

      const onUp = () => {
        setDraggingPane(null);
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
      };

      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
    },
    [layout.libWidth, layout.insWidth, layout.dockHeight]
  );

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
        if (!artA && n.data.spec.category === 'source' && outs.audio?.kind === 'audio') {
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

  const executePipeline = useCallback(async (spec: GraphSpec, bypassCache = false) => {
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
      const summary = `${res.executed_count} ran · ${res.cache_hits} cached · ${Math.round(
        res.total_elapsed_ms
      )} ms`;
      setRunSummary(summary);
      setLiveStatus(`Pipeline completed: ${summary}`);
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
  }, []);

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
          animated: false,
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
      setLiveStatus(`Loaded recipe ${recipe.name}`);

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
            animated: false,
            style: { stroke: PORT_COLORS[pType] },
          },
          eds
        )
      );
    },
    [nodes, setEdges]
  );

  const handleAddNode = useCallback(
    (spec: ProcessorSpec, overrides?: { label?: string; params?: Record<string, any> }) => {
      const id = `${spec.type_id}_${Math.random().toString(36).slice(2, 6)}`;
      const defaults: Record<string, any> = {};
      for (const p of spec.params) defaults[p.name] = p.default;
      const initialParams = overrides?.params ? { ...defaults, ...overrides.params } : defaults;
      const label = overrides?.label || spec.label;
      const offset = (nodes.length % 5) * 32;
      const newNode: Node<PrismNodeData> = {
        id,
        type: 'prism',
        position: { x: 260 + offset, y: 120 + offset },
        data: { label, spec },
      };
      setNodes((prev) => [...prev, newNode]);
      setNodeParams((prev) => ({ ...prev, [id]: initialParams }));
      setSelectedNodeId(id);
      setLayout((prev) => ({ ...prev, insOpen: true }));
      setLiveStatus(`Added ${label}`);
      if (spec.type_id === 'spectral_patch') {
        setPatchTargetNodeId(id);
        setActiveTab('spectrogram');
        setLayout((prev) => ({ ...prev, insOpen: true, dockOpen: true }));
      }
      return id;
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
      setLiveStatus('Removed module');
    },
    [setNodes, setEdges, selectedNodeId, patchTargetNodeId]
  );

  const handleApplyAutoFix = useCallback(
    (suggestion: FixSuggestion, hNodeId: string) => {
      const fixSpec = specMap.get(suggestion.recommended_node_type);
      if (!fixSpec) return;

      const incoming =
        edges.find((e) => e.target === hNodeId && (e.targetHandle || 'audio') === 'audio') ||
        edges.find((e) => e.target === hNodeId);
      const suggestedNode = suggestion.insert_after_node_id
        ? nodes.find((n) => n.id === suggestion.insert_after_node_id)
        : undefined;
      // Only honor insert_after_node_id if it actually exposes an audio output port
      // (analysis.py may populate it with the health_analyze node itself).
      const suggestedHasAudioOut = Boolean(
        suggestedNode?.data.spec.outputs.some((o) => o.type === 'audio')
      );
      const upstreamId = suggestedHasAudioOut
        ? suggestedNode!.id
        : incoming?.source || nodes[0]?.id;
      const upstreamNode = nodes.find((n) => n.id === upstreamId);
      if (!upstreamId || !upstreamNode) return;

      const matchedEdgeToHealth = edges.find(
        (e) => e.source === upstreamId && e.target === hNodeId
      );
      const srcHandle =
        matchedEdgeToHealth?.sourceHandle ||
        upstreamNode.data.spec.outputs.find((o) => o.type === 'audio')?.name ||
        'audio';
      const srcPortType = upstreamNode.data.spec.outputs.find((o) => o.name === srcHandle)?.type;
      if (srcPortType && srcPortType !== 'audio') return;

      const fixInHandle = fixSpec.inputs.find((i) => i.type === 'audio')?.name || 'audio';
      const fixOutHandle = fixSpec.outputs.find((o) => o.type === 'audio')?.name || 'audio';

      const fixId = `autofix_${suggestion.recommended_node_type}_${Math.random()
        .toString(36)
        .slice(2, 5)}`;
      const newNode: Node<PrismNodeData> = {
        id: fixId,
        type: 'prism',
        position: { x: upstreamNode.position.x + 250, y: upstreamNode.position.y + 80 },
        data: { label: `Auto: ${fixSpec.label}`, spec: fixSpec },
      };

      const defaults: Record<string, any> = {};
      for (const p of fixSpec.params) defaults[p.name] = p.default;

      const nextNodes = [...nodes, newNode];
      const nextParams = {
        ...nodeParams,
        [fixId]: { ...defaults, ...suggestion.recommended_params },
      };

      let reroutedCount = 0;
      const nextEdges: Edge[] = edges.map((e) => {
        if (
          e.source === upstreamId &&
          (e.sourceHandle || 'audio') === srcHandle &&
          e.target !== fixId
        ) {
          reroutedCount += 1;
          return {
            ...e,
            source: fixId,
            sourceHandle: fixOutHandle,
            style: e.style ?? { stroke: PORT_COLORS.audio },
          };
        }
        return e;
      });

      nextEdges.push({
        id: `e-fix-in-${fixId}`,
        source: upstreamId,
        sourceHandle: srcHandle,
        target: fixId,
        targetHandle: fixInHandle,
        animated: false,
        style: { stroke: PORT_COLORS.audio },
      });

      if (reroutedCount === 0 && hNodeId && hNodeId !== upstreamId && hNodeId !== fixId) {
        const hNode = nodes.find((n) => n.id === hNodeId);
        const hInHandle = hNode?.data.spec.inputs.find((i) => i.type === 'audio')?.name;
        if (hInHandle) {
          nextEdges.push({
            id: `e-fix-out-${fixId}`,
            source: fixId,
            sourceHandle: fixOutHandle,
            target: hNodeId,
            targetHandle: hInHandle,
            animated: false,
            style: { stroke: PORT_COLORS.audio },
          });
        }
      }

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
        handleAddNode(srcSpec, {
          label: uploaded.filename,
          params: {
            file_id: uploaded.file_id,
            file_hash: uploaded.file_hash,
            filename: uploaded.filename,
            target_sr: 44100,
          },
        });
      }
      setLiveStatus(`Uploaded ${uploaded.filename}`);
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
    setLiveStatus(`Exported ${spec.id || 'pipeline'}.prismaudio.json`);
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
      setLiveStatus(`Exported ${graphId}_stems.zip`);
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

  // Global studio shortcuts: Cmd/Ctrl+Enter runs pipeline, Space toggles A/B, 1-4 switches dock tab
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
      } else if (!e.metaKey && !e.ctrlKey && !e.altKey) {
        const tabMap: Record<string, DockTab> = {
          '1': 'spectrogram',
          '2': 'health',
          '3': 'xray',
          '4': 'mixer',
        };
        if (tabMap[e.key]) {
          setActiveTab(tabMap[e.key]);
          setLayout((prev) => ({ ...prev, dockOpen: true }));
        }
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [
    isRunning,
    playing,
    artifactA,
    artifactB,
    monitorMode,
    abMix,
    lufsMatch,
    buildGraphSpec,
    executePipeline,
  ]);

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-[#0d0e10] text-[#f1f3f5]">
      <div className="sr-only" aria-live="polite">
        {liveStatus}
      </div>

      {/* Pro-Studio Hardware Command Bar */}
      <header className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-white/[0.08] bg-[#121417] px-3">
        {/* Brand + Recipe Quick Switcher */}
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex shrink-0 items-center gap-2">
            <div className="flex h-7 w-7 items-center justify-center rounded-md border border-white/[0.12] bg-[#1c1f24]">
              <svg viewBox="0 0 28 28" className="h-4.5 w-4.5" aria-hidden="true">
                <polygon
                  points="14,3 25,24 3,24"
                  fill="none"
                  stroke="#e6e9ed"
                  strokeWidth="2.2"
                  strokeLinejoin="round"
                />
                <line x1="1" y1="15" x2="10.5" y2="13.5" stroke="#f1f3f5" strokeWidth="1.5" />
                <line x1="17.5" y1="12" x2="27" y2="9" stroke="#f0a020" strokeWidth="1.6" />
                <line x1="18.5" y1="15.5" x2="27" y2="15.5" stroke="#2ec4d6" strokeWidth="1.6" />
                <line x1="19" y1="19" x2="27" y2="21.5" stroke="#3ecf8e" strokeWidth="1.6" />
              </svg>
            </div>
            <div className="leading-none">
              <div className="flex items-center gap-1.5">
                <h1 className="m-0 text-[13px] font-semibold tracking-tight text-[#f1f3f5]">
                  PrismAudio
                </h1>
                <span
                  role="img"
                  aria-label={isRunning ? 'Pipeline running' : errorBanner ? 'Pipeline error' : 'Studio ready'}
                  title={isRunning ? 'Running' : errorBanner ? 'Error' : 'Ready'}
                  className={`h-1.5 w-1.5 rounded-full ${
                    isRunning
                      ? 'animate-pulse bg-[#f0a020]'
                      : errorBanner
                      ? 'bg-[#e5534b]'
                      : 'bg-[#3ecf8e]'
                  }`}
                />
              </div>
              <div className="mono mt-0.5 text-[8.5px] uppercase tracking-[0.12em] text-[#9aa3b0]">
                Audio DAG Studio
              </div>
            </div>
          </div>

          <div className="hidden h-5 w-px bg-white/[0.08] sm:block" aria-hidden="true" />

          {recipes.length > 0 ? (
            <select
              id="active-recipe-select"
              name="active-recipe"
              aria-label="Active recipe"
              value={graphId}
              onChange={(e) => {
                const rec = recipes.find((r) => r.id === e.target.value);
                if (rec) loadRecipe(rec);
              }}
              className="hw-select hw-lcd hidden max-w-[240px] truncate rounded-sm px-2 py-1 text-[11px] font-medium text-[#e6e9ed] transition-ui focus:border-[#f0a020]/70 sm:block"
            >
              {recipes.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </select>
          ) : (
            <span className="hidden truncate text-[11.5px] font-medium text-[#b4bcc8] sm:inline">
              {graphName}
            </span>
          )}

          {runSummary && (
            <span className="mono hw-lcd hidden shrink-0 items-center gap-1 whitespace-nowrap rounded-sm px-2 py-0.5 text-[9.5px] font-medium text-[#5ad9a0] lg:inline-flex">
              <Zap className="h-2.5 w-2.5 shrink-0 text-[#f0a020]" aria-hidden="true" />
              {runSummary}
            </span>
          )}
        </div>

        {/* Action Controls */}
        <div className="flex shrink-0 items-center gap-1.5">
          {/* Panel Layout Toggles */}
          <div
            role="group"
            aria-label="Toggle workspace panels"
            className="flex items-center rounded-sm border border-white/[0.08] bg-[#0e1013] p-0.5"
          >
            <button
              type="button"
              aria-pressed={layout.libOpen}
              aria-label="Toggle library panel"
              title="Toggle Library"
              onClick={() =>
                setLayout((prev) => {
                  const next = !prev.libOpen;
                  const isMobile = typeof window !== 'undefined' && window.innerWidth < 768;
                  return { ...prev, libOpen: next, insOpen: isMobile && next ? false : prev.insOpen };
                })
              }
              className={`flex h-6 w-6 items-center justify-center rounded-[3px] transition-ui ${
                layout.libOpen
                  ? 'bg-[#252930] text-[#f1f3f5]'
                  : 'text-[#9aa3b0] hover:text-[#e6e9ed]'
              }`}
            >
              <PanelLeft className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-pressed={layout.dockOpen}
              aria-label="Toggle bottom dock"
              title="Toggle Bottom Dock"
              onClick={() => setLayout((prev) => ({ ...prev, dockOpen: !prev.dockOpen }))}
              className={`flex h-6 w-6 items-center justify-center rounded-[3px] transition-ui ${
                layout.dockOpen
                  ? 'bg-[#252930] text-[#f1f3f5]'
                  : 'text-[#9aa3b0] hover:text-[#e6e9ed]'
              }`}
            >
              <PanelBottom className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
            <button
              type="button"
              aria-pressed={layout.insOpen}
              aria-label="Toggle inspector panel"
              title="Toggle Inspector"
              onClick={() =>
                setLayout((prev) => {
                  const next = !prev.insOpen;
                  const isMobile = typeof window !== 'undefined' && window.innerWidth < 768;
                  return { ...prev, insOpen: next, libOpen: isMobile && next ? false : prev.libOpen };
                })
              }
              className={`flex h-6 w-6 items-center justify-center rounded-[3px] transition-ui ${
                layout.insOpen
                  ? 'bg-[#252930] text-[#f1f3f5]'
                  : 'text-[#9aa3b0] hover:text-[#e6e9ed]'
              }`}
            >
              <PanelRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>

          <input
            ref={fileInputRef}
            id="audio-upload-input"
            name="audio-upload"
            type="file"
            accept="audio/*,video/*"
            aria-label="Upload audio or video file"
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
            aria-label="Upload audio or video"
            title="Upload audio or video"
            className="inline-flex whitespace-nowrap items-center gap-1.5 rounded-sm border border-white/[0.1] bg-[#1c1f24] px-2 py-1.5 text-[11px] font-medium text-[#e6e9ed] transition-ui hover:border-white/[0.2] hover:bg-[#252930] sm:px-2.5"
          >
            <Upload className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">Upload</span>
          </button>

          <button
            type="button"
            onClick={handleExportRecipe}
            aria-label="Recipe export JSON"
            title="Export recipe JSON"
            className="hidden whitespace-nowrap items-center gap-1.5 rounded-sm border border-white/[0.1] bg-[#1c1f24] px-2.5 py-1.5 text-[11px] font-medium text-[#e6e9ed] transition-ui hover:border-white/[0.2] hover:bg-[#252930] sm:inline-flex"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            Recipe
          </button>

          <button
            type="button"
            onClick={() => setModelsOpen(true)}
            aria-label="Models manager"
            title="Open optional AI Model Manager"
            className="inline-flex whitespace-nowrap items-center gap-1.5 rounded-sm border border-white/[0.1] bg-[#1c1f24] px-2 py-1.5 text-[11px] font-medium text-[#e6e9ed] transition-ui hover:border-[#f0a020]/45 hover:text-[#f5b84d] sm:px-2.5"
          >
            <Sparkles className="h-3.5 w-3.5 text-[#f0a020]" aria-hidden="true" />
            <span className="hidden sm:inline">Models</span>
          </button>

          <button
            type="button"
            disabled={isRunning}
            onClick={() => void executePipeline(buildGraphSpec(), true)}
            title="Force full re-run bypassing SHA-256 cache"
            aria-label="Force full re-run"
            className="hidden h-7 w-7 items-center justify-center rounded-sm border border-white/[0.1] bg-[#1c1f24] text-[#aab2bd] transition-ui hover:border-white/[0.2] hover:text-[#f1f3f5] disabled:opacity-50 sm:flex"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isRunning ? 'animate-spin' : ''}`} aria-hidden="true" />
          </button>

          <button
            type="button"
            disabled={isRunning}
            onClick={() => void executePipeline(buildGraphSpec(), false)}
            title="Run Pipeline (⌘/Ctrl + Enter)"
            className="inline-flex whitespace-nowrap items-center gap-1.5 rounded-sm bg-[#f0a020] px-3 py-1.5 text-[11px] font-semibold text-[#11100b] transition-ui hover:bg-[#f5b13f] disabled:opacity-60"
          >
            {isRunning ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Play className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
            )}
            <span>Run</span>
            <kbd className="mono hidden rounded-sm bg-black/15 px-1 text-[9px] font-semibold sm:inline">
              ⌘↵
            </kbd>
          </button>
        </div>
      </header>

      {errorBanner && (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 border-b border-[#e5534b]/40 bg-[#2a1616] px-3.5 py-1.5 text-[11.5px] text-[#f7948e]"
        >
          <span className="truncate">{errorBanner}</span>
          <button
            type="button"
            onClick={() => setErrorBanner(null)}
            className="shrink-0 rounded-sm px-2 py-0.5 text-[10.5px] font-medium text-[#f1f3f5] hover:bg-white/[0.08]"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Main Studio Workspace */}
      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        {layout.libOpen && (
          <>
            <div className="flex h-full shrink-0 max-md:absolute max-md:inset-y-0 max-md:left-0 max-md:z-30 max-md:shadow-2xl max-md:border-r max-md:border-white/[0.12]">
              <NodeLibrary
                width={layout.libWidth}
                processors={processors}
                recipes={recipes}
                activeRecipeId={graphId}
                onAddNode={handleAddNode}
                onLoadRecipe={(r) => loadRecipe(r)}
                onCollapse={() => setLayout((prev) => ({ ...prev, libOpen: false }))}
              />
            </div>
            <div
              role="separator"
              tabIndex={0}
              aria-orientation="vertical"
              aria-label="Resize library panel"
              aria-valuenow={layout.libWidth}
              aria-valuemin={200}
              aria-valuemax={380}
              data-dragging={draggingPane === 'lib'}
              onPointerDown={(e) => startResize('lib', e)}
              onDoubleClick={() =>
                setLayout((prev) => ({ ...prev, libWidth: DEFAULT_LAYOUT.libWidth }))
              }
              onKeyDown={(e) => {
                if (e.key === 'ArrowLeft') {
                  setLayout((prev) => ({ ...prev, libWidth: clamp(prev.libWidth - 16, 200, 380) }));
                } else if (e.key === 'ArrowRight') {
                  setLayout((prev) => ({ ...prev, libWidth: clamp(prev.libWidth + 16, 200, 380) }));
                }
              }}
              className="split-handle split-handle-col max-md:hidden"
            />
          </>
        )}

        {/* Center: DAG Canvas + Resizable Transport/Dock */}
        <main className="flex min-w-0 flex-1 flex-col overflow-hidden bg-[#0d0e10]">
          <div className="relative min-h-[200px] flex-1">
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onNodeClick={(_, node) => setSelectedNodeId(node.id)}
              onPaneClick={() => setSelectedNodeId(null)}
              onNodesDelete={(deleted) => {
                const ids = new Set(deleted.map((d) => d.id));
                if (selectedNodeId && ids.has(selectedNodeId)) setSelectedNodeId(null);
                if (patchTargetNodeId && ids.has(patchTargetNodeId)) setPatchTargetNodeId(null);
              }}
              deleteKeyCode={['Backspace', 'Delete']}
              fitView
              fitViewOptions={{ padding: 0.16 }}
              colorMode="dark"
            >
              <Background
                variant={BackgroundVariant.Dots}
                gap={22}
                size={1.0}
                color="rgba(255,255,255,0.1)"
              />
              <Controls showInteractive={false} />
              <MiniMap
                pannable
                zoomable
                nodeColor={(n) => {
                  const data = n.data as PrismNodeData | undefined;
                  return data?.spec
                    ? getCategoryAccent(data.spec.category, data.spec.available)
                    : '#5f6672';
                }}
                maskColor="rgba(13, 14, 16, 0.78)"
                style={{ width: 132, height: 84 }}
              />
            </ReactFlow>

            {/* Compact Canvas Signal Legend */}
            <div className="hw-lcd mono pointer-events-none absolute left-2.5 top-2.5 hidden items-center gap-2.5 rounded-sm px-2 py-1 text-[9px] text-[#aab2bd] sm:flex">
              <span className="inline-flex items-center gap-1">
                <span className="h-1.5 w-1.5 rounded-[1px]" style={{ background: PORT_COLORS.audio }} />
                Audio
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-1.5 w-1.5 rounded-[1px]" style={{ background: PORT_COLORS.stems }} />
                Stems
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-1.5 w-1.5 rounded-[1px]" style={{ background: PORT_COLORS.analysis }} />
                Data
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="h-1.5 w-1.5 rounded-[1px]" style={{ background: PORT_COLORS.mask }} />
                Mask
              </span>
              <span className="border-l border-white/[0.1] pl-2 text-[#9aa3b0]">
                {nodes.length}N · {edges.length}E
              </span>
            </div>

            {nodes.length === 0 && (
              <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-6">
                <div className="hw-module max-w-xs rounded-md p-4 text-center">
                  <div className="text-[12.5px] font-semibold text-[#f1f3f5]">Empty Patchbay</div>
                  <p className="mt-1 text-[11px] leading-relaxed text-[#9aa3b0]">
                    Add processor modules or load a built-in recipe from the left library to begin routing audio.
                  </p>
                </div>
              </div>
            )}
          </div>

          {layout.dockOpen && (
            <div
              role="separator"
              tabIndex={0}
              aria-orientation="horizontal"
              aria-label="Resize bottom dock"
              aria-valuenow={layout.dockHeight}
              aria-valuemin={140}
              aria-valuemax={420}
              data-dragging={draggingPane === 'dock'}
              onPointerDown={(e) => startResize('dock', e)}
              onDoubleClick={() =>
                setLayout((prev) => ({ ...prev, dockHeight: DEFAULT_LAYOUT.dockHeight }))
              }
              onKeyDown={(e) => {
                if (e.key === 'ArrowUp') {
                  setLayout((prev) => ({
                    ...prev,
                    dockHeight: clamp(prev.dockHeight + 16, 140, 420),
                  }));
                } else if (e.key === 'ArrowDown') {
                  setLayout((prev) => ({
                    ...prev,
                    dockHeight: clamp(prev.dockHeight - 16, 140, 420),
                  }));
                }
              }}
              className="split-handle split-handle-row"
            />
          )}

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
            dockOpen={layout.dockOpen}
            onSetTab={(t) => {
              setActiveTab(t);
              if (!layout.dockOpen) setLayout((prev) => ({ ...prev, dockOpen: true }));
            }}
            onToggleDock={() => setLayout((prev) => ({ ...prev, dockOpen: !prev.dockOpen }))}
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
              engineRef.current?.updateAB(
                monitorMode,
                v,
                lufsMatch,
                artifactA?.lufs,
                artifactB?.lufs
              );
            }}
            onToggleLufsMatch={() => {
              const next = !lufsMatch;
              setLufsMatch(next);
              engineRef.current?.updateAB(
                monitorMode,
                abMix,
                next,
                artifactA?.lufs,
                artifactB?.lufs
              );
            }}
            onUpdateStem={() => {}}
            onExportZip={() => void handleExportZip()}
          />

          {/* Bottom Dock Body */}
          {layout.dockOpen && (
            <section
              role="tabpanel"
              aria-labelledby={`dock-tab-${activeTab}`}
              style={{ height: layout.dockHeight }}
              className="shrink-0 bg-[#14161a]"
            >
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
                      [patchTargetNodeId]: {
                        ...(nodeParams[patchTargetNodeId] || {}),
                        patches: [],
                      },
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
          )}
        </main>

        {layout.insOpen && (
          <>
            <div
              role="separator"
              tabIndex={0}
              aria-orientation="vertical"
              aria-label="Resize inspector panel"
              aria-valuenow={layout.insWidth}
              aria-valuemin={240}
              aria-valuemax={420}
              data-dragging={draggingPane === 'ins'}
              onPointerDown={(e) => startResize('ins', e)}
              onDoubleClick={() =>
                setLayout((prev) => ({ ...prev, insWidth: DEFAULT_LAYOUT.insWidth }))
              }
              onKeyDown={(e) => {
                if (e.key === 'ArrowLeft') {
                  setLayout((prev) => ({ ...prev, insWidth: clamp(prev.insWidth + 16, 240, 420) }));
                } else if (e.key === 'ArrowRight') {
                  setLayout((prev) => ({ ...prev, insWidth: clamp(prev.insWidth - 16, 240, 420) }));
                }
              }}
              className="split-handle split-handle-col max-md:hidden"
            />
            <div className="flex h-full shrink-0 max-md:absolute max-md:inset-y-0 max-md:right-0 max-md:z-30 max-md:shadow-2xl max-md:border-l max-md:border-white/[0.12]">
              <InspectorPanel
                width={layout.insWidth}
                nodeId={selectedNodeId}
                nodeLabel={selectedNode?.data.label || ''}
                params={selectedNodeId ? nodeParams[selectedNodeId] || {} : {}}
                spec={selectedNode?.data.spec || null}
                result={selectedNodeId ? results[selectedNodeId] : undefined}
                onChangeParam={handleChangeParam}
                onDeleteNode={handleDeleteNode}
                onCollapse={() => setLayout((prev) => ({ ...prev, insOpen: false }))}
                onInspectAudio={(art, label, nid) => {
                  setSpectrogramLabel(label);
                  if (nodes.find((n) => n.id === nid)?.data.spec.type_id === 'spectral_patch') {
                    setPatchTargetNodeId(nid);
                  }
                  setActiveTab('spectrogram');
                  setLayout((prev) => ({ ...prev, dockOpen: true }));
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
                  setLayout((prev) => ({ ...prev, dockOpen: true }));
                  const incoming = edges.find((e) => e.target === nid);
                  const srcAudio = incoming
                    ? results[incoming.source]?.outputs?.[incoming.sourceHandle || 'audio']
                    : null;
                  if (srcAudio?.artifact_id) {
                    setSpectrogramLabel(`Patch Input (${srcAudio.label})`);
                    void fetchSpectrogram(srcAudio.artifact_id).then(setSpectrogram).catch(() => {});
                  }
                }}
              />
            </div>
          </>
        )}
      </div>

      {modelsOpen && (
        <Suspense fallback={null}>
          <ModelManagerModal
            open={modelsOpen}
            onClose={() => setModelsOpen(false)}
            hardware={hardware}
            neuralPacks={neuralPacks}
          />
        </Suspense>
      )}
    </div>
  );
}

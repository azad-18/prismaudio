export type PortType = 'audio' | 'stems' | 'analysis' | 'mask';
export type EngineKind = 'dsp' | 'neural';
export type CategoryType =
  | 'source'
  | 'separate'
  | 'enhance'
  | 'surgical'
  | 'master'
  | 'transform'
  | 'analyze';

export interface PortSpec {
  name: string;
  label: string;
  type: PortType;
  required: boolean;
  description: string;
}

export interface ParamOption {
  label: string;
  value: string | number | boolean;
}

export interface ParamSpec {
  name: string;
  label: string;
  type: 'number' | 'integer' | 'boolean' | 'select' | 'string' | 'patches';
  default: any;
  min?: number | null;
  max?: number | null;
  step?: number | null;
  unit?: string | null;
  options?: ParamOption[] | null;
  description: string;
}

export interface ProcessorSpec {
  type_id: string;
  label: string;
  category: CategoryType;
  description: string;
  engine_kind: EngineKind;
  license: string;
  requires_package?: string | null;
  available: boolean;
  unavailable_reason?: string | null;
  install_command?: string | null;
  inputs: PortSpec[];
  outputs: PortSpec[];
  params: ParamSpec[];
  color: string;
}

export interface PatchRegion {
  id: string;
  t0: number;
  t1: number;
  f0: number;
  f1: number;
  gain_db: number;
  mode: 'attenuate' | 'isolate' | 'inpaint';
  feather: number;
}

export interface GraphNodeSpec {
  id: string;
  type: string;
  label?: string | null;
  position: { x: number; y: number };
  params: Record<string, any>;
}

export interface GraphEdgeSpec {
  id: string;
  source: string;
  source_port: string;
  target: string;
  target_port: string;
}

export interface GraphSpec {
  id: string;
  name: string;
  description: string;
  nodes: GraphNodeSpec[];
  edges: GraphEdgeSpec[];
}

export interface AudioArtifact {
  artifact_id: string;
  kind: 'audio';
  label: string;
  file_path: string;
  sample_rate: number;
  channels: number;
  duration_sec: number;
  lufs?: number | null;
  peak_db?: number | null;
  rms_db?: number | null;
}

export interface FixSuggestion {
  id: string;
  severity: 'info' | 'warn' | 'critical';
  title: string;
  reason: string;
  metric_name: string;
  metric_value: string;
  recommended_node_type: string;
  recommended_params: Record<string, any>;
  insert_after_node_id?: string | null;
}

export interface HealthReport {
  kind: 'health';
  duration_sec: number;
  sample_rate: number;
  channels: number;
  integrated_lufs: number;
  true_peak_db: number;
  rms_db: number;
  crest_factor_db: number;
  clipping_samples: number;
  clipping_ratio_pct: number;
  phase_correlation: number;
  noise_floor_db: number;
  estimated_snr_db: number;
  spectral_flatness: number;
  hum_detected_hz?: number | null;
  hum_peak_db?: number | null;
  click_events: number;
  health_score: number;
  grade: string;
  suggestions: FixSuggestion[];
}

export interface BleedXRayReport {
  kind: 'bleed_xray';
  stem_names: string[];
  residual_energy_pct: number;
  energy_conserved: boolean;
  bleed_score: number;
  energy_share_pct: Record<string, number>;
  pairwise_similarity: Record<string, Record<string, number>>;
  duration_sec: number;
  f_min: number;
  f_max: number;
  freq_bins: number;
  time_bins: number;
  matrix: number[][];
}

export interface MusicInfoReport {
  kind: 'music_info';
  bpm: number;
  key: string;
  camelot: string;
  confidence: number;
  beat_count: number;
  beat_times: number[];
  duration_sec: number;
}

export interface NodeExecutionResult {
  node_id: string;
  node_type: string;
  cache_key: string;
  status: 'cached' | 'executed' | 'error';
  elapsed_ms: number;
  outputs: Record<string, any>;
  error?: string | null;
}

export interface GraphRunResult {
  run_id: string;
  graph_id: string;
  status: 'completed' | 'error';
  total_elapsed_ms: number;
  cache_hits: number;
  executed_count: number;
  results: Record<string, NodeExecutionResult>;
  error?: string | null;
}

export interface SpectrogramData {
  duration_sec: number;
  sample_rate: number;
  f_min: number;
  f_max: number;
  freq_bins: number;
  time_bins: number;
  db_min: number;
  db_max: number;
  freqs: number[];
  matrix: number[][];
}

export interface HardwareInfo {
  cpu_count: number;
  platform: string;
  python: string;
  ffmpeg_available: boolean;
  cuda_available: boolean;
  cuda_device?: string | null;
  mps_available: boolean;
  recommended_profile: string;
}

export interface NeuralPackInfo {
  type_id: string;
  label: string;
  category: CategoryType;
  description: string;
  license: string;
  requires_package?: string | null;
  available: boolean;
  unavailable_reason?: string | null;
  install_command?: string | null;
}

export const PORT_COLORS: Record<PortType, string> = {
  audio: '#2ec4d6',
  stems: '#84a9dc',
  analysis: '#3ecf8e',
  mask: '#f0a020',
};

export const CATEGORY_ACCENTS: Record<CategoryType, string> = {
  source: '#3ecf8e',
  separate: '#84a9dc',
  enhance: '#2ec4d6',
  surgical: '#f0a020',
  master: '#e2e6eb',
  transform: '#6cb2a8',
  analyze: '#94a3b8',
};

export const STEM_COLORS: Record<string, string> = {
  vocals: '#2ec4d6',
  drums: '#f0a020',
  bass: '#84a9dc',
  other: '#3ecf8e',
  instrumental: '#a3adb8',
  harmonic: '#84a9dc',
  percussive: '#f0a020',
  texture: '#2ec4d6',
  mid: '#2ec4d6',
  side: '#84a9dc',
  low: '#e5534b',
  high: '#f0a020',
};

export function getCategoryAccent(category: CategoryType, available = true): string {
  if (!available) return '#5f6672';
  return CATEGORY_ACCENTS[category] || '#84a9dc';
}

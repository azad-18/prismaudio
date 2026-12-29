import type {
  GraphRunResult,
  GraphSpec,
  HardwareInfo,
  NeuralPackInfo,
  ProcessorSpec,
  SpectrogramData,
} from '../types/graph';

export async function fetchProcessors(): Promise<ProcessorSpec[]> {
  const res = await fetch('/api/processors');
  if (!res.ok) throw new Error('Failed to load processors');
  return res.json();
}

export async function fetchRecipes(): Promise<GraphSpec[]> {
  const res = await fetch('/api/recipes');
  if (!res.ok) throw new Error('Failed to load recipes');
  return res.json();
}

export async function fetchModels(): Promise<{ hardware: HardwareInfo; neural_packs: NeuralPackInfo[] }> {
  const res = await fetch('/api/models');
  if (!res.ok) throw new Error('Failed to load models info');
  return res.json();
}

export async function saveRecipe(graph: GraphSpec): Promise<{ saved: boolean; id: string }> {
  const res = await fetch('/api/recipes', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(graph),
  });
  if (!res.ok) throw new Error('Failed to save recipe');
  return res.json();
}

export async function uploadAudio(file: File): Promise<{
  file_id: string;
  file_hash: string;
  filename: string;
  sample_rate: number;
  duration_sec: number;
  lufs: number;
}> {
  const fd = new FormData();
  fd.append('file', file);
  const res = await fetch('/api/upload', { method: 'POST', body: fd });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Upload failed' }));
    throw new Error(err.detail || 'Upload failed');
  }
  return res.json();
}

export async function runGraph(
  graph: GraphSpec,
  bypassCache = false
): Promise<GraphRunResult> {
  const res = await fetch(`/api/graph/run?bypass_cache=${bypassCache ? 'true' : 'false'}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(graph),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Pipeline execution failed' }));
    throw new Error(err.detail || 'Pipeline execution failed');
  }
  return res.json();
}

export async function runGraphStream(
  graph: GraphSpec,
  onEvent: (evt: any) => void,
  bypassCache = false
): Promise<GraphRunResult> {
  const res = await fetch(`/api/graph/run-stream?bypass_cache=${bypassCache ? 'true' : 'false'}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(graph),
  });
  if (!res.ok) {
    const err = await res
      .json()
      .catch(() => ({ detail: `Pipeline execution failed (${res.status})` }));
    throw new Error(err.detail || `Pipeline execution failed (${res.status})`);
  }
  if (!res.body) {
    return runGraph(graph, bypassCache);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = '';
  let finalResult: GraphRunResult | null = null;

  const processBlock = (block: string) => {
    const dataLine = block.split(/\r?\n/).find((l) => l.startsWith('data:'));
    if (!dataLine) return;
    const jsonStr = dataLine.slice(5).trim();
    if (!jsonStr) return;
    let evt: any;
    try {
      evt = JSON.parse(jsonStr);
    } catch {
      return;
    }
    onEvent(evt);
    if (evt.event === 'complete' && evt.result) {
      finalResult = evt.result;
    } else if (evt.event === 'error') {
      throw new Error(evt.error || 'DAG execution error');
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    const parts = buf.split(/\r?\n\r?\n/);
    buf = parts.pop() || '';
    for (const block of parts) {
      processBlock(block);
    }
  }
  if (buf.trim()) {
    processBlock(buf);
  }
  if (!finalResult) {
    throw new Error('Pipeline stream ended unexpectedly without a result');
  }
  return finalResult;
}

export async function fetchSpectrogram(artifactId: string): Promise<SpectrogramData> {
  const res = await fetch(`/api/artifacts/${encodeURIComponent(artifactId)}/spectrogram`);
  if (!res.ok) throw new Error('Failed to load spectrogram');
  return res.json();
}

export async function exportStemsZip(artifactIds: string[], labels: Record<string, string>): Promise<Blob> {
  const res = await fetch('/api/artifacts/export-zip', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ artifact_ids: artifactIds, labels }),
  });
  if (!res.ok) throw new Error('Export failed');
  return res.blob();
}

export function artifactAudioUrl(artifactId: string, download = false): string {
  return `/api/artifacts/${encodeURIComponent(artifactId)}/audio${download ? '?download=true' : ''}`;
}

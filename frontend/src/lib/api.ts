export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8000";

export interface SparkPoint {
  year: number;
  frequency: number;
}

export interface NeighborTopic {
  topic_id: number;
  display_name: string;
  similarity: number;
}

export interface TopicCardData {
  topic_id: number;
  display_name: string;
  raw_label: string;
  doc_count: number;
  proportion_pct: number;
  keywords: string[];
  dominant_subfield: string;
  purity_pct: number;
  avg_citations: number;
  median_citations: number;
  rep_title_1: string;
  rep_title_2: string;
  centroid_umap_x: number;
  centroid_umap_y: number;
  early_count: number;
  recent_count: number;
  growth_rate_pct: number;
  trend_status: "rising" | "stable" | "cooling";
  neighbors: NeighborTopic[];
  sparkline?: SparkPoint[];
}

export interface UmapBubble {
  topic_id: number;
  display_name: string;
  x: number;
  y: number;
  z: number;
  growth_rate_pct: number;
  trend_status: "rising" | "stable" | "cooling";
  avg_citations: number;
  dominant_subfield: string;
  keywords: string[];
}

export interface DashboardData {
  kpis: {
    total_papers: number;
    clustered_papers: number;
    coverage_pct: number;
    total_topics: number;
    year_range: [number, number];
    dynamic_synced_papers: number;
    coherence_cv: number;
    topic_diversity_pct: number;
    external_purity_pct: number;
    last_sync: {
      run_id: string;
      finished_at: string | null;
      status: string;
      accepted_count: number;
      quarantined_count: number;
    } | null;
  };
  rising_stars: TopicCardData[];
  cooling_topics: TopicCardData[];
  high_impact_topics: TopicCardData[];
  top_topics: TopicCardData[];
  all_topics_summary: {
    topic_id: number;
    display_name: string;
    doc_count: number;
    growth_rate_pct: number;
    trend_status: "rising" | "stable" | "cooling";
    avg_citations: number;
    dominant_subfield: string;
    keywords: string[];
  }[];
  multi_year_chart: Record<string, number>[];
  multi_year_legend: {
    key: string;
    topic_id: number;
    display_name: string;
    growth_rate_pct: number;
  }[];
  subfield_distribution: { name: string; count: number; avg_citations: number }[];
  year_distribution: { year: number; count: number }[];
  umap_bubbles: UmapBubble[];
}

export interface PaperItem {
  id?: number;
  vector_idx?: number;
  openalex_id: string;
  title: string;
  abstract: string;
  doi: string;
  oa_url: string;
  authors: string;
  publication_year: number;
  cited_by_count: number;
  work_type: string;
  source_name: string;
  publisher_name_verified: string;
  language: string;
  primary_subfield: string;
  topic_id: number;
  topic_label: string;
  topic_display_name?: string;
  topic_keywords: string;
  cosine_sim?: number | null;
  hybrid_score?: number | null;
  source_origin?: string;
}

export interface TopicDetailData {
  topic: TopicCardData;
  trends: { year: number; frequency: number; words: string[] }[];
  survey_starters: PaperItem[];
  top_papers: PaperItem[];
  recent_papers: PaperItem[];
  suggested_prompts: string[];
}

export interface FilterOptions {
  topics: { topic_id: number; display_name: string; doc_count: number; trend_status: string }[];
  subfields: { name: string; count: number }[];
  work_types: { name: string; count: number }[];
  years: number[];
}

export interface CitationItem {
  index: number;
  openalex_id: string;
  title: string;
  authors: string;
  publication_year: number;
  cited_by_count: number;
  work_type: string;
  source_name: string;
  doi: string;
  oa_url: string;
  topic_id: number;
  topic_display_name: string;
  cosine_sim?: number | null;
  hybrid_score?: number | null;
  is_pinned?: boolean;
  abstract_snippet: string;
}

export interface ChatSessionSummary {
  session_id: string;
  title: string;
  mode: string;
  created_at: string;
  updated_at: string;
}

export interface SyncStatusData {
  live: {
    running: boolean;
    run_id: string | null;
    stage: string;
    detail: string;
    progress_pct: number;
  };
  stats: {
    total_papers: number;
    bootstrap_papers: number;
    dynamic_synced_papers: number;
    quarantine_count: number;
    last_sync_from_date: string;
  };
  google_sheets: {
    spreadsheet_id: string;
    raw_tab: string;
    clean_tab: string;
    quarantine_tab: string;
    service_account_configured: boolean;
    service_account_path: string;
  };
  scheduler: {
    enabled: boolean;
    day_of_week: string;
    hour: number;
    minute: number;
    batch_limit: number;
    next_run_time: string | null;
  };
  recent_runs: {
    run_id: string;
    started_at: string;
    finished_at: string | null;
    trigger_type: string;
    status: string;
    from_date: string;
    fetched_count: number;
    accepted_count: number;
    quarantined_count: number;
    duplicate_skipped: number;
    sheets_raw_appended: number;
    sheets_clean_appended: number;
    notes: string;
  }[];
  quarantine_samples: {
    id: number;
    run_id: string;
    openalex_id: string;
    title: string;
    doi: string;
    publication_year: number;
    failed_reasons: string;
    created_at: string;
  }[];
}

const CLIENT_ID_STORAGE_KEY = "researchmate_client_id";

export function getOrCreateClientId(): string {
  if (typeof window === "undefined") return "";
  try {
    let cid = window.localStorage.getItem(CLIENT_ID_STORAGE_KEY)?.trim() || "";
    if (!cid) {
      cid =
        typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
          ? crypto.randomUUID()
          : `rm-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
      window.localStorage.setItem(CLIENT_ID_STORAGE_KEY, cid);
    }
    return cid;
  } catch {
    return "";
  }
}

function needsClientId(path: string): boolean {
  return path.startsWith("/api/chat");
}

function buildClientHeaders(path: string, extra?: Record<string, string>): Record<string, string> {
  const headers: Record<string, string> = { ...(extra || {}) };
  if (needsClientId(path)) {
    const cid = getOrCreateClientId();
    if (cid) headers["X-Client-Id"] = cid;
  }
  return headers;
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    cache: "no-store",
    headers: buildClientHeaders(path),
    signal,
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`API ${res.status}: ${txt}`);
  }
  return res.json() as Promise<T>;
}

export async function apiJson<T>(path: string, method: "POST" | "PUT" | "DELETE", body?: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers: buildClientHeaders(path, { "Content-Type": "application/json" }),
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const txt = await res.text();
    throw new Error(`API ${res.status}: ${txt}`);
  }
  return res.json() as Promise<T>;
}

export function formatDoiUrl(doi: string): string {
  if (!doi) return "";
  return doi.startsWith("http") ? doi : `https://doi.org/${doi}`;
}

export async function streamRagChat(
  payload: {
    message: string;
    mode: "qa" | "idea" | "compare";
    session_id?: string | null;
    topic_id?: number | null;
    year_min?: number | null;
    year_max?: number | null;
    work_type?: string | null;
    pinned_paper_ids?: string[];
    top_k?: number;
  },
  handlers: {
    onMeta?: (data: { session_id: string; rewritten_query: string; mode: string }) => void;
    onCitations?: (citations: CitationItem[]) => void;
    onDelta?: (text: string) => void;
    onDone?: (data: { session_id: string; model: string }) => void;
    onError?: (msg: string) => void;
  },
  signal?: AbortSignal
): Promise<void> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}/api/chat/stream`, {
      method: "POST",
      headers: buildClientHeaders("/api/chat/stream", { "Content-Type": "application/json" }),
      body: JSON.stringify({ ...payload, client_id: getOrCreateClientId() }),
      signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      handlers.onDone?.({ session_id: payload.session_id || "", model: "" });
      return;
    }
    handlers.onError?.("Tidak dapat terhubung ke server RAG. Periksa koneksi lalu coba lagi.");
    return;
  }

  if (!res.ok || !res.body) {
    handlers.onError?.(`Gagal terhubung ke server RAG (HTTP ${res.status}).`);
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let sawTerminalEvent = false;

  const dispatchBlock = (rawBlock: string) => {
    let evName = "message";
    let dataStr = "";
    for (const line of rawBlock.split("\n")) {
      if (line.startsWith("event:")) evName = line.slice(6).trim();
      else if (line.startsWith("data:")) dataStr += line.slice(5).trim();
    }
    if (!dataStr) return;
    try {
      const parsed = JSON.parse(dataStr);
      if (evName === "meta") handlers.onMeta?.(parsed);
      else if (evName === "citations") handlers.onCitations?.(parsed.citations || []);
      else if (evName === "delta") handlers.onDelta?.(parsed.text || "");
      else if (evName === "done") {
        sawTerminalEvent = true;
        handlers.onDone?.(parsed);
      } else if (evName === "error") {
        sawTerminalEvent = true;
        handlers.onError?.(parsed.message || "Terjadi galat pada streaming.");
      }
    } catch {
      // ignore partial JSON frames
    }
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const chunks = buffer.split("\n\n");
      buffer = chunks.pop() || "";
      for (const rawBlock of chunks) {
        dispatchBlock(rawBlock);
      }
    }
    // Flush any remaining SSE frame sent without trailing double newline
    if (buffer.trim()) {
      dispatchBlock(buffer);
    }
    // Guarantee the UI spinner stops even if the upstream proxy closes the SSE stream silently
    if (!sawTerminalEvent) {
      handlers.onError?.("Koneksi streaming terputus sebelum jawaban selesai. Silakan kirim ulang atau klik Sesi Baru.");
    }
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      if (!sawTerminalEvent) {
        handlers.onDone?.({ session_id: payload.session_id || "", model: "" });
      }
      return;
    }
    if (!sawTerminalEvent) {
      handlers.onError?.("Aliran jawaban terputus tiba-tiba. Silakan coba kirim ulang pertanyaan.");
    }
  } finally {
    try {
      reader.releaseLock();
    } catch {
      // ignore already released lock
    }
  }
}

"use client";

import React, { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import {
  Send,
  Lightbulb,
  GitCompare,
  BookOpen,
  Pin,
  X,
  Plus,
  Trash2,
  ExternalLink,
  FileText,
  Quote,
  Search,
  MessageSquare,
  SlidersHorizontal,
  Loader2,
  ShieldCheck,
  RefreshCw,
  Maximize2,
  Minimize2,
  Square,
} from "lucide-react";
import {
  apiGet,
  apiJson,
  formatDoiUrl,
  streamRagChat,
  type ChatSessionSummary,
  type CitationItem,
  type FilterOptions,
} from "@/lib/api";
import { usePinnedPapers } from "@/lib/pinned-context";
import RemaMascot from "@/components/RemaMascot";
import PaperDetailModal from "@/components/PaperDetailModal";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  rewritten_query?: string;
  citations?: CitationItem[];
}

function normalizeMathMarkdown(text: string): string {
  return text
    .replace(/\\\[([\s\S]*?)\\\]/g, (_, expr) => `\n$$\n${expr.trim()}\n$$\n`)
    .replace(/\\\((.*?)\\\)/g, (_, expr) => `$${expr}$`);
}

interface StarterPrompt {
  mode: "qa" | "idea" | "compare";
  label: string;
  prompt: string;
  topic_id?: number;
}

function ChatContent() {
  const searchParams = useSearchParams();
  const { pinned, removePin, clearPins } = usePinnedPapers();

  const [mode, setMode] = useState<"qa" | "idea" | "compare">(
    (searchParams.get("mode") as "qa" | "idea" | "compare") || "qa"
  );
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessions, setSessions] = useState<ChatSessionSummary[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [activeCitations, setActiveCitations] = useState<CitationItem[]>([]);
  const [highlightedCitation, setHighlightedCitation] = useState<number | null>(null);
  const [selectedPaperId, setSelectedPaperId] = useState<string | null>(null);

  const [input, setInput] = useState(searchParams.get("q") || "");
  const [topicId, setTopicId] = useState<string>(searchParams.get("topic_id") || "all");
  const currentYear = new Date().getFullYear();
  const [yearMin, setYearMin] = useState<number>(2021);
  const [yearMax, setYearMax] = useState<number>(Math.max(2026, currentYear));
  const [workType, setWorkType] = useState<string>("all");
  const [topK, setTopK] = useState<number>(7);

  const [filters, setFilters] = useState<FilterOptions | null>(null);
  const [starterPrompts, setStarterPrompts] = useState<StarterPrompt[]>([]);
  const [loadingSuggestions, setLoadingSuggestions] = useState<boolean>(true);
  const [streaming, setStreaming] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState<boolean>(false);
  const [mobileRefsOpen, setMobileRefsOpen] = useState<boolean>(false);
  const [desktopExpanded, setDesktopExpanded] = useState<boolean>(false);

  const endRef = useRef<HTMLDivElement>(null);
  const didAutoRun = useRef<boolean>(false);
  const streamAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    try {
      if (window.localStorage.getItem("researchmate_chat_expanded") === "1") {
        setDesktopExpanded(true);
      }
    } catch {
      // ignore storage errors
    }
    return () => {
      streamAbortRef.current?.abort();
    };
  }, []);

  const toggleDesktopExpanded = () => {
    setDesktopExpanded((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem("researchmate_chat_expanded", next ? "1" : "0");
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  const stopStreaming = () => {
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    setStreaming(false);
  };

  const availableYears =
    filters?.years && filters.years.length > 0
      ? filters.years
      : Array.from({ length: Math.max(2026, currentYear) - 2021 + 1 }, (_, i) => 2021 + i);

  const loadSuggestions = (activeTopicId: string = topicId) => {
    setLoadingSuggestions(true);
    const qs = activeTopicId !== "all" ? `?topic_id=${encodeURIComponent(activeTopicId)}` : "";
    apiGet<StarterPrompt[]>(`/api/chat/suggestions${qs}`)
      .then((items) => setStarterPrompts(items || []))
      .catch(() => setStarterPrompts([]))
      .finally(() => setLoadingSuggestions(false));
  };

  const loadSessions = () => {
    apiGet<ChatSessionSummary[]>("/api/chat/sessions")
      .then(setSessions)
      .catch(() => { });
  };

  useEffect(() => {
    apiGet<FilterOptions>("/api/filters")
      .then((f) => {
        setFilters(f);
        if (f.years && f.years.length > 0) {
          setYearMin(f.years[0]);
          setYearMax(f.years[f.years.length - 1]);
        }
      })
      .catch(() => { });
    loadSessions();
  }, []);

  useEffect(() => {
    loadSuggestions(topicId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [topicId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streaming]);

  const sendMessage = async (overrideText?: string, overrideMode?: "qa" | "idea" | "compare") => {
    const text = (overrideText ?? input).trim();
    const activeMode = overrideMode ?? mode;
    if (!text || streaming) return;

    setErrorMsg(null);
    setInput("");
    setStreaming(true);

    const userMsgId = `u-${Date.now()}`;
    const aiMsgId = `a-${Date.now() + 1}`;

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: text },
      { id: aiMsgId, role: "assistant", content: "", citations: [] },
    ]);

    const minYearBound = availableYears[0];
    const maxYearBound = availableYears[availableYears.length - 1];

    streamAbortRef.current?.abort();
    const controller = new AbortController();
    streamAbortRef.current = controller;

    try {
      await streamRagChat(
        {
          message: text,
          mode: activeMode,
          session_id: sessionId,
          topic_id: topicId !== "all" ? Number(topicId) : null,
          year_min: yearMin > minYearBound ? yearMin : null,
          year_max: yearMax < maxYearBound ? yearMax : null,
          work_type: workType !== "all" ? workType : null,
          pinned_paper_ids: pinned.map((p) => p.openalex_id),
          top_k: topK,
        },
        {
          onMeta: (meta) => {
            setSessionId(meta.session_id);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === userMsgId ? { ...m, rewritten_query: meta.rewritten_query } : m
              )
            );
          },
          onCitations: (cits) => {
            setActiveCitations(cits);
            setMessages((prev) =>
              prev.map((m) => (m.id === aiMsgId ? { ...m, citations: cits } : m))
            );
          },
          onDelta: (chunk) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === aiMsgId ? { ...m, content: m.content + chunk } : m
              )
            );
          },
          onDone: () => {
            setStreaming(false);
            loadSessions();
          },
          onError: (msg) => {
            setErrorMsg(msg);
            setStreaming(false);
          },
        },
        controller.signal
      );
    } finally {
      if (streamAbortRef.current === controller) {
        streamAbortRef.current = null;
      }
      setStreaming(false);
    }
  };

  useEffect(() => {
    const initialQ = searchParams.get("q");
    if (initialQ && !didAutoRun.current) {
      didAutoRun.current = true;
      const m = (searchParams.get("mode") as "qa" | "idea" | "compare") || "qa";
      setMode(m);
      setTimeout(() => {
        sendMessage(initialQ, m);
      }, 150);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openSession = async (sid: string) => {
    try {
      const res = await apiGet<{
        session: ChatSessionSummary;
        messages: {
          id: number;
          role: "user" | "assistant";
          content: string;
          rewritten_query?: string;
          citations: CitationItem[];
        }[];
      }>(`/api/chat/sessions/${sid}`);
      setSessionId(sid);
      setMode((res.session.mode as "qa" | "idea" | "compare") || "qa");
      setMessages(
        res.messages.map((m) => ({
          id: String(m.id),
          role: m.role,
          content: m.content,
          rewritten_query: m.rewritten_query,
          citations: m.citations,
        }))
      );
      const lastAi = [...res.messages].reverse().find((m) => m.role === "assistant");
      setActiveCitations(lastAi?.citations || []);
    } catch {
      // ignore
    }
  };

  const deleteSession = async (sid: string, e: React.MouseEvent) => {
    e.stopPropagation();
    await apiJson(`/api/chat/sessions/${sid}`, "DELETE");
    if (sessionId === sid) {
      setSessionId(null);
      setMessages([]);
      setActiveCitations([]);
    }
    loadSessions();
  };

  const startNewChat = () => {
    setSessionId(null);
    setMessages([]);
    setActiveCitations([]);
    setErrorMsg(null);
  };

  const focusCitation = (idx: number) => {
    setHighlightedCitation(idx);
    if (desktopExpanded || (typeof window !== "undefined" && window.innerWidth < 1024)) {
      setMobileRefsOpen(true);
    }
    setTimeout(() => {
      const el = document.getElementById(`evidence-card-${idx}`);
      el?.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 80);
    setTimeout(() => setHighlightedCitation(null), 2600);
  };

  const renderSidebarContent = (onAfterAction?: () => void) => (
    <>
      <button
        onClick={() => {
          startNewChat();
          onAfterAction?.();
        }}
        className="flex w-full items-center justify-center gap-2 rounded-2xl bg-[#2d5af7] px-4 py-3 text-xs font-extrabold text-white shadow-sm transition hover:bg-[#1d44d8]"
      >
        <Plus className="h-4 w-4" /> Sesi Baru bersama Rema
      </button>

      {/* Reference Scope Filters */}
      <div className="space-y-3 rounded-2xl border border-[#efe7d8] bg-white p-4 shadow-2xs">
        <div className="flex items-center gap-1.5 text-xs font-extrabold text-slate-900">
          <SlidersHorizontal className="h-3.5 w-3.5 text-[#2d5af7]" />
          Filter Sumber Referensi
        </div>

        <div>
          <label className="mb-1 block text-[11px] font-bold text-slate-500">Fokus Topik</label>
          <select
            value={topicId}
            onChange={(e) => setTopicId(e.target.value)}
            className="w-full rounded-xl border border-[#ebe4d6] bg-[#fffbf4] px-2.5 py-2 text-xs font-bold text-slate-700"
          >
            <option value="all">
              {filters?.topics.length ? `Semua ${filters.topics.length} Topik` : "Semua Topik"}
            </option>
            {filters?.topics.map((t) => (
              <option key={t.topic_id} value={String(t.topic_id)}>
                {t.display_name}
              </option>
            ))}
          </select>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="mb-1 block text-[11px] font-bold text-slate-500">Dari Tahun</label>
            <select
              value={yearMin}
              onChange={(e) => setYearMin(Number(e.target.value))}
              className="w-full rounded-xl border border-[#ebe4d6] bg-[#fffbf4] px-2 py-1.5 font-mono text-xs font-bold"
            >
              {availableYears.map((y) => (
                <option key={y} value={y}>{y}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-bold text-slate-500">Sampai</label>
            <select
              value={yearMax}
              onChange={(e) => setYearMax(Number(e.target.value))}
              className="w-full rounded-xl border border-[#ebe4d6] bg-[#fffbf4] px-2 py-1.5 font-mono text-xs font-bold"
            >
              {availableYears.map((y) => (
                <option key={y} value={y}>{y}</option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="mb-1 block text-[11px] font-bold text-slate-500">Jenis Paper</label>
            <select
              value={workType}
              onChange={(e) => setWorkType(e.target.value)}
              className="w-full rounded-xl border border-[#ebe4d6] bg-[#fffbf4] px-2 py-1.5 text-xs font-bold"
            >
              <option value="all">Semua</option>
              <option value="article">Jurnal</option>
              <option value="review">Review</option>
              <option value="conference-paper">Konferensi</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-bold text-slate-500">Jml. Rujukan</label>
            <select
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="w-full rounded-xl border border-[#ebe4d6] bg-[#fffbf4] px-2 py-1.5 font-mono text-xs font-bold"
            >
              {[5, 7, 10].map((k) => (
                <option key={k} value={k}>{k} Jurnal</option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {/* Pinned Papers Box */}
      {pinned.length > 0 && (
        <div className="rounded-2xl border-2 border-[#f65c02]/35 bg-[#fff3eb] p-3.5">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-xs font-extrabold text-[#f65c02]">
              <Pin className="h-3.5 w-3.5" /> Paper Disematkan ({pinned.length})
            </span>
            <button onClick={clearPins} className="text-[11px] font-bold text-slate-500 hover:underline">
              Hapus
            </button>
          </div>
          <p className="mt-1 text-[10px] font-medium text-slate-600">
            Paper yang disematkan otomatis diprioritaskan menjadi rujukan utama Rema.
          </p>
          <div className="mt-2 space-y-1.5">
            {pinned.map((p) => (
              <div
                key={p.openalex_id}
                className="flex items-start justify-between gap-2 rounded-xl bg-white p-2 text-[11px] shadow-2xs"
              >
                <span className="line-clamp-2 font-bold text-slate-800">{p.title}</span>
                <button onClick={() => removePin(p.openalex_id)} className="text-slate-400 hover:text-rose-500">
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Saved Chat History */}
      <div className="flex-1 rounded-2xl border border-[#ebe4d6] bg-white p-3.5">
        <div className="mb-2 flex items-center gap-1.5 text-xs font-extrabold text-slate-900">
          <MessageSquare className="h-3.5 w-3.5 text-[#2d5af7]" /> Riwayat Konsultasi
        </div>
        {sessions.length === 0 ? (
          <p className="text-[11px] text-slate-400">Belum ada riwayat sesi tersimpan.</p>
        ) : (
          <div className="space-y-1">
            {sessions.map((s) => (
              <div
                key={s.session_id}
                onClick={() => {
                  openSession(s.session_id);
                  onAfterAction?.();
                }}
                className={`group flex cursor-pointer items-center justify-between gap-2 rounded-xl px-2.5 py-2 text-xs transition ${sessionId === s.session_id
                    ? "bg-[#2d5af7] font-bold text-white"
                    : "text-slate-600 hover:bg-[#fffbf4]"
                  }`}
              >
                <span className="truncate">{s.title}</span>
                <button
                  onClick={(e) => deleteSession(s.session_id, e)}
                  className={`shrink-0 lg:hidden lg:group-hover:block ${sessionId === s.session_id ? "text-white/80 hover:text-white" : "text-slate-400 hover:text-rose-500"
                    }`}
                  aria-label="Hapus sesi"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </>
  );

  const renderCitationsList = () => (
    activeCitations.length === 0 ? (
      <div className="rounded-xl border border-dashed border-[#e2d9c8] bg-[#fffbf4]/60 p-6 text-center text-xs leading-relaxed text-slate-500">
        Daftar jurnal asli yang digunakan Rema untuk menjawab pertanyaanmu akan tampil otomatis di sini lengkap dengan DOI dan tautan baca.
      </div>
    ) : (
      activeCitations.map((c) => {
        const isHighlighted = highlightedCitation === c.index;
        return (
          <div
            key={`${c.index}-${c.openalex_id}`}
            id={`evidence-card-${c.index}`}
            role="button"
            tabIndex={0}
            onClick={() => setSelectedPaperId(c.openalex_id)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                setSelectedPaperId(c.openalex_id);
              }
            }}
            className={`group cursor-pointer rounded-xl border p-3.5 text-left transition-colors ${isHighlighted
                ? "border-[#f65c02] bg-[#fff3eb] ring-1 ring-[#f65c02]/40"
                : "border-[#ece3d3] bg-[#fffbf4]/50 hover:border-[#2d5af7]/60 hover:bg-white"
              }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-[#2d5af7] px-2 text-[11px] font-semibold text-white tabular-nums">
                {c.index}
              </span>
              <div className="flex items-center gap-2 text-[11px]">
                {c.is_pinned && (
                  <span className="font-semibold text-[#f65c02]">
                    Disematkan
                  </span>
                )}
                {c.cosine_sim != null && (
                  <span className="font-semibold text-[#f65c02] tabular-nums">
                    {(c.cosine_sim * 100).toFixed(0)}% cocok
                  </span>
                )}
              </div>
            </div>

            <h4 className="mt-2 text-[13px] font-semibold leading-snug text-slate-900 transition-colors group-hover:text-[#2d5af7]">
              {c.title}
            </h4>

            <p className="mt-1 text-xs text-slate-500 tabular-nums">
              {c.publication_year} ·{" "}
              <span className="inline-flex items-center gap-0.5 font-medium text-[#2d5af7]">
                <Quote className="h-2.5 w-2.5" /> {c.cited_by_count} sitasi
              </span>
            </p>

            <p className="mt-1.5 line-clamp-3 text-xs leading-relaxed text-slate-600">
              {c.abstract_snippet}
            </p>

            <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-[#efe8da] pt-2 text-xs">
              <div className="flex items-center gap-3">
                {c.doi && (
                  <a
                    href={formatDoiUrl(c.doi)}
                    target="_blank"
                    rel="noreferrer"
                    onClick={(e) => e.stopPropagation()}
                    className="inline-flex items-center gap-1 font-semibold text-[#2d5af7] hover:underline"
                  >
                    DOI <ExternalLink className="h-3 w-3" />
                  </a>
                )}
                {c.oa_url && (
                  <a
                    href={c.oa_url}
                    target="_blank"
                    rel="noreferrer"
                    onClick={(e) => e.stopPropagation()}
                    className="inline-flex items-center gap-1 font-semibold text-[#f65c02] hover:underline"
                  >
                    <FileText className="h-3 w-3" /> Baca Jurnal
                  </a>
                )}
              </div>
              <span className="inline-flex items-center gap-1 font-medium text-slate-500 transition-colors group-hover:text-[#2d5af7]">
                <BookOpen className="h-3 w-3" /> Abstrak Lengkap
              </span>
            </div>
          </div>
        );
      })
    )
  );

  return (
    <div
      className={`mx-auto grid h-[calc(100dvh-106px)] grid-cols-1 gap-2.5 px-2 py-2 sm:gap-3 sm:px-4 sm:py-3 lg:h-[calc(100dvh-65px)] lg:grid-cols-12 lg:gap-4 lg:py-4 ${
        desktopExpanded ? "max-w-[1200px]" : "max-w-[1440px]"
      }`}
    >
      {/* LEFT SIDEBAR: SESSIONS + REFERENCE FILTERS (DESKTOP STANDARD MODE) */}
      <aside
        className={`hidden flex-col gap-3 overflow-y-auto lg:col-span-3 ${
          desktopExpanded ? "" : "lg:flex"
        }`}
      >
        {renderSidebarContent()}
      </aside>

      {/* CENTER: MAIN CHAT WORKSPACE */}
      <section
        className={`flex h-full min-h-0 flex-col overflow-hidden rounded-2xl border border-[#ebe4d6] bg-white shadow-xs sm:rounded-3xl ${
          desktopExpanded ? "lg:col-span-12" : "lg:col-span-5 xl:col-span-6"
        }`}
      >
        {/* Solid Flat #2d5af7 Top Mode Bar + Mobile / Focus Controls */}
        <div className="flex flex-col gap-1.5 border-b border-[#ebe4d6] bg-[#2d5af7] px-2.5 py-2 text-white sm:gap-2 sm:px-4 sm:py-3">
          {/* Utility bar: always visible on mobile, also shown on desktop when expanded */}
          <div className={`flex items-center justify-between gap-2 ${desktopExpanded ? "" : "lg:hidden"}`}>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setMobileMenuOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-white/15 px-2.5 py-1.5 text-[11px] font-bold text-white transition hover:bg-white/25"
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
                <span>Filter &amp; Riwayat</span>
                {pinned.length > 0 && (
                  <span className="inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-[#f65c02] px-1 text-[10px] font-extrabold tabular-nums">
                    {pinned.length}
                  </span>
                )}
              </button>
              <button
                type="button"
                onClick={startNewChat}
                className="inline-flex items-center gap-1 rounded-xl bg-white/15 px-2.5 py-1.5 text-[11px] font-bold text-white transition hover:bg-white/25"
                title="Sesi Baru"
              >
                <Plus className="h-3.5 w-3.5" /> Baru
              </button>
            </div>
            <button
              type="button"
              onClick={() => setMobileRefsOpen(true)}
              className="inline-flex items-center gap-1 rounded-xl bg-white px-2.5 py-1.5 text-[11px] font-extrabold text-[#2d5af7] shadow-2xs transition hover:bg-[#fffbf4]"
            >
              <BookOpen className="h-3.5 w-3.5 text-[#f65c02]" />
              <span>Jurnal ({activeCitations.length})</span>
            </button>
          </div>

          <div className="flex items-center justify-between gap-2">
            <div className="flex w-full gap-1.5 overflow-x-auto pb-0.5 lg:w-auto lg:flex-wrap lg:overflow-visible lg:pb-0">
              {[
                { id: "qa", label: "Tanya Literatur", shortLabel: "Tanya", icon: BookOpen },
                { id: "idea", label: "Ide & Celah Riset", shortLabel: "Ide Riset", icon: Lightbulb },
                { id: "compare", label: "Bandingkan Paper", shortLabel: "Bandingkan", icon: GitCompare },
              ].map((tab) => {
                const Icon = tab.icon;
                const active = mode === tab.id;
                return (
                  <button
                    key={tab.id}
                    onClick={() => setMode(tab.id as "qa" | "idea" | "compare")}
                    className={`inline-flex flex-1 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-xl px-2.5 py-1.5 text-[11px] font-extrabold transition sm:flex-initial sm:px-3.5 sm:text-xs ${active
                        ? "bg-[#f65c02] text-white shadow-sm"
                        : "bg-white/15 text-white hover:bg-white/25"
                      }`}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    <span className="sm:hidden">{tab.shortLabel}</span>
                    <span className="hidden sm:inline">{tab.label}</span>
                  </button>
                );
              })}
            </div>
            <div className="hidden shrink-0 items-center gap-1.5 lg:flex">
              {!desktopExpanded && (
                <span className="hidden items-center gap-1 rounded-full bg-white/15 px-2.5 py-1 text-[11px] font-bold text-white xl:inline-flex">
                  <ShieldCheck className="h-3.5 w-3.5 fill-white text-[#f65c02]" /> Berbasis Jurnal Asli
                </span>
              )}
              <button
                type="button"
                onClick={toggleDesktopExpanded}
                title={desktopExpanded ? "Kembali ke tampilan 3 kolom standar" : "Perbesar area chat (mode fokus)"}
                className="inline-flex items-center gap-1.5 rounded-xl bg-white/15 px-2.5 py-1.5 text-[11px] font-bold text-white transition hover:bg-white/25"
              >
                {desktopExpanded ? (
                  <>
                    <Minimize2 className="h-3.5 w-3.5" />
                    <span>Standar</span>
                  </>
                ) : (
                  <>
                    <Maximize2 className="h-3.5 w-3.5" />
                    <span>Perbesar</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </div>

        {/* Messages Feed */}
        <div className="flex-1 min-h-0 space-y-4 overflow-y-auto overscroll-contain p-3 sm:p-5">
          {messages.length === 0 ? (
            <div className="flex min-h-full flex-col items-center justify-start px-1 py-3 text-center sm:px-3 lg:justify-center lg:py-0">
              <RemaMascot variant="full" className="h-24 w-28 sm:h-32 sm:w-36" />
              <h2 className="mt-2 text-lg font-extrabold leading-snug text-slate-900 sm:text-xl">
                Halo! Aku Rema, Teman Konsultasi Risetmu
              </h2>
              <p className="mt-1.5 max-w-lg text-xs leading-relaxed text-slate-600 sm:mt-2 sm:text-sm">
                Tanyakan apa saja seputar penelitian Ilmu Komputer dalam <strong>Bahasa Indonesia maupun Inggris</strong>. Rema siap membantu merangkum literatur, menemukan ide dan celah riset, hingga membandingkan beberapa jurnal sekaligus — lengkap dengan tautan publikasi aslinya.
              </p>

              <div className="mt-6 w-full max-w-2xl">
                <div className="mb-2.5 flex items-center justify-between px-1">
                  <span className="text-[11px] font-semibold text-slate-500">
                    {topicId !== "all"
                      ? "Rekomendasi pertanyaan untuk topik terpilih"
                      : "Rekomendasi pertanyaan dari tren riset terkini"}
                  </span>
                  <button
                    type="button"
                    onClick={() => loadSuggestions(topicId)}
                    disabled={loadingSuggestions}
                    className="inline-flex items-center gap-1 rounded-full border border-[#e5dccb] bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-600 transition hover:border-[#2d5af7] hover:text-[#2d5af7] disabled:opacity-50"
                  >
                    <RefreshCw className={`h-3 w-3 ${loadingSuggestions ? "animate-spin" : ""}`} />
                    Ganti rekomendasi
                  </button>
                </div>

                <div className="grid gap-2.5 sm:grid-cols-2">
                  {loadingSuggestions && starterPrompts.length === 0
                    ? [0, 1, 2, 3].map((idx) => (
                        <div
                          key={idx}
                          className="h-24 animate-pulse rounded-2xl border border-[#ebe4d6] bg-[#fffbf4]"
                        />
                      ))
                    : starterPrompts.map((sp, i) => (
                        <button
                          key={`${sp.topic_id ?? i}-${i}`}
                          onClick={() => {
                            setMode(sp.mode);
                            sendMessage(sp.prompt, sp.mode);
                          }}
                          className="rounded-2xl border border-[#ebe4d6] bg-[#fffbf4] p-3.5 text-left transition hover:border-[#2d5af7] hover:bg-white hover:shadow-sm"
                        >
                          <span
                            className={`inline-block rounded-full px-2.5 py-0.5 text-[10px] font-extrabold ${sp.mode === "idea"
                                ? "bg-[#f65c02] text-white"
                                : "bg-[#2d5af7] text-white"
                              }`}
                          >
                            {sp.label}
                          </span>
                          <p className="mt-2 text-xs font-bold leading-snug text-slate-800">
                            {sp.prompt}
                          </p>
                        </button>
                      ))}
                </div>
              </div>
            </div>
          ) : (
            messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex flex-col ${msg.role === "user" ? "items-end" : "items-start"}`}
              >
                {msg.role === "user" ? (
                  <div className="max-w-[92%] space-y-1.5 sm:max-w-[85%]">
                    <div className="rounded-2xl rounded-tr-sm bg-[#2d5af7] px-3.5 py-2.5 text-sm font-semibold text-white shadow-sm sm:px-4 sm:py-3">
                      {msg.content}
                    </div>
                    {msg.rewritten_query && (
                      <div className="flex flex-wrap items-center justify-end gap-1 text-[11px] text-slate-400">
                        <Search className="h-3 w-3 shrink-0 text-[#f65c02]" />
                        <span>Kata kunci:</span>
                        <span className="max-w-full break-words rounded-md border border-[#ebe4d6] bg-[#fffbf4] px-2 py-0.5 font-mono text-[10px] text-slate-600">
                          {msg.rewritten_query}
                        </span>
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="w-full rounded-2xl rounded-tl-sm border border-[#ebe4d6] bg-[#fffbf4]/75 p-4 sm:p-5">
                    <div className="mb-2 flex items-center justify-between">
                      <div className="flex items-center gap-2 text-xs font-extrabold text-slate-900">
                        <span className="flex h-7 w-7 items-center justify-center rounded-xl bg-white p-0.5 ring-1 ring-[#ebe4d6]">
                          <RemaMascot variant="head" className="h-6 w-6" />
                        </span>
                        Rema
                      </div>
                      {msg.citations && msg.citations.length > 0 && (
                        <button
                          onClick={() => {
                            setActiveCitations(msg.citations || []);
                            if (desktopExpanded || (typeof window !== "undefined" && window.innerWidth < 1024)) {
                              setMobileRefsOpen(true);
                            }
                          }}
                          className="text-[11px] font-extrabold text-[#2d5af7] hover:underline"
                        >
                          {msg.citations.length} jurnal rujukan
                        </button>
                      )}
                    </div>

                    {msg.content ? (
                      <div className="rag-markdown max-w-full overflow-x-hidden text-sm break-words">
                        <ReactMarkdown
                          remarkPlugins={[remarkGfm, remarkMath]}
                          rehypePlugins={[rehypeKatex]}
                        >
                          {normalizeMathMarkdown(msg.content)}
                        </ReactMarkdown>
                      </div>
                    ) : (
                      <div className="flex items-center gap-2 py-2 text-xs font-bold text-[#2d5af7]">
                        <Loader2 className="h-4 w-4 animate-spin text-[#f65c02]" />
                        Rema sedang membaca referensi jurnal...
                      </div>
                    )}

                    {/* Quick clickable citation chips */}
                    {msg.citations && msg.citations.length > 0 && (
                      <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-[#efe8da] pt-3">
                        <span className="text-[11px] font-bold text-slate-400">Referensi:</span>
                        {msg.citations.map((c) => (
                          <button
                            key={c.index}
                            onClick={() => {
                              setActiveCitations(msg.citations || []);
                              focusCitation(c.index);
                            }}
                            className="inline-flex items-center gap-1 rounded-lg bg-[#2d5af7] px-2.5 py-0.5 text-[11px] font-bold text-white transition hover:bg-[#f65c02]"
                            title={c.title}
                          >
                            [{c.index}] {c.publication_year}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))
          )}

          {errorMsg && (
            <div className="rounded-2xl border border-rose-200 bg-rose-50 p-3.5 text-xs font-semibold text-rose-700">
              {errorMsg}
            </div>
          )}
          <div ref={endRef} />
        </div>

        {/* Input Composer */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendMessage();
          }}
          className="border-t border-[#ebe4d6] bg-white p-2.5 sm:p-3.5"
        >
          <div className="flex items-end gap-2">
            <textarea
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  sendMessage();
                }
              }}
              placeholder={
                mode === "idea"
                  ? "Ceritakan minat risetmu untuk ide & celah riset..."
                  : mode === "compare"
                    ? "Minta Rema membandingkan metode atau paper..."
                    : "Tulis pertanyaan risetmu (ID atau EN)..."
              }
              className="min-h-[44px] flex-1 resize-none rounded-2xl border-2 border-[#e8dfd0] bg-[#fffbf4] px-3.5 py-2.5 text-base font-medium text-slate-900 placeholder:text-slate-400 focus:border-[#2d5af7] focus:bg-white focus:outline-none sm:min-h-[56px] sm:px-4 sm:text-sm"
            />
            {streaming ? (
              <button
                type="button"
                onClick={stopStreaming}
                title="Hentikan jawaban"
                aria-label="Hentikan jawaban"
                className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-slate-800 text-white shadow-md transition hover:bg-slate-700 sm:h-12 sm:w-12"
              >
                <Square className="h-4 w-4 fill-current" />
              </button>
            ) : (
              <button
                type="submit"
                disabled={!input.trim()}
                aria-label="Kirim pertanyaan"
                className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-[#f65c02] text-white shadow-md transition hover:bg-[#e05200] disabled:opacity-40 sm:h-12 sm:w-12"
              >
                <Send className="h-5 w-5" />
              </button>
            )}
          </div>
        </form>
      </section>

      {/* RIGHT PANEL: LIVE EVIDENCE & CITATIONS (DESKTOP STANDARD MODE) */}
      <aside
        className={`hidden h-full flex-col overflow-hidden rounded-2xl border border-[#ece3d3] bg-white lg:col-span-4 xl:col-span-3 ${
          desktopExpanded ? "" : "lg:flex"
        }`}
      >
        <div className="border-b border-[#ece3d3] bg-[#fffbf4] px-4 py-3.5">
          <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
            <BookOpen className="h-4 w-4 text-[#f65c02]" />
            Referensi Jurnal ({activeCitations.length})
          </h3>
          <p className="mt-0.5 text-xs text-slate-500">
            Klik kartu jurnal untuk membaca abstrak lengkap, atau klik nomor sitasi pada jawaban Rema.
          </p>
        </div>

        <div className="flex-1 space-y-2.5 overflow-y-auto p-3.5">
          {renderCitationsList()}
        </div>
      </aside>

      {/* DRAWER: FILTERS & CHAT HISTORY (mobile & desktop focus mode) */}
      {mobileMenuOpen && (
        <div
          onClick={() => setMobileMenuOpen(false)}
          className={`fixed inset-0 z-50 flex justify-start bg-slate-950/45 backdrop-blur-[2px] ${
            desktopExpanded ? "" : "lg:hidden"
          }`}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="flex h-full w-[88vw] max-w-sm flex-col bg-[#fffbf4] shadow-2xl"
          >
            <div className="flex items-center justify-between bg-[#2d5af7] px-4 py-3.5 text-white">
              <h3 className="flex items-center gap-2 text-sm font-extrabold">
                <SlidersHorizontal className="h-4 w-4" /> Filter &amp; Riwayat
              </h3>
              <button
                onClick={() => setMobileMenuOpen(false)}
                className="rounded-xl bg-white/15 p-1.5 text-white hover:bg-white/25"
                aria-label="Tutup panel filter"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex flex-1 flex-col gap-3 overflow-y-auto p-3.5">
              {renderSidebarContent(() => setMobileMenuOpen(false))}
            </div>
          </div>
        </div>
      )}

      {/* DRAWER: LIVE EVIDENCE & CITATIONS (mobile & desktop focus mode) */}
      {mobileRefsOpen && (
        <div
          onClick={() => setMobileRefsOpen(false)}
          className={`fixed inset-0 z-50 flex justify-end bg-slate-950/45 backdrop-blur-[2px] ${
            desktopExpanded ? "" : "lg:hidden"
          }`}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="flex h-full w-[90vw] max-w-sm flex-col bg-white shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-[#ece3d3] bg-[#fffbf4] px-4 py-3.5">
              <div>
                <h3 className="flex items-center gap-2 text-sm font-bold text-slate-900">
                  <BookOpen className="h-4 w-4 text-[#f65c02]" />
                  Referensi Jurnal ({activeCitations.length})
                </h3>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  Ketuk kartu untuk membaca abstrak lengkap.
                </p>
              </div>
              <button
                onClick={() => setMobileRefsOpen(false)}
                className="rounded-xl border border-[#ebe4d6] bg-white p-1.5 text-slate-600 hover:text-slate-900"
                aria-label="Tutup panel referensi"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex-1 space-y-2.5 overflow-y-auto p-3.5">
              {renderCitationsList()}
            </div>
          </div>
        </div>
      )}

      <PaperDetailModal
        openalexId={selectedPaperId}
        onClose={() => setSelectedPaperId(null)}
        onSelectPaper={(nextId) => setSelectedPaperId(nextId)}
      />
    </div>
  );
}

export default function ChatPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-7xl px-4 py-10 text-sm text-slate-500">
          Memuat halaman Tanya Rema...
        </div>
      }
    >
      <ChatContent />
    </Suspense>
  );
}

"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  X,
  TrendingUp,
  TrendingDown,
  Minus,
  Sparkles,
  ExternalLink,
  BookOpen,
  Layers,
  Pin,
  ArrowRight,
  Quote,
} from "lucide-react";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from "recharts";
import { apiGet, formatDoiUrl, type TopicDetailData } from "@/lib/api";
import { usePinnedPapers } from "@/lib/pinned-context";
import PaperDetailModal from "@/components/PaperDetailModal";

interface Props {
  topicId: number | null;
  onClose: () => void;
  onSelectTopic: (topicId: number) => void;
}

function trendLabel(status: "rising" | "stable" | "cooling"): string {
  if (status === "rising") return "Sedang Tren";
  if (status === "cooling") return "Menurun";
  return "Stabil";
}

export default function TopicDetailDrawer({ topicId, onClose, onSelectTopic }: Props) {
  const router = useRouter();
  const { isPinned, togglePin } = usePinnedPapers();
  const [data, setData] = useState<TopicDetailData | null>(null);
  const [loading, setLoading] = useState(false);
  const [selectedPaperId, setSelectedPaperId] = useState<string | null>(null);

  useEffect(() => {
    if (topicId === null) {
      setData(null);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    apiGet<TopicDetailData>(`/api/topics/${topicId}`, controller.signal)
      .then((res) => setData(res))
      .catch((err) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setData(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [topicId]);

  if (topicId === null) return null;

  const openChatWithPrompt = (prompt: string, mode: "qa" | "idea" = "idea") => {
    const params = new URLSearchParams({
      topic_id: String(topicId),
      mode,
      q: prompt,
    });
    onClose();
    router.push(`/chat?${params.toString()}`);
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-950/40 backdrop-blur-[2px]">
      <div className="relative flex h-full w-full max-w-2xl flex-col overflow-hidden bg-[#fffbf4] shadow-2xl">
        {/* Solid Flat #2d5af7 Header */}
        <div className="flex items-start justify-between gap-4 bg-[#2d5af7] px-6 py-5 text-white">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              {data && (
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-3 py-0.5 text-xs font-extrabold ${
                    data.topic.trend_status === "rising"
                      ? "bg-[#f65c02] text-white"
                      : data.topic.trend_status === "cooling"
                      ? "bg-white/20 text-white"
                      : "bg-white text-[#2d5af7]"
                  }`}
                >
                  {data.topic.trend_status === "rising" && <TrendingUp className="h-3.5 w-3.5" />}
                  {data.topic.trend_status === "cooling" && <TrendingDown className="h-3.5 w-3.5" />}
                  {data.topic.trend_status === "stable" && <Minus className="h-3.5 w-3.5" />}
                  {trendLabel(data.topic.trend_status)} (
                  {data.topic.growth_rate_pct > 0
                    ? `+${data.topic.growth_rate_pct.toFixed(0)}%`
                    : `${data.topic.growth_rate_pct.toFixed(0)}%`}
                  )
                </span>
              )}
              {data && (
                <span className="rounded-full bg-white/15 px-2.5 py-0.5 text-xs font-semibold text-blue-100">
                  {data.topic.dominant_subfield}
                </span>
              )}
            </div>
            <h2 className="mt-2 text-xl font-extrabold text-white">
              {data ? data.topic.display_name : "Memuat detail topik..."}
            </h2>
          </div>
          <button
            onClick={onClose}
            className="rounded-xl bg-white/15 p-2 text-white transition hover:bg-white/25"
            aria-label="Tutup panel"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {loading || !data ? (
            <div className="space-y-4">
              <div className="h-24 animate-pulse rounded-2xl bg-white" />
              <div className="h-48 animate-pulse rounded-2xl bg-white" />
              <div className="h-36 animate-pulse rounded-2xl bg-white" />
            </div>
          ) : (
            <>
              {/* Quick Stats */}
              <div className="grid grid-cols-3 gap-3">
                <div className="rounded-2xl border border-[#efe7d8] bg-white p-3.5 shadow-2xs">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Total Publikasi
                  </span>
                  <div className="mt-1 font-mono text-2xl font-extrabold text-slate-900">
                    {data.topic.doc_count.toLocaleString("id-ID")}
                  </div>
                  <span className="text-[11px] text-slate-500">{data.topic.proportion_pct}% dari korpus</span>
                </div>
                <div className="rounded-2xl border border-[#efe7d8] bg-white p-3.5 shadow-2xs">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Rata-Rata Sitasi
                  </span>
                  <div className="mt-1 font-mono text-2xl font-extrabold text-[#2d5af7]">
                    {data.topic.avg_citations.toFixed(1)}
                  </div>
                  <span className="text-[11px] text-slate-500">Median: {data.topic.median_citations} sitasi</span>
                </div>
                <div className="rounded-2xl border border-[#efe7d8] bg-white p-3.5 shadow-2xs">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400">
                    Publikasi 2024–2026
                  </span>
                  <div className="mt-1 font-mono text-2xl font-extrabold text-[#f65c02]">
                    {data.topic.recent_count}
                  </div>
                  <span className="text-[11px] text-slate-500">vs {data.topic.early_count} (2021–2023)</span>
                </div>
              </div>

              {/* Keywords */}
              <div className="rounded-2xl border border-[#ebe4d6] bg-white p-4">
                <h3 className="text-xs font-extrabold uppercase tracking-wider text-slate-500">
                  Kata Kunci Utama
                </h3>
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {data.topic.keywords.map((kw) => (
                    <span
                      key={kw}
                      className="rounded-lg border border-[#2d5af7]/25 bg-[#eef2ff] px-2.5 py-1 text-xs font-bold text-[#2d5af7]"
                    >
                      {kw}
                    </span>
                  ))}
                </div>
              </div>

              {/* Yearly Trend Chart */}
              <div className="rounded-2xl border border-[#ebe4d6] bg-white p-4">
                <div className="mb-2 flex items-center justify-between">
                  <h3 className="text-sm font-extrabold text-slate-900">Tren Publikasi (2021–2026)</h3>
                  <button
                    onClick={() => {
                      onClose();
                      router.push(`/explorer?topic_id=${topicId}`);
                    }}
                    className="inline-flex items-center gap-1 text-xs font-extrabold text-[#2d5af7] hover:underline"
                  >
                    Lihat semua jurnal <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </div>
                <div className="h-44 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={data.trends} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                      <defs>
                        <linearGradient id="topicGrad" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#f65c02" stopOpacity={0.35} />
                          <stop offset="95%" stopColor="#f65c02" stopOpacity={0.03} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#f1ece1" />
                      <XAxis dataKey="year" tick={{ fontSize: 11, fill: "#475569" }} />
                      <YAxis tick={{ fontSize: 11, fill: "#475569" }} />
                      <Tooltip
                        contentStyle={{
                          background: "#ffffff",
                          border: "2px solid #2d5af7",
                          borderRadius: "12px",
                          fontSize: "12px",
                        }}
                      />
                      <Area
                        type="monotone"
                        dataKey="frequency"
                        name="Jumlah Publikasi"
                        stroke="#f65c02"
                        strokeWidth={2.8}
                        fill="url(#topicGrad)"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* Ask Rema Starter Prompts */}
              <div className="rounded-2xl border-2 border-[#f65c02]/35 bg-[#fff3eb] p-4">
                <div className="flex items-center gap-2 text-sm font-extrabold text-slate-900">
                  <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#f65c02] text-white">
                    <Sparkles className="h-4 w-4" />
                  </span>
                  Konsultasikan Topik Ini bersama Rema
                </div>
                <p className="mt-1 text-xs text-slate-600">
                  Klik pertanyaan di bawah untuk langsung berdiskusi dengan Rema tentang metode, celah penelitian, atau ide judul baru:
                </p>
                <div className="mt-3 space-y-2">
                  {data.suggested_prompts.map((prompt, idx) => (
                    <button
                      key={idx}
                      onClick={() => openChatWithPrompt(prompt, idx === 0 ? "qa" : "idea")}
                      className="flex w-full items-center justify-between gap-3 rounded-xl border border-[#f5c7a7] bg-white px-3.5 py-2.5 text-left text-xs font-bold text-slate-800 transition hover:border-[#f65c02] hover:bg-[#fffbf4]"
                    >
                      <span>{prompt}</span>
                      <ArrowRight className="h-4 w-4 shrink-0 text-[#f65c02]" />
                    </button>
                  ))}
                </div>
              </div>

              {/* Interdisciplinary Neighbors */}
              <div className="rounded-2xl border border-[#ebe4d6] bg-white p-4">
                <div className="flex items-center gap-2 text-sm font-extrabold text-slate-900">
                  <Layers className="h-4 w-4 text-[#2d5af7]" />
                  Topik Terkait untuk Ide Riset Lintas-Bidang
                </div>
                <p className="mt-0.5 text-xs text-slate-500">
                  Kombinasikan topik ini dengan bidang serumpun berikut untuk mendapatkan ide penelitian yang unik:
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {data.topic.neighbors.map((nb) => (
                    <button
                      key={nb.topic_id}
                      onClick={() => onSelectTopic(nb.topic_id)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-[#2d5af7]/25 bg-[#eef2ff]/60 px-3 py-1.5 text-xs font-bold text-[#2d5af7] transition hover:bg-[#2d5af7] hover:text-white"
                    >
                      <span>{nb.display_name}</span>
                    </button>
                  ))}
                </div>
              </div>

              {/* Survey & Review Starters */}
              {data.survey_starters.length > 0 && (
                <div className="rounded-2xl border border-[#ebe4d6] bg-white p-4">
                  <div className="flex items-center gap-2 text-sm font-extrabold text-slate-900">
                    <BookOpen className="h-4 w-4 text-[#f65c02]" />
                    Bacaan Wajib Awal (Paper Review & Survey)
                  </div>
                  <div className="mt-3 space-y-2.5">
                    {data.survey_starters.slice(0, 4).map((p) => {
                      const pinned = isPinned(p.openalex_id);
                      return (
                        <div
                          key={p.openalex_id}
                          onClick={() => setSelectedPaperId(p.openalex_id)}
                          className="cursor-pointer rounded-xl border border-[#efe8da] bg-[#fffbf4] p-3 transition hover:border-[#2d5af7] hover:bg-white"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <h4 className="text-xs font-extrabold leading-snug text-slate-900">
                              {p.title}
                            </h4>
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                togglePin(p);
                              }}
                              className={`shrink-0 rounded-lg p-1.5 transition ${
                                pinned
                                  ? "bg-[#f65c02] text-white"
                                  : "bg-white text-slate-400 hover:text-[#f65c02]"
                              }`}
                              title={pinned ? "Lepas sematan" : "Simpan paper untuk dibahas bersama Rema"}
                            >
                              <Pin className="h-3.5 w-3.5" />
                            </button>
                          </div>
                          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                            <span className="font-mono font-bold text-slate-700">{p.publication_year}</span>
                            <span>•</span>
                            <span className="inline-flex items-center gap-0.5 font-mono font-bold text-[#2d5af7]">
                              <Quote className="h-3 w-3" /> {p.cited_by_count.toLocaleString("id-ID")} sitasi
                            </span>
                            <span>•</span>
                            <span className="max-w-[200px] truncate">{p.source_name}</span>
                            {p.doi && (
                              <a
                                href={formatDoiUrl(p.doi)}
                                target="_blank"
                                rel="noreferrer"
                                onClick={(e) => e.stopPropagation()}
                                className="ml-auto inline-flex items-center gap-1 font-bold text-[#2d5af7] hover:underline"
                              >
                                DOI <ExternalLink className="h-3 w-3" />
                              </a>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Top Cited Papers */}
              <div className="rounded-2xl border border-[#ebe4d6] bg-white p-4">
                <h3 className="text-sm font-extrabold text-slate-900">Publikasi Paling Banyak Dikutip</h3>
                <div className="mt-3 space-y-2.5">
                  {data.top_papers.slice(0, 5).map((p) => {
                    const pinned = isPinned(p.openalex_id);
                    return (
                      <div
                        key={p.openalex_id}
                        onClick={() => setSelectedPaperId(p.openalex_id)}
                        className="cursor-pointer rounded-xl border border-slate-100 bg-slate-50/70 p-3 transition hover:border-[#2d5af7] hover:bg-white"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <h4 className="text-xs font-extrabold leading-snug text-slate-900">{p.title}</h4>
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              togglePin(p);
                            }}
                            className={`shrink-0 rounded-lg p-1.5 transition ${
                              pinned
                                ? "bg-[#f65c02] text-white"
                                : "bg-white text-slate-400 hover:text-[#f65c02]"
                            }`}
                            title={pinned ? "Lepas sematan" : "Simpan paper untuk dibahas bersama Rema"}
                          >
                            <Pin className="h-3.5 w-3.5" />
                          </button>
                        </div>
                        <p className="mt-1 line-clamp-2 text-[11px] text-slate-600">{p.abstract}</p>
                        <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
                          <span className="font-mono font-bold text-slate-700">{p.publication_year}</span>
                          <span>•</span>
                          <span className="font-mono font-bold text-[#2d5af7]">
                            {p.cited_by_count.toLocaleString("id-ID")} sitasi
                          </span>
                          {p.oa_url && (
                            <a
                              href={p.oa_url}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => e.stopPropagation()}
                              className="ml-auto inline-flex items-center gap-1 font-bold text-[#f65c02] hover:underline"
                            >
                              Buka Jurnal <ExternalLink className="h-3 w-3" />
                            </a>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </>
          )}
        </div>
      </div>

      <PaperDetailModal
        openalexId={selectedPaperId}
        onClose={() => setSelectedPaperId(null)}
        onSelectPaper={(nextId) => setSelectedPaperId(nextId)}
      />
    </div>
  );
}

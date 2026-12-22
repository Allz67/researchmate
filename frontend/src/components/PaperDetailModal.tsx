"use client";

import React, { useEffect, useState } from "react";
import { ExternalLink, FileText, Pin, X } from "lucide-react";
import { apiGet, formatDoiUrl, type PaperItem } from "@/lib/api";
import { usePinnedPapers } from "@/lib/pinned-context";

export interface PaperDetailResponse {
  paper: PaperItem;
  related_papers: PaperItem[];
}

interface PaperDetailModalProps {
  openalexId: string | null;
  onClose: () => void;
  onSelectPaper?: (openalexId: string) => void;
}

export default function PaperDetailModal({
  openalexId,
  onClose,
  onSelectPaper,
}: PaperDetailModalProps) {
  const { isPinned, togglePin } = usePinnedPapers();
  const [activeId, setActiveId] = useState<string | null>(openalexId);
  const [detail, setDetail] = useState<PaperDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setActiveId(openalexId);
  }, [openalexId]);

  useEffect(() => {
    if (!activeId) {
      setDetail(null);
      setError(null);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setError(null);

    apiGet<PaperDetailResponse>(
      `/api/papers/detail?openalex_id=${encodeURIComponent(activeId)}`
    )
      .then((res) => {
        if (!cancelled) setDetail(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setDetail(null);
          setError(err instanceof Error ? err.message : "Gagal memuat detail publikasi.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeId]);

  useEffect(() => {
    if (!activeId) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [activeId, onClose]);

  if (!activeId) return null;

  const handleOpenRelated = (nextId: string) => {
    setActiveId(nextId);
    onSelectPaper?.(nextId);
  };

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-[2px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="max-h-[90dvh] w-full max-w-3xl overflow-y-auto overscroll-contain rounded-2xl border border-[#ebe4d6] bg-[#fffbf4] p-4 shadow-2xl sm:rounded-3xl sm:p-6"
      >
        {loading ? (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <div className="h-6 w-40 animate-pulse rounded-lg bg-white" />
              <button
                onClick={onClose}
                className="rounded-xl border border-[#ebe4d6] bg-white p-2 text-slate-500 hover:text-slate-900"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="h-64 animate-pulse rounded-2xl bg-white" />
          </div>
        ) : error || !detail ? (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-extrabold text-slate-900">Detail Publikasi</h2>
              <button
                onClick={onClose}
                className="rounded-xl border border-[#ebe4d6] bg-white p-2 text-slate-500 hover:text-slate-900"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="rounded-2xl border border-rose-200 bg-white p-5 text-sm text-rose-700">
              {error || "Publikasi tidak ditemukan."}
            </div>
          </div>
        ) : (
          <>
            <div className="flex items-start justify-between gap-4">
              <div>
                {detail.paper.topic_display_name && (
                  <p className="text-xs font-semibold text-[#2d5af7]">
                    {detail.paper.topic_display_name}
                  </p>
                )}
                <h2 className="mt-1 text-xl font-bold leading-snug text-slate-900">
                  {detail.paper.title}
                </h2>
                {detail.paper.authors && (
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                    {detail.paper.authors}
                  </p>
                )}
              </div>
              <button
                onClick={onClose}
                aria-label="Tutup detail publikasi"
                className="shrink-0 rounded-xl border border-[#e9e1d2] bg-white p-2 text-slate-500 transition hover:text-slate-900"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-3.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-slate-600 tabular-nums">
              <span className="font-semibold text-slate-800">{detail.paper.publication_year}</span>
              <span className="text-slate-300">·</span>
              <span className="font-semibold text-[#2d5af7]">
                {detail.paper.cited_by_count.toLocaleString("id-ID")} sitasi
              </span>
              {detail.paper.source_name && (
                <>
                  <span className="text-slate-300">·</span>
                  <span className="font-medium text-slate-700">{detail.paper.source_name}</span>
                </>
              )}
              {detail.paper.primary_subfield && (
                <>
                  <span className="text-slate-300">·</span>
                  <span className="text-slate-500">{detail.paper.primary_subfield}</span>
                </>
              )}
            </div>

            <div className="mt-4 rounded-2xl border border-[#e9e1d2] bg-white p-5">
              <h3 className="text-xs font-semibold text-[#2d5af7]">
                Abstrak Lengkap
              </h3>
              <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-slate-700">
                {detail.paper.abstract || "Abstrak tidak tersedia untuk publikasi ini."}
              </p>
            </div>

            <div className="mt-4 flex flex-wrap gap-2.5">
              <button
                onClick={() => togglePin(detail.paper)}
                className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-semibold transition-colors ${
                  isPinned(detail.paper.openalex_id)
                    ? "bg-[#f65c02] text-white"
                    : "bg-[#2d5af7] text-white hover:bg-[#1d44d8]"
                }`}
              >
                <Pin className="h-3.5 w-3.5" />
                {isPinned(detail.paper.openalex_id)
                  ? "Sudah Disematkan ke Rema"
                  : "Sematkan Paper ke Rema"}
              </button>
              {detail.paper.doi && (
                <a
                  href={formatDoiUrl(detail.paper.doi)}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#e6decb] bg-white px-4 py-2 text-xs font-semibold text-slate-700 transition-colors hover:border-[#2d5af7]"
                >
                  Buka DOI <ExternalLink className="h-3.5 w-3.5" />
                </a>
              )}
              {detail.paper.oa_url && (
                <a
                  href={detail.paper.oa_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 rounded-full border border-[#f65c02]/30 bg-[#fff3eb] px-4 py-2 text-xs font-semibold text-[#f65c02] transition-colors hover:bg-[#ffe7d6]"
                >
                  <FileText className="h-3.5 w-3.5" /> Buka PDF / Jurnal
                </a>
              )}
            </div>

            {detail.related_papers.length > 0 && (
              <div className="mt-6">
                <h3 className="text-sm font-bold text-slate-900">
                  5 Publikasi Serupa yang Direkomendasikan
                </h3>
                <div className="mt-2.5 space-y-2">
                  {detail.related_papers.map((rp) => (
                    <div
                      key={rp.openalex_id}
                      onClick={() => handleOpenRelated(rp.openalex_id)}
                      className="cursor-pointer rounded-xl border border-[#ece3d3] bg-white p-3.5 transition-colors hover:border-[#2d5af7]/60"
                    >
                      <div className="flex items-start justify-between gap-3">
                        <h4 className="text-xs font-semibold leading-snug text-slate-900">{rp.title}</h4>
                        <span className="shrink-0 text-[11px] font-semibold text-[#f65c02] tabular-nums">
                          {((rp.cosine_sim || 0) * 100).toFixed(0)}% mirip
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-slate-500 tabular-nums">
                        {rp.publication_year} · {rp.cited_by_count} sitasi · {rp.source_name}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

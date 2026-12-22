"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Search,
  Pin,
  ExternalLink,
  FileText,
  Sparkles,
  Quote,
  SlidersHorizontal,
  ChevronLeft,
  ChevronRight,
  GitCompare,
  Layers,
} from "lucide-react";
import {
  apiGet,
  formatDoiUrl,
  type FilterOptions,
  type PaperItem,
} from "@/lib/api";
import { usePinnedPapers } from "@/lib/pinned-context";
import PaperDetailModal from "@/components/PaperDetailModal";

interface SearchResult {
  total: number;
  mode: string;
  items: PaperItem[];
  translated_query?: string | null;
}

function ExplorerContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { pinned, isPinned, togglePin, clearPins } = usePinnedPapers();

  const [query, setQuery] = useState(searchParams.get("q") || "");
  const [debouncedQuery, setDebouncedQuery] = useState(searchParams.get("q") || "");
  const [topicId, setTopicId] = useState<string>(searchParams.get("topic_id") || "all");
  const [subfield, setSubfield] = useState<string>("all");
  const [workType, setWorkType] = useState<string>("all");
  const currentYear = new Date().getFullYear();
  const defaultYearMin = 2021;
  const defaultYearMax = Math.max(2026, currentYear);
  const [yearMin, setYearMin] = useState<number>(defaultYearMin);
  const [yearMax, setYearMax] = useState<number>(defaultYearMax);
  const [sortBy, setSortBy] = useState<string>("hybrid");
  const [page, setPage] = useState<number>(0);

  const [filters, setFilters] = useState<FilterOptions | null>(null);
  const [result, setResult] = useState<SearchResult>({ total: 0, mode: "browse", items: [] });
  const [loading, setLoading] = useState<boolean>(true);
  const [selectedPaperId, setSelectedPaperId] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const reqSeqRef = useRef<number>(0);

  const PAGE_SIZE = 15;

  const availableYears =
    filters?.years && filters.years.length > 0
      ? filters.years
      : Array.from({ length: defaultYearMax - defaultYearMin + 1 }, (_, i) => defaultYearMin + i);

  const effectiveYearMinBound = availableYears[0];
  const effectiveYearMaxBound = availableYears[availableYears.length - 1];

  useEffect(() => {
    if (debouncedQuery === query) return;
    const timer = setTimeout(() => {
      setDebouncedQuery(query);
      setPage(0);
    }, 350);
    return () => clearTimeout(timer);
  }, [query, debouncedQuery]);

  useEffect(() => {
    const controller = new AbortController();
    apiGet<FilterOptions>("/api/filters", controller.signal)
      .then((f) => {
        setFilters(f);
        if (f.years && f.years.length > 0) {
          const nextMin = f.years[0];
          const nextMax = f.years[f.years.length - 1];
          setYearMin((prev) => (prev === nextMin ? prev : nextMin));
          setYearMax((prev) => (prev === nextMax ? prev : nextMax));
        }
      })
      .catch(() => { });
    return () => controller.abort();
  }, []);

  const runSearch = useCallback(
    async (pageIdx: number, overrideQuery?: string) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      const mySeq = ++reqSeqRef.current;

      setLoading(true);
      const qVal = (overrideQuery ?? debouncedQuery).trim();
      const params = new URLSearchParams({
        q: qVal,
        sort_by: sortBy,
        limit: String(PAGE_SIZE),
        offset: String(pageIdx * PAGE_SIZE),
      });
      // Omit redundant full-range year bounds so backend ChromaDB skips scanning all 30k metadata rows
      if (yearMin > effectiveYearMinBound) params.set("year_min", String(yearMin));
      if (yearMax < effectiveYearMaxBound) params.set("year_max", String(yearMax));
      if (topicId !== "all") params.set("topic_id", topicId);
      if (subfield !== "all") params.set("subfield", subfield);
      if (workType !== "all") params.set("work_type", workType);

      try {
        const res = await apiGet<SearchResult>(`/api/papers/search?${params.toString()}`, controller.signal);
        if (mySeq === reqSeqRef.current) {
          setResult(res);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (mySeq === reqSeqRef.current) {
          setResult({ total: 0, mode: "error", items: [] });
        }
      } finally {
        if (mySeq === reqSeqRef.current) {
          setLoading(false);
        }
      }
    },
    [debouncedQuery, topicId, subfield, workType, yearMin, yearMax, sortBy, effectiveYearMinBound, effectiveYearMaxBound]
  );

  useEffect(() => {
    runSearch(page);
  }, [runSearch, page]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const openPaperDetail = (openalexId: string) => {
    setSelectedPaperId(openalexId);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();
    const queryChanged = debouncedQuery !== query;
    if (queryChanged) {
      setDebouncedQuery(query);
    }
    if (page !== 0) {
      setPage(0);
    } else if (!queryChanged) {
      runSearch(0, trimmed);
    }
  };

  return (
    <div className="w-full">
      {/* Full-Width Solid #2d5af7 Editorial Search Band */}
      <section className="w-full bg-[#2d5af7] pb-8 pt-8 text-white">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-end">
            <div>
              <p className="text-[11px] font-extrabold uppercase tracking-[0.16em] text-blue-200">
                Eksplorasi Jurnal Ilmu Komputer
              </p>
              <h1 className="mt-1 text-2xl font-extrabold text-white sm:text-3xl">
                Cari Literatur Ilmiah
              </h1>
              <p className="mt-1 max-w-2xl text-xs leading-relaxed text-blue-100 sm:text-sm">
                Cari jurnal dan publikasi berdasarkan topik, metode, atau pertanyaan risetmu. Hasil disusun otomatis berdasarkan relevansi, jumlah sitasi, dan keterbaruan.
              </p>
            </div>
            <span className="inline-flex w-fit shrink-0 items-center rounded-full bg-white/15 px-3.5 py-1.5 font-mono text-xs font-extrabold text-white ring-1 ring-white/25">
              {result.total.toLocaleString("id-ID")} publikasi ditemukan
            </span>
          </div>

          <form
            onSubmit={handleSubmit}
            className="mt-5 flex flex-col gap-2 rounded-3xl bg-white p-1.5 shadow-lg sm:flex-row sm:items-center sm:rounded-full"
          >
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-4 top-1/2 h-4.5 w-4.5 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Ketik topik, metode, atau permasalahan riset... (mis. penyakit daun, deteksi phishing, federated learning)"
                className="w-full rounded-full bg-transparent py-2.5 pl-11 pr-4 text-base font-medium text-slate-900 placeholder:text-slate-400 focus:outline-none sm:text-sm"
              />
            </div>
            <button
              type="submit"
              className="rounded-full bg-[#f65c02] px-7 py-2.5 text-sm font-extrabold text-white transition hover:bg-[#e05200]"
            >
              Cari Jurnal
            </button>
          </form>
        </div>
      </section>

      {/* Clean White Filter Strip */}
      <section className="w-full border-b border-[#ece3d3] bg-white py-4">
        <div className="mx-auto grid max-w-6xl grid-cols-1 gap-3 px-4 sm:grid-cols-2 sm:px-6 lg:grid-cols-5">
          <div>
            <label className="mb-1 flex items-center gap-1 text-xs font-semibold text-[#2d5af7]">
              <SlidersHorizontal className="h-3 w-3" /> Topik Penelitian
            </label>
            <select
              value={topicId}
              onChange={(e) => {
                setTopicId(e.target.value);
                setPage(0);
              }}
              className="w-full rounded-xl border border-[#e6decb] bg-[#fffbf4] px-3 py-2 text-xs font-medium text-slate-700 focus:border-[#2d5af7] focus:outline-none"
            >
              <option value="all">
                {filters?.topics.length ? `Semua ${filters.topics.length} Topik` : "Semua Topik"}
              </option>
              {filters?.topics.map((t) => (
                <option key={t.topic_id} value={String(t.topic_id)}>
                  {t.display_name} ({t.doc_count})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-600">
              Bidang Ilmu
            </label>
            <select
              value={subfield}
              onChange={(e) => {
                setSubfield(e.target.value);
                setPage(0);
              }}
              className="w-full rounded-xl border border-[#e6decb] bg-[#fffbf4] px-3 py-2 text-xs font-medium text-slate-700 focus:border-[#2d5af7] focus:outline-none"
            >
              <option value="all">Semua Bidang</option>
              {filters?.subfields.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.name} ({s.count.toLocaleString("id-ID")})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-600">
              Jenis Publikasi
            </label>
            <select
              value={workType}
              onChange={(e) => {
                setWorkType(e.target.value);
                setPage(0);
              }}
              className="w-full rounded-xl border border-[#e6decb] bg-[#fffbf4] px-3 py-2 text-xs font-medium text-slate-700 focus:border-[#2d5af7] focus:outline-none"
            >
              <option value="all">Semua Jenis</option>
              <option value="article">Artikel Jurnal</option>
              <option value="review">Paper Review / Survey</option>
              <option value="conference-paper">Prosiding Konferensi</option>
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-600">
              Rentang Tahun
            </label>
            <div className="flex items-center gap-1.5">
              <select
                value={yearMin}
                onChange={(e) => {
                  setYearMin(Number(e.target.value));
                  setPage(0);
                }}
                className="w-full rounded-xl border border-[#e6decb] bg-[#fffbf4] px-2.5 py-2 text-xs font-medium text-slate-700 tabular-nums"
              >
                {availableYears.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
              <span className="text-xs text-slate-400">–</span>
              <select
                value={yearMax}
                onChange={(e) => {
                  setYearMax(Number(e.target.value));
                  setPage(0);
                }}
                className="w-full rounded-xl border border-[#e6decb] bg-[#fffbf4] px-2.5 py-2 text-xs font-medium text-slate-700 tabular-nums"
              >
                {availableYears.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-600">
              Urutkan
            </label>
            <select
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value);
                setPage(0);
              }}
              className="w-full rounded-xl border border-[#e6decb] bg-[#fffbf4] px-3 py-2 text-xs font-medium text-slate-700 focus:border-[#2d5af7] focus:outline-none"
            >
              <option value="hybrid">Paling Direkomendasikan</option>
              <option value="newest">Terbaru</option>
              <option value="citations">Sitasi Terbanyak</option>
            </select>
          </div>
        </div>
      </section>

      <div className="mx-auto max-w-6xl space-y-5 px-4 py-7 sm:px-6">
        {/* Concise transparency strip explaining the active sort order & cross-lingual query match */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[#ece3d3] bg-white/80 px-4 py-2.5 text-xs text-slate-600">
          <span>
            {sortBy === "hybrid" && debouncedQuery.trim() ? (
              <>
                <strong className="font-semibold text-[#2d5af7]">Paling Direkomendasikan:</strong>{" "}
                kombinasi <strong>74% relevansi makna</strong>, <strong>16% dampak sitasi</strong>, dan{" "}
                <strong>10% keterbaruan tahun</strong>.
              </>
            ) : sortBy === "hybrid" ? (
              <>
                <strong className="font-semibold text-[#2d5af7]">Paling Direkomendasikan:</strong>{" "}
                diurutkan berdasarkan <strong>jumlah sitasi tertinggi</strong> dan{" "}
                <strong>tahun terbit terbaru</strong> (ketik kata kunci untuk mengaktifkan skor hibrida 74/16/10).
              </>
            ) : sortBy === "newest" ? (
              <>
                <strong className="font-semibold text-[#2d5af7]">Terbaru:</strong>{" "}
                diurutkan dari <strong>tahun terbit paling mutakhir</strong>
                {debouncedQuery.trim() ? " dengan tetap menjaga relevansi terhadap kata kunci." : "."}
              </>
            ) : (
              <>
                <strong className="font-semibold text-[#2d5af7]">Sitasi Terbanyak:</strong>{" "}
                diurutkan dari <strong>jumlah kutipan tertinggi</strong>
                {debouncedQuery.trim() ? " dengan tetap menjaga relevansi terhadap kata kunci." : "."}
              </>
            )}
          </span>
          {result.translated_query && (
            <span className="inline-flex items-center rounded-full bg-[#eef2ff] px-3 py-1 text-[11px] font-medium text-[#2d5af7]">
              Lintas bahasa ID→EN: &ldquo;{result.translated_query}&rdquo;
            </span>
          )}
        </div>

        {/* Results List */}
        {loading ? (
          <div className="space-y-3">
            {[1, 2, 3, 4, 5].map((i) => (
              <div key={i} className="h-36 animate-pulse rounded-2xl bg-white" />
            ))}
          </div>
        ) : result.items.length === 0 ? (
          <div className="rounded-2xl border border-[#e9e1d2] bg-white p-12 text-center">
            <p className="text-sm font-semibold text-slate-700">Tidak ada publikasi yang cocok dengan filter saat ini.</p>
            <p className="mt-1 text-xs text-slate-500">Coba ubah kata kunci atau longgarkan filter topik dan tahun.</p>
          </div>
        ) : (
          <div className="space-y-3.5">
            {result.items.map((paper) => {
              const pinnedFlag = isPinned(paper.openalex_id);
              return (
                <article
                  key={paper.openalex_id}
                  role="button"
                  tabIndex={0}
                  onClick={() => openPaperDetail(paper.openalex_id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      openPaperDetail(paper.openalex_id);
                    }
                  }}
                  className="group cursor-pointer rounded-2xl border border-[#ece3d3] bg-white p-5 transition-colors duration-150 hover:border-[#2d5af7]/60 hover:bg-[#fcfdff]"
                >
                  <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
                    <div className="flex-1">
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
                        <span className="font-semibold text-[#2d5af7]">
                          {paper.topic_display_name}
                        </span>
                        <span className="text-slate-300">·</span>
                        <span className="font-medium text-slate-600 tabular-nums">
                          {paper.publication_year}
                        </span>
                        <span className="text-slate-300">·</span>
                        <span className="capitalize text-slate-500">
                          {paper.work_type}
                        </span>
                        {paper.cosine_sim != null && (
                          <>
                            <span className="text-slate-300">·</span>
                            <span className="font-semibold text-[#f65c02] tabular-nums">
                              Cocok {(paper.cosine_sim * 100).toFixed(0)}%
                            </span>
                          </>
                        )}
                        {paper.source_origin === "dynamic_sync" && (
                          <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
                            Terbaru
                          </span>
                        )}
                      </div>

                      <h2 className="mt-1.5 text-[17px] font-bold leading-snug text-slate-900 transition-colors group-hover:text-[#2d5af7]">
                        {paper.title}
                      </h2>

                      <p className="mt-1 text-xs text-slate-500">
                        {paper.authors.slice(0, 140)}
                        {paper.authors.length > 140 ? "..." : ""} ·{" "}
                        <span className="font-medium text-slate-700">{paper.source_name}</span>
                      </p>

                      <p className="mt-2.5 line-clamp-3 text-[13px] leading-relaxed text-slate-600">
                        {paper.abstract}
                      </p>
                    </div>

                    {/* Right Action Column */}
                    <div className="flex shrink-0 flex-row items-center justify-between gap-3 sm:flex-col sm:items-end">
                      <div className="flex items-center gap-1.5 text-sm font-semibold text-[#2d5af7] tabular-nums">
                        <Quote className="h-3.5 w-3.5" />
                        <span>{paper.cited_by_count.toLocaleString("id-ID")}</span>
                        <span className="text-xs font-normal text-slate-500">sitasi</span>
                      </div>

                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          togglePin(paper);
                        }}
                        title="Sematkan paper ini untuk dibahas fokus atau dibandingkan bersama Rema"
                        className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                          pinnedFlag
                            ? "bg-[#f65c02] text-white"
                            : "bg-[#fff3eb] text-[#f65c02] ring-1 ring-[#f65c02]/25 hover:bg-[#f65c02] hover:text-white"
                        }`}
                      >
                        <Pin className="h-3.5 w-3.5" />
                        {pinnedFlag ? "Disematkan" : "Sematkan ke Rema"}
                      </button>
                    </div>
                  </div>

                  {/* Card Footer Links */}
                  <div className="mt-3.5 flex flex-wrap items-center gap-4 border-t border-[#f3ede2] pt-3 text-xs">
                    <span className="inline-flex items-center gap-1 font-semibold text-[#2d5af7] group-hover:underline">
                      <Layers className="h-3.5 w-3.5" /> Abstrak Lengkap & Jurnal Serupa
                    </span>
                    {paper.doi && (
                      <a
                        href={formatDoiUrl(paper.doi)}
                        target="_blank"
                        rel="noreferrer"
                        onClick={(e) => e.stopPropagation()}
                        className="inline-flex items-center gap-1 font-medium text-slate-600 hover:text-[#2d5af7]"
                      >
                        DOI <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                    {paper.oa_url && (
                      <a
                        href={paper.oa_url}
                        target="_blank"
                        rel="noreferrer"
                        onClick={(e) => e.stopPropagation()}
                        className="inline-flex items-center gap-1 font-semibold text-[#f65c02] hover:underline"
                      >
                        <FileText className="h-3.5 w-3.5" /> Buka PDF / Jurnal
                      </a>
                    )}
                    <span className="ml-auto text-xs text-slate-400">
                      {paper.primary_subfield}
                    </span>
                  </div>
                </article>
              );
            })}
          </div>
        )}

        {/* Pagination */}
        <div className="flex items-center justify-between rounded-2xl border border-[#ebe4d6] bg-white px-4 py-3 text-xs font-bold text-slate-600">
          <span>
            Halaman <strong className="font-mono text-[#2d5af7]">{page + 1}</strong>
          </span>
          <div className="flex items-center gap-2">
            <button
              disabled={page === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="inline-flex items-center gap-1 rounded-xl border border-[#ebe4d6] px-3 py-1.5 disabled:opacity-40 hover:border-[#2d5af7] hover:text-[#2d5af7]"
            >
              <ChevronLeft className="h-4 w-4" /> Sebelumnya
            </button>
            <button
              disabled={result.items.length < PAGE_SIZE}
              onClick={() => setPage((p) => p + 1)}
              className="inline-flex items-center gap-1 rounded-xl border border-[#ebe4d6] px-3 py-1.5 disabled:opacity-40 hover:border-[#2d5af7] hover:text-[#2d5af7]"
            >
              Berikutnya <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>

        {/* Floating Pinned Tray (Solid #2d5af7) */}
        {pinned.length > 0 && (
          <div className="sticky bottom-3 z-30 flex flex-col justify-between gap-3 rounded-2xl bg-[#2d5af7] px-4 py-3.5 text-white shadow-2xl sm:bottom-4 sm:flex-row sm:flex-wrap sm:items-center sm:px-5">
            <div className="flex items-center gap-3 text-xs">
              <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-[#f65c02] font-mono text-sm font-extrabold text-white">
                {pinned.length}
              </span>
              <div>
                <p className="font-extrabold">Paper Disematkan untuk Rema</p>
                <p className="text-[11px] text-blue-100">
                  Paper ini akan diprioritaskan untuk dirangkum, ditanyakan, atau dibuat tabel perbandingannya oleh Rema.
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={clearPins}
                className="rounded-xl bg-white/15 px-3 py-2 text-xs font-bold text-white hover:bg-white/25"
              >
                Bersihkan
              </button>
              <button
                onClick={() =>
                  router.push(
                    `/chat?mode=compare&q=${encodeURIComponent(
                      "Bandingkan paper yang saya sematkan dalam bentuk tabel terstruktur (fokus masalah, metode utama, temuan, kelebihan, dan keterbatasan)."
                    )}`
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#f65c02] px-4 py-2 text-xs font-extrabold text-white shadow-sm hover:bg-[#e05200]"
              >
                <GitCompare className="h-3.5 w-3.5" /> Bandingkan Paper
              </button>
              <button
                onClick={() => router.push("/chat?mode=qa")}
                className="inline-flex items-center gap-1.5 rounded-xl bg-white px-4 py-2 text-xs font-extrabold text-[#2d5af7] hover:bg-[#fffbf4]"
              >
                <Sparkles className="h-3.5 w-3.5" /> Diskusikan dengan Rema
              </button>
            </div>
          </div>
        )}

        {/* Paper Detail & Similar Papers Modal */}
        <PaperDetailModal
          openalexId={selectedPaperId}
          onClose={() => setSelectedPaperId(null)}
          onSelectPaper={(nextId) => setSelectedPaperId(nextId)}
        />
      </div>
    </div>
  );
}

export default function ExplorerPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-7xl px-4 py-10 text-sm text-slate-500">
          Memuat halaman Cari Literatur...
        </div>
      }
    >
      <ExplorerContent />
    </Suspense>
  );
}

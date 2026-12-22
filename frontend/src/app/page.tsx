"use client";

import React, { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Search,
  TrendingUp,
  TrendingDown,
  Award,
  ArrowRight,
  ArrowUpRight,
  Filter,
  MessageCircle,
} from "lucide-react";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  BarChart,
  Bar,
  Cell,
} from "recharts";
import { apiGet, type DashboardData, type TopicCardData } from "@/lib/api";
import TopicDetailDrawer from "@/components/TopicDetailDrawer";
import RemaMascot from "@/components/RemaMascot";

const LINE_COLORS = ["#2d5af7", "#f65c02", "#0f766e", "#7c3aed", "#0284c7", "#d97706"];

function trendLabel(status: "rising" | "stable" | "cooling"): string {
  if (status === "rising") return "Sedang Tren";
  if (status === "cooling") return "Menurun";
  return "Stabil";
}

function MiniSparkline({ data, color }: { data?: { year: number; frequency: number }[]; color: string }) {
  if (!data || data.length < 2) return null;
  const max = Math.max(...data.map((d) => d.frequency), 1);
  const min = Math.min(...data.map((d) => d.frequency), 0);
  const span = Math.max(max - min, 1);
  const pts = data
    .map((d, i) => {
      const x = (i / (data.length - 1)) * 78 + 2;
      const y = 26 - ((d.frequency - min) / span) * 20;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg viewBox="0 0 82 30" className="h-7 w-20 shrink-0">
      <polyline
        fill="none"
        stroke={color}
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={pts}
      />
    </svg>
  );
}

export default function HomePage() {
  const router = useRouter();
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [heroQuery, setHeroQuery] = useState("");
  const [radarTab, setRadarTab] = useState<"rising" | "impact" | "cooling">("rising");
  const [selectedTopicId, setSelectedTopicId] = useState<number | null>(null);
  const [dirFilter, setDirFilter] = useState<"all" | "rising" | "stable" | "cooling">("all");
  const [dirQuery, setDirQuery] = useState("");

  useEffect(() => {
    apiGet<DashboardData>("/api/dashboard")
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  const radarTopics: TopicCardData[] = useMemo(() => {
    if (!data) return [];
    if (radarTab === "rising") return data.rising_stars;
    if (radarTab === "impact") return data.high_impact_topics;
    return data.cooling_topics;
  }, [data, radarTab]);

  const directoryTopics = useMemo(() => {
    if (!data) return [];
    return data.all_topics_summary.filter((t) => {
      if (dirFilter !== "all" && t.trend_status !== dirFilter) return false;
      if (dirQuery.trim()) {
        const q = dirQuery.toLowerCase();
        return (
          t.display_name.toLowerCase().includes(q) ||
          t.dominant_subfield.toLowerCase().includes(q) ||
          t.keywords.some((k) => k.toLowerCase().includes(q)) ||
          `t${t.topic_id}` === q
        );
      }
      return true;
    });
  }, [data, dirFilter, dirQuery]);

  const handleHeroSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const q = heroQuery.trim();
    if (!q) {
      router.push("/explorer");
      return;
    }
    router.push(`/explorer?q=${encodeURIComponent(q)}`);
  };

  if (loading) {
    return (
      <div className="space-y-8">
        <div className="mx-auto max-w-6xl px-4 py-16 sm:px-6">
          <div className="h-72 animate-pulse rounded-3xl bg-white" />
        </div>
        <div className="h-28 animate-pulse bg-[#2d5af7]/20" />
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="mx-auto max-w-2xl px-4 py-16 text-center">
        <div className="rounded-2xl border border-[#f65c02]/25 bg-white p-8">
          <h2 className="text-lg font-bold text-slate-900">Layanan Belum Terhubung</h2>
          <p className="mt-2 text-sm text-slate-600">{error || "Tidak dapat memuat data dashboard."}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="w-full overflow-x-clip">
      {/* ================================================================ */}
      {/* BAND 1: AIRY FULL-BLEED HERO (#fffbf4)                           */}
      {/* ================================================================ */}
      <section className="relative bg-[#fffbf4] pb-16 pt-10 sm:pb-20 sm:pt-14">
        <div className="mx-auto grid max-w-6xl items-center gap-12 px-4 sm:px-6 lg:grid-cols-12">
          {/* Left Editorial Column */}
          <div className="lg:col-span-7">
            <p className="text-sm font-semibold text-[#f65c02]">
              Literatur Ilmu Komputer · {data.kpis.year_range[0]}–{data.kpis.year_range[1]}
            </p>

            <h1 className="mt-2.5 text-4xl font-bold leading-[1.12] text-slate-900 sm:text-[52px]">
              Temukan Arah{" "}
              <span className="relative inline-block text-[#2d5af7]">
                Penelitianmu
                <svg
                  className="absolute -bottom-1.5 left-0 w-full"
                  viewBox="0 0 220 10"
                  fill="none"
                  preserveAspectRatio="none"
                >
                  <path d="M2 7C58 2 162 2 218 7" stroke="#f65c02" strokeWidth="3.5" strokeLinecap="round" />
                </svg>
              </span>{" "}
              bersama Rema
            </h1>

            <p className="mt-5 max-w-xl text-[15px] leading-relaxed text-slate-600">
              Jelajahi puluhan ribu jurnal Ilmu Komputer di berbagai bidang, pantau topik yang sedang tren, dan diskusikan ide penelitianmu langsung bersama Rema berbasis referensi asli.
            </p>

            {/* Clean Search Bar */}
            <form
              onSubmit={handleHeroSearch}
              className="mt-7 flex flex-col gap-2 rounded-2xl border border-[#e6decb] bg-white p-1.5 shadow-sm sm:flex-row sm:items-center sm:rounded-full"
            >
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={heroQuery}
                  onChange={(e) => setHeroQuery(e.target.value)}
                  placeholder="Cari topik, metode, atau ide riset... (mis. deteksi kanker, LLM)"
                  className="w-full rounded-full bg-transparent py-2.5 pl-11 pr-3 text-base text-slate-900 placeholder:text-slate-400 focus:outline-none sm:text-sm"
                />
              </div>
              <button
                type="submit"
                className="inline-flex items-center justify-center whitespace-nowrap rounded-full bg-[#f65c02] px-6 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#dc5100]"
              >
                Cari Literatur
              </button>
            </form>

            {/* Secondary Action + Quick Topic Links */}
            <div className="mt-5 flex flex-wrap items-center gap-x-6 gap-y-2.5">
              <button
                type="button"
                onClick={() =>
                  router.push(
                    heroQuery.trim()
                      ? `/chat?mode=idea&q=${encodeURIComponent(heroQuery.trim())}`
                      : "/chat?mode=idea"
                  )
                }
                className="inline-flex items-center gap-2 text-sm font-semibold text-[#2d5af7] transition-colors hover:text-[#f65c02]"
              >
                <span className="flex h-8 w-8 items-center justify-center rounded-full bg-[#eef2ff] text-[#2d5af7]">
                  <MessageCircle className="h-4 w-4" />
                </span>
                Diskusi ide riset dengan Rema
                <ArrowRight className="h-4 w-4" />
              </button>

              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="text-slate-400">Populer:</span>
                {data.rising_stars.slice(0, 2).map((t) => (
                  <button
                    key={t.topic_id}
                    onClick={() => setSelectedTopicId(t.topic_id)}
                    className="rounded-full bg-white px-3 py-1 font-medium text-slate-700 ring-1 ring-[#e6decb] transition-colors hover:text-[#2d5af7] hover:ring-[#2d5af7]"
                  >
                    {t.display_name}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Right Showcase Card with Rema */}
          <div className="relative lg:col-span-5">
            <div className="relative mx-auto max-w-sm">
              {/* Solid Cobalt Geometric Offset Frame */}
              <div className="absolute -bottom-3.5 -right-3.5 h-full w-full rounded-[28px] bg-[#2d5af7]" />
              {/* Playful Orange Accent Circle */}
              <div className="absolute -left-4 -top-4 h-14 w-14 rounded-full bg-[#f65c02]" />

              {/* Main White Showcase Card */}
              <div className="relative rounded-[28px] border border-[#e9e1d2] bg-white p-7 text-center shadow-sm">
                <p className="inline-flex items-center rounded-full bg-[#fff3eb] px-3.5 py-1 text-xs font-semibold text-[#f65c02]">
                  Halo! Aku Rema, teman risetmu
                </p>
                <div className="my-3 flex justify-center">
                  <RemaMascot variant="full" className="h-44 w-48" />
                </div>
                <p className="text-[13px] leading-relaxed text-slate-500">
                  Siap membantumu menemukan jurnal relevan, merangkum literatur, dan mencari celah penelitian.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ================================================================ */}
      {/* BAND 2: FULL-WIDTH SOLID #2d5af7 STATS STRIP                     */}
      {/* ================================================================ */}
      <section className="w-full bg-[#2d5af7] py-9 text-white">
        <div className="mx-auto grid max-w-6xl grid-cols-2 gap-6 px-4 sm:px-6 md:grid-cols-4 md:divide-x md:divide-white/20">
          <div className="md:px-6 md:first:pl-0">
            <div className="font-display text-3xl font-bold tabular-nums sm:text-4xl">
              {data.kpis.total_papers.toLocaleString("id-ID")}
            </div>
            <p className="mt-1 text-xs text-blue-100">Publikasi Terkurasi</p>
          </div>
          <div className="md:px-6">
            <div className="font-display text-3xl font-bold tabular-nums sm:text-4xl">
              {data.kpis.total_topics}
            </div>
            <p className="mt-1 text-xs text-blue-100">Topik Riset Aktif</p>
          </div>
          <div className="md:px-6">
            <div className="font-display text-3xl font-bold tabular-nums sm:text-4xl">
              {data.kpis.year_range[0]}–{data.kpis.year_range[1]}
            </div>
            <p className="mt-1 text-xs text-blue-100">Rentang Tahun Publikasi</p>
          </div>
          <div className="md:px-6">
            <div className="font-display text-3xl font-bold tabular-nums sm:text-4xl">100%</div>
            <p className="mt-1 text-xs text-blue-100">Referensi Terverifikasi DOI</p>
          </div>
        </div>
      </section>

      {/* ================================================================ */}
      {/* BAND 3: RADAR TREN PENELITIAN (PURE WHITE)                       */}
      {/* ================================================================ */}
      <section className="w-full bg-white py-16 sm:py-20">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="text-3xl font-bold text-slate-900">
              Pantau Topik yang Sedang Tren
            </h2>
            <p className="mt-2 text-sm text-slate-500">
              Klik topik mana pun untuk melihat bacaan wajib dan ide penelitiannya.
            </p>

            {/* Centered Slim Single-Line 3 Tabs */}
            <div className="mt-6 inline-flex rounded-full bg-[#fffbf4] p-1 ring-1 ring-[#e6decb]">
              <button
                onClick={() => setRadarTab("rising")}
                className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-4 py-1.5 text-xs font-semibold transition-colors ${
                  radarTab === "rising"
                    ? "bg-[#f65c02] text-white"
                    : "text-slate-600 hover:text-[#f65c02]"
                }`}
              >
                <TrendingUp className="h-3.5 w-3.5 shrink-0" />
                Sedang Tren
              </button>
              <button
                onClick={() => setRadarTab("impact")}
                className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-4 py-1.5 text-xs font-semibold transition-colors ${
                  radarTab === "impact"
                    ? "bg-[#2d5af7] text-white"
                    : "text-slate-600 hover:text-[#2d5af7]"
                }`}
              >
                <Award className="h-3.5 w-3.5 shrink-0" />
                Sitasi Terbanyak
              </button>
              <button
                onClick={() => setRadarTab("cooling")}
                className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-4 py-1.5 text-xs font-semibold transition-colors ${
                  radarTab === "cooling"
                    ? "bg-slate-800 text-white"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <TrendingDown className="h-3.5 w-3.5 shrink-0" />
                Menurun
              </button>
            </div>
          </div>

          {/* Spacious Clean Cards Grid */}
          <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {radarTopics.map((topic) => {
              const isRising = topic.trend_status === "rising";
              const isCooling = topic.trend_status === "cooling";
              const sparkColor = isRising ? "#f65c02" : isCooling ? "#64748b" : "#2d5af7";

              return (
                <button
                  key={topic.topic_id}
                  onClick={() => setSelectedTopicId(topic.topic_id)}
                  className="group flex flex-col justify-between rounded-2xl border border-[#ece3d3] bg-[#fffbf4]/60 p-5 text-left transition-colors duration-150 hover:border-[#2d5af7]/60 hover:bg-white"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span
                        className={`font-semibold ${
                          isRising
                            ? "text-[#f65c02]"
                            : isCooling
                            ? "text-slate-500"
                            : "text-[#2d5af7]"
                        }`}
                      >
                        {trendLabel(topic.trend_status)}
                      </span>
                      <span
                        className={`text-xs font-semibold tabular-nums ${
                          topic.growth_rate_pct >= 0 ? "text-[#f65c02]" : "text-slate-500"
                        }`}
                      >
                        {topic.growth_rate_pct >= 0 ? "+" : ""}
                        {topic.growth_rate_pct.toFixed(0)}%
                      </span>
                    </div>

                    <h3 className="mt-2.5 text-[15px] font-bold leading-snug text-slate-900 transition-colors group-hover:text-[#2d5af7]">
                      {topic.display_name}
                    </h3>
                    <p className="mt-1 text-xs text-slate-500">{topic.dominant_subfield}</p>
                  </div>

                  <div className="mt-5 flex items-end justify-between border-t border-[#efe7d8] pt-3.5">
                    <div className="space-y-0.5 text-xs text-slate-500 tabular-nums">
                      <div>
                        <span className="font-semibold text-slate-900">
                          {topic.doc_count.toLocaleString("id-ID")}
                        </span>{" "}
                        publikasi
                      </div>
                      <div>
                        Rata-rata{" "}
                        <span className="font-semibold text-[#2d5af7]">
                          {topic.avg_citations.toFixed(0)}
                        </span>{" "}
                        sitasi
                      </div>
                    </div>
                    <MiniSparkline data={topic.sparkline} color={sparkColor} />
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </section>

      {/* ================================================================ */}
      {/* BAND 4: MULTI-YEAR TRENDS (#fffbf4)                              */}
      {/* ================================================================ */}
      <section className="w-full bg-[#fffbf4] py-16 sm:py-20">
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-4 sm:px-6 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <h2 className="text-3xl font-bold leading-tight text-slate-900">
              Lihat Pergeseran Minat Penelitian dari Tahun ke Tahun
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-slate-600">
              Bandingkan pertumbuhan {data.multi_year_legend.length} topik terbesar Ilmu Komputer ({data.kpis.year_range[0]}–{data.kpis.year_range[1]}) agar kamu dapat melihat arah perkembangannya. Klik salah satu topik di bawah ini untuk membuka bacaan awalnya.
            </p>

            <div className="mt-5 flex flex-wrap gap-2">
              {data.multi_year_legend.map((item, idx) => (
                <button
                  key={item.key}
                  onClick={() => setSelectedTopicId(item.topic_id)}
                  className="inline-flex items-center gap-2 rounded-full bg-white px-3 py-1.5 text-xs font-medium text-slate-700 ring-1 ring-[#e6decb] transition-colors hover:text-[#2d5af7] hover:ring-[#2d5af7]"
                >
                  <span
                    className="h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: LINE_COLORS[idx % LINE_COLORS.length] }}
                  />
                  <span>{item.display_name}</span>
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={() => router.push("/explorer")}
              className="mt-6 inline-flex items-center gap-2 rounded-full bg-[#2d5af7] px-6 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#1d44d8]"
            >
              Jelajahi Semua Jurnal <ArrowRight className="h-4 w-4" />
            </button>
          </div>

          <div className="rounded-2xl border border-[#e9e1d2] bg-white p-6 shadow-xs lg:col-span-7">
            <div className="h-80 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.multi_year_chart} margin={{ top: 12, right: 16, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#f1ece1" />
                  <XAxis dataKey="year" tick={{ fontSize: 12, fill: "#475569", fontWeight: 500 }} />
                  <YAxis tick={{ fontSize: 12, fill: "#475569" }} />
                  <Tooltip
                    contentStyle={{
                      background: "#ffffff",
                      border: "1px solid #e2e8f0",
                      borderRadius: "12px",
                      boxShadow: "0 8px 20px rgba(15,23,42,0.06)",
                      fontSize: "12px",
                    }}
                  />
                  {data.multi_year_legend.map((item, idx) => (
                    <Line
                      key={item.key}
                      type="monotone"
                      dataKey={item.key}
                      name={item.display_name}
                      stroke={LINE_COLORS[idx % LINE_COLORS.length]}
                      strokeWidth={2.8}
                      dot={{ r: 3.5 }}
                      activeDot={{ r: 5.5 }}
                    />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>
      </section>

      {/* ================================================================ */}
      {/* BAND 5: SUBFIELD MAP (PURE WHITE)                                */}
      {/* ================================================================ */}
      <section className="w-full bg-white py-16 sm:py-20">
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-4 sm:px-6 lg:grid-cols-12">
          <div className="order-2 rounded-2xl border border-[#e9e1d2] bg-[#fffbf4] p-6 lg:order-1 lg:col-span-7">
            <div className="h-80 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={data.subfield_distribution.slice(0, 7)}
                  layout="vertical"
                  margin={{ top: 4, right: 16, left: 6, bottom: 4 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#ece4d5" horizontal={false} />
                  <XAxis type="number" tick={{ fontSize: 11, fill: "#64748b" }} />
                  <YAxis
                    type="category"
                    dataKey="name"
                    width={155}
                    tick={{ fontSize: 11, fill: "#1e293b", fontWeight: 500 }}
                  />
                  <Tooltip
                    contentStyle={{
                      background: "#ffffff",
                      border: "1px solid #e2e8f0",
                      borderRadius: "12px",
                      fontSize: "12px",
                    }}
                  />
                  <Bar dataKey="count" name="Publikasi" radius={[0, 6, 6, 0]}>
                    {data.subfield_distribution.slice(0, 7).map((_, idx) => (
                      <Cell key={idx} fill={idx === 0 ? "#2d5af7" : idx === 1 ? "#f65c02" : "#567af9"} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="order-1 lg:order-2 lg:col-span-5">
            <h2 className="text-3xl font-bold leading-tight text-slate-900">
              Sebaran Publikasi di Seluruh Subbidang Ilmu Komputer
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-slate-600">
              Dari Artificial Intelligence, Computer Vision, hingga Sistem Informasi dan Jaringan — pahami peta besar bidang riset sebelum mempersempit fokus penelitianmu.
            </p>

            {/* Clean Typographic Mini Stats */}
            <div className="mt-6 grid grid-cols-3 gap-4 border-t border-[#efe7d8] pt-5">
              {data.subfield_distribution.slice(0, 3).map((sf, i) => (
                <div key={sf.name}>
                  <div
                    className={`font-display text-xl font-bold tabular-nums ${
                      i === 0 ? "text-[#2d5af7]" : i === 1 ? "text-[#f65c02]" : "text-slate-900"
                    }`}
                  >
                    {sf.count.toLocaleString("id-ID")}
                  </div>
                  <div className="mt-0.5 line-clamp-2 text-[11px] font-medium text-slate-500">
                    {sf.name}
                  </div>
                </div>
              ))}
            </div>

            <button
              type="button"
              onClick={() => router.push("/chat?mode=idea")}
              className="mt-6 inline-flex items-center gap-2 rounded-full bg-[#f65c02] px-6 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#dc5100]"
            >
              Konsultasi Ide dengan Rema <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      </section>

      {/* ================================================================ */}
      {/* BAND 6: CLEAN EDITORIAL SUBJECT DIRECTORY (#fffbf4)              */}
      {/* ================================================================ */}
      <section className="w-full bg-[#fffbf4] pb-24 pt-16 sm:pt-20">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <div className="mx-auto max-w-2xl text-center">
            <h2 className="text-3xl font-bold text-slate-900">
              Jelajahi Seluruh {data.kpis.total_topics} Topik Penelitian
            </h2>
            <p className="mt-2 text-sm text-slate-500">
              Saring topik berdasarkan kata kunci atau status tren. Klik topik mana pun untuk membuka detailnya.
            </p>

            <div className="mt-6 flex flex-wrap items-center justify-center gap-2">
              <div className="relative">
                <Filter className="pointer-events-none absolute left-3.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#2d5af7]" />
                <input
                  type="text"
                  value={dirQuery}
                  onChange={(e) => setDirQuery(e.target.value)}
                  placeholder="Cari topik atau kata kunci..."
                  className="rounded-full border border-[#e5dccb] bg-white py-2 pl-9 pr-4 text-xs font-medium text-slate-800 focus:border-[#2d5af7] focus:outline-none"
                />
              </div>
              {(["all", "rising", "stable", "cooling"] as const).map((st) => (
                <button
                  key={st}
                  onClick={() => setDirFilter(st)}
                  className={`whitespace-nowrap rounded-full px-3.5 py-2 text-xs font-semibold transition-colors ${
                    dirFilter === st
                      ? st === "rising"
                        ? "bg-[#f65c02] text-white"
                        : "bg-[#2d5af7] text-white"
                      : "bg-white text-slate-600 ring-1 ring-[#e5dccb] hover:text-[#2d5af7]"
                  }`}
                >
                  {st === "all"
                    ? "Semua"
                    : st === "rising"
                    ? "Sedang Tren"
                    : st === "stable"
                    ? "Stabil"
                    : "Menurun"}
                </button>
              ))}
            </div>
          </div>

          <div className="mt-9 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {directoryTopics.map((t) => {
              const isRising = t.trend_status === "rising";
              const isCooling = t.trend_status === "cooling";
              return (
                <button
                  key={t.topic_id}
                  onClick={() => setSelectedTopicId(t.topic_id)}
                  className="group flex items-center justify-between gap-3 rounded-xl border border-[#ece3d3] bg-white px-4 py-3.5 text-left transition-colors duration-150 hover:border-[#2d5af7]/60 hover:bg-[#fcfdff]"
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <span
                      className={`h-2 w-2 shrink-0 rounded-full ${
                        isRising ? "bg-[#f65c02]" : isCooling ? "bg-slate-400" : "bg-[#2d5af7]"
                      }`}
                    />
                    <div className="min-w-0">
                      <div className="truncate text-[13px] font-semibold text-slate-900 transition-colors group-hover:text-[#2d5af7]">
                        {t.display_name}
                      </div>
                      <div className="mt-0.5 flex items-center gap-1.5 text-xs text-slate-500 tabular-nums">
                        <span>{t.doc_count} publikasi</span>
                        <span className="text-slate-300">·</span>
                        <span>{t.avg_citations.toFixed(0)} sitasi</span>
                      </div>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <span
                      className={`whitespace-nowrap text-[11px] font-semibold ${
                        isRising
                          ? "text-[#f65c02]"
                          : isCooling
                          ? "text-slate-400"
                          : "text-[#2d5af7]"
                      }`}
                    >
                      {trendLabel(t.trend_status)}
                    </span>
                    <ArrowUpRight className="h-3.5 w-3.5 text-slate-300 transition-colors group-hover:text-[#2d5af7]" />
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </section>

      {/* ================================================================ */}
      {/* BAND 7: FLOATING ORANGE CTA OVERLAPPING INTO BLUE FOOTER         */}
      {/* ================================================================ */}
      <section className="relative bg-gradient-to-b from-[#fffbf4] from-50% to-[#2d5af7] to-50% px-4 pb-6 sm:px-6">
        <div className="mx-auto flex max-w-5xl flex-col items-center justify-between gap-6 rounded-[28px] bg-[#f65c02] px-7 py-8 text-white shadow-xl sm:flex-row sm:px-10">
          <div className="max-w-lg text-center sm:text-left">
            <h2 className="text-2xl font-bold leading-snug text-white sm:text-3xl">
              Masih bingung menentukan judul atau celah penelitian?
            </h2>
            <p className="mt-2.5 text-sm leading-relaxed text-orange-50">
              Ceritakan minatmu ke Rema — dapatkan rangkuman literatur, ide topik baru, dan tabel perbandingan jurnal berbasis referensi asli.
            </p>
            <button
              type="button"
              onClick={() => router.push("/chat?mode=idea")}
              className="mt-5 inline-flex items-center gap-2 rounded-full bg-white px-6 py-2.5 text-sm font-semibold text-[#f65c02] transition-colors hover:bg-[#fffbf4]"
            >
              Mulai Diskusi dengan Rema <ArrowRight className="h-4 w-4" />
            </button>
          </div>
          {/* Warm cream circular medallion so orange Rema mascot never blends into the orange banner */}
          <div className="flex h-44 w-44 shrink-0 items-center justify-center rounded-full bg-[#fffbf4] p-4 shadow-md ring-4 ring-white/25">
            <RemaMascot variant="full" className="h-36 w-40" />
          </div>
        </div>
      </section>

      {/* TOPIC DETAIL SLIDE-OVER DRAWER */}
      <TopicDetailDrawer
        topicId={selectedTopicId}
        onClose={() => setSelectedTopicId(null)}
        onSelectTopic={(tid) => setSelectedTopicId(tid)}
      />
    </div>
  );
}

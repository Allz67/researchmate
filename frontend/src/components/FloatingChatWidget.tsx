"use client";

import React, { useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  X,
  ArrowRight,
  Lightbulb,
  BookOpen,
  GitCompare,
} from "lucide-react";
import RemaMascot from "./RemaMascot";

const QUICK_ACTIONS = [
  {
    icon: Lightbulb,
    title: "Cari Ide & Celah Riset",
    desc: "Dapatkan rekomendasi topik dan judul penelitian terbaru",
    href: "/chat?mode=idea",
    accent: "bg-[#fff3eb] text-[#f65c02]",
  },
  {
    icon: BookOpen,
    title: "Tanya & Rangkum Literatur",
    desc: "Tanyakan metode atau temuan langsung dari jurnal asli",
    href: "/chat?mode=qa",
    accent: "bg-[#eef2ff] text-[#2d5af7]",
  },
  {
    icon: GitCompare,
    title: "Bandingkan Beberapa Jurnal",
    desc: "Susun tabel perbandingan metode, hasil, dan keterbatasan",
    href: "/chat?mode=compare",
    accent: "bg-[#eef2ff] text-[#2d5af7]",
  },
];

export default function FloatingChatWidget() {
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [quickInput, setQuickInput] = useState("");
  const [dismissedBubble, setDismissedBubble] = useState(false);

  if (pathname.startsWith("/chat")) return null;

  const handleQuickAsk = (e: React.FormEvent) => {
    e.preventDefault();
    const q = quickInput.trim();
    setOpen(false);
    if (!q) {
      router.push("/chat");
      return;
    }
    router.push(`/chat?mode=qa&q=${encodeURIComponent(q)}`);
  };

  return (
    <div className="fixed bottom-4 right-4 z-40 flex flex-col items-end gap-2.5 sm:bottom-5 sm:right-5">
      {/* Expanded Mini Consultation Card */}
      {open && (
        <div className="max-h-[80dvh] w-[calc(100vw-2rem)] max-w-[370px] overflow-y-auto rounded-3xl border-2 border-[#2d5af7]/25 bg-white shadow-2xl">
          <div className="flex items-center justify-between bg-[#2d5af7] px-5 py-3.5 text-white">
            <div className="flex items-center gap-2.5">
              <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[#fffbf4] p-1 shadow-xs">
                <RemaMascot variant="head" className="h-9 w-9" />
              </div>
              <div>
                <h3 className="text-sm font-extrabold">Tanya Rema</h3>
                <p className="text-[11px] text-blue-100">Teman konsultasi risetmu</p>
              </div>
            </div>
            <button
              onClick={() => setOpen(false)}
              className="rounded-lg p-1.5 text-white/80 transition hover:bg-white/15 hover:text-white"
              aria-label="Tutup jendela Rema"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="space-y-2.5 bg-[#fffbf4] p-4">
            <p className="text-xs font-semibold text-slate-600">
              Halo! Aku Rema. Pilih topik bantuan atau ketik langsung pertanyaan risetmu:
            </p>
            {QUICK_ACTIONS.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.title}
                  onClick={() => {
                    setOpen(false);
                    router.push(item.href);
                  }}
                  className="flex w-full items-center gap-3 rounded-2xl border border-[#ebe4d6] bg-white p-3 text-left transition hover:border-[#2d5af7] hover:shadow-xs"
                >
                  <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${item.accent}`}>
                    <Icon className="h-4 w-4" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-extrabold text-slate-900">{item.title}</div>
                    <div className="text-[11px] text-slate-500">{item.desc}</div>
                  </div>
                  <ArrowRight className="h-4 w-4 shrink-0 text-slate-400" />
                </button>
              );
            })}

            <form onSubmit={handleQuickAsk} className="pt-1">
              <div className="flex gap-2">
                <input
                  type="text"
                  value={quickInput}
                  onChange={(e) => setQuickInput(e.target.value)}
                  placeholder="Tulis pertanyaanmu untuk Rema..."
                  className="flex-1 rounded-xl border border-[#e3dac9] bg-white px-3 py-2 text-base text-slate-900 placeholder:text-slate-400 focus:border-[#2d5af7] focus:outline-none sm:text-xs"
                />
                <button
                  type="submit"
                  className="inline-flex items-center justify-center rounded-xl bg-[#f65c02] px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-[#d94d00]"
                >
                  Tanya
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Helpful Nudge Callout (desktop/tablet only so mobile content stays unobstructed) */}
      {!open && !dismissedBubble && pathname === "/" && (
        <div className="hidden items-center gap-2 rounded-2xl border border-[#ece3d3] bg-white px-3.5 py-2 text-xs font-medium text-slate-700 shadow-md sm:flex">
          <span className="h-2 w-2 rounded-full bg-[#f65c02]" />
          <span>Bingung cari topik riset? Yuk diskusi bareng Rema!</span>
          <button
            onClick={() => setDismissedBubble(true)}
            className="ml-1 text-slate-400 hover:text-slate-700"
            aria-label="Tutup pesan"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Floating Rema Mascot Button (compact circle on mobile, pill on desktop) */}
      <button
        onClick={() => setOpen((prev) => !prev)}
        className="group flex items-center gap-2.5 rounded-full border-2 border-white bg-[#2d5af7] p-1 text-sm font-semibold text-white shadow-lg transition hover:bg-[#1e43cc] sm:py-1.5 sm:pl-2 sm:pr-5"
        aria-label="Buka konsultasi bersama Rema"
      >
        {open ? (
          <span className="flex h-11 w-11 items-center justify-center rounded-full bg-[#f65c02] sm:h-10 sm:w-10">
            <X className="h-5 w-5 text-white" />
          </span>
        ) : (
          <span className="flex h-11 w-11 items-center justify-center rounded-full bg-[#fffbf4] p-0.5 transition-transform group-hover:-rotate-6">
            <RemaMascot variant="head" className="h-10 w-10" />
          </span>
        )}
        <div className="hidden text-left leading-tight sm:block">
          <div className="font-display text-xs font-bold text-white">Tanya Rema</div>
          <div className="text-[11px] text-blue-100">Konsultasi Riset</div>
        </div>
      </button>
    </div>
  );
}

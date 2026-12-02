"use client";

import React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Pin } from "lucide-react";
import { usePinnedPapers } from "@/lib/pinned-context";
import RemaMascot from "@/components/RemaMascot";

const NAV_ITEMS = [
  { href: "/", label: "Beranda" },
  { href: "/explorer", label: "Cari Literatur" },
  { href: "/chat", label: "Tanya Rema" },
];

export default function Navbar() {
  const pathname = usePathname();
  const { pinned } = usePinnedPapers();

  return (
    <header className="sticky top-0 z-40 border-b border-[#ece3d3] bg-white/95 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-6 px-4 sm:px-6">
        {/* Rema Mascot Brand Mark + Editorial Wordmark */}
        <Link href="/" className="group flex items-center gap-2.5">
          <RemaMascot
            variant="head"
            animated={false}
            className="h-9 w-9 transition-transform duration-200 group-hover:scale-105"
          />
          <span className="font-display text-[20px] font-bold tracking-tight text-slate-900">
            Research<span className="text-[#2d5af7]">Mate</span>
          </span>
        </Link>

        {/* Clean Human Editorial Navigation Links */}
        <nav className="hidden items-center gap-8 md:flex">
          {NAV_ITEMS.map((item) => {
            const active =
              item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`relative py-5 text-[14px] font-medium transition-colors ${
                  active ? "font-semibold text-[#2d5af7]" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <span className="inline-flex items-center gap-1.5">
                  {item.label}
                  {item.href === "/chat" && pinned.length > 0 && (
                    <span className="inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-[#f65c02] px-1.5 text-[11px] font-semibold text-white tabular-nums">
                      {pinned.length}
                    </span>
                  )}
                </span>
                {active && (
                  <span className="absolute bottom-0 left-0 right-0 h-[2.5px] rounded-t-full bg-[#2d5af7]" />
                )}
              </Link>
            );
          })}
        </nav>

        {/* Right side: only visible when user has pinned papers */}
        <div className="flex items-center gap-2">
          {pinned.length > 0 && (
            <Link
              href="/chat?mode=compare"
              className="inline-flex items-center gap-1.5 rounded-full bg-[#fff3eb] px-3.5 py-1.5 text-xs font-semibold text-[#f65c02] ring-1 ring-[#f65c02]/20 transition hover:bg-[#f65c02] hover:text-white"
              title="Bandingkan atau bahas paper yang disematkan bersama Rema"
            >
              <Pin className="h-3.5 w-3.5" />
              <span className="tabular-nums">{pinned.length} Disematkan</span>
            </Link>
          )}
        </div>
      </div>

      {/* Mobile Navigation */}
      <div className="flex items-center justify-around border-t border-[#ece3d3] bg-[#fffbf4] px-2 py-2 md:hidden">
        {NAV_ITEMS.map((item) => {
          const active =
            item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`rounded-full px-3.5 py-1 text-xs font-semibold ${
                active ? "bg-[#2d5af7] text-white" : "text-slate-600"
              }`}
            >
              {item.label}
            </Link>
          );
        })}
      </div>
    </header>
  );
}

"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import type { PaperItem } from "./api";

interface PinnedContextValue {
  pinned: PaperItem[];
  isPinned: (openalexId: string) => boolean;
  togglePin: (paper: PaperItem) => void;
  removePin: (openalexId: string) => void;
  clearPins: () => void;
}

const PinnedContext = createContext<PinnedContextValue>({
  pinned: [],
  isPinned: () => false,
  togglePin: () => {},
  removePin: () => {},
  clearPins: () => {},
});

const STORAGE_KEY = "researchmate_pinned_papers_v1";

export function PinnedPapersProvider({ children }: { children: React.ReactNode }) {
  const [pinned, setPinned] = useState<PaperItem[]>([]);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) setPinned(parsed);
      }
    } catch {
      // ignore storage errors
    }
  }, []);

  const persist = (next: PaperItem[]) => {
    setPinned(next);
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      // ignore storage errors
    }
  };

  const isPinned = (id: string) => pinned.some((p) => p.openalex_id === id);

  const togglePin = (paper: PaperItem) => {
    if (isPinned(paper.openalex_id)) {
      persist(pinned.filter((p) => p.openalex_id !== paper.openalex_id));
    } else {
      const next = [...pinned.slice(-7), paper]; // cap at 8 pinned papers
      persist(next);
    }
  };

  const removePin = (id: string) => {
    persist(pinned.filter((p) => p.openalex_id !== id));
  };

  const clearPins = () => persist([]);

  return (
    <PinnedContext.Provider value={{ pinned, isPinned, togglePin, removePin, clearPins }}>
      {children}
    </PinnedContext.Provider>
  );
}

export function usePinnedPapers() {
  return useContext(PinnedContext);
}

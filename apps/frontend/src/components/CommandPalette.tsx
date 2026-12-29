import { useEffect, useMemo, useRef, useState } from "react";
import type { InputMode, SavedSessionItem } from "../api";
import type { NavPage } from "../types";

interface CommandItem {
  id: string;
  group: string;
  label: string;
  hint?: string;
  action: () => void;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  onNavigate: (page: NavPage, reportId?: string) => void;
  onStartMode: (mode: InputMode) => void;
  onReplayIntro: () => void;
  onSignOut?: () => void;
  recentRuns: SavedSessionItem[];
}

export function CommandPalette({
  open,
  onClose,
  onNavigate,
  onStartMode,
  onReplayIntro,
  onSignOut,
  recentRuns,
}: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [activeIdx, setActiveIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const items = useMemo<CommandItem[]>(() => {
    const base: CommandItem[] = [
      { id: "nav-overview", group: "Navigate", label: "Go to Overview", hint: "Command deck", action: () => onNavigate("overview") },
      { id: "nav-research", group: "Navigate", label: "Open Analysis Workbench", hint: "Run query", action: () => onNavigate("research") },
      { id: "nav-history", group: "Navigate", label: "Browse Research Archive", hint: "Past runs", action: () => onNavigate("history") },
      { id: "nav-projects", group: "Navigate", label: "Open Team Projects", hint: "Collaborate", action: () => onNavigate("projects") },
      { id: "nav-knowledge", group: "Navigate", label: "Open Knowledge Base", hint: "Papers & RAG", action: () => onNavigate("knowledge") },
      { id: "act-seq", group: "Quick Start", label: "New DNA Sequence Analysis", hint: "SEQ", action: () => onStartMode("sequence") },
      { id: "act-var", group: "Quick Start", label: "New Genetic Variant Lookup", hint: "VAR", action: () => onStartMode("variant") },
      { id: "act-mix", group: "Quick Start", label: "New Combined Sequence + Variant", hint: "MIX", action: () => onStartMode("combined") },
      { id: "act-cmp", group: "Quick Start", label: "Compare 2+ DNA Sequences", hint: "CMP", action: () => onStartMode("compare") },
      { id: "act-intro", group: "Experience", label: "Replay DNA Intro Animation", action: onReplayIntro },
    ];
    if (onSignOut) {
      base.push({ id: "act-signout", group: "Account", label: "Sign out", action: onSignOut });
    }
    for (const run of recentRuns.slice(0, 5)) {
      base.push({
        id: `run-${run.research_id}`,
        group: "Recent Reports",
        label: run.research_question,
        hint: run.research_id,
        action: () => onNavigate("report", run.research_id),
      });
    }
    return base;
  }, [onNavigate, onStartMode, onReplayIntro, onSignOut, recentRuns]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (i) =>
        i.label.toLowerCase().includes(q) ||
        i.group.toLowerCase().includes(q) ||
        (i.hint ?? "").toLowerCase().includes(q),
    );
  }, [items, query]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIdx(0);
      window.setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      else if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIdx((i) => (filtered.length ? (i + 1) % filtered.length : 0));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIdx((i) => (filtered.length ? (i - 1 + filtered.length) % filtered.length : 0));
      } else if (e.key === "Enter" && filtered[activeIdx]) {
        e.preventDefault();
        filtered[activeIdx].action();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, filtered, activeIdx, onClose]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
      className="no-print fixed inset-0 z-50 flex items-start justify-center px-3 pt-[max(4vh,env(safe-area-inset-top))] sm:px-4 sm:pt-[12vh]"
    >
      <button
        type="button"
        aria-label="Close command palette"
        onClick={onClose}
        className="fixed inset-0 bg-transparent"
      />
      <div className="bm-liquid-popover relative z-10 w-full max-w-2xl overflow-hidden rounded-3xl">
        <div className="flex items-center gap-3.5 border-b border-line-subtle px-5 py-4.5">
          <svg className="size-5 text-brand" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <circle cx="11" cy="11" r="7" />
            <path strokeLinecap="round" d="m20 20-3.5-3.5" />
          </svg>
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIdx(0);
            }}
            placeholder="Search reports, jump to a module, or start an analysis…"
            className="flex-1 bg-transparent text-base text-ink placeholder:text-ink-muted focus:outline-none"
          />
          <kbd className="rounded-md border border-line bg-surface-muted px-2 py-1 font-mono text-[0.68rem] text-ink-muted">
            ESC
          </kbd>
        </div>

        <ul className="max-h-[min(26rem,62dvh)] overflow-y-auto p-2.5 sm:p-3">
          {filtered.length === 0 ? (
            <li className="px-4 py-10 text-center text-sm text-ink-muted">No matching commands.</li>
          ) : (
            filtered.map((item, idx) => {
              const selected = idx === activeIdx;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    onMouseEnter={() => setActiveIdx(idx)}
                    onClick={() => {
                      item.action();
                      onClose();
                    }}
                    className={`flex w-full cursor-pointer items-center justify-between gap-4 rounded-xl px-4 py-3.5 text-left transition ${
                      selected
                        ? "bg-brand-soft text-brand-ink ring-1 ring-brand-soft-border"
                        : "text-ink-secondary hover:bg-surface-muted"
                    }`}
                  >
                    <div className="min-w-0">
                      <div className="font-mono text-[0.65rem] uppercase tracking-[0.12em] text-ink-muted">
                        {item.group}
                      </div>
                      <div className="truncate text-[0.95rem] font-medium text-ink">{item.label}</div>
                    </div>
                    {item.hint && (
                      <span className="shrink-0 rounded-md bg-surface-muted px-2.5 py-1 font-mono text-[0.7rem] text-ink-muted">
                        {item.hint}
                      </span>
                    )}
                  </button>
                </li>
              );
            })
          )}
        </ul>
      </div>
    </div>
  );
}

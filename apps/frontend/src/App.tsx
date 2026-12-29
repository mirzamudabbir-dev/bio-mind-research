import { Suspense, lazy, useEffect, useRef, useState } from "react";
import type { Session } from "@supabase/supabase-js";
import {
  cancelResearch,
  fetchKnowledgeDocuments,
  fetchProfile,
  fetchProjects,
  fetchResearchEvents,
  fetchResearchHistory,
  fetchResearchReport,
  fetchResearchStatus,
  submitResearch,
  updateProfile,
  type InputMode,
  type JobEvent,
  type KnowledgeDoc,
  type ProjectSummary,
  type ReportEnvelope,
  type ResearchStatusResponse,
  type SavedSessionItem,
  type UserProfile,
  type VariantFormat,
} from "./api";
import { AppShell } from "./components/AppShell";
import { AuthGate } from "./components/AuthGate";
import { CommandPalette } from "./components/CommandPalette";
import { DnaCardLoader } from "./components/DnaCardLoader";
import { DnaSplash } from "./components/DnaSplash";
import { OverviewDashboard } from "./components/OverviewDashboard";
import { WorkbenchPanel, type CompareSeqDraft } from "./components/WorkbenchPanel";
import { isSupabaseConfigured, supabase } from "./supabase";
import type { NavPage } from "./types";

const HistoryPanel = lazy(() =>
  import("./components/HistoryPanel").then((m) => ({ default: m.HistoryPanel })),
);
const KnowledgeBasePanel = lazy(() =>
  import("./components/KnowledgeBasePanel").then((m) => ({ default: m.KnowledgeBasePanel })),
);
const ProjectsPanel = lazy(() =>
  import("./components/ProjectsPanel").then((m) => ({ default: m.ProjectsPanel })),
);
const ReportView = lazy(() =>
  import("./components/ReportView").then((m) => ({ default: m.ReportView })),
);

const InviteAcceptView = lazy(() =>
  import("./components/InviteAcceptView").then((m) => ({ default: m.InviteAcceptView })),
);

const PENDING_INVITE_KEY = "biomind_pending_invite_token";

function readInviteTokenFromUrl(): string | null {
  const hashRaw = window.location.hash.replace(/^#\/?/, "");
  if (hashRaw.startsWith("invite/")) {
    const token = decodeURIComponent(hashRaw.slice(7).split(/[?#]/)[0]).trim();
    if (token) return token;
  }
  const params = new URLSearchParams(window.location.search);
  const qToken = params.get("invite")?.trim();
  if (qToken) return qToken;
  return null;
}

function parseHashRoute(): { page: NavPage; reportId: string | null } {
  const raw = window.location.hash.replace(/^#\/?/, "");
  if (raw.startsWith("report/")) {
    return { page: "report", reportId: decodeURIComponent(raw.slice(7)) };
  }
  const valid: NavPage[] = ["overview", "research", "history", "projects", "knowledge"];
  if (valid.includes(raw as NavPage)) {
    return { page: raw as NavPage, reportId: null };
  }
  return { page: "overview", reportId: null };
}

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [authReady, setAuthReady] = useState(!isSupabaseConfigured);
  const [inviteToken, setInviteToken] = useState<string | null>(() => {
    const fromUrl = readInviteTokenFromUrl();
    if (fromUrl) {
      try {
        sessionStorage.setItem(PENDING_INVITE_KEY, fromUrl);
      } catch {
        // Ignore storage failures
      }
      return fromUrl;
    }
    try {
      return sessionStorage.getItem(PENDING_INVITE_KEY);
    } catch {
      return null;
    }
  });
  // Skip intro splash when landing directly on an invite link so sign-up/accept is immediate.
  const [showIntro, setShowIntro] = useState<boolean>(() => !readInviteTokenFromUrl());

  useEffect(() => {
    const syncInvite = () => {
      const fromUrl = readInviteTokenFromUrl();
      if (fromUrl) {
        try {
          sessionStorage.setItem(PENDING_INVITE_KEY, fromUrl);
        } catch {
          // Ignore storage failures
        }
        setInviteToken(fromUrl);
      }
    };
    window.addEventListener("hashchange", syncInvite);
    window.addEventListener("popstate", syncInvite);
    return () => {
      window.removeEventListener("hashchange", syncInvite);
      window.removeEventListener("popstate", syncInvite);
    };
  }, []);

  useEffect(() => {
    if (!supabase) return;
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setAuthReady(true);
    });
    const { data: listener } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession);
    });
    return () => listener.subscription.unsubscribe();
  }, []);

  const exitInvite = (joined = false) => {
    try {
      sessionStorage.removeItem(PENDING_INVITE_KEY);
    } catch {
      // Ignore storage failures
    }
    setInviteToken(null);
    const targetHash = joined ? "#/projects" : "#/overview";
    window.history.replaceState(null, "", `${window.location.pathname}${targetHash}`);
  };

  const finishIntro = () => setShowIntro(false);
  const replayIntro = () => setShowIntro(true);

  if (!authReady) {
    return (
      <div className="bm-grid-bg flex min-h-dvh items-center justify-center bg-canvas font-mono text-xs uppercase tracking-[0.14em] text-ink-muted">
        Initializing BioMind…
      </div>
    );
  }

  if (inviteToken) {
    return (
      <Suspense
        fallback={
          <div className="bm-grid-bg flex min-h-dvh items-center justify-center bg-canvas font-mono text-xs uppercase tracking-[0.14em] text-ink-muted">
            Loading invitation…
          </div>
        }
      >
        <InviteAcceptView token={inviteToken} session={session} onExit={exitInvite} />
      </Suspense>
    );
  }

  return (
    <>
      {showIntro && <DnaSplash onComplete={finishIntro} />}
      {isSupabaseConfigured && !session ? (
        <AuthGate />
      ) : (
        <WorkspaceShell session={session} onReplayIntro={replayIntro} />
      )}
    </>
  );
}

function WorkspaceShell({
  session,
  onReplayIntro,
}: {
  session: Session | null;
  onReplayIntro: () => void;
}) {
  const initialRoute = parseHashRoute();
  const [page, setPage] = useState<NavPage>(initialRoute.page);
  const [reportReturnPage, setReportReturnPage] = useState<Exclude<NavPage, "report">>("history");
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [history, setHistory] = useState<SavedSessionItem[]>([]);
  const [documents, setDocuments] = useState<KnowledgeDoc[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");

  // Form state
  const [mode, setMode] = useState<InputMode>("sequence");
  const [question, setQuestion] = useState("");
  const [sequence, setSequence] = useState("");
  const [seqFormat, setSeqFormat] = useState<"raw" | "fasta" | "auto">("auto");
  const [seqOrganism, setSeqOrganism] = useState("");
  const [seqAssembly, setSeqAssembly] = useState("");
  const [seqChromosome, setSeqChromosome] = useState("");
  const [seqStartPos, setSeqStartPos] = useState("");
  const [seqStrand, setSeqStrand] = useState<"" | "+" | "-">("");
  const [variantFormat, setVariantFormat] = useState<VariantFormat>("rsid");
  const [rsid, setRsid] = useState("");
  const [hgvs, setHgvs] = useState("");
  const [varOrganism, setVarOrganism] = useState("Homo sapiens");
  const [varAssembly, setVarAssembly] = useState("");
  const [chromosome, setChromosome] = useState("");
  const [position, setPosition] = useState("");
  const [refAllele, setRefAllele] = useState("");
  const [altAllele, setAltAllele] = useState("");
  const [compareSequences, setCompareSequences] = useState<CompareSeqDraft[]>([
    { id: "cmp-1", label: "Sequence 1", organism: "", sequence: "" },
    { id: "cmp-2", label: "Sequence 2", organism: "", sequence: "" },
  ]);

  // Validation & submission state
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Active job & report state
  const [activeResearchId, setActiveResearchId] = useState<string | null>(initialRoute.reportId);
  const [jobStatus, setJobStatus] = useState<ResearchStatusResponse | null>(null);
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [report, setReport] = useState<ReportEnvelope | null>(null);
  const [reportLoading, setReportLoading] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const [paletteOpen, setPaletteOpen] = useState(false);

  useEffect(() => {
    const onShortcut = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  }, []);

  const firstErrorRef = useRef<HTMLDivElement | null>(null);
  const needsSequence = mode === "sequence" || mode === "combined";
  const needsVariant = mode === "variant" || mode === "combined";
  const editableProjects = projects.filter((p) => p.role === "owner" || p.role === "editor");

  const navigate = (next: NavPage, reportId?: string) => {
    setPage(next);
    const hash = next === "report" && reportId ? `#/report/${encodeURIComponent(reportId)}` : `#/${next}`;
    if (window.location.hash !== hash) {
      window.history.pushState(null, "", hash);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  useEffect(() => {
    const onHash = () => {
      const parsed = parseHashRoute();
      setPage(parsed.page);
      if (parsed.page === "report" && parsed.reportId) {
        setActiveResearchId(parsed.reportId);
      }
    };
    window.addEventListener("popstate", onHash);
    return () => window.removeEventListener("popstate", onHash);
  }, []);

  const loadWorkspaceData = async () => {
    if (!session) return;
    try {
      const [me, projList, hist, docResult] = await Promise.all([
        fetchProfile(),
        fetchProjects(),
        fetchResearchHistory(),
        fetchKnowledgeDocuments()
          .then((docs) => ({ ok: true as const, docs }))
          .catch(() => ({ ok: false as const, docs: [] as KnowledgeDoc[] })),
      ]);
      setProfile(me);
      setProjects(projList);
      setHistory(hist);
      if (docResult.ok) setDocuments(docResult.docs);
    } catch {
      // Backend might be restarting momentarily
    }
  };

  useEffect(() => {
    loadWorkspaceData();
  }, [session?.user.id]);

  // Non-overlapping polling until job completes, fails, or is cancelled.
  useEffect(() => {
    if (!activeResearchId) return;
    let stopped = false;
    let timerId: number | null = null;
    let consecutiveErrors = 0;

    const scheduleNext = (delayMs = 3000) => {
      if (stopped) return;
      timerId = window.setTimeout(poll, delayMs);
    };

    const poll = async () => {
      try {
        const [statusResp, eventResp] = await Promise.all([
          fetchResearchStatus(activeResearchId),
          fetchResearchEvents(activeResearchId),
        ]);
        if (stopped) return;
        if (consecutiveErrors > 0) {
          consecutiveErrors = 0;
          setSubmitError(null);
          setReportError(null);
        }
        setJobStatus(statusResp);
        setEvents(eventResp);

        if (statusResp.status === "completed") {
          const env = await fetchResearchReport(activeResearchId);
          if (!stopped && env) {
            setReport(env);
            setReportError(null);
            setReportLoading(false);
            setAnnouncement("Your research report is ready.");
            loadWorkspaceData();
          } else if (!stopped) {
            setReportLoading(false);
            setReportError("The job finished, but no report payload was found.");
          }
          stopped = true;
          return;
        }
        if (statusResp.status === "failed" || statusResp.status === "cancelled") {
          setReportLoading(false);
          setReportError(statusResp.last_error || `Research job ${statusResp.status}.`);
          setAnnouncement(`Research job ${statusResp.status}.`);
          loadWorkspaceData();
          stopped = true;
          return;
        }
        scheduleNext(3000);
      } catch (err) {
        if (stopped) return;
        consecutiveErrors += 1;
        if (consecutiveErrors >= 3) {
          const msg = err instanceof Error ? err.message : "Could not check job status.";
          setReportLoading(false);
          setSubmitError(msg);
          setReportError(msg);
        }
        scheduleNext(Math.min(3000 * consecutiveErrors, 10000));
      }
    };

    poll();

    return () => {
      stopped = true;
      if (timerId !== null) window.clearTimeout(timerId);
    };
  }, [activeResearchId]);

  const handleOpenSavedReport = (researchId: string) => {
    if (page !== "report") setReportReturnPage(page);
    setSubmitError(null);
    setReportError(null);
    setReportLoading(true);
    setReport(null);
    setJobStatus(null);
    setEvents([]);
    setActiveResearchId(researchId);
    navigate("report", researchId);
  };

  const handleReuseInputs = (item: SavedSessionItem) => {
    const p = item.request_payload || {};
    const nextMode = (p.input_type as InputMode) || item.input_type || "sequence";
    setMode(nextMode);
    setQuestion(String(p.research_question ?? item.research_question ?? ""));
    setSelectedProjectId(item.project_id ? String(item.project_id) : "");

    if (nextMode === "sequence") {
      setSequence(String(p.sequence ?? ""));
      setSeqFormat((p.sequence_format as "raw" | "fasta" | "auto") || "auto");
      setSeqOrganism(String(p.organism ?? ""));
      setSeqAssembly(String(p.genome_assembly ?? ""));
    } else if (nextMode === "compare" && Array.isArray(p.sequences)) {
      const items = p.sequences as Array<Record<string, unknown>>;
      if (items.length >= 2) {
        setCompareSequences(
          items.map((item, idx) => ({
            id: `reuse-${Date.now()}-${idx}`,
            label: String(item.label ?? `Sequence ${idx + 1}`),
            organism: String(item.organism ?? ""),
            sequence: String(item.sequence ?? ""),
          })),
        );
      }
    } else if (nextMode === "combined" && p.sequence && typeof p.sequence === "object") {
      const s = p.sequence as Record<string, unknown>;
      setSequence(String(s.sequence ?? ""));
      setSeqFormat((s.sequence_format as "raw" | "fasta" | "auto") || "auto");
      setSeqOrganism(String(s.organism ?? ""));
      setSeqAssembly(String(s.genome_assembly ?? ""));
      setSeqChromosome(String(s.chromosome ?? ""));
      setSeqStartPos(s.start_position ? String(s.start_position) : "");
      setSeqStrand((s.strand as "" | "+" | "-") || "");
    }

    if (
      (nextMode === "variant" || nextMode === "combined") &&
      p.variant &&
      typeof p.variant === "object"
    ) {
      const v = p.variant as Record<string, unknown>;
      setVariantFormat((v.representation as VariantFormat) || "rsid");
      setRsid(String(v.rsid ?? ""));
      setHgvs(String(v.hgvs ?? ""));
      setVarOrganism(String(v.organism ?? "Homo sapiens"));
      setVarAssembly(String(v.genome_assembly ?? ""));
      setChromosome(String(v.chromosome ?? ""));
      setPosition(v.position ? String(v.position) : "");
      setRefAllele(String(v.reference_allele ?? ""));
      setAltAllele(String(v.alternate_allele ?? ""));
    }

    setErrors({});
    setSubmitError(null);
    navigate("research");
    setAnnouncement("Inputs loaded from saved research. Edit and click Run Research Analysis.");
  };

  const handleApplySamplePreset = (preset: "fasta" | "rsid" | "genomic" | "compare") => {
    setErrors({});
    setSubmitError(null);
    if (preset === "fasta") {
      setMode("sequence");
      setSequence(">sample_sequence_format\nATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAGCCCCCTCTGAGTCAGGAAACATTTTCA");
      setSeqFormat("fasta");
      setSeqOrganism("Homo sapiens");
      setSeqAssembly("GRCh38");
      setQuestion("Summarize published evidence and computed sequence properties for this sample DNA region.");
    } else if (preset === "compare") {
      setMode("compare");
      setCompareSequences([
        {
          id: "sample-cmp-1",
          label: "Human TP53 exon fragment",
          organism: "Homo sapiens",
          sequence: ">human_tp53_frag\nATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAGCCCCCTCTGAGTCAGGAAACATTTTCA",
        },
        {
          id: "sample-cmp-2",
          label: "Variant / Altered fragment",
          organism: "Homo sapiens",
          sequence: ">altered_tp53_frag\nATGGAGGAGCCGCAGTCAGATCCTAGCGTTGAGCCCCCTCTGAGTCAGGAAACTTTTTCA",
        },
        {
          id: "sample-cmp-3",
          label: "Exact Human duplicate",
          organism: "Homo sapiens",
          sequence: ">human_tp53_dup\nATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAGCCCCCTCTGAGTCAGGAAACATTTTCA",
        },
      ]);
      setQuestion(
        "Compare these DNA sequences, determine which are identical, and summarize their similarities and differences.",
      );
    } else if (preset === "rsid") {
      setMode("variant");
      setVariantFormat("rsid");
      setRsid("rs121912651");
      setVarAssembly("GRCh38");
      setQuestion("What database records and literature findings exist for rs121912651?");
    } else {
      setMode("variant");
      setVariantFormat("genomic");
      setVarOrganism("Homo sapiens");
      setVarAssembly("GRCh38");
      setChromosome("17");
      setPosition("7674220");
      setRefAllele("C");
      setAltAllele("T");
      setQuestion("Evaluate available annotations and literature evidence for this GRCh38 variant.");
    }
    setAnnouncement("Loaded example format input.");
  };

  const handleSaveProfile = async (displayName: string, institution: string) => {
    try {
      const updated = await updateProfile({
        display_name: displayName,
        institution,
      });
      setProfile(updated);
      setAnnouncement("Profile updated.");
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Could not update profile.");
    }
  };

  const clearError = (field: string) => {
    if (errors[field]) {
      setErrors((prev) => {
        const next = { ...prev };
        delete next[field];
        return next;
      });
    }
  };

  const validateForm = (): Record<string, string> => {
    const next: Record<string, string> = {};
    if (!question.trim()) next.question = "Please enter a research question.";
    if (needsSequence && !sequence.trim()) {
      next.sequence = "Please paste DNA letters or upload a FASTA file.";
    }
    if (mode === "compare") {
      if (compareSequences.length < 2) {
        next.compare = "Add at least 2 DNA sequences to compare.";
      } else {
        const emptyIdx = compareSequences.findIndex((s) => !s.sequence.trim());
        if (emptyIdx !== -1) {
          next.compare = `DNA #${emptyIdx + 1} is empty. Paste DNA letters or remove the extra card.`;
        }
      }
    }
    if (needsVariant) {
      if (variantFormat === "rsid" && !/^rs[1-9][0-9]*$/i.test(rsid.trim())) {
        next.rsid = "Enter a valid ID like rs121912651 (rs followed by numbers).";
      }
      if (variantFormat === "hgvs" && !hgvs.trim().includes(":")) {
        next.hgvs = "Enter a change like NC_000017.11:g.7674220C>T.";
      }
      if (variantFormat === "genomic") {
        if (!varOrganism.trim()) {
          next.varOrganism = "Please state the species (for example, Homo sapiens).";
        }
        if (!varAssembly) {
          next.varAssembly =
            "Please choose a genome map version — BioMind never guesses GRCh37 or GRCh38.";
        }
        if (!chromosome.trim()) next.chromosome = "Enter a chromosome (for example, 17).";
        const posNum = Number(position);
        if (!Number.isInteger(posNum) || posNum < 1) {
          next.position = "Position must be a whole number starting at 1.";
        }
        if (!/^[ACGTacgt]+$/.test(refAllele.trim())) {
          next.refAllele = "Use only A, C, G, or T for the original letter(s).";
        }
        if (!/^[ACGTacgt]+$/.test(altAllele.trim())) {
          next.altAllele = "Use only A, C, G, or T for the new letter(s).";
        } else if (refAllele.trim().toUpperCase() === altAllele.trim().toUpperCase()) {
          next.altAllele = "New letter(s) must be different from original letter(s).";
        }
      }
    }
    return next;
  };

  const buildVariantPayload = (): Record<string, unknown> => {
    if (variantFormat === "rsid") {
      return { representation: "rsid", rsid: rsid.trim(), genome_assembly: varAssembly || null };
    }
    if (variantFormat === "hgvs") {
      return { representation: "hgvs", hgvs: hgvs.trim(), genome_assembly: varAssembly || null };
    }
    return {
      representation: "genomic",
      organism: varOrganism.trim(),
      genome_assembly: varAssembly,
      chromosome: chromosome.trim(),
      position: Number(position),
      reference_allele: refAllele.trim(),
      alternate_allele: altAllele.trim(),
    };
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setSubmitError(null);
    const foundErrors = validateForm();
    setErrors(foundErrors);
    if (Object.keys(foundErrors).length > 0) {
      setAnnouncement("Please fix the highlighted fields before submitting.");
      window.setTimeout(() => firstErrorRef.current?.focus(), 0);
      return;
    }

    let payload: Record<string, unknown>;
    if (mode === "sequence") {
      payload = {
        input_type: "sequence",
        sequence,
        sequence_format: seqFormat,
        organism: seqOrganism.trim() || null,
        genome_assembly: seqAssembly || null,
        research_question: question.trim(),
      };
    } else if (mode === "variant") {
      payload = {
        input_type: "variant",
        variant: buildVariantPayload(),
        research_question: question.trim(),
      };
    } else if (mode === "compare") {
      payload = {
        input_type: "compare",
        sequences: compareSequences.map((item, idx) => ({
          label: item.label.trim() || `Sequence ${idx + 1}`,
          sequence: item.sequence,
          sequence_format: "auto",
          organism: item.organism.trim() || null,
        })),
        research_question: question.trim(),
      };
    } else {
      payload = {
        input_type: "combined",
        sequence: {
          sequence,
          sequence_format: seqFormat,
          organism: seqOrganism.trim() || null,
          genome_assembly: seqAssembly || null,
          chromosome: seqChromosome.trim() || null,
          start_position: seqStartPos ? Number(seqStartPos) : null,
          strand: seqStrand || null,
        },
        variant: buildVariantPayload(),
        research_question: question.trim(),
      };
    }

    if (selectedProjectId) payload.project_id = Number(selectedProjectId);

    setSubmitting(true);
    setReport(null);
    setEvents([]);
    setJobStatus(null);
    try {
      const accepted = await submitResearch(payload);
      setActiveResearchId(accepted.research_id);
      setAnnouncement(`Research job ${accepted.research_id} submitted.`);
      loadWorkspaceData();
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to submit research request.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancelById = async (researchId: string) => {
    try {
      await cancelResearch(researchId);
      setAnnouncement(`Research job ${researchId} cancelled.`);
      if (researchId === activeResearchId) {
        const [statusResp, eventResp] = await Promise.all([
          fetchResearchStatus(researchId).catch(() => null),
          fetchResearchEvents(researchId).catch(() => null),
        ]);
        if (statusResp) setJobStatus(statusResp);
        if (eventResp) setEvents(eventResp);
        setReportLoading(false);
      }
      await loadWorkspaceData();
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Could not cancel job.");
    }
  };

  const handleCancel = async () => {
    if (!activeResearchId) return;
    await handleCancelById(activeResearchId);
  };

  const displayName = profile?.display_name || session?.user.email?.split("@")[0] || "Researcher";

  return (
    <>
    <CommandPalette
      open={paletteOpen}
      onClose={() => setPaletteOpen(false)}
      onNavigate={(next, reportId) => {
        if (next === "report" && reportId) handleOpenSavedReport(reportId);
        else navigate(next);
      }}
      onStartMode={(m) => {
        setMode(m);
        setErrors({});
        navigate("research");
      }}
      onReplayIntro={onReplayIntro}
      onSignOut={() => supabase?.auth.signOut()}
      recentRuns={history}
    />
    <AppShell
      page={page}
      reportReturnPage={reportReturnPage}
      onNavigate={(next) => navigate(next, next === "report" ? activeResearchId ?? undefined : undefined)}
      counts={{
        history: history.length,
        projects: projects.length,
        documents: documents.length > 0 ? documents.length : null,
      }}
      activeJobStatus={jobStatus?.status}
      profile={profile}
      userEmail={session?.user.email}
      onSaveProfile={handleSaveProfile}
      onSignOut={() => supabase?.auth.signOut()}
      onReplayIntro={onReplayIntro}
      onOpenPalette={() => setPaletteOpen(true)}
      hasActiveReport={Boolean(report)}
    >
      <div aria-live="polite" className="visually-hidden">
        {announcement}
      </div>

      {page === "overview" && (
        <OverviewDashboard
          displayName={displayName}
          history={history}
          projects={projects}
          documents={documents}
          onStartMode={(m) => {
            setMode(m);
            setErrors({});
            navigate("research");
          }}
          onNavigate={(p) => navigate(p)}
          onOpenReport={handleOpenSavedReport}
          onReuseSession={handleReuseInputs}
        />
      )}

      {page === "history" && (
        <Suspense fallback={<div className="bm-card rounded-2xl p-6"><DnaCardLoader label="Loading archive…" /></div>}>
          <HistoryPanel
            history={history}
            onRefresh={loadWorkspaceData}
            onOpenReport={handleOpenSavedReport}
            onReuseInputs={handleReuseInputs}
            onCancelJob={handleCancelById}
          />
        </Suspense>
      )}

      {page === "projects" && (
        <Suspense fallback={<div className="bm-card rounded-2xl p-6"><DnaCardLoader label="Loading projects…" /></div>}>
          <ProjectsPanel
            projects={projects}
            onRefresh={loadWorkspaceData}
            onOpenReport={handleOpenSavedReport}
            onReuseSession={handleReuseInputs}
          />
        </Suspense>
      )}

      {page === "knowledge" && (
        <Suspense fallback={<div className="bm-card rounded-2xl p-6"><DnaCardLoader label="Loading knowledge base…" /></div>}>
          <KnowledgeBasePanel projects={projects} onDocsChange={setDocuments} />
        </Suspense>
      )}

      {page === "report" && (
        <div className="bm-animate-in space-y-5">
          <div className="no-print flex flex-wrap items-center justify-between gap-3">
            <button
              type="button"
              onClick={() => navigate(reportReturnPage)}
              className="bm-btn-secondary cursor-pointer rounded-xl px-4 py-2 text-sm font-medium"
            >
              ← Back to{" "}
              {reportReturnPage === "projects"
                ? "Team Projects"
                : reportReturnPage === "research"
                  ? "Analysis Workbench"
                  : reportReturnPage === "overview"
                    ? "Overview"
                    : "Research Archive"}
            </button>
            <div className="flex items-center gap-2">
              {activeResearchId && (
                <span className="bm-tabular rounded-lg bg-surface-muted px-2.5 py-1 font-mono text-xs text-ink-secondary">
                  {activeResearchId}
                </span>
              )}
              {(() => {
                const match = history.find((item) => item.research_id === activeResearchId);
                return match ? (
                  <button
                    type="button"
                    onClick={() => handleReuseInputs(match)}
                    className="bm-btn-secondary cursor-pointer rounded-xl px-3.5 py-1.5 text-xs font-medium"
                  >
                    Reuse inputs
                  </button>
                ) : null;
              })()}
            </div>
          </div>

          {reportError && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-danger-border bg-danger-soft p-4 text-sm text-danger"
            >
              <span aria-hidden="true" className="font-bold">!</span>
              <span>{reportError}</span>
            </div>
          )}

          {reportLoading && !report && (
            <div className="bm-card rounded-2xl p-6">
              <DnaCardLoader
                label="Reopening research dossier…"
                sublabel={activeResearchId ?? "Restoring archived report"}
              />
            </div>
          )}

          {report && (
            <Suspense fallback={<div className="bm-card rounded-2xl p-6"><DnaCardLoader label="Rendering dossier…" /></div>}>
              <ReportView envelope={report} />
            </Suspense>
          )}

          {jobStatus && (
            <section className="no-print bm-card rounded-2xl p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-brand-ink">
                    Pipeline Execution Log
                  </p>
                  <h2 className="bm-display mt-0.5 text-base font-semibold text-ink">
                    Run Details &amp; Progress
                  </h2>
                  <p className="mt-0.5 text-xs text-ink-muted">
                    ID: <span className="bm-tabular font-mono text-ink-secondary">{jobStatus.research_id}</span> ·{" "}
                    Status:{" "}
                    <strong className="font-mono uppercase text-brand-ink">{jobStatus.status}</strong>
                  </p>
                </div>
                {(jobStatus.status === "queued" || jobStatus.status === "running") && (
                  <button
                    type="button"
                    onClick={handleCancel}
                    className="bm-btn-secondary cursor-pointer rounded-lg px-3 py-1.5 text-xs font-medium"
                  >
                    Cancel job
                  </button>
                )}
              </div>
              {events.length > 0 && (
                <ol className="mt-4 space-y-2 border-l-2 border-brand-soft-border pl-4 text-sm text-ink-secondary">
                  {events.map((ev, idx) => (
                    <li key={`${idx}-${ev.created_at}`}>
                      <span className="font-semibold capitalize text-ink">{ev.event_type}</span>
                      {ev.stage ? (
                        <span className="font-mono text-xs text-ink-muted"> ({ev.stage})</span>
                      ) : (
                        ""
                      )}
                      : {ev.message}
                    </li>
                  ))}
                </ol>
              )}
            </section>
          )}
        </div>
      )}

      {page === "research" && (
        <WorkbenchPanel
          mode={mode}
          onModeChange={(m) => {
            setMode(m);
            setSubmitError(null);
          }}
          question={question}
          onQuestionChange={setQuestion}
          sequence={sequence}
          onSequenceChange={setSequence}
          seqFormat={seqFormat}
          onSeqFormatChange={setSeqFormat}
          seqOrganism={seqOrganism}
          onSeqOrganismChange={setSeqOrganism}
          seqAssembly={seqAssembly}
          onSeqAssemblyChange={setSeqAssembly}
          seqChromosome={seqChromosome}
          onSeqChromosomeChange={setSeqChromosome}
          seqStartPos={seqStartPos}
          onSeqStartPosChange={setSeqStartPos}
          seqStrand={seqStrand}
          onSeqStrandChange={setSeqStrand}
          variantFormat={variantFormat}
          onVariantFormatChange={setVariantFormat}
          rsid={rsid}
          onRsidChange={setRsid}
          hgvs={hgvs}
          onHgvsChange={setHgvs}
          varOrganism={varOrganism}
          onVarOrganismChange={setVarOrganism}
          varAssembly={varAssembly}
          onVarAssemblyChange={setVarAssembly}
          chromosome={chromosome}
          onChromosomeChange={setChromosome}
          position={position}
          onPositionChange={setPosition}
          refAllele={refAllele}
          onRefAlleleChange={setRefAllele}
          altAllele={altAllele}
          onAltAlleleChange={setAltAllele}
          editableProjects={editableProjects}
          selectedProjectId={selectedProjectId}
          onSelectedProjectIdChange={setSelectedProjectId}
          errors={errors}
          submitError={submitError}
          submitting={submitting}
          onClearError={clearError}
          onClearAllErrors={() => setErrors({})}
          onSubmit={handleSubmit}
          firstErrorRef={firstErrorRef}
          jobStatus={jobStatus}
          events={events}
          report={report}
          onCancelJob={handleCancel}
          onOpenFullReport={() => {
            if (activeResearchId) {
              setReportReturnPage("research");
              navigate("report", activeResearchId);
            }
          }}
          onApplySamplePreset={handleApplySamplePreset}
          compareSequences={compareSequences}
          onCompareSequencesChange={setCompareSequences}
        />
      )}
    </AppShell>
    </>
  );
}

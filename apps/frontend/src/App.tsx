import { useEffect, useId, useRef, useState } from "react";
import type { Session } from "@supabase/supabase-js";
import {
  cancelResearch,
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
  type ProjectSummary,
  type ReportEnvelope,
  type ResearchStatusResponse,
  type SavedSessionItem,
  type UserProfile,
  type VariantFormat,
} from "./api";
import { AuthGate } from "./components/AuthGate";
import { BrandMark } from "./components/BrandMark";
import { KnowledgeBasePanel } from "./components/KnowledgeBasePanel";
import { ProjectsPanel } from "./components/ProjectsPanel";
import { ReportView } from "./components/ReportView";
import { isSupabaseConfigured, supabase } from "./supabase";

type NavPage = "research" | "history" | "projects" | "knowledge" | "report";

const MODES: Array<{ id: InputMode; label: string; help: string }> = [
  { id: "sequence", label: "DNA Sequence", help: "Plain letters or FASTA text" },
  { id: "variant", label: "Genetic Change", help: "rsID, HGVS text, or map position" },
  { id: "combined", label: "Both Combined", help: "Check a DNA snippet and change together" },
];

const VARIANT_FORMATS: Array<{ id: VariantFormat; label: string }> = [
  { id: "rsid", label: "Database ID (rsID)" },
  { id: "hgvs", label: "Change text (HGVS)" },
  { id: "genomic", label: "Map position" },
];

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [authReady, setAuthReady] = useState(!isSupabaseConfigured);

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

  if (!authReady) {
    return (
      <div className="bm-grid-backdrop flex min-h-dvh flex-col items-center justify-center gap-3 bg-canvas text-sm text-ink-muted">
        <BrandMark className="size-10" />
        <p className="font-mono text-xs uppercase tracking-[0.12em]">Loading BioMind…</p>
      </div>
    );
  }

  if (isSupabaseConfigured && !session) {
    return <AuthGate />;
  }

  return <WorkspaceShell session={session} />;
}

function WorkspaceShell({ session }: { session: Session | null }) {
  const formTitleId = useId();
  const [page, setPage] = useState<NavPage>("research");
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [showProfileEdit, setShowProfileEdit] = useState(false);
  const [editName, setEditName] = useState("");
  const [editInst, setEditInst] = useState("");
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [history, setHistory] = useState<SavedSessionItem[]>([]);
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

  // Validation & submission state
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Active job state
  const [activeResearchId, setActiveResearchId] = useState<string | null>(null);
  const [reportRefreshKey, setReportRefreshKey] = useState(0);
  const [reportReturnPage, setReportReturnPage] = useState<"history" | "projects" | "research">("history");
  const [reportLoading, setReportLoading] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);
  const [jobStatus, setJobStatus] = useState<ResearchStatusResponse | null>(null);
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [report, setReport] = useState<ReportEnvelope | null>(null);
  const [announcement, setAnnouncement] = useState("");

  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const firstErrorRef = useRef<HTMLDivElement | null>(null);

  const needsSequence = mode === "sequence" || mode === "combined";
  const needsVariant = mode === "variant" || mode === "combined";
  const editableProjects = projects.filter((p) => p.role === "owner" || p.role === "editor");

  const loadWorkspaceData = async () => {
    if (!session) return;
    try {
      const [me, projList, hist] = await Promise.all([
        fetchProfile(),
        fetchProjects(),
        fetchResearchHistory(),
      ]);
      setProfile(me);
      setEditName(me.display_name || "");
      setEditInst(me.institution || "");
      setProjects(projList);
      setHistory(hist);
    } catch {
      // Backend might be restarting momentarily
    }
  };

  useEffect(() => {
    loadWorkspaceData();
  }, [session?.user.id]);

  // Poll job status until complete, failed, or cancelled.
  useEffect(() => {
    if (!activeResearchId) return;
    let stopped = false;

    const poll = async () => {
      try {
        const [statusResp, eventResp] = await Promise.all([
          fetchResearchStatus(activeResearchId),
          fetchResearchEvents(activeResearchId),
        ]);
        if (stopped) return;
        setJobStatus(statusResp);
        setEvents(eventResp);

        if (statusResp.status === "completed") {
          const env = await fetchResearchReport(activeResearchId);
          if (stopped) return;
          if (env) {
            setReport(env);
            setReportError(null);
            setAnnouncement("Your research report is ready.");
            loadWorkspaceData();
          } else {
            setReportError("This run is marked completed, but no report file was returned yet.");
          }
          setReportLoading(false);
          stopped = true;
        } else if (statusResp.status === "failed" || statusResp.status === "cancelled") {
          setReportLoading(false);
          setReportError(
            statusResp.last_error ||
              `This research run ${statusResp.status} before a report could be generated.`,
          );
          setAnnouncement(`Research job ${statusResp.status}.`);
          loadWorkspaceData();
          stopped = true;
        } else {
          setReportLoading(false);
        }
      } catch (err) {
        if (!stopped) {
          const message = err instanceof Error ? err.message : "Could not check job status.";
          setSubmitError(message);
          setReportError(message);
          setReportLoading(false);
        }
      }
    };

    poll();
    const timer = window.setInterval(() => {
      if (!stopped) poll();
    }, 3000);

    return () => {
      stopped = true;
      window.clearInterval(timer);
    };
  }, [activeResearchId, reportRefreshKey]);

  const handleOpenSavedReport = async (researchId: string) => {
    if (page === "history" || page === "projects" || page === "research") {
      setReportReturnPage(page);
    }
    setPage("report");
    setSubmitError(null);
    setReportError(null);
    setReport(null);
    setJobStatus(null);
    setEvents([]);
    setReportLoading(true);
    setActiveResearchId(researchId);
    setReportRefreshKey((n) => n + 1);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleReuseInputs = (item: SavedSessionItem) => {
    const p = item.request_payload || {};
    const nextMode = (p.input_type as InputMode) || item.input_type || "sequence";
    setMode(nextMode);
    setQuestion(String(p.research_question ?? item.research_question ?? ""));
    setSelectedProjectId(item.project_id ? String(item.project_id) : "");

    if (nextMode === "sequence") {
      setSequence(String(p.sequence ?? ""));
      setSeqFormat(((p.sequence_format as "raw" | "fasta" | "auto") || "auto"));
      setSeqOrganism(String(p.organism ?? ""));
      setSeqAssembly(String(p.genome_assembly ?? ""));
    } else if (nextMode === "combined" && p.sequence && typeof p.sequence === "object") {
      const s = p.sequence as Record<string, unknown>;
      setSequence(String(s.sequence ?? ""));
      setSeqFormat(((s.sequence_format as "raw" | "fasta" | "auto") || "auto"));
      setSeqOrganism(String(s.organism ?? ""));
      setSeqAssembly(String(s.genome_assembly ?? ""));
      setSeqChromosome(String(s.chromosome ?? ""));
      setSeqStartPos(s.start_position ? String(s.start_position) : "");
      setSeqStrand((s.strand as "" | "+" | "-") || "");
    }

    if ((nextMode === "variant" || nextMode === "combined") && p.variant && typeof p.variant === "object") {
      const v = p.variant as Record<string, unknown>;
      const rep = (v.representation as VariantFormat) || "rsid";
      setVariantFormat(rep);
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
    setPage("research");
    setAnnouncement("Inputs loaded from saved research. Edit and click Run Research Analysis.");
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const updated = await updateProfile({
        display_name: editName.trim(),
        institution: editInst.trim(),
      });
      setProfile(updated);
      setShowProfileEdit(false);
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

  const handleTabKeyDown = (event: React.KeyboardEvent, idx: number) => {
    let nextIdx: number | null = null;
    if (event.key === "ArrowRight") nextIdx = (idx + 1) % MODES.length;
    if (event.key === "ArrowLeft") nextIdx = (idx - 1 + MODES.length) % MODES.length;
    if (nextIdx !== null) {
      event.preventDefault();
      setMode(MODES[nextIdx].id);
      tabRefs.current[nextIdx]?.focus();
    }
  };

  const handleFastaFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;
    setSequence(await file.text());
    setSeqFormat("auto");
    clearError("sequence");
  };

  const validateForm = (): Record<string, string> => {
    const next: Record<string, string> = {};
    if (!question.trim()) next.question = "Please enter a research question.";
    if (needsSequence && !sequence.trim()) {
      next.sequence = "Please paste DNA letters or upload a FASTA file.";
    }
    if (needsVariant) {
      if (variantFormat === "rsid" && !/^rs[1-9][0-9]*$/i.test(rsid.trim())) {
        next.rsid = "Enter a valid ID like rs121912651 (rs followed by numbers).";
      }
      if (variantFormat === "hgvs" && !hgvs.trim().includes(":")) {
        next.hgvs = "Enter a change like NC_000017.11:g.7674220C>T.";
      }
      if (variantFormat === "genomic") {
        if (!varOrganism.trim()) next.varOrganism = "Please state the species (for example, Homo sapiens).";
        if (!varAssembly) {
          next.varAssembly = "Please choose a genome map version — BioMind never guesses GRCh37 or GRCh38.";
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

    if (selectedProjectId) {
      payload.project_id = Number(selectedProjectId);
    }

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

  const handleCancel = async () => {
    if (!activeResearchId) return;
    try {
      await cancelResearch(activeResearchId);
      setAnnouncement("Cancellation requested.");
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Could not cancel job.");
    }
  };

  const inputClass = (field: string) =>
    `w-full rounded-lg border px-3.5 py-2.5 text-sm text-ink transition ${
      errors[field]
        ? "border-danger bg-danger-soft/45"
        : "border-line-input bg-surface hover:border-line-input-hover"
    }`;

  return (
    <div className="min-h-dvh">
      <div aria-live="polite" className="visually-hidden">
        {announcement}
      </div>

      <header className="bm-masthead sticky top-0 z-20 border-b border-line">
        <div className="bm-accent-rule w-full" aria-hidden="true" />
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <BrandMark className="size-9" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-lg font-bold tracking-tight text-ink">BioMind</h1>
                <span className="rounded-full border border-bio-border bg-bio-soft px-2 py-0.5 font-mono text-[0.65rem] font-semibold uppercase tracking-[0.08em] text-bio-ink">
                  Research Use Only
                </span>
              </div>
              <p className="text-xs text-ink-muted">
                Evidence-backed genomic research workspace (not a clinical diagnostic tool)
              </p>
            </div>
          </div>
          {session && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setShowProfileEdit((v) => !v)}
                className="rounded-full border border-line bg-surface-subtle px-3 py-1.5 text-xs font-medium text-ink transition hover:border-line-input hover:bg-surface-muted"
              >
                {profile?.display_name || session.user.email}
              </button>
              <button
                type="button"
                onClick={() => supabase?.auth.signOut()}
                className="bm-btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
              >
                Sign out
              </button>
            </div>
          )}
        </div>

        <nav className="mx-auto flex max-w-5xl gap-1 overflow-x-auto px-4 sm:px-6" aria-label="Workspace">
          {(
            [
              ["research", "New Research"],
              ["history", `My Research (${history.length})`],
              ["projects", `Projects (${projects.length})`],
              ["knowledge", "Knowledge Base"],
            ] as Array<[NavPage, string]>
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setPage(id)}
              className={`bm-tabular whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-medium transition ${
                page === id || (page === "report" && reportReturnPage === id)
                  ? "border-brand text-brand-ink"
                  : "border-transparent text-ink-muted hover:border-line-input hover:text-ink"
              }`}
            >
              {label}
            </button>
          ))}
        </nav>
      </header>

      <main className="mx-auto max-w-5xl space-y-6 px-4 py-7 sm:px-6">
        {showProfileEdit && profile && (
          <form
            onSubmit={handleSaveProfile}
            className="bm-card flex flex-wrap items-end gap-3 rounded-2xl p-5"
          >
            <div className="min-w-48 flex-1">
              <label htmlFor="prof-name" className="block text-xs font-medium text-ink-secondary">
                Display name
              </label>
              <input
                id="prof-name"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line-input bg-surface px-3 py-2 text-sm text-ink transition hover:border-line-input-hover"
              />
            </div>
            <div className="min-w-48 flex-1">
              <label htmlFor="prof-inst" className="block text-xs font-medium text-ink-secondary">
                Lab / Institution (optional)
              </label>
              <input
                id="prof-inst"
                value={editInst}
                onChange={(e) => setEditInst(e.target.value)}
                className="mt-1 w-full rounded-lg border border-line-input bg-surface px-3 py-2 text-sm text-ink transition hover:border-line-input-hover"
              />
            </div>
            <button
              type="submit"
              className="bm-btn-primary rounded-lg px-4 py-2 text-sm font-semibold"
            >
              Save Profile
            </button>
          </form>
        )}

        {page === "history" && (
          <section className="bm-card rounded-2xl p-6">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-bio-ink">
                  Archive
                </p>
                <h2 className="mt-0.5 text-lg font-semibold tracking-tight text-ink">
                  Saved Research History
                </h2>
              </div>
              <button
                type="button"
                onClick={loadWorkspaceData}
                className="bm-btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
              >
                Refresh
              </button>
            </div>
            {history.length === 0 ? (
              <p className="mt-4 rounded-xl border border-dashed border-line p-5 text-sm text-ink-muted">
                No saved runs yet. Start your first run under "New Research".
              </p>
            ) : (
              <ul className="mt-4 space-y-3">
                {history.map((item) => (
                  <li
                    key={item.research_id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface-subtle/35 p-4 transition hover:border-line-input/80 hover:bg-surface"
                  >
                    <div>
                      <div className="text-sm font-semibold text-ink">
                        {item.research_question}
                      </div>
                      <div className="mt-1 text-xs text-ink-muted">
                        <span className="bm-tabular rounded bg-surface-muted px-1.5 py-0.5 font-mono text-ink-secondary">
                          {item.research_id}
                        </span>{" "}
                        · <span className="capitalize">{item.input_type}</span> ·{" "}
                        <strong className="font-mono text-[0.7rem] uppercase text-brand-ink">
                          {item.status}
                        </strong>{" "}
                        · {item.project_name ? `Project: ${item.project_name}` : "Personal"}
                      </div>
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => handleReuseInputs(item)}
                        className="bm-btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
                      >
                        Reuse inputs
                      </button>
                      <button
                        type="button"
                        onClick={() => handleOpenSavedReport(item.research_id)}
                        className="bm-btn-primary rounded-lg px-3 py-1.5 text-xs font-medium"
                      >
                        Open report
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        {page === "projects" && (
          <ProjectsPanel
            projects={projects}
            onRefresh={loadWorkspaceData}
            onOpenReport={handleOpenSavedReport}
            onReuseSession={handleReuseInputs}
          />
        )}

        {page === "knowledge" && <KnowledgeBasePanel projects={projects} />}

        {page === "report" && (
          <div className="space-y-5">
            <div className="no-print flex flex-wrap items-center justify-between gap-3">
              <button
                type="button"
                onClick={() => setPage(reportReturnPage)}
                className="bm-btn-secondary rounded-lg px-3.5 py-2 text-sm font-medium"
              >
                ← Back to{" "}
                {reportReturnPage === "projects"
                  ? "Projects"
                  : reportReturnPage === "research"
                    ? "New Research"
                    : "My Research"}
              </button>
              <div className="flex items-center gap-2">
                {activeResearchId && (
                  <span className="bm-tabular rounded bg-surface-muted px-2 py-1 font-mono text-xs text-ink-secondary">
                    {activeResearchId}
                  </span>
                )}
                {(() => {
                  const match = history.find((item) => item.research_id === activeResearchId);
                  return match ? (
                    <button
                      type="button"
                      onClick={() => handleReuseInputs(match)}
                      className="bm-btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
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
                <span aria-hidden="true" className="font-semibold">
                  !
                </span>
                <span>{reportError}</span>
              </div>
            )}

            {reportLoading && !report && (
              <div
                role="status"
                className="bm-card rounded-2xl p-8 text-center text-sm text-ink-muted"
              >
                Loading report…
              </div>
            )}

            {report && <ReportView envelope={report} />}

            {jobStatus && (
              <section className="no-print bm-card rounded-2xl p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-brand-ink">
                      Pipeline Log
                    </p>
                    <h2 className="mt-0.5 text-base font-semibold tracking-tight text-ink">
                      Run Details & Progress
                    </h2>
                    <p className="mt-0.5 text-xs text-ink-muted">
                      ID:{" "}
                      <span className="bm-tabular rounded bg-surface-muted px-1.5 py-0.5 font-mono text-ink-secondary">
                        {jobStatus.research_id}
                      </span>{" "}
                      · Status:{" "}
                      <strong className="font-mono text-[0.7rem] uppercase text-brand-ink">
                        {jobStatus.status}
                      </strong>
                    </p>
                  </div>
                  {(jobStatus.status === "queued" || jobStatus.status === "running") && (
                    <button
                      type="button"
                      onClick={handleCancel}
                      className="bm-btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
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
          <>
            <section className="no-print bm-card rounded-2xl p-6 sm:p-7">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-bio-ink">
                    Analysis Workbench
                  </p>
                  <h2 id={formTitleId} className="mt-0.5 text-lg font-semibold tracking-tight text-ink">
                    Start a Research Run
                  </h2>
                </div>
                {editableProjects.length > 0 && (
                  <div className="flex items-center gap-2 text-xs">
                    <label htmlFor="save-scope" className="font-medium text-ink-secondary">
                      Save in:
                    </label>
                    <select
                      id="save-scope"
                      value={selectedProjectId}
                      onChange={(e) => setSelectedProjectId(e.target.value)}
                      className="rounded-lg border border-line-input bg-surface px-2.5 py-1.5 text-xs text-ink transition hover:border-line-input-hover"
                    >
                      <option value="">Personal (only me)</option>
                      {editableProjects.map((p) => (
                        <option key={p.id} value={String(p.id)}>
                          Project: {p.name}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
              </div>

              <div
                role="tablist"
                aria-label="Input type"
                className="mt-5 grid grid-cols-1 gap-2.5 sm:grid-cols-3"
              >
                {MODES.map((item, idx) => {
                  const selected = mode === item.id;
                  return (
                    <button
                      key={item.id}
                      ref={(el) => {
                        tabRefs.current[idx] = el;
                      }}
                      type="button"
                      role="tab"
                      id={`tab-${item.id}`}
                      aria-selected={selected}
                      tabIndex={selected ? 0 : -1}
                      onKeyDown={(e) => handleTabKeyDown(e, idx)}
                      onClick={() => {
                        setMode(item.id);
                        setErrors({});
                        setSubmitError(null);
                      }}
                      className={`rounded-xl border px-4 py-3.5 text-left transition ${
                        selected
                          ? "border-brand bg-brand-soft text-brand-ink ring-1 ring-brand"
                          : "border-line bg-surface-subtle text-ink-secondary hover:border-line-input hover:bg-surface-muted/70"
                      }`}
                    >
                      <div className="text-sm font-semibold">{item.label}</div>
                      <div className={`mt-0.5 text-xs ${selected ? "text-brand-ink/80" : "text-ink-muted"}`}>
                        {item.help}
                      </div>
                    </button>
                  );
                })}
              </div>

              <form aria-labelledby={formTitleId} onSubmit={handleSubmit} noValidate className="mt-6 space-y-6">
                {Object.keys(errors).length > 0 && (
                  <div
                    ref={firstErrorRef}
                    tabIndex={-1}
                    role="alert"
                    className="flex items-start gap-2 rounded-lg border border-danger-border bg-danger-soft p-3 text-sm text-danger"
                  >
                    <span aria-hidden="true" className="font-semibold">
                      !
                    </span>
                    <span>
                      <strong className="font-semibold">Please check your inputs:</strong>{" "}
                      {Object.values(errors)[0]}
                    </span>
                  </div>
                )}
                {submitError && (
                  <div
                    role="alert"
                    className="flex items-start gap-2 rounded-lg border border-danger-border bg-danger-soft p-3 text-sm text-danger"
                  >
                    <span aria-hidden="true" className="font-semibold">
                      !
                    </span>
                    <span>{submitError}</span>
                  </div>
                )}

                {needsSequence && (
                  <fieldset className="space-y-4 rounded-xl border border-line bg-surface-subtle/40 p-5">
                    <legend className="rounded bg-surface px-2 font-mono text-[0.7rem] font-semibold uppercase tracking-[0.1em] text-ink-secondary">
                      DNA Sequence
                    </legend>
                    <div className="space-y-1.5">
                      <label htmlFor="dna-input" className="block text-sm font-medium text-ink">
                        DNA letters or FASTA text <span aria-hidden="true" className="text-danger">*</span>
                      </label>
                      <p id="dna-hint" className="text-xs text-ink-muted">
                        Paste A, C, G, T (or N for unknown). FASTA title lines starting with &gt; are accepted.
                      </p>
                      <textarea
                        id="dna-input"
                        rows={4}
                        value={sequence}
                        onChange={(e) => {
                          setSequence(e.target.value);
                          clearError("sequence");
                        }}
                        aria-invalid={Boolean(errors.sequence)}
                        aria-describedby="dna-hint"
                        autoCapitalize="none"
                        autoCorrect="off"
                        spellCheck={false}
                        className={`${inputClass("sequence")} bm-dna-field text-[0.8125rem]`}
                        placeholder="ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAG..."
                      />
                      {errors.sequence && <p className="text-xs font-medium text-danger">Error: {errors.sequence}</p>}
                    </div>
                    <div className="grid gap-4 sm:grid-cols-3">
                      <div className="space-y-1.5">
                        <label htmlFor="seq-file" className="block text-xs font-medium text-ink-secondary">
                          Or load a FASTA / TXT file
                        </label>
                        <input
                          id="seq-file"
                          type="file"
                          accept=".fa,.fasta,.txt"
                          onChange={handleFastaFile}
                          className="block w-full text-xs text-ink-muted file:mr-3 file:px-3 file:py-2 file:text-xs"
                        />
                      </div>
                      <div className="space-y-1.5">
                        <label htmlFor="seq-org" className="block text-xs font-medium text-ink-secondary">
                          Species (optional)
                        </label>
                        <input id="seq-org" value={seqOrganism} onChange={(e) => setSeqOrganism(e.target.value)} placeholder="Homo sapiens" className={inputClass("seqOrganism")} />
                      </div>
                      <div className="space-y-1.5">
                        <label htmlFor="seq-assembly" className="block text-xs font-medium text-ink-secondary">
                          Genome map version (optional)
                        </label>
                        <select id="seq-assembly" value={seqAssembly} onChange={(e) => setSeqAssembly(e.target.value)} className={inputClass("seqAssembly")}>
                          <option value="">Not specified</option>
                          <option value="GRCh38">GRCh38</option>
                          <option value="GRCh37">GRCh37</option>
                        </select>
                      </div>
                    </div>
                    {mode === "combined" && (
                      <div className="grid gap-4 border-t border-line-subtle pt-4 sm:grid-cols-3">
                        <input placeholder="Snippet chromosome (e.g. 17)" value={seqChromosome} onChange={(e) => setSeqChromosome(e.target.value)} className={inputClass("seqChromosome")} />
                        <input placeholder="Starting position (e.g. 100)" inputMode="numeric" value={seqStartPos} onChange={(e) => setSeqStartPos(e.target.value)} className={`${inputClass("seqStartPos")} bm-tabular font-mono`} />
                        <select value={seqStrand} onChange={(e) => setSeqStrand(e.target.value as "" | "+" | "-")} className={inputClass("seqStrand")}>
                          <option value="">Strand unknown</option>
                          <option value="+">Forward (+)</option>
                          <option value="-">Reverse (-)</option>
                        </select>
                      </div>
                    )}
                  </fieldset>
                )}

                {needsVariant && (
                  <fieldset className="space-y-4 rounded-xl border border-line bg-surface-subtle/40 p-5">
                    <legend className="rounded bg-surface px-2 font-mono text-[0.7rem] font-semibold uppercase tracking-[0.1em] text-ink-secondary">
                      Genetic Change (Variant)
                    </legend>
                    <div className="flex flex-wrap gap-4">
                      {VARIANT_FORMATS.map((fmt) => (
                        <label key={fmt.id} className="inline-flex cursor-pointer items-center gap-2 text-sm text-ink">
                          <input type="radio" name="variant_format" value={fmt.id} checked={variantFormat === fmt.id} onChange={() => { setVariantFormat(fmt.id); setErrors({}); }} className="accent-brand" />
                          <span>{fmt.label}</span>
                        </label>
                      ))}
                    </div>
                    {variantFormat === "rsid" && (
                      <div className="grid gap-4 sm:grid-cols-2">
                        <div className="space-y-1.5">
                          <label htmlFor="rsid-input" className="block text-sm font-medium text-ink">rsID *</label>
                          <input id="rsid-input" value={rsid} onChange={(e) => { setRsid(e.target.value); clearError("rsid"); }} placeholder="rs121912651" spellCheck={false} className={`${inputClass("rsid")} bm-tabular font-mono`} />
                          {errors.rsid && <p className="text-xs font-medium text-danger">Error: {errors.rsid}</p>}
                        </div>
                        <div className="space-y-1.5">
                          <label htmlFor="rsid-assembly" className="block text-sm font-medium text-ink">Genome map version (optional)</label>
                          <select id="rsid-assembly" value={varAssembly} onChange={(e) => setVarAssembly(e.target.value)} className={inputClass("varAssembly")}>
                            <option value="">Not specified</option>
                            <option value="GRCh38">GRCh38</option>
                            <option value="GRCh37">GRCh37</option>
                          </select>
                        </div>
                      </div>
                    )}
                    {variantFormat === "hgvs" && (
                      <div className="grid gap-4 sm:grid-cols-2">
                        <div className="space-y-1.5">
                          <label htmlFor="hgvs-input" className="block text-sm font-medium text-ink">HGVS text *</label>
                          <input id="hgvs-input" value={hgvs} onChange={(e) => { setHgvs(e.target.value); clearError("hgvs"); }} placeholder="NC_000017.11:g.7674220C>T" spellCheck={false} className={`${inputClass("hgvs")} bm-tabular font-mono`} />
                          {errors.hgvs && <p className="text-xs font-medium text-danger">Error: {errors.hgvs}</p>}
                        </div>
                        <div className="space-y-1.5">
                          <label htmlFor="hgvs-assembly" className="block text-sm font-medium text-ink">Genome map version (optional)</label>
                          <select id="hgvs-assembly" value={varAssembly} onChange={(e) => setVarAssembly(e.target.value)} className={inputClass("varAssembly")}>
                            <option value="">Not specified</option>
                            <option value="GRCh38">GRCh38</option>
                            <option value="GRCh37">GRCh37</option>
                          </select>
                        </div>
                      </div>
                    )}
                    {variantFormat === "genomic" && (
                      <div className="grid gap-4 sm:grid-cols-2">
                        <div className="space-y-1.5">
                          <label htmlFor="var-org" className="block text-sm font-medium text-ink">Species *</label>
                          <input id="var-org" value={varOrganism} onChange={(e) => { setVarOrganism(e.target.value); clearError("varOrganism"); }} className={inputClass("varOrganism")} />
                          {errors.varOrganism && <p className="text-xs font-medium text-danger">Error: {errors.varOrganism}</p>}
                        </div>
                        <div className="space-y-1.5">
                          <label htmlFor="var-assembly" className="block text-sm font-medium text-ink">Genome map version *</label>
                          <select id="var-assembly" value={varAssembly} onChange={(e) => { setVarAssembly(e.target.value); clearError("varAssembly"); }} className={inputClass("varAssembly")}>
                            <option value="">Choose version…</option>
                            <option value="GRCh38">GRCh38</option>
                            <option value="GRCh37">GRCh37</option>
                          </select>
                          {errors.varAssembly && <p className="text-xs font-medium text-danger">Error: {errors.varAssembly}</p>}
                        </div>
                        <div className="space-y-1.5">
                          <label htmlFor="chr-input" className="block text-sm font-medium text-ink">Chromosome *</label>
                          <input id="chr-input" value={chromosome} onChange={(e) => { setChromosome(e.target.value); clearError("chromosome"); }} placeholder="17" className={`${inputClass("chromosome")} font-mono`} />
                          {errors.chromosome && <p className="text-xs font-medium text-danger">Error: {errors.chromosome}</p>}
                        </div>
                        <div className="space-y-1.5">
                          <label htmlFor="pos-input" className="block text-sm font-medium text-ink">Position (starts at 1) *</label>
                          <input id="pos-input" inputMode="numeric" value={position} onChange={(e) => { setPosition(e.target.value); clearError("position"); }} placeholder="7674220" className={`${inputClass("position")} bm-tabular font-mono`} />
                          {errors.position && <p className="text-xs font-medium text-danger">Error: {errors.position}</p>}
                        </div>
                        <div className="space-y-1.5">
                          <label htmlFor="ref-input" className="block text-sm font-medium text-ink">Original letter(s) *</label>
                          <input id="ref-input" value={refAllele} onChange={(e) => { setRefAllele(e.target.value); clearError("refAllele"); }} placeholder="C" className={`${inputClass("refAllele")} bm-dna-field`} />
                          {errors.refAllele && <p className="text-xs font-medium text-danger">Error: {errors.refAllele}</p>}
                        </div>
                        <div className="space-y-1.5">
                          <label htmlFor="alt-input" className="block text-sm font-medium text-ink">New letter(s) *</label>
                          <input id="alt-input" value={altAllele} onChange={(e) => { setAltAllele(e.target.value); clearError("altAllele"); }} placeholder="T" className={`${inputClass("altAllele")} bm-dna-field`} />
                          {errors.altAllele && <p className="text-xs font-medium text-danger">Error: {errors.altAllele}</p>}
                        </div>
                      </div>
                    )}
                  </fieldset>
                )}

                <div className="space-y-1.5">
                  <label htmlFor="question-input" className="block text-sm font-medium text-ink">
                    Research question <span aria-hidden="true" className="text-danger">*</span>
                  </label>
                  <textarea
                    id="question-input"
                    rows={2}
                    value={question}
                    onChange={(e) => {
                      setQuestion(e.target.value);
                      clearError("question");
                    }}
                    placeholder="What evidence exists in published studies for this sequence or change?"
                    className={inputClass("question")}
                  />
                  {errors.question && <p className="text-xs font-medium text-danger">Error: {errors.question}</p>}
                </div>

                <div className="flex justify-end border-t border-line-subtle pt-4">
                  <button
                    type="submit"
                    disabled={submitting}
                    className="bm-btn-primary min-h-11 rounded-lg px-6 py-2.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {submitting ? "Submitting…" : "Run Research Analysis"}
                  </button>
                </div>
              </form>
            </section>

            {jobStatus && (
              <section className="no-print bm-card rounded-2xl p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-brand-ink">
                      Pipeline Status
                    </p>
                    <h2 className="mt-0.5 text-base font-semibold tracking-tight text-ink">
                      Job Progress
                    </h2>
                    <p className="mt-0.5 text-xs text-ink-muted">
                      ID:{" "}
                      <span className="bm-tabular rounded bg-surface-muted px-1.5 py-0.5 font-mono text-ink-secondary">
                        {jobStatus.research_id}
                      </span>{" "}
                      · Status:{" "}
                      <strong className="font-mono text-[0.7rem] uppercase text-brand-ink">
                        {jobStatus.status}
                      </strong>
                    </p>
                  </div>
                  {(jobStatus.status === "queued" || jobStatus.status === "running") && (
                    <button
                      type="button"
                      onClick={handleCancel}
                      className="bm-btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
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

            {report && (
              <div className="space-y-3">
                <div className="no-print flex justify-end">
                  <button
                    type="button"
                    onClick={() => {
                      setReportReturnPage("research");
                      setPage("report");
                      window.scrollTo({ top: 0, behavior: "smooth" });
                    }}
                    className="bm-btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
                  >
                    Open full report view
                  </button>
                </div>
                <ReportView envelope={report} />
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}

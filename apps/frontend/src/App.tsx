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
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-600">
        Loading BioMind…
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
    `w-full rounded-lg border px-3 py-2.5 text-base text-slate-900 shadow-xs transition ${
      errors[field]
        ? "border-rose-500 bg-rose-50/40"
        : "border-slate-300 bg-white hover:border-slate-400"
    }`;

  return (
    <div className="min-h-screen bg-slate-50">
      <div aria-live="polite" className="visually-hidden">
        {announcement}
      </div>

      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-4">
          <div>
            <h1 className="text-xl font-bold tracking-tight text-slate-900">BioMind</h1>
            <p className="text-xs text-slate-600">
              Evidence-backed genomic research workspace (not a clinical diagnostic tool)
            </p>
          </div>
          {session && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setShowProfileEdit((v) => !v)}
                className="rounded-full bg-slate-100 px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-200"
              >
                {profile?.display_name || session.user.email}
              </button>
              <button
                type="button"
                onClick={() => supabase?.auth.signOut()}
                className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Sign out
              </button>
            </div>
          )}
        </div>

        <nav className="mx-auto flex max-w-5xl gap-1 overflow-x-auto px-4" aria-label="Workspace">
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
              className={`whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-medium transition ${
                page === id || (page === "report" && reportReturnPage === id)
                  ? "border-teal-700 text-teal-800"
                  : "border-transparent text-slate-600 hover:text-slate-900"
              }`}
            >
              {label}
            </button>
          ))}
        </nav>
      </header>

      <main className="mx-auto max-w-5xl space-y-6 px-4 py-6">
        {showProfileEdit && profile && (
          <form
            onSubmit={handleSaveProfile}
            className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
          >
            <div className="flex-1 min-w-48">
              <label htmlFor="prof-name" className="block text-xs font-medium text-slate-700">
                Display name
              </label>
              <input
                id="prof-name"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div className="flex-1 min-w-48">
              <label htmlFor="prof-inst" className="block text-xs font-medium text-slate-700">
                Lab / Institution (optional)
              </label>
              <input
                id="prof-inst"
                value={editInst}
                onChange={(e) => setEditInst(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <button
              type="submit"
              className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800"
            >
              Save Profile
            </button>
          </form>
        )}

        {page === "history" && (
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold text-slate-900">Saved Research History</h2>
              <button
                type="button"
                onClick={loadWorkspaceData}
                className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Refresh
              </button>
            </div>
            {history.length === 0 ? (
              <p className="mt-3 text-sm text-slate-500">
                No saved runs yet. Start your first run under "New Research".
              </p>
            ) : (
              <ul className="mt-4 space-y-3">
                {history.map((item) => (
                  <li
                    key={item.research_id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 p-4"
                  >
                    <div>
                      <div className="text-sm font-semibold text-slate-900">
                        {item.research_question}
                      </div>
                      <div className="mt-1 text-xs text-slate-500">
                        <span className="font-mono">{item.research_id}</span> ·{" "}
                        <span className="capitalize">{item.input_type}</span> ·{" "}
                        <strong className="uppercase">{item.status}</strong> ·{" "}
                        {item.project_name ? `Project: ${item.project_name}` : "Personal"}
                      </div>
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => handleReuseInputs(item)}
                        className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Reuse inputs
                      </button>
                      <button
                        type="button"
                        onClick={() => handleOpenSavedReport(item.research_id)}
                        className="rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-teal-800"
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
                className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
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
                  <span className="font-mono text-xs text-slate-500">{activeResearchId}</span>
                )}
                {(() => {
                  const match = history.find((item) => item.research_id === activeResearchId);
                  return match ? (
                    <button
                      type="button"
                      onClick={() => handleReuseInputs(match)}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      Reuse inputs
                    </button>
                  ) : null;
                })()}
              </div>
            </div>

            {reportError && (
              <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
                {reportError}
              </div>
            )}

            {reportLoading && !report && (
              <div role="status" className="rounded-2xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-600 shadow-xs">
                Loading report…
              </div>
            )}

            {report && <ReportView envelope={report} />}

            {jobStatus && (
              <section className="no-print rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">Run Details & Progress</h2>
                    <p className="mt-0.5 text-xs text-slate-600">
                      ID: <span className="font-mono">{jobStatus.research_id}</span> · Status:{" "}
                      <strong className="uppercase">{jobStatus.status}</strong>
                    </p>
                  </div>
                  {(jobStatus.status === "queued" || jobStatus.status === "running") && (
                    <button
                      type="button"
                      onClick={handleCancel}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      Cancel job
                    </button>
                  )}
                </div>
                {events.length > 0 && (
                  <ol className="mt-4 space-y-2 border-l-2 border-slate-200 pl-4 text-sm text-slate-700">
                    {events.map((ev, idx) => (
                      <li key={`${idx}-${ev.created_at}`}>
                        <span className="font-medium capitalize text-slate-900">{ev.event_type}</span>
                        {ev.stage ? ` (${ev.stage})` : ""}: {ev.message}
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
            <section className="no-print rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 id={formTitleId} className="text-lg font-semibold text-slate-900">
                  Start a Research Run
                </h2>
                {editableProjects.length > 0 && (
                  <div className="flex items-center gap-2 text-xs">
                    <label htmlFor="save-scope" className="font-medium text-slate-600">
                      Save in:
                    </label>
                    <select
                      id="save-scope"
                      value={selectedProjectId}
                      onChange={(e) => setSelectedProjectId(e.target.value)}
                      className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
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
                className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-3"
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
                      className={`rounded-xl border px-4 py-3 text-left transition ${
                        selected
                          ? "border-teal-600 bg-teal-50 text-teal-950 ring-1 ring-teal-600"
                          : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
                      }`}
                    >
                      <div className="text-sm font-semibold">{item.label}</div>
                      <div className="mt-0.5 text-xs text-slate-600">{item.help}</div>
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
                    className="rounded-lg border border-rose-300 bg-rose-50 p-3 text-sm text-rose-900"
                  >
                    <strong className="font-semibold">Please check your inputs:</strong>{" "}
                    {Object.values(errors)[0]}
                  </div>
                )}
                {submitError && (
                  <div role="alert" className="rounded-lg border border-rose-300 bg-rose-50 p-3 text-sm text-rose-900">
                    {submitError}
                  </div>
                )}

                {needsSequence && (
                  <fieldset className="space-y-4 rounded-xl border border-slate-200 p-4">
                    <legend className="px-2 text-sm font-semibold text-slate-900">DNA Sequence</legend>
                    <div className="space-y-1.5">
                      <label htmlFor="dna-input" className="block text-sm font-medium text-slate-800">
                        DNA letters or FASTA text <span aria-hidden="true">*</span>
                      </label>
                      <p id="dna-hint" className="text-xs text-slate-500">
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
                        className={`${inputClass("sequence")} font-mono text-sm`}
                        placeholder="ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAG..."
                      />
                      {errors.sequence && <p className="text-xs font-medium text-rose-700">Error: {errors.sequence}</p>}
                    </div>
                    <div className="grid gap-4 sm:grid-cols-3">
                      <div className="space-y-1">
                        <label htmlFor="seq-file" className="block text-xs font-medium text-slate-700">
                          Or load a FASTA / TXT file
                        </label>
                        <input
                          id="seq-file"
                          type="file"
                          accept=".fa,.fasta,.txt"
                          onChange={handleFastaFile}
                          className="block w-full text-xs text-slate-600 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-100 file:px-3 file:py-2 file:text-xs file:font-medium hover:file:bg-slate-200"
                        />
                      </div>
                      <div className="space-y-1">
                        <label htmlFor="seq-org" className="block text-xs font-medium text-slate-700">
                          Species (optional)
                        </label>
                        <input id="seq-org" value={seqOrganism} onChange={(e) => setSeqOrganism(e.target.value)} placeholder="Homo sapiens" className={inputClass("seqOrganism")} />
                      </div>
                      <div className="space-y-1">
                        <label htmlFor="seq-assembly" className="block text-xs font-medium text-slate-700">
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
                      <div className="grid gap-4 border-t border-slate-100 pt-3 sm:grid-cols-3">
                        <input placeholder="Snippet chromosome (e.g. 17)" value={seqChromosome} onChange={(e) => setSeqChromosome(e.target.value)} className={inputClass("seqChromosome")} />
                        <input placeholder="Starting position (e.g. 100)" inputMode="numeric" value={seqStartPos} onChange={(e) => setSeqStartPos(e.target.value)} className={inputClass("seqStartPos")} />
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
                  <fieldset className="space-y-4 rounded-xl border border-slate-200 p-4">
                    <legend className="px-2 text-sm font-semibold text-slate-900">Genetic Change (Variant)</legend>
                    <div className="flex flex-wrap gap-4">
                      {VARIANT_FORMATS.map((fmt) => (
                        <label key={fmt.id} className="inline-flex items-center gap-2 text-sm text-slate-800">
                          <input type="radio" name="variant_format" value={fmt.id} checked={variantFormat === fmt.id} onChange={() => { setVariantFormat(fmt.id); setErrors({}); }} className="accent-teal-700" />
                          <span>{fmt.label}</span>
                        </label>
                      ))}
                    </div>
                    {variantFormat === "rsid" && (
                      <div className="grid gap-4 sm:grid-cols-2">
                        <div>
                          <label htmlFor="rsid-input" className="block text-sm font-medium text-slate-800">rsID *</label>
                          <input id="rsid-input" value={rsid} onChange={(e) => { setRsid(e.target.value); clearError("rsid"); }} placeholder="rs121912651" spellCheck={false} className={`${inputClass("rsid")} font-mono`} />
                          {errors.rsid && <p className="text-xs text-rose-700">Error: {errors.rsid}</p>}
                        </div>
                        <div>
                          <label htmlFor="rsid-assembly" className="block text-sm font-medium text-slate-800">Genome map version (optional)</label>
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
                        <div>
                          <label htmlFor="hgvs-input" className="block text-sm font-medium text-slate-800">HGVS text *</label>
                          <input id="hgvs-input" value={hgvs} onChange={(e) => { setHgvs(e.target.value); clearError("hgvs"); }} placeholder="NC_000017.11:g.7674220C>T" spellCheck={false} className={`${inputClass("hgvs")} font-mono text-sm`} />
                          {errors.hgvs && <p className="text-xs text-rose-700">Error: {errors.hgvs}</p>}
                        </div>
                        <div>
                          <label htmlFor="hgvs-assembly" className="block text-sm font-medium text-slate-800">Genome map version (optional)</label>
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
                        <div>
                          <label htmlFor="var-org" className="block text-sm font-medium text-slate-800">Species *</label>
                          <input id="var-org" value={varOrganism} onChange={(e) => { setVarOrganism(e.target.value); clearError("varOrganism"); }} className={inputClass("varOrganism")} />
                          {errors.varOrganism && <p className="text-xs text-rose-700">Error: {errors.varOrganism}</p>}
                        </div>
                        <div>
                          <label htmlFor="var-assembly" className="block text-sm font-medium text-slate-800">Genome map version *</label>
                          <select id="var-assembly" value={varAssembly} onChange={(e) => { setVarAssembly(e.target.value); clearError("varAssembly"); }} className={inputClass("varAssembly")}>
                            <option value="">Choose version…</option>
                            <option value="GRCh38">GRCh38</option>
                            <option value="GRCh37">GRCh37</option>
                          </select>
                          {errors.varAssembly && <p className="text-xs text-rose-700">Error: {errors.varAssembly}</p>}
                        </div>
                        <div>
                          <label htmlFor="chr-input" className="block text-sm font-medium text-slate-800">Chromosome *</label>
                          <input id="chr-input" value={chromosome} onChange={(e) => { setChromosome(e.target.value); clearError("chromosome"); }} placeholder="17" className={inputClass("chromosome")} />
                          {errors.chromosome && <p className="text-xs text-rose-700">Error: {errors.chromosome}</p>}
                        </div>
                        <div>
                          <label htmlFor="pos-input" className="block text-sm font-medium text-slate-800">Position (starts at 1) *</label>
                          <input id="pos-input" inputMode="numeric" value={position} onChange={(e) => { setPosition(e.target.value); clearError("position"); }} placeholder="7674220" className={inputClass("position")} />
                          {errors.position && <p className="text-xs text-rose-700">Error: {errors.position}</p>}
                        </div>
                        <div>
                          <label htmlFor="ref-input" className="block text-sm font-medium text-slate-800">Original letter(s) *</label>
                          <input id="ref-input" value={refAllele} onChange={(e) => { setRefAllele(e.target.value); clearError("refAllele"); }} placeholder="C" className={`${inputClass("refAllele")} font-mono`} />
                          {errors.refAllele && <p className="text-xs text-rose-700">Error: {errors.refAllele}</p>}
                        </div>
                        <div>
                          <label htmlFor="alt-input" className="block text-sm font-medium text-slate-800">New letter(s) *</label>
                          <input id="alt-input" value={altAllele} onChange={(e) => { setAltAllele(e.target.value); clearError("altAllele"); }} placeholder="T" className={`${inputClass("altAllele")} font-mono`} />
                          {errors.altAllele && <p className="text-xs text-rose-700">Error: {errors.altAllele}</p>}
                        </div>
                      </div>
                    )}
                  </fieldset>
                )}

                <div className="space-y-1.5">
                  <label htmlFor="question-input" className="block text-sm font-medium text-slate-800">
                    Research question *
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
                  {errors.question && <p className="text-xs font-medium text-rose-700">Error: {errors.question}</p>}
                </div>

                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={submitting}
                    className="min-h-11 rounded-lg bg-teal-700 px-6 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-teal-800 disabled:opacity-60"
                  >
                    {submitting ? "Submitting…" : "Run Research Analysis"}
                  </button>
                </div>
              </form>
            </section>

            {jobStatus && (
              <section className="no-print rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">Job Progress</h2>
                    <p className="mt-0.5 text-xs text-slate-600">
                      ID: <span className="font-mono">{jobStatus.research_id}</span> · Status:{" "}
                      <strong className="uppercase">{jobStatus.status}</strong>
                    </p>
                  </div>
                  {(jobStatus.status === "queued" || jobStatus.status === "running") && (
                    <button
                      type="button"
                      onClick={handleCancel}
                      className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      Cancel job
                    </button>
                  )}
                </div>
                {events.length > 0 && (
                  <ol className="mt-4 space-y-2 border-l-2 border-slate-200 pl-4 text-sm text-slate-700">
                    {events.map((ev, idx) => (
                      <li key={`${idx}-${ev.created_at}`}>
                        <span className="font-medium capitalize text-slate-900">{ev.event_type}</span>
                        {ev.stage ? ` (${ev.stage})` : ""}: {ev.message}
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
                    className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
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

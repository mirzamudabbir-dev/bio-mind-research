import { useState } from "react";
import { DnaCardLoader } from "./DnaCardLoader";
import { ThemeSelect } from "./ThemeSelect";
import {
  createProject,
  fetchProjectDetail,
  inviteProjectMember,
  removeProjectMember,
  resendProjectInvite,
  type InviteMemberResponse,
  type ProjectDetail,
  type ProjectSummary,
  type SavedSessionItem,
} from "../api";

interface ProjectsPanelProps {
  projects: ProjectSummary[];
  onRefresh: () => Promise<void>;
  onOpenReport: (researchId: string) => void;
  onReuseSession: (session: SavedSessionItem) => void;
}

export function ProjectsPanel({
  projects,
  onRefresh,
  onOpenReport,
  onReuseSession,
}: ProjectsPanelProps) {
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selected, setSelected] = useState<ProjectDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"editor" | "viewer">("editor");
  const [inviteNotice, setInviteNotice] = useState<string | null>(null);
  const [inviteWarning, setInviteWarning] = useState<string | null>(null);
  const [fallbackInviteUrl, setFallbackInviteUrl] = useState<string | null>(null);
  const [copiedFallback, setCopiedFallback] = useState(false);
  const [inviting, setInviting] = useState(false);
  const [resendingId, setResendingId] = useState<number | null>(null);
  const [confirmRemoveId, setConfirmRemoveId] = useState<number | null>(null);
  const [removingId, setRemovingId] = useState<number | null>(null);

  const applyInviteResult = (res: InviteMemberResponse, isResend = false) => {
    setCopiedFallback(false);
    if (res.already_active) {
      setInviteNotice(`${res.email} is already active — updated role to ${res.role}.`);
      setInviteWarning(null);
      setFallbackInviteUrl(null);
      return;
    }
    if (res.email_sent) {
      setInviteNotice(
        isResend
          ? `Sent a fresh invite link to ${res.email}. Previous links are now invalid.`
          : `Sent a single-use invite link to ${res.email} as ${res.role}. They can join only by opening that email link.`,
      );
      setInviteWarning(null);
      setFallbackInviteUrl(null);
      return;
    }
    setInviteNotice(null);
    setInviteWarning(
      res.email_error
        ? `Invite created for ${res.email}, but email delivery failed: ${res.email_error}`
        : `Invite created for ${res.email}, but Gmail email is not configured yet.`,
    );
    setFallbackInviteUrl(res.invite_url ?? null);
  };

  const handleRemoveMember = async (memberId: number, email: string) => {
    if (!selected) return;
    setError(null);
    setInviteNotice(null);
    setRemovingId(memberId);
    try {
      await removeProjectMember(selected.id, memberId);
      setConfirmRemoveId(null);
      setInviteNotice(`Removed ${email} from ${selected.name}.`);
      setSelected(await fetchProjectDetail(selected.id));
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not remove teammate.");
    } finally {
      setRemovingId(null);
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!name.trim()) {
      setError("Please enter a project name.");
      return;
    }
    setBusy(true);
    try {
      const created = await createProject(name.trim(), desc.trim());
      setName("");
      setDesc("");
      await onRefresh();
      setSelected(await fetchProjectDetail(created.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create project.");
    } finally {
      setBusy(false);
    }
  };

  const openProject = async (id: number) => {
    setError(null);
    setInviteNotice(null);
    setInviteWarning(null);
    setFallbackInviteUrl(null);
    setCopiedFallback(false);
    setLoadingDetail(true);
    try {
      setSelected(await fetchProjectDetail(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load project.");
    } finally {
      setLoadingDetail(false);
    }
  };

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected || !inviteEmail.trim()) return;
    setError(null);
    setInviteNotice(null);
    setInviteWarning(null);
    setFallbackInviteUrl(null);
    setInviting(true);
    try {
      const m = await inviteProjectMember(selected.id, inviteEmail.trim(), inviteRole);
      setInviteEmail("");
      applyInviteResult(m, false);
      setSelected(await fetchProjectDetail(selected.id));
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not invite teammate.");
    } finally {
      setInviting(false);
    }
  };

  const handleResendInvite = async (memberId: number) => {
    if (!selected) return;
    setError(null);
    setInviteNotice(null);
    setInviteWarning(null);
    setFallbackInviteUrl(null);
    setResendingId(memberId);
    try {
      const m = await resendProjectInvite(selected.id, memberId);
      applyInviteResult(m, true);
      setSelected(await fetchProjectDetail(selected.id));
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not resend invitation.");
    } finally {
      setResendingId(null);
    }
  };

  const handleCopyFallback = async () => {
    if (!fallbackInviteUrl) return;
    try {
      await navigator.clipboard.writeText(fallbackInviteUrl);
      setCopiedFallback(true);
    } catch {
      setCopiedFallback(false);
    }
  };

  return (
    <div className="bm-animate-in space-y-6">
      <section className="bm-card-glow overflow-hidden rounded-2xl">
        <div className="p-6">
          <p className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-neural">
            Collaborative Labs
          </p>
          <h2 className="bm-display mt-0.5 text-xl font-bold tracking-tight text-ink">
            Create a Team Project
          </h2>
          <p className="mt-1 max-w-[66ch] text-sm text-ink-secondary">
            Share research runs, verification dossiers, and private literature corpora with lab collaborators.
          </p>

          {error && (
            <div
              role="alert"
              className="mt-4 flex items-start gap-2 rounded-xl border border-danger-border bg-danger-soft p-3 text-sm text-danger"
            >
              <span aria-hidden="true" className="font-bold">!</span>
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleCreate} className="mt-5 grid gap-3 sm:grid-cols-12">
            <div className="sm:col-span-5">
              <label htmlFor="proj-name" className="visually-hidden">
                Project name
              </label>
              <input
                id="proj-name"
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Project name (e.g. TP53 Lab Study)"
                className="bm-input"
              />
            </div>
            <div className="sm:col-span-5">
              <label htmlFor="proj-desc" className="visually-hidden">
                Short note (optional)
              </label>
              <input
                id="proj-desc"
                type="text"
                value={desc}
                onChange={(e) => setDesc(e.target.value)}
                placeholder="Short description (optional)"
                className="bm-input"
              />
            </div>
            <button
              type="submit"
              disabled={busy}
              className="bm-btn-primary cursor-pointer rounded-xl px-4 py-2.5 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60 sm:col-span-2"
            >
              {busy ? "Creating…" : "Create"}
            </button>
          </form>
        </div>
      </section>

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="space-y-3 lg:col-span-4">
          <div className="flex items-center justify-between px-1">
            <h3 className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-ink-muted">
              Workspaces ({projects.length})
            </h3>
          </div>
          {projects.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-line bg-surface-subtle/40 p-6 text-center text-sm text-ink-muted">
              No projects yet. Create one above to collaborate with teammates.
            </div>
          ) : (
            projects.map((p) => {
              const active = selected?.id === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => openProject(p.id)}
                  className={`w-full cursor-pointer rounded-2xl border p-4 text-left transition ${
                    active
                      ? "border-brand bg-brand-soft ring-1 ring-brand"
                      : "border-line bg-surface hover:border-line-input-hover hover:bg-surface-subtle"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="bm-display text-sm font-bold text-ink">{p.name}</span>
                    <span className="rounded-md border border-line bg-surface-muted px-2 py-0.5 font-mono text-[0.64rem] font-semibold uppercase text-ink-secondary">
                      {p.role}
                    </span>
                  </div>
                  {p.description && (
                    <p className="mt-1 line-clamp-2 text-xs text-ink-muted">{p.description}</p>
                  )}
                  <div className="bm-tabular mt-3 flex flex-wrap gap-3 font-mono text-[0.68rem] text-ink-muted">
                    <span>{p.member_count} members</span>
                    <span>{p.session_count} runs</span>
                    <span>{p.document_count} papers</span>
                  </div>
                </button>
              );
            })
          )}
        </div>

        <div className="lg:col-span-8">
          {loadingDetail ? (
            <div className="bm-card rounded-2xl p-6">
              <DnaCardLoader
                label="Loading project workspace…"
                sublabel="Fetching shared runs & literature"
              />
            </div>
          ) : !selected ? (
            <div className="bm-card rounded-2xl border-dashed p-10 text-center">
              <p className="bm-display text-base font-semibold text-ink">Select a project workspace</p>
              <p className="mt-1 text-xs text-ink-muted">
                Choose a project on the left to manage teammates, shared papers, and research runs.
              </p>
            </div>
          ) : (
            <div className="bm-card space-y-6 rounded-2xl p-6">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line-subtle pb-4">
                <div>
                  <div className="flex items-center gap-2">
                    <h3 className="bm-display text-2xl font-bold tracking-tight text-ink">
                      {selected.name}
                    </h3>
                    <span className="rounded-full border border-brand-soft-border bg-brand-soft px-2.5 py-0.5 font-mono text-[0.65rem] font-semibold uppercase text-brand-ink">
                      {selected.role}
                    </span>
                  </div>
                  {selected.description && (
                    <p className="mt-1.5 text-sm text-ink-secondary">{selected.description}</p>
                  )}
                </div>
                <div className="bm-tabular flex gap-2 font-mono text-xs text-ink-muted">
                  <span className="rounded-lg border border-line bg-surface-subtle px-2.5 py-1">
                    {selected.members.length} members
                  </span>
                  <span className="rounded-lg border border-line bg-surface-subtle px-2.5 py-1">
                    {selected.documents.length} papers
                  </span>
                  <span className="rounded-lg border border-line bg-surface-subtle px-2.5 py-1">
                    {selected.sessions.length} runs
                  </span>
                </div>
              </div>

              {/* Members */}
              <div>
                <h4 className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-ink-muted">
                  Teammates
                </h4>
                <ul className="mt-2.5 divide-y divide-line-subtle text-sm">
                  {selected.members.map((m) => (
                    <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                      <div>
                        <span className="font-medium text-ink">{m.display_name || m.email}</span>
                        <span className="ml-2 font-mono text-xs text-ink-muted">{m.email}</span>
                        {m.status === "invited" && m.expires_at && (
                          <span className="ml-2 font-mono text-[0.65rem] text-ink-muted">
                            (expires {new Date(m.expires_at).toLocaleDateString()})
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="rounded-full border border-line bg-surface-subtle px-2.5 py-0.5 font-mono text-[0.66rem] capitalize text-ink-secondary">
                          {m.role} · {m.status}
                        </span>
                        {(selected.role === "owner" || selected.role === "editor") &&
                          m.status === "invited" && (
                            <button
                              type="button"
                              disabled={resendingId === m.id}
                              onClick={() => handleResendInvite(m.id)}
                              className="cursor-pointer rounded-md border border-line px-2 py-0.5 text-[0.7rem] font-medium text-ink-muted transition hover:border-brand hover:bg-brand-soft hover:text-brand-ink disabled:opacity-60"
                            >
                              {resendingId === m.id ? "Sending…" : "Resend"}
                            </button>
                          )}
                        {selected.role === "owner" && m.role !== "owner" && (
                          confirmRemoveId === m.id ? (
                            <div className="flex items-center gap-1.5">
                              <button
                                type="button"
                                disabled={removingId === m.id}
                                onClick={() => handleRemoveMember(m.id, m.email)}
                                className="cursor-pointer rounded-md border border-danger-border bg-danger-soft px-2 py-0.5 text-[0.7rem] font-semibold text-danger disabled:opacity-60"
                              >
                                {removingId === m.id ? "Removing…" : "Confirm"}
                              </button>
                              <button
                                type="button"
                                onClick={() => setConfirmRemoveId(null)}
                                className="cursor-pointer rounded-md border border-line bg-surface px-2 py-0.5 text-[0.7rem] text-ink-muted hover:text-ink"
                              >
                                Cancel
                              </button>
                            </div>
                          ) : (
                            <button
                              type="button"
                              onClick={() => setConfirmRemoveId(m.id)}
                              className="cursor-pointer rounded-md border border-line px-2 py-0.5 text-[0.7rem] font-medium text-ink-muted transition hover:border-danger-border hover:bg-danger-soft hover:text-danger"
                            >
                              Remove
                            </button>
                          )
                        )}
                      </div>
                    </li>
                  ))}
                </ul>

                {(selected.role === "owner" || selected.role === "editor") && (
                  <form onSubmit={handleInvite} className="mt-4 flex flex-wrap gap-2">
                    <input
                      type="email"
                      value={inviteEmail}
                      onChange={(e) => setInviteEmail(e.target.value)}
                      placeholder="teammate@institution.edu"
                      required
                      className="bm-input w-full min-w-0 sm:min-w-52 sm:flex-1"
                    />
                    <ThemeSelect
                      ariaLabel="Member role"
                      value={inviteRole}
                      onChange={(v) => setInviteRole(v as "editor" | "viewer")}
                      className="min-w-48 sm:w-auto"
                      options={[
                        { value: "editor", label: "Editor (run & upload)" },
                        { value: "viewer", label: "Viewer (read only)" },
                      ]}
                    />
                    <button
                      type="submit"
                      disabled={inviting}
                      className="bm-btn-primary cursor-pointer rounded-xl px-4 py-2 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {inviting ? "Sending…" : "Send invite"}
                    </button>
                  </form>
                )}
                {inviteNotice && (
                  <p role="status" className="mt-2.5 text-xs font-medium text-verified">
                    ✓ {inviteNotice}
                  </p>
                )}
                {inviteWarning && (
                  <div
                    role="status"
                    className="mt-3 space-y-2 rounded-xl border border-line bg-surface-subtle p-3 text-xs text-ink-secondary"
                  >
                    <p>{inviteWarning}</p>
                    {fallbackInviteUrl && (
                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          type="text"
                          readOnly
                          value={fallbackInviteUrl}
                          aria-label="Fallback single-use invite link"
                          className="bm-input min-w-0 flex-1 font-mono text-[0.7rem]"
                        />
                        <button
                          type="button"
                          onClick={handleCopyFallback}
                          className="bm-btn-secondary cursor-pointer rounded-lg px-3 py-1.5 text-xs font-medium"
                        >
                          {copiedFallback ? "Copied" : "Copy link"}
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Shared Documents (previously hidden!) */}
              <div className="border-t border-line-subtle pt-5">
                <h4 className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-ink-muted">
                  Shared Papers ({selected.documents.length})
                </h4>
                {selected.documents.length === 0 ? (
                  <p className="mt-2 text-xs text-ink-muted">
                    No papers uploaded to this project yet. Upload one under Knowledge Base and select this project.
                  </p>
                ) : (
                  <ul className="mt-3 grid gap-2.5 sm:grid-cols-2">
                    {selected.documents.map((doc) => (
                      <li
                        key={doc.id}
                        className="rounded-xl border border-line bg-surface-subtle/50 p-3 text-xs"
                      >
                        <div className="truncate font-semibold text-ink">{doc.source_key}</div>
                        <div className="bm-tabular mt-1 flex items-center gap-2 font-mono text-[0.68rem] text-ink-muted">
                          <span className="uppercase">{doc.source_type}</span>
                          <span>·</span>
                          <span>{doc.chunk_count} chunks</span>
                          <span>·</span>
                          <span className="capitalize text-bio-ink">{doc.ingestion_status}</span>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              {/* Shared Runs */}
              <div className="border-t border-line-subtle pt-5">
                <h4 className="font-mono text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-ink-muted">
                  Shared Research Runs ({selected.sessions.length})
                </h4>
                {selected.sessions.length === 0 ? (
                  <p className="mt-2 text-xs text-ink-muted">
                    No runs in this project yet. Choose this project in Analysis Workbench to add one.
                  </p>
                ) : (
                  <ul className="mt-3 space-y-2.5">
                    {selected.sessions.map((s) => (
                      <li
                        key={s.research_id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface-subtle/50 p-3.5 text-sm"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="truncate font-semibold text-ink">{s.research_question}</div>
                          <div className="mt-0.5 text-xs text-ink-muted">
                            <span className="bm-tabular font-mono">{s.research_id}</span> ·{" "}
                            <span className="font-mono uppercase">{s.status}</span> · by{" "}
                            {s.owner_name || "teammate"}
                          </div>
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => onReuseSession(s)}
                            className="bm-btn-secondary cursor-pointer rounded-lg px-3 py-1.5 text-xs font-medium"
                          >
                            Reuse
                          </button>
                          <button
                            type="button"
                            onClick={() => onOpenReport(s.research_id)}
                            className="bm-btn-primary cursor-pointer rounded-lg px-3 py-1.5 text-xs font-semibold"
                          >
                            Open
                          </button>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

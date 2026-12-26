import { useState } from "react";
import {
  createProject,
  fetchProjectDetail,
  inviteProjectMember,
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
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"editor" | "viewer">("editor");
  const [inviteNotice, setInviteNotice] = useState<string | null>(null);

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
    try {
      setSelected(await fetchProjectDetail(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load project.");
    }
  };

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected || !inviteEmail.trim()) return;
    setError(null);
    setInviteNotice(null);
    try {
      const m = await inviteProjectMember(selected.id, inviteEmail.trim(), inviteRole);
      setInviteEmail("");
      setInviteNotice(
        m.status === "active"
          ? `${m.email} added to the project as ${m.role}.`
          : `Invite saved for ${m.email}. They will join automatically when they sign up.`,
      );
      setSelected(await fetchProjectDetail(selected.id));
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not invite teammate.");
    }
  };

  return (
    <div className="space-y-6">
      <section className="bm-card rounded-2xl p-6">
        <p className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-bio-ink">
          Collaboration
        </p>
        <h2 className="mt-1 text-lg font-semibold tracking-tight text-ink">
          Create a Team Project
        </h2>
        <p className="mt-1 text-sm text-ink-secondary">
          Projects let multiple teammates share research runs, reports, and uploaded papers privately.
        </p>

        {error && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-lg border border-danger-border bg-danger-soft p-3 text-sm text-danger"
          >
            <span aria-hidden="true" className="font-semibold">
              !
            </span>
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleCreate} className="mt-4 grid gap-3 sm:grid-cols-3">
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Project name (e.g. TP53 Lab Study)"
            className="rounded-lg border border-line-input bg-surface px-3.5 py-2 text-sm text-ink transition hover:border-line-input-hover"
          />
          <input
            type="text"
            value={desc}
            onChange={(e) => setDesc(e.target.value)}
            placeholder="Short note (optional)"
            className="rounded-lg border border-line-input bg-surface px-3.5 py-2 text-sm text-ink transition hover:border-line-input-hover"
          />
          <button
            type="submit"
            disabled={busy}
            className="bm-btn-primary rounded-lg px-4 py-2 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy ? "Creating…" : "Create Project"}
          </button>
        </form>
      </section>

      <div className="grid gap-5 md:grid-cols-3">
        <div className="space-y-2.5 md:col-span-1">
          <h3 className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
            Your Projects ({projects.length})
          </h3>
          {projects.length === 0 ? (
            <p className="rounded-xl border border-dashed border-line-input/60 bg-surface/60 p-4 text-sm text-ink-muted">
              No projects yet. Create one above to collaborate with teammates.
            </p>
          ) : (
            projects.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => openProject(p.id)}
                className={`w-full rounded-xl border p-4 text-left transition ${
                  selected?.id === p.id
                    ? "border-brand bg-brand-soft/75 ring-1 ring-brand"
                    : "border-line bg-surface hover:border-line-input hover:bg-surface-subtle"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-ink">{p.name}</span>
                  <span className="rounded-full border border-line bg-surface-muted px-2 py-0.5 font-mono text-[0.7rem] font-medium capitalize text-ink-secondary">
                    {p.role}
                  </span>
                </div>
                <p className="bm-tabular mt-1.5 font-mono text-xs text-ink-muted">
                  {p.member_count} member(s) · {p.session_count} run(s) · {p.document_count} paper(s)
                </p>
              </button>
            ))
          )}
        </div>

        <div className="md:col-span-2">
          {!selected ? (
            <div className="bm-card rounded-2xl p-6 text-sm text-ink-muted">
              Select a project on the left to manage teammates and view shared research.
            </div>
          ) : (
            <div className="bm-card space-y-5 rounded-2xl p-6">
              <div>
                <h3 className="bm-serif-display text-xl font-semibold text-ink">{selected.name}</h3>
                {selected.description && (
                  <p className="mt-1 text-sm text-ink-secondary">{selected.description}</p>
                )}
              </div>

              <div>
                <h4 className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                  Teammates
                </h4>
                <ul className="mt-2 divide-y divide-line-subtle text-sm">
                  {selected.members.map((m) => (
                    <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                      <div>
                        <span className="font-medium text-ink">
                          {m.display_name || m.email}
                        </span>
                        <span className="ml-2 text-xs text-ink-muted">{m.email}</span>
                      </div>
                      <span className="rounded-full border border-line bg-surface-subtle px-2.5 py-0.5 font-mono text-[0.7rem] capitalize text-ink-secondary">
                        {m.role} · {m.status}
                      </span>
                    </li>
                  ))}
                </ul>

                {(selected.role === "owner" || selected.role === "editor") && (
                  <form onSubmit={handleInvite} className="mt-4 flex flex-wrap gap-2">
                    <input
                      type="email"
                      value={inviteEmail}
                      onChange={(e) => setInviteEmail(e.target.value)}
                      placeholder="teammate@example.com"
                      required
                      className="min-w-48 flex-1 rounded-lg border border-line-input bg-surface px-3.5 py-2 text-sm text-ink transition hover:border-line-input-hover"
                    />
                    <select
                      value={inviteRole}
                      onChange={(e) => setInviteRole(e.target.value as "editor" | "viewer")}
                      className="rounded-lg border border-line-input bg-surface px-3 py-2 text-sm text-ink transition hover:border-line-input-hover"
                    >
                      <option value="editor">Editor (can run & upload)</option>
                      <option value="viewer">Viewer (read only)</option>
                    </select>
                    <button
                      type="submit"
                      className="bm-btn-primary rounded-lg px-4 py-2 text-sm font-semibold"
                    >
                      Invite
                    </button>
                  </form>
                )}
                {inviteNotice && (
                  <p role="status" className="mt-2.5 text-xs font-medium text-verified">
                    ✓ {inviteNotice}
                  </p>
                )}
              </div>

              <div className="border-t border-line-subtle pt-5">
                <h4 className="font-mono text-[0.7rem] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                  Shared Research Runs
                </h4>
                {selected.sessions.length === 0 ? (
                  <p className="mt-2 text-xs text-ink-muted">
                    No runs in this project yet. Pick this project in "New Research" to add one.
                  </p>
                ) : (
                  <ul className="mt-3 space-y-2.5">
                    {selected.sessions.map((s) => (
                      <li
                        key={s.research_id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface-subtle/40 p-3.5 text-sm"
                      >
                        <div>
                          <div className="font-medium text-ink">{s.research_question}</div>
                          <div className="mt-0.5 text-xs text-ink-muted">
                            <span className="bm-tabular font-mono">{s.research_id}</span> ·{" "}
                            <span className="font-medium uppercase">{s.status}</span> · by{" "}
                            {s.owner_name || "teammate"}
                          </div>
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => onReuseSession(s)}
                            className="bm-btn-secondary rounded-lg px-3 py-1.5 text-xs font-medium"
                          >
                            Reuse
                          </button>
                          <button
                            type="button"
                            onClick={() => onOpenReport(s.research_id)}
                            className="bm-btn-primary rounded-lg px-3 py-1.5 text-xs font-medium"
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

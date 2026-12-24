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
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="text-lg font-semibold text-slate-900">Create a Team Project</h2>
        <p className="mt-1 text-sm text-slate-600">
          Projects let multiple teammates share research runs, reports, and uploaded papers privately.
        </p>

        {error && (
          <div role="alert" className="mt-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
            {error}
          </div>
        )}

        <form onSubmit={handleCreate} className="mt-4 grid gap-3 sm:grid-cols-3">
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Project name (e.g. TP53 Lab Study)"
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <input
            type="text"
            value={desc}
            onChange={(e) => setDesc(e.target.value)}
            placeholder="Short note (optional)"
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-60"
          >
            {busy ? "Creating…" : "Create Project"}
          </button>
        </form>
      </section>

      <div className="grid gap-4 md:grid-cols-3">
        <div className="space-y-2 md:col-span-1">
          <h3 className="text-sm font-semibold text-slate-700">Your Projects</h3>
          {projects.length === 0 ? (
            <p className="rounded-xl border border-dashed border-slate-300 p-4 text-sm text-slate-500">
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
                    ? "border-teal-600 bg-teal-50 ring-1 ring-teal-600"
                    : "border-slate-200 bg-white hover:bg-slate-50"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">{p.name}</span>
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs capitalize text-slate-700">
                    {p.role}
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  {p.member_count} member(s) · {p.session_count} run(s) · {p.document_count} paper(s)
                </p>
              </button>
            ))
          )}
        </div>

        <div className="md:col-span-2">
          {!selected ? (
            <div className="rounded-2xl border border-slate-200 bg-white p-6 text-sm text-slate-500">
              Select a project on the left to manage teammates and view shared research.
            </div>
          ) : (
            <div className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
              <div>
                <h3 className="text-lg font-bold text-slate-900">{selected.name}</h3>
                {selected.description && (
                  <p className="mt-1 text-sm text-slate-600">{selected.description}</p>
                )}
              </div>

              <div>
                <h4 className="text-sm font-semibold text-slate-900">Teammates</h4>
                <ul className="mt-2 divide-y divide-slate-100 text-sm">
                  {selected.members.map((m) => (
                    <li key={m.id} className="flex items-center justify-between py-2">
                      <div>
                        <span className="font-medium text-slate-800">
                          {m.display_name || m.email}
                        </span>
                        <span className="ml-2 text-xs text-slate-500">{m.email}</span>
                      </div>
                      <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs capitalize text-slate-700">
                        {m.role} · {m.status}
                      </span>
                    </li>
                  ))}
                </ul>

                {(selected.role === "owner" || selected.role === "editor") && (
                  <form onSubmit={handleInvite} className="mt-3 flex flex-wrap gap-2">
                    <input
                      type="email"
                      value={inviteEmail}
                      onChange={(e) => setInviteEmail(e.target.value)}
                      placeholder="teammate@example.com"
                      required
                      className="min-w-48 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    />
                    <select
                      value={inviteRole}
                      onChange={(e) => setInviteRole(e.target.value as "editor" | "viewer")}
                      className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    >
                      <option value="editor">Editor (can run & upload)</option>
                      <option value="viewer">Viewer (read only)</option>
                    </select>
                    <button
                      type="submit"
                      className="rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800"
                    >
                      Invite
                    </button>
                  </form>
                )}
                {inviteNotice && (
                  <p role="status" className="mt-2 text-xs font-medium text-emerald-700">
                    {inviteNotice}
                  </p>
                )}
              </div>

              <div className="border-t border-slate-100 pt-4">
                <h4 className="text-sm font-semibold text-slate-900">Shared Research Runs</h4>
                {selected.sessions.length === 0 ? (
                  <p className="mt-2 text-xs text-slate-500">
                    No runs in this project yet. Pick this project in "New Research" to add one.
                  </p>
                ) : (
                  <ul className="mt-2 space-y-2">
                    {selected.sessions.map((s) => (
                      <li
                        key={s.research_id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-3 text-sm"
                      >
                        <div>
                          <div className="font-medium text-slate-900">{s.research_question}</div>
                          <div className="text-xs text-slate-500">
                            {s.research_id} · {s.status} · by {s.owner_name || "teammate"}
                          </div>
                        </div>
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => onReuseSession(s)}
                            className="rounded-md border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                          >
                            Reuse
                          </button>
                          <button
                            type="button"
                            onClick={() => onOpenReport(s.research_id)}
                            className="rounded-md bg-teal-700 px-2.5 py-1 text-xs font-medium text-white hover:bg-teal-800"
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

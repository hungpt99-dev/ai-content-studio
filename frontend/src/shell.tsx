import { useEffect, useState, ReactNode } from "react";
import { NavLink, Link, useNavigate } from "react-router-dom";
import { api, errorMessage } from "./api";
import { useAuth } from "./auth";
import { Button, Badge, StatCard, Spinner, EmptyState, ErrorState, PageHeader, Card, CardHeader, CardTitle, CardBody, StatusBadge, Field, TextInput, Textarea } from "./ui";

type Project = { id: string; name: string; slug: string; status: string; role?: string };

const NAV = [
  { to: "/", label: "Overview", icon: "▦" },
  { to: "/projects", label: "Projects", icon: "▤" },
  { to: "/content", label: "All Content", icon: "▩" },
  { to: "/production", label: "Production Queue", icon: "⏳" },
  { to: "/approvals", label: "Approval Center", icon: "✓" },
  { to: "/media", label: "Media Library", icon: "▧" },
  { to: "/workflows", label: "Workflow Studio", icon: "⚙" },
  { to: "/prompts", label: "AI Prompt Studio", icon: "✦" },
  { to: "/templates", label: "Templates", icon: "▥" },
  { to: "/social", label: "Social Accounts", icon: "◍" },
  { to: "/analytics", label: "Analytics", icon: "▬" },
  { to: "/settings", label: "System Settings", icon: "⚑" },
];

export function Layout({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [projects, setProjects] = useState<Project[]>([]);
  const [active, setActive] = useState("");

  useEffect(() => {
    api.get("/api/projects").then((d) => {
      setProjects(d.items || []);
      const m = window.location.pathname.match(/^\/p\/([^/]+)/);
      if (m) setActive(m[1]);
      else setActive("");
    }).catch(() => {});
  }, [window.location.pathname]);

  const switchProject = (id: string) => navigate(`/p/${id}`);

  return (
    <div className="min-h-screen bg-ink-50 text-ink-900">
      <aside className="fixed inset-y-0 left-0 w-60 overflow-y-auto border-r border-ink-800 bg-ink-950 text-slate-300">
        <div className="flex items-center gap-2 px-4 py-4">
          <div className="grid h-8 w-8 place-items-center rounded-lg bg-accent text-sm font-bold text-white">AI</div>
          <div>
            <div className="text-sm font-semibold text-white">Content Studio</div>
            <div className="text-[11px] text-slate-400">Multi-project AI production</div>
          </div>
        </div>
        <div className="px-3 pb-2">
          <div className="mb-1 text-[10px] uppercase tracking-wider text-slate-500">Project</div>
          <select value={active} onChange={(e) => switchProject(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-ink-900 px-2 py-1.5 text-xs text-slate-200">
            <option value="">All projects (global view)</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </div>
        <nav className="px-2 py-2">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"}
              className={({ isActive }) =>
                `mb-0.5 flex items-center gap-2 rounded-lg px-2.5 py-2 text-xs ${isActive ? "bg-slate-800 text-white" : "text-slate-400 hover:bg-slate-900 hover:text-slate-100"}`}>
              <span className="w-4 text-center">{n.icon}</span>{n.label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto border-t border-slate-800 p-3 text-[11px] text-slate-500">
          {user && <div className="truncate text-slate-300">{user.display_name}</div>}
          <div className="text-[10px] uppercase tracking-wider text-slate-600">{user?.global_role}</div>
          <button onClick={() => logout().then(() => navigate("/login"))} className="mt-2 text-xs text-slate-400 hover:text-white">Sign out</button>
        </div>
      </aside>
      <main className="pl-60">
        <div className="mx-auto max-w-7xl px-5 py-6">{children}</div>
      </main>
    </div>
  );
}

export function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("admin@home.arpa");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setError(null);
    try { await login(email, password); navigate("/"); }
    catch (e2) { setError(errorMessage(e2)); } finally { setBusy(false); }
  };

  return (
    <div className="grid min-h-screen place-items-center bg-ink-950 p-6">
      <div className="w-full max-w-sm rounded-xl2 border border-slate-800 bg-ink-900 p-6 text-slate-200">
        <div className="mb-4 flex items-center gap-2">
          <div className="grid h-9 w-9 place-items-center rounded-lg bg-accent font-bold text-white">AI</div>
          <div>
            <div className="text-base font-semibold text-white">AI Content Studio</div>
            <div className="text-xs text-slate-400">Sign in to your workspace</div>
          </div>
        </div>
        <form onSubmit={submit} className="space-y-3">
          <div>
            <label className="mb-1 block text-xs text-slate-400">Email</label>
            <input value={email} onChange={(e) => setEmail(e.target.value)} type="email" required className="w-full rounded-lg border border-slate-700 bg-ink-800 px-3 py-2 text-sm text-white" />
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Password</label>
            <input value={password} onChange={(e) => setPassword(e.target.value)} type="password" required className="w-full rounded-lg border border-slate-700 bg-ink-800 px-3 py-2 text-sm text-white" />
          </div>
          {error && <div className="rounded-lg bg-red-500/10 px-3 py-2 text-xs text-red-300">{error}</div>}
          <Button type="submit" size="lg" className="w-full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
        </form>
        <p className="mt-4 text-[11px] leading-relaxed text-slate-500">
          Project-level permissions are enforced server-side. Requests outside your projects return 403.
        </p>
      </div>
    </div>
  );
}

export function Overview() {
  const [projects, setProjects] = useState<any[]>([]);
  const [snapshots, setSnapshots] = useState<any[]>([]);
  const [audit, setAudit] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);

  const load = () => {
    setErr(null);
    Promise.all([
      api.get("/api/projects"),
      api.get("/api/analytics"),
      api.get("/api/system/audit").catch(() => ({ items: [] })),
    ]).then(([p, a, au]) => {
      setProjects(p.items || []);
      setSnapshots(a.items || []);
      setAudit(au.items || []);
    }).catch((e) => setErr(errorMessage(e)));
  };
  useEffect(() => { load(); }, []);

  if (err) return <ErrorState message={err} onRetry={load} />;

  const views = snapshots.reduce((a, r) => a + (r.views || 0), 0);
  const likes = snapshots.reduce((a, r) => a + (r.likes || 0), 0);
  const comments = snapshots.reduce((a, r) => a + (r.comments || 0), 0);
  const totalContent = projects.reduce((a, p) => a + (p.counts?.total_content || 0), 0);
  const published = projects.reduce((a, p) => a + (p.counts?.published || 0), 0);
  const review = projects.reduce((a, p) => a + (p.counts?.pending_approval || 0), 0);
  const failed = projects.reduce((a, p) => a + (p.counts?.failed_jobs || 0), 0);
  const byProject = projects.map((p) => {
    const rows = snapshots.filter((s) => s.project_id === p.id);
    return { id: p.id, name: p.name, views: rows.reduce((a, r) => a + (r.views || 0), 0), snapshots: rows.length };
  });

  return (
    <>
      <PageHeader title="Overview" subtitle="Production activity and performance across every project you can access." />
      <div className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Projects" value={projects.length} hint="Active and archived projects" />
        <StatCard label="Content items" value={totalContent} />
        <StatCard label="Published" value={published} hint={`${review} awaiting review`} tone="good" />
        <StatCard label="Failed jobs" value={failed || "—"} tone={failed ? "bad" : "default"} />
      </div>
      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        <StatCard label="Imported views" value={views || "—"} hint="Sum of imported snapshots" />
        <StatCard label="Imported likes" value={likes || "—"} />
        <StatCard label="Imported comments" value={comments || "—"} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Projects</CardTitle></CardHeader>
          <CardBody>
            {projects.length === 0 && <EmptyState title="No projects yet" hint="Create a project to start production." />}
            <ul className="divide-y divide-ink-700/60">
              {projects.map((p: any) => (
                <li key={p.id} className="flex items-center justify-between py-2">
                  <div>
                    <Link to={`/p/${p.id}`} className="text-sm font-medium text-ink-900 hover:text-accent">{p.name}</Link>
                    <div className="text-xs text-ink-700/70">{p.slug} · {p.status}</div>
                  </div>
                  <div className="flex gap-2">
                    <Badge tone="blue">{p.counts?.total_content ?? 0} content</Badge>
                    <Badge tone="amber">{p.counts?.pending_approval ?? 0} review</Badge>
                  </div>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Recent activity</CardTitle></CardHeader>
          <CardBody>
            {audit.length === 0 && <EmptyState title="No recent activity" />}
            <ul className="space-y-2">
              {audit.slice(0, 15).map((a: any, i: number) => (
                <li key={a.id || i} className="flex items-start gap-2 text-xs">
                  <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-accent" />
                  <span>{a.action || a.type}</span>
                  <span className="ml-auto text-ink-700/60">{a.created_at ? new Date(a.created_at).toLocaleString() : ""}</span>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      </div>
      <Card className="mt-4">
        <CardHeader><CardTitle>Imported performance by project</CardTitle></CardHeader>
        <CardBody>
          {byProject.every((p) => p.views === 0 && p.snapshots === 0) && <EmptyState title="No imported analytics yet" hint="Platform metrics are ingested from connected accounts; missing data is shown as unavailable." />}
          <table className="w-full text-sm">
            <thead><tr className="text-left text-[11px] uppercase tracking-wide text-ink-700/70"><th className="py-1.5">Project</th><th className="py-1.5">Snapshot rows</th><th className="py-1.5">Imported views</th></tr></thead>
            <tbody>
              {byProject.map((p) => (
                <tr key={p.id} className="border-t border-ink-700/60">
                  <td className="py-1.5">{p.name}</td><td className="py-1.5">{p.snapshots || "—"}</td><td className="py-1.5">{p.views || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardBody>
      </Card>
    </>
  );
}

export function Projects() {
  const [items, setItems] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [show, setShow] = useState(false);
  const [form, setForm] = useState({ name: "", slug: "", description: "", category: "", language: "en", topics: "", content_pillars: "", tone_of_voice: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const navigate = useNavigate();

  const load = () => api.get("/api/projects").then((d) => setItems(d.items || [])).catch((e) => setErr(errorMessage(e)));
  useEffect(() => { load(); }, []);

  const create = async () => {
    try {
      const d = await api.post("/api/projects", {
        name: form.name, slug: form.slug || undefined, description: form.description,
        category: form.category, language: form.language,
        topics: form.topics.split(",").map((s) => s.trim()).filter(Boolean),
        content_pillars: form.content_pillars.split(",").map((s) => s.trim()).filter(Boolean),
        tone_of_voice: form.tone_of_voice,
      });
      setMsg(`Created ${d.name}`); setShow(false); load();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const duplicate = async (p: any) => {
    try { const d = await api.post(`/api/projects/${p.id}/duplicate`, {}); setMsg(`Duplicated as ${d.name}`); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const archive = async (p: any) => {
    if (!confirm(`Archive "${p.name}"?`)) return;
    try { await api.post(`/api/projects/${p.id}/archive`, {}); setMsg("Archived"); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const remove = async (p: any) => {
    const ok = confirm(`Permanently delete "${p.name}"? This cannot be undone. Type the name to confirm.`);
    if (!ok) return;
    const name = prompt(`Type the project name to confirm permanent deletion:`);
    if (name !== p.name) { setMsg("Deletion cancelled (name mismatch)."); return; }
    try { await api.post(`/api/projects/${p.id}/delete`, { confirmation: name }); setMsg("Deleted"); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  return (
    <>
      <PageHeader title="Projects" subtitle="Independent channels with their own prompts, workflows, accounts and history."
        actions={<Button onClick={() => setShow(true)}>New project</Button>} />
      {msg && <div className="mb-3 rounded-lg bg-accent/10 px-3 py-2 text-sm text-accent-dark">{msg}</div>}
      {err && <ErrorState message={err} onRetry={load} />}
      <div className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Projects" value={items.length} />
        <StatCard label="Content" value={items.reduce((a, p) => a + (p.counts?.total_content || 0), 0)} />
        <StatCard label="Awaiting review" value={items.reduce((a, p) => a + (p.counts?.pending_approval || 0), 0)} tone="warn" />
        <StatCard label="Published" value={items.reduce((a, p) => a + (p.counts?.published || 0), 0)} tone="good" />
      </div>
      <Card>
        <CardHeader><CardTitle>All projects</CardTitle></CardHeader>
        <CardBody>
          {items.length === 0 && <EmptyState title="No projects" hint="Create your first project to begin." />}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-[11px] uppercase tracking-wide text-ink-700/70">
                <th className="py-2 pr-3">Project</th><th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3">Content</th><th className="py-2 pr-3">Review</th><th className="py-2 pr-3">Published</th><th className="py-2">Actions</th>
              </tr></thead>
              <tbody>
                {items.map((p) => (
                  <tr key={p.id} className="border-t border-ink-700/60">
                    <td className="py-2 pr-3">
                      <Link to={`/p/${p.id}`} className="font-medium text-ink-900 hover:text-accent">{p.name}</Link>
                      <div className="text-xs text-ink-700/70">{p.slug}</div>
                    </td>
                    <td className="py-2 pr-3"><StatusBadge value={p.status} /></td>
                    <td className="py-2 pr-3">{p.counts?.total_content ?? 0}</td>
                    <td className="py-2 pr-3">{p.counts?.pending_approval ?? 0}</td>
                    <td className="py-2 pr-3">{p.counts?.published ?? 0}</td>
                    <td className="py-2">
                      <div className="flex gap-1">
                        <Button size="sm" variant="secondary" onClick={() => duplicate(p)}>Duplicate</Button>
                        <Button size="sm" variant="ghost" onClick={() => archive(p)}>Archive</Button>
                        <Button size="sm" variant="danger" onClick={() => remove(p)}>Delete</Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardBody>
      </Card>

      {show && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-950/50 p-4" onClick={() => setShow(false)}>
          <div className="w-full max-w-lg rounded-xl2 bg-white p-5" onClick={(e) => e.stopPropagation()}>
            <div className="text-base font-semibold">Create project</div>
            <div className="mt-3 grid gap-2 sm:grid-cols-2">
              <Field label="Name"><TextInput value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
              <Field label="Slug (auto if empty)"><TextInput value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} /></Field>
              <Field label="Category"><TextInput value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} /></Field>
              <Field label="Language"><TextInput value={form.language} onChange={(e) => setForm({ ...form, language: e.target.value })} /></Field>
              <Field label="Description" className="sm:col-span-2"><Textarea rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
              <Field label="Topics (comma separated)" className="sm:col-span-2"><TextInput value={form.topics} onChange={(e) => setForm({ ...form, topics: e.target.value })} /></Field>
              <Field label="Content pillars (comma separated)" className="sm:col-span-2"><TextInput value={form.content_pillars} onChange={(e) => setForm({ ...form, content_pillars: e.target.value })} /></Field>
              <Field label="Tone of voice" className="sm:col-span-2"><TextInput value={form.tone_of_voice} onChange={(e) => setForm({ ...form, tone_of_voice: e.target.value })} /></Field>
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setShow(false)}>Cancel</Button>
              <Button onClick={create}>Create project</Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

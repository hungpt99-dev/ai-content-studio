import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useNavigate } from "react-router-dom";
import { api, errorMessage } from "./api";
import { Badge, Button, Card, CardBody, CardHeader, CardTitle, StatCard, StatusBadge, Spinner, EmptyState, ErrorState, PageHeader, Field, TextInput, Textarea, Select } from "./ui";

type Project = { id: string; name: string; slug: string; status: string; counts?: any };

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "content", label: "Content" },
  { id: "production", label: "Production" },
  { id: "review", label: "Review & Approval" },
  { id: "workflow", label: "Workflow" },
  { id: "ai", label: "AI Configuration" },
  { id: "prompts", label: "Prompt Library" },
  { id: "media", label: "Media Assets" },
  { id: "templates", label: "Templates" },
  { id: "publishing", label: "Publishing" },
  { id: "analytics", label: "Analytics" },
  { id: "settings", label: "Project Settings" },
];

export function ProjectWorkspace() {
  const { projectId = "" } = useParams();
  const navigate = useNavigate();
  const [tab, setTab] = useState("overview");
  const [projects, setProjects] = useState<Project[]>([]);
  const [project, setProject] = useState<Project | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.get("/api/projects").then((d) => {
      setProjects(d.items || []);
      setProject((d.items || []).find((p: any) => p.id === projectId) || null);
    }).catch((e) => setErr(errorMessage(e)));
  }, [projectId]);

  const render = () => {
    if (err) return <ErrorState message={err} onRetry={() => location.reload()} />;
    if (!project) return <Spinner label="Loading project…" />;
    switch (tab) {
      case "overview": return <ProjectOverview projectId={project.id} />;
      case "content": return <ProjectContent projectId={project.id} />;
      case "production": return <ProjectProduction projectId={project.id} />;
      case "review": return <ProjectReview projectId={project.id} />;
      case "workflow": return <ProjectWorkflow projectId={project.id} />;
      case "ai": return <ProjectAi projectId={project.id} />;
      case "prompts": return <ProjectPrompts projectId={project.id} />;
      case "media": return <ProjectMedia projectId={project.id} />;
      case "templates": return <ProjectTemplates projectId={project.id} />;
      case "publishing": return <ProjectPublishing projectId={project.id} />;
      case "analytics": return <ProjectAnalytics projectId={project.id} />;
      case "settings": return <ProjectSettings project={project} />;
      default: return <ProjectOverview projectId={project.id} />;
    }
  };

  return (
    <>
      <div className="mb-2 text-xs"><Link to="/projects" className="text-ink-700/70 hover:text-accent">← Projects</Link></div>
      <PageHeader title={project.name} subtitle={`${project.slug} · ${project.status}`}
        actions={<StatusBadge value={project.status} />} />
      <div className="mb-3 flex gap-1 overflow-x-auto border-b border-ink-700/60">
        {TABS.map((t) => (
          <button key={t.id} onClick={() => setTab(t.id)}
            className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium ${tab === t.id ? "border-accent text-accent" : "border-transparent text-ink-700/70 hover:text-ink-900"}`}>
            {t.label}
          </button>
        ))}
      </div>
      {render()}
    </>
  );
}

function ProjectOverview({ projectId }: { projectId: string }) {
  const [data, setData] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const navigate = useNavigate();

  useEffect(() => { api.get(`/api/projects/${projectId}/overview`).then(setData).catch((e) => setErr(errorMessage(e))); }, [projectId]);

  if (err) return <ErrorState message={err} />;
  if (!data) return <Spinner label="Loading project…" />;

  const m = data.metrics || {};
  const recent = data.recent_activity || [];
  const execs = data.recent_executions || [];

  return (
    <>
      <div className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Total videos" value={m.total_videos ?? "—"} />
        <StatCard label="Ideas / scripts / storyboards awaiting review" value={`${m.ideas_waiting_for_review ?? "—"} / ${m.scripts_awaiting_approval ?? "—"} / ${m.storyboards_awaiting_approval ?? "—"}`} />
        <StatCard label="Rendering" value={m.videos_rendering ?? "—"} />
        <StatCard label="Awaiting final approval" value={m.videos_awaiting_final_approval ?? "—"} tone="warn" />
        <StatCard label="Published" value={m.published_videos ?? "—"} tone="good" />
        <StatCard label="Failed jobs" value={m.failed_jobs ?? "—"} tone={m.failed_jobs ? "bad" : "default"} />
        <StatCard label="Views / likes / comments" value={`${m.total_views ?? "—"} / ${m.total_likes ?? "—"} / ${m.total_comments ?? "—"}`} />
        <StatCard label="Publishing success" value={m.publishing_success_rate ?? "—"} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Recent production activity</CardTitle></CardHeader>
          <CardBody>
            {recent.length === 0 && <EmptyState title="No recent activity" />}
            <ul className="space-y-2">
              {recent.slice(0, 10).map((a: any, i: number) => (
                <li key={i} className="flex items-start gap-2 text-xs">
                  <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-accent" />
                  <span>{a.action || a.type}</span>
                  <span className="ml-auto text-ink-700/60">{a.created_at ? new Date(a.created_at).toLocaleString() : ""}</span>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Production pipeline</CardTitle></CardHeader>
          <CardBody>
            {execs.length === 0 && <EmptyState title="No executions" />}
            <ul className="divide-y divide-ink-700/60">
              {execs.map((e: any) => (
                <li key={e.id} className="flex items-center justify-between py-2 text-xs">
                  <span>{e.id.slice(0, 8)} · <StatusBadge value={e.status} /> · {e.current_stage || "—"}</span>
                  <span className="text-ink-700/70">{e.error || (e.started_at ? new Date(e.started_at).toLocaleString() : "")}</span>
                </li>
              ))}
            </ul>
            <div className="mt-2 flex gap-2">
              <Button size="sm" variant="secondary" onClick={() => navigate(`/p/${projectId}/production`)}>Open production queue</Button>
            </div>
          </CardBody>
        </Card>
      </div>
      <Card className="mt-3">
        <CardHeader><CardTitle>Content performance</CardTitle></CardHeader>
        <CardBody>
          <div className="text-xs text-ink-700/80">Use Analytics for imported metrics. Missing metrics are shown as unavailable, not zero.</div>
        </CardBody>
      </Card>
    </>
  );
}

function ProjectContent({ projectId }: { projectId: string }) {
  const [items, setItems] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const navigate = useNavigate();

  useEffect(() => { api.get(`/api/content?project_id=${projectId}`).then((d) => setItems(d.items || [])).catch((e) => setErr(errorMessage(e))); }, [projectId]);

  return (
    <Card>
      <CardHeader><CardTitle>Content ({items.length})</CardTitle></CardHeader>
      <CardBody>
        {err && <ErrorState message={err} />}
        {items.length === 0 && <EmptyState title="No content" hint="Create content or submit an idea for production." />}
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-[11px] uppercase tracking-wide text-ink-700/70">
              <th className="py-2 pr-3">Title</th><th className="py-2 pr-3">Status</th><th className="py-2 pr-3">Version</th><th className="py-2 pr-3">Format</th><th className="py-2">Open</th>
            </tr></thead>
            <tbody>
              {items.map((c) => (
                <tr key={c.id} className="border-t border-ink-700/60">
                  <td className="py-2 pr-3"><button className="font-medium text-ink-900 hover:text-accent" onClick={() => navigate(`/content/${c.id}`)}>{c.title}</button></td>
                  <td className="py-2 pr-3"><StatusBadge value={c.status} /></td>
                  <td className="py-2 pr-3">v{c.current_version}</td>
                  <td className="py-2 pr-3 text-xs">{c.format || "—"}</td>
                  <td className="py-2"><Button size="sm" variant="ghost" onClick={() => navigate(`/content/${c.id}`)}>Open</Button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardBody>
    </Card>
  );
}

function ProjectProduction({ projectId }: { projectId: string }) {
  const [execs, setExecs] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.get(`/api/projects/${projectId}/workflow`).then((d) => setExecs(d.recent_executions || [])).catch((e) => setErr(errorMessage(e)));
  }, [projectId]);
  return (
    <Card>
      <CardHeader><CardTitle>Workflow executions</CardTitle></CardHeader>
      <CardBody>
        {err && <ErrorState message={err} />}
        {execs.length === 0 && <EmptyState title="No executions" />}
        <ul className="divide-y divide-ink-700/60">
          {execs.map((e) => (
            <li key={e.id} className="flex flex-wrap items-center justify-between py-2 text-xs">
              <span>{e.id.slice(0, 8)} · <StatusBadge value={e.status} /> · stage {e.current_stage || "—"}</span>
              <span className="text-ink-700/70">{e.error || (e.started_at ? new Date(e.started_at).toLocaleString() : "")}</span>
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}

function ProjectReview({ projectId }: { projectId: string }) {
  const [items, setItems] = useState<any[]>([]);
  const navigate = useNavigate();
  useEffect(() => { api.get(`/api/review/queue?project_id=${projectId}`).then((d) => setItems(d.items || [])).catch(() => {}); }, [projectId]);
  return (
    <Card>
      <CardHeader><CardTitle>Review queue ({items.length})</CardTitle></CardHeader>
      <CardBody>
        {items.length === 0 && <EmptyState title="No items waiting for review" />}
        <div className="grid gap-2 sm:grid-cols-2">
          {items.map((v: any) => (
            <div key={v.id} className="rounded-lg border border-ink-700/60 p-2">
              <div className="text-sm font-medium">{v.content_title || v.title} <StatusBadge value={v.status} /></div>
              <div className="text-xs text-ink-700/70">v{v.version} · {v.qc_status ? `QC ${v.qc_status}` : "QC —"}</div>
              <Button size="sm" variant="secondary" onClick={() => navigate(`/approvals/${v.id}`)} className="mt-2">Review</Button>
            </div>
          ))}
        </div>
      </CardBody>
    </Card>
  );
}

function ProjectWorkflow({ projectId }: { projectId: string }) {
  const [wf, setWf] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.get(`/api/projects/${projectId}/workflow`).then((d) => setWf(d.workflow)).catch((e) => setErr(errorMessage(e))); }, [projectId]);
  if (err) return <ErrorState message={err} />;
  if (!wf) return <Spinner label="Loading workflow…" />;
  return (
    <Card>
      <CardHeader><CardTitle>{wf.name} v{wf.current_version} <StatusBadge value={wf.status} /></CardTitle></CardHeader>
      <CardBody>
        <div className="mb-2 text-xs text-ink-700/70">Trigger: {wf.trigger_type || "manual"} {wf.schedule_cron ? `· ${wf.schedule_cron}` : ""} · Stages: {wf.stages?.length || 0}</div>
        <ol className="grid gap-1 sm:grid-cols-2 lg:grid-cols-3">
          {(wf.stages || []).map((s: any, i: number) => (
            <li key={s.id || i} className={`rounded-lg border px-2 py-1 text-xs ${s.enabled ? "border-ink-700/60" : "border-dashed text-ink-700/60"}`}>
              <div className="font-medium">{i + 1}. {s.name}</div>
              <div>{s.type}{s.approval_required ? " · approval required" : ""}{s.enabled ? "" : " · disabled"}</div>
            </li>
          ))}
        </ol>
      </CardBody>
    </Card>
  );
}

function ProjectAi({ projectId }: { projectId: string }) {
  const [config, setConfig] = useState<any>(null);
  const [prompts, setPrompts] = useState<any[]>([]);
  const [providers, setProviders] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.get(`/api/projects/${projectId}/ai-config`).then(setConfig).catch((e) => setErr(errorMessage(e)));
    api.get("/api/prompts").then((d) => setPrompts((d.items || d || []).filter((p: any) => !p.project_id || p.project_id === projectId))).catch(() => {});
    api.get("/api/system/providers").then((d) => setProviders(d.items || d || [])).catch(() => {});
  }, [projectId]);
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <Card>
        <CardHeader><CardTitle>AI configuration</CardTitle></CardHeader>
        <CardBody>
          {err && <ErrorState message={err} />}
          {!config && !err && <Spinner />}
          {config && <pre className="max-h-[420px] overflow-auto rounded-lg bg-ink-950 p-3 text-[11px] text-emerald-200">{JSON.stringify(config, null, 2)}</pre>}
          <p className="mt-2 text-[11px] text-ink-700/70">Secrets are never returned or displayed. Task-specific models fall back to the default connection when set.</p>
        </CardBody>
      </Card>
      <div className="space-y-3">
        <Card>
          <CardHeader><CardTitle>Project prompts ({prompts.length})</CardTitle></CardHeader>
          <CardBody>
            {prompts.length === 0 && <EmptyState title="No project prompts" hint="Prompts inherit global defaults when not project-owned." />}
            <ul className="divide-y divide-ink-700/60">
              {prompts.map((p) => <li key={p.id} className="py-1.5 text-sm">{p.name}<span className="ml-2 text-xs text-ink-700/70">{p.category}</span></li>)}
            </ul>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Provider connections ({providers.length})</CardTitle></CardHeader>
          <CardBody>
            <ul className="divide-y divide-ink-700/60">
              {providers.map((p) => <li key={p.id} className="flex items-center justify-between py-1.5 text-sm"><span>{p.name || p.provider}</span><StatusBadge value={p.status} /></li>)}
            </ul>
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

function ProjectPrompts({ projectId }: { projectId: string }) {
  const [prompts, setPrompts] = useState<any[]>([]);
  useEffect(() => {
    api.get("/api/prompts").then((d) => setPrompts((d.items || d || []).filter((p: any) => !p.project_id || p.project_id === projectId))).catch(() => {});
  }, [projectId]);
  return (
    <Card>
      <CardHeader><CardTitle>Prompt library ({prompts.length})</CardTitle></CardHeader>
      <CardBody>
        {prompts.length === 0 && <EmptyState title="No prompts" />}
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {prompts.map((p) => (
            <div key={p.id} className="rounded-lg border border-ink-700/60 p-2">
              <div className="text-sm font-medium">{p.name}</div>
              <div className="text-xs text-ink-700/70">{p.category} · v{p.current_version || p.version || "?"}</div>
              <div className="mt-1 text-[11px] text-ink-700/70">{p.is_archived ? "archived" : "active"}</div>
            </div>
          ))}
        </div>
        <div className="mt-2 text-xs text-ink-700/70">Open the AI Prompt Studio to edit, version or test prompts.</div>
      </CardBody>
    </Card>
  );
}

function ProjectMedia({ projectId }: { projectId: string }) {
  const [items, setItems] = useState<any[]>([]);
  useEffect(() => { api.get("/api/media").then((d) => setItems((d.items || d || []).filter((a: any) => !a.project_id || a.project_id === projectId))).catch(() => {}); }, [projectId]);
  return (
    <Card>
      <CardHeader><CardTitle>Media assets ({items.length})</CardTitle></CardHeader>
      <CardBody>
        {items.length === 0 && <EmptyState title="No assets" />}
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {items.map((a) => (
            <div key={a.id} className="rounded-lg border border-ink-700/60 p-2">
              <div className="text-sm font-medium">{a.filename || a.name}</div>
              <div className="text-xs text-ink-700/70">{a.kind} · {a.license || "no license"}</div>
              <div className="mt-1"><StatusBadge value={a.verification_status} /></div>
            </div>
          ))}
        </div>
        <div className="mt-2 text-xs text-ink-700/70">Use the Media Library to upload or replace assets.</div>
      </CardBody>
    </Card>
  );
}

function ProjectTemplates({ projectId }: { projectId: string }) {
  const [items, setItems] = useState<any[]>([]);
  useEffect(() => { api.get(`/api/templates?project_id=${projectId}`).then((d) => setItems(d.items || d || [])).catch(() => {}); }, [projectId]);
  return (
    <Card>
      <CardHeader><CardTitle>Templates ({items.length})</CardTitle></CardHeader>
      <CardBody>
        {items.length === 0 && <EmptyState title="No templates" />}
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {items.map((t) => <div key={t.id} className="rounded-lg border border-ink-700/60 p-2"><div className="text-sm font-medium">{t.name}</div><div className="text-xs text-ink-700/70">{t.kind} · v{t.version}</div><StatusBadge value={t.status} /></div>)}
        </div>
      </CardBody>
    </Card>
  );
}

function ProjectPublishing({ projectId }: { projectId: string }) {
  const [accounts, setAccounts] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    api.get(`/api/projects/${projectId}/social-accounts`).then((d) => setAccounts(d.items || d || [])).catch(() => {});
    api.get(`/api/publishing?project_id=${projectId}`).then((d) => setJobs(d.items || d || [])).catch(() => {});
  }, [projectId]);
  const retry = async (id: string) => { try { await api.post(`/api/publishing/${id}/retry`, {}); setMsg("Retry queued."); } catch (e) { setMsg(errorMessage(e)); } };
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <Card>
        <CardHeader><CardTitle>Assigned accounts ({accounts.length})</CardTitle></CardHeader>
        <CardBody>
          {accounts.length === 0 && <EmptyState title="No accounts assigned" hint="Connect accounts globally, then assign them to this project." />}
          <ul className="divide-y divide-ink-700/60">
            {accounts.map((a) => <li key={a.id} className="py-1.5 text-sm">{a.account_label || a.platform}<span className="ml-2 text-xs text-ink-700/70">{a.platform} · {a.status}</span></li>)}
          </ul>
        </CardBody>
      </Card>
      <Card>
        <CardHeader><CardTitle>Publishing jobs ({jobs.length})</CardTitle></CardHeader>
        <CardBody>
          {msg && <div className="mb-2 rounded bg-accent/10 px-2 py-1 text-xs text-accent-dark">{msg}</div>}
          {jobs.length === 0 && <EmptyState title="No jobs" />}
          <ul className="divide-y divide-ink-700/60">
            {jobs.map((j) => (
              <li key={j.id} className="flex items-center justify-between py-1.5 text-xs">
                <span>{j.id.slice(0, 8)} · {j.content_title || j.content_id?.slice(0, 8)}</span>
                <span className="flex items-center gap-2"><StatusBadge value={j.status} /><Button size="sm" variant="secondary" onClick={() => retry(j.id)}>Retry</Button></span>
              </li>
            ))}
          </ul>
        </CardBody>
      </Card>
    </div>
  );
}

function ProjectAnalytics({ projectId }: { projectId: string }) {
  const [items, setItems] = useState<any[]>([]);
  useEffect(() => { api.get(`/api/analytics?project_id=${projectId}`).then((d) => setItems(d.items || [])).catch(() => {}); }, [projectId]);
  const views = items.reduce((a, r) => a + (r.views || 0), 0);
  const likes = items.reduce((a, r) => a + (r.likes || 0), 0);
  const comments = items.reduce((a, r) => a + (r.comments || 0), 0);
  return (
    <>
      <div className="mb-3 grid gap-3 sm:grid-cols-3">
        <StatCard label="Views (imported)" value={views || "—"} />
        <StatCard label="Likes" value={likes || "—"} />
        <StatCard label="Comments" value={comments || "—"} />
      </div>
      <Card>
        <CardHeader><CardTitle>Snapshot rows ({items.length})</CardTitle></CardHeader>
        <CardBody>
          {items.length === 0 && <EmptyState title="No imported metrics" hint="Metrics appear after platform ingestion or manual import." />}
          <ul className="divide-y divide-ink-700/60">
            {items.map((r) => <li key={r.id} className="flex flex-wrap items-center justify-between py-1.5 text-xs"><span>{r.metric_date} · <Badge tone="slate">{r.platform}</Badge></span><span>views {r.views} · likes {r.likes} · comments {r.comments} · shares {r.shares}</span></li>)}
          </ul>
        </CardBody>
      </Card>
    </>
  );
}

function ProjectSettings({ project }: { project: Project }) {
  const [form, setForm] = useState({ name: project.name, description: "", topics: "", content_pillars: "", tone_of_voice: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const navigate = useNavigate();

  const save = async () => {
    try {
      await api.patch(`/api/projects/${project.id}`, {
        name: form.name, description: form.description,
        topics: form.topics.split(",").map((s) => s.trim()).filter(Boolean),
        content_pillars: form.content_pillars.split(",").map((s) => s.trim()).filter(Boolean),
        tone_of_voice: form.tone_of_voice,
      });
      setMsg("Project settings saved.");
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const archive = async () => { if (confirm("Archive this project?")) { try { await api.post(`/api/projects/${project.id}/archive`, {}); navigate("/projects"); } catch (e) { setMsg(errorMessage(e)); } } };
  const remove = async () => {
    const name = prompt(`Type the project name to confirm permanent deletion:`);
    if (name !== project.name) { setMsg("Deletion cancelled (name mismatch)."); return; }
    try { await api.post(`/api/projects/${project.id}/delete`, { confirmation: name }); navigate("/projects"); }
    catch (e) { setMsg(errorMessage(e)); }
  };
  const duplicate = async () => { try { const d = await api.post(`/api/projects/${project.id}/duplicate`, {}); navigate(`/p/${d.id}`); } catch (e) { setMsg(errorMessage(e)); } };

  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <Card>
        <CardHeader><CardTitle>Project settings</CardTitle></CardHeader>
        <CardBody>
          {msg && <div className="mb-2 rounded bg-accent/10 px-2 py-1 text-xs text-accent-dark">{msg}</div>}
          <div className="grid gap-2 sm:grid-cols-2">
            <Field label="Name"><TextInput value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
            <Field label="Description"><TextInput value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
            <Field label="Topics (comma separated)" className="sm:col-span-2"><TextInput value={form.topics} onChange={(e) => setForm({ ...form, topics: e.target.value })} /></Field>
            <Field label="Content pillars (comma separated)" className="sm:col-span-2"><TextInput value={form.content_pillars} onChange={(e) => setForm({ ...form, content_pillars: e.target.value })} /></Field>
            <Field label="Tone of voice" className="sm:col-span-2"><TextInput value={form.tone_of_voice} onChange={(e) => setForm({ ...form, tone_of_voice: e.target.value })} /></Field>
          </div>
          <div className="mt-2 flex gap-2"><Button onClick={save}>Save settings</Button></div>
        </CardBody>
      </Card>
      <Card>
        <CardHeader><CardTitle>Danger zone</CardTitle></CardHeader>
        <CardBody>
          <p className="mb-2 text-xs text-ink-700/80">Archive hides the project from daily queues but keeps data. Delete requires typing the project name and fails if dependencies exist.</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={duplicate}>Duplicate project</Button>
            <Button variant="ghost" onClick={archive}>Archive</Button>
            <Button variant="danger" onClick={remove}>Delete permanently</Button>
          </div>
        </CardBody>
      </Card>
    </div>
  );
}

import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useNavigate, useSearchParams } from "react-router-dom";
import { X } from "lucide-react";
import { api, errorMessage } from "./api";
import {
  Badge, Button, Card, CardBody, CardHeader, CardTitle, StatCard, StatusBadge, Spinner, EmptyState,
  ErrorState, PageHeader, ConfirmDialog, Select, TextInput, Textarea, Field, Tabs, CostBadge,
  CostSummary, CostBreakdown, DataTable, FilterBar, SearchInput, Timeline, ActivityFeed, MetricCard,
} from "./ui";
import { VideoPlayer } from "./VideoPlayer";

type Content = {
  id: string; project_id: string; title: string; description: string; topic: string; angle: string;
  format: string; target_platform: string; status: string; current_version: number; scheduled_at: string | null;
  published_url: string | null; published_at: string | null; archived_at: string | null; created_at: string;
  versions: any[]; script: any | null; storyboard: any | null; videos: any[]; approvals: any[]; executions: any[];
  costs?: any; video_costs?: any[]; research?: any; assets?: any;
};

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "script", label: "Script" },
  { id: "research", label: "Research" },
  { id: "media", label: "Media assets" },
  { id: "storyboard", label: "Storyboard" },
  { id: "videos", label: "Videos & reviews" },
  { id: "costs", label: "Costs" },
  { id: "activity", label: "Production activity" },
];

export function ContentIndex() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [items, setItems] = useState<any[]>([]);
  const [projects, setProjects] = useState<any[]>([]);
  const [costs, setCosts] = useState<Record<string, any>>({});
  const [projectId, setProjectId] = useState("");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [newItem, setNewItem] = useState({ project_id: "", title: "", topic: "", angle: "", format: "short_video", target_platform: "tiktok", hook: "" });
  const [creating, setCreating] = useState(false);
  const [createErr, setCreateErr] = useState<string | null>(null);
  const navigate = useNavigate();

  const submitNew = async () => {
    if (!newItem.project_id || newItem.title.trim().length < 2) { setCreateErr("Choose a project and a title (min 2 chars)."); return; }
    setCreating(true); setCreateErr(null);
    try {
      const d = await api.post("/api/content", {
        project_id: newItem.project_id, title: newItem.title, topic: newItem.topic || null,
        angle: newItem.angle || null, format: newItem.format, target_platform: newItem.target_platform,
        hook: newItem.hook || null,
      });
      setShowForm(false);
      navigate(`/content/${d.id}`);
    } catch (e) { setCreateErr(errorMessage(e)); }
    finally { setCreating(false); }
  };

  useEffect(() => {
    if (searchParams.get("new") === "1") {
      setShowForm(true);
      setSearchParams({}, { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  const load = () => {
    const params = new URLSearchParams();
    if (projectId) params.set("project_id", projectId);
    if (status) params.set("status", status);
    if (q) params.set("q", q);
    api.get(`/api/content?${params}`).then((d) => {
      const list = d.items || [];
      setItems(list);
      // Per-content ledger totals: one bounded request per item (list pages are small).
      Promise.all(list.slice(0, 100).map((c: any) => api.get(`/api/costs/content/${c.id}`).catch(() => null)))
        .then((res) => setCosts(Object.fromEntries(res.filter(Boolean).map((r: any, i: number) => [(list[i]?.id || r.content_id), r]))))
        .catch(() => {});
    }).catch((e) => setErr(errorMessage(e)));
  };
  useEffect(() => { api.get("/api/projects").then((d) => setProjects(d.items || [])).catch(() => {}); }, []);
  useEffect(() => { load(); }, [projectId, status, q]);

  const rows = items;
  const reset = () => { setProjectId(""); setStatus(""); setQ(""); };

  return (
    <>
      <PageHeader eyebrow="Content" title="All content" subtitle="Every content item across projects. Estimated and actual cost come from the append-only ledger."
        actions={<Button onClick={() => { setShowForm((v) => !v); setCreateErr(null); }}>{showForm ? "Cancel" : "New content"}</Button>} />

      <FilterBar search={q} onSearch={setQ} resultCount={rows.length} onReset={reset}>
        <Select value={projectId} onChange={(e) => setProjectId(e.target.value)} className="max-w-220">
          <option value="">All projects</option>
          {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
        <Select value={status} onChange={(e) => setStatus(e.target.value)} className="max-w-220">
          <option value="">All statuses</option>
          {["IDEA_CREATED", "SCRIPTING", "SCRIPT_EDITED", "READY_FOR_REVIEW", "REVIEW_PENDING", "APPROVED", "REVISION_REQUIRED", "RENDERING", "PUBLISHED", "ARCHIVED"].map((s) => <option key={s} value={s}>{s}</option>)}
        </Select>
      </FilterBar>

      {showForm && (
        <Card className="mb-3">
          <CardHeader><CardTitle>New content</CardTitle></CardHeader>
          <CardBody>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <Field label="Project"><Select value={newItem.project_id} onChange={(e) => setNewItem({ ...newItem, project_id: e.target.value })}><option value="">Select project</option>{projects.map((p: any) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
              <Field label="Title"><TextInput value={newItem.title} onChange={(e) => setNewItem({ ...newItem, title: e.target.value })} placeholder="Video title" /></Field>
              <Field label="Topic"><TextInput value={newItem.topic} onChange={(e) => setNewItem({ ...newItem, topic: e.target.value })} placeholder="Topic / seed" /></Field>
              <Field label="Angle"><TextInput value={newItem.angle} onChange={(e) => setNewItem({ ...newItem, angle: e.target.value })} placeholder="Angle" /></Field>
              <Field label="Format"><Select value={newItem.format} onChange={(e) => setNewItem({ ...newItem, format: e.target.value })}><option value="short_video">short_video</option><option value="long_video">long_video</option><option value="reel">reel</option><option value="shorts">shorts</option><option value="tier_list">tier_list</option></Select></Field>
              <Field label="Target platform"><Select value={newItem.target_platform} onChange={(e) => setNewItem({ ...newItem, target_platform: e.target.value })}><option value="tiktok">tiktok</option><option value="youtube">youtube</option><option value="facebook">facebook</option><option value="instagram">instagram</option><option value="other">other</option></Select></Field>
              <Field label="Hook (optional)" className="sm:col-span-2 lg:col-span-3"><Textarea value={newItem.hook} onChange={(e) => setNewItem({ ...newItem, hook: e.target.value })} placeholder="Opening hook / script hook" /></Field>
            </div>
            {createErr && <div className="mt-2 text-sm text-danger">{createErr}</div>}
            <div className="mt-3 flex gap-2"><Button onClick={submitNew} disabled={creating}>{creating ? "Creating..." : "Create content"}</Button><Button variant="secondary" onClick={() => setShowForm(false)}>Cancel</Button></div>
          </CardBody>
        </Card>
      )}
      {err && <ErrorState message={err} onRetry={load} />}
      <Card>
        <CardHeader className="flex items-center justify-between">
          <CardTitle>{rows.length} content items</CardTitle>
          <span className="text-xs text-text-muted">Estimated vs actual is shown per row; click a row to open detail.</span>
        </CardHeader>
        <CardBody className="p-0">
          <DataTable
            density="compact"
            rows={items}
            rowKey={(c) => c.id}
            onRowClick={(c) => navigate(`/content/${c.id}`)}
            empty={<EmptyState title="No content matches" hint="Adjust filters or create new content." />}
            columns={[
              { key: "title", label: "Title", render: (c: any) => (<div><div className="font-medium text-text">{c.title}</div><div className="text-xs text-text-muted">{c.topic || c.angle || "—"}</div></div>) },
              { key: "project", label: "Project", render: (c: any) => <span className="text-text">{c.project_name || c.project_id.slice(0, 8)}</span> },
              { key: "status", label: "Status", render: (c: any) => <StatusBadge value={c.status} /> },
              { key: "version", label: "Version", render: (c: any) => <span className="tabular-nums">v{c.current_version}</span> },
              { key: "format", label: "Format", render: (c: any) => <span className="text-text">{c.format || "—"}</span> },
              { key: "costs", label: "Estimated", render: (c: any) => <span className="tabular-nums text-text">${Number(costs[c.id]?.totals?.total_estimated_usd ?? 0).toFixed(2)}</span> },
              { key: "actual", label: "Actual", render: (c: any) => <span className={`tabular-nums font-medium ${Number(costs[c.id]?.totals?.total_actual_usd || 0) > 0 ? "text-success" : "text-text-muted"}`}>${Number(costs[c.id]?.totals?.total_actual_usd || 0).toFixed(2)}</span> },
              { key: "status2", label: "Cost status", render: (c: any) => <Badge tone={costs[c.id]?.cost_status === "NO_DATA" ? "slate" : costs[c.id]?.cost_status === "ESTIMATED" ? "amber" : "green"}>{costs[c.id]?.cost_status || "NO DATA"}</Badge> },
              { key: "updated", label: "Updated", render: (c: any) => <span className="text-text-muted">{c.created_at ? new Date(c.created_at).toLocaleDateString() : "—"}</span> },
              { key: "open", label: "", align: "right", render: () => <Button size="sm" variant="ghost">Open →</Button> },
            ]}
          />
        </CardBody>
      </Card>
    </>
  );
}

export function ContentDetail() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState<Content | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tab, setTab] = useState("overview");
  const [hook, setHook] = useState("");
  const [verdict, setVerdict] = useState("");
  const [cta, setCta] = useState("");
  const [scenes, setScenes] = useState<any[]>([]);
  const [confirm, setConfirm] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [regen, setRegen] = useState({ scope: "full", scene_id: "", instruction: "" });
  const [renderJob, setRenderJob] = useState<any>(null);
  const [renderBusy, setRenderBusy] = useState(false);
  const [renderErr, setRenderErr] = useState<string | null>(null);
  const [projects, setProjects] = useState<any[]>([]);

  const submitRender = async () => {
    setRenderBusy(true); setRenderErr(null);
    try {
      const d = await api.post("/api/render-jobs", { content_id: id, scope: "full" });
      setRenderJob(d);
      setMsg("Render queued. Watch the production queue or refresh this page.");
    } catch (e) { setRenderErr(errorMessage(e)); }
    finally { setRenderBusy(false); }
  };

  const load = () => api.get(`/api/content/${id}`).then((d) => {
    const content = d.content || d;
    const cv = d.current_version && typeof d.current_version === "object" ? d.current_version : null;
    const normalized: Content = {
      ...content,
      current_version: content.current_version ?? cv?.version ?? null,
      script: cv?.script_rows || cv?.script || d.script || null,
      storyboard: cv?.storyboard || null,
      research: cv?.research || {},
      assets: cv?.assets || [],
      versions: d.versions || [],
      videos: d.videos || [],
      approvals: d.approvals || [],
      executions: d.executions || [],
      costs: d.costs || null,
      video_costs: d.video_costs || [],
    };
    setData(normalized);
    setHook(normalized.script?.hook || "");
    setVerdict(normalized.script?.verdict || "");
    setCta(normalized.script?.cta || "");
    setScenes(normalized.script?.scenes || []);
  }).catch((e) => setErr(errorMessage(e)));

  useEffect(() => { load(); }, [id]);
  useEffect(() => { api.get("/api/projects").then((d) => setProjects(d.items || [])).catch(() => {}); }, []);

  const project = useMemo(() => projects.find((p) => p.id === data?.project_id), [projects, data]);
  const costs = data?.costs;
  const activeVideo = data?.videos?.[0];
  const approved = data?.approvals?.some((a: any) => a.decision === "approved" && !a.invalidated_at);
  const busy = ["RENDERING", "REVIEW_PENDING", "SCRIPTING"].includes(data?.status || "");

  const saveScript = async () => {
    try {
      await api.patch(`/api/content/${id}/script`, { hook, verdict, cta, scenes, confirm_replace_approved: confirm });
      setMsg("Script saved as a new version. Any approval was invalidated."); setConfirm(false); load();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const regenerate = async () => {
    try {
      await api.post(`/api/content/${id}/regenerate`, { scope: regen.scope, scene_id: regen.scene_id || undefined, instruction: regen.instruction || undefined });
      setMsg(`Regeneration requested (${regen.scope}). A production job was created.`); load();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const restore = async (version: number) => {
    try { await api.post(`/api/content/${id}/versions/${version}/restore`, { confirm: true }); setMsg(`Restored v${version}`); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const duplicate = async () => {
    try { const d = await api.post(`/api/content/${id}/duplicate`, {}); setMsg(`Duplicated as "${d.title}"`); navigate(`/content/${d.id}`); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const archive = async () => {
    if (!window.confirm("Archive this content?")) return;
    try { await api.post(`/api/content/${id}/archive`, {}); setMsg("Archived"); load(); } catch (e) { setMsg(errorMessage(e)); }
  };

  if (err) return <ErrorState message={err} onRetry={load} />;
  if (!data) return <Spinner label="Loading content…" />;

  const research: any = data.research || {};
  const storyboard: any = data.storyboard || {};
  const storyboardScenes: any[] = storyboard.scenes || data.script?.scenes || [];
  const mediaAssets: any[] = data.assets || [];
  const approvedVersion = data.approvals.find((a: any) => a.decision === "approved" && !a.invalidated_at);
  const latestVersion = data.versions?.[0];
  const costRows = data.video_costs || [];

  return (
    <>
      <div className="mb-2 text-xs">
        <Link to="/content" className="text-text-muted hover:text-action">← All content</Link>
        <span className="mx-1 text-text-subtle">/</span>
        <Link to={`/p/${data.project_id}`} className="text-text-muted hover:text-action">{project?.name || "Project"}</Link>
      </div>

      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="mb-1 flex flex-wrap items-center gap-2">
            <StatusBadge value={data.status} />
            <Badge tone="slate">v{data.current_version}</Badge>
            {approvedVersion && <Badge tone="green">Approved v{approvedVersion.video_version_version ?? approvedVersion.video_version_id?.slice(0, 8)}</Badge>}
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-text">{data.title}</h1>
          <p className="mt-0.5 max-w-3xl text-sm text-text-muted">{data.description || data.angle || "No description"}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="secondary" onClick={duplicate}>Duplicate</Button>
          <Button size="sm" variant="ghost" onClick={archive}>Archive</Button>
          <Button size="sm" variant="primary" onClick={submitRender} disabled={renderBusy}>{renderBusy ? "Queuing…" : renderJob ? `Render (${renderJob.status})` : "Submit for render"}</Button>
          <Button size="sm" variant="secondary" onClick={() => activeVideo && navigate(`/approvals/${activeVideo.id}`)} disabled={!activeVideo}>Open video review</Button>
        </div>
      </div>

      {msg && <div className="mb-3 rounded-lg border border-border bg-action-soft px-3 py-2 text-sm text-action">{msg}</div>}
      {renderErr && <div className="mb-3 rounded-lg border border-border bg-danger-soft px-3 py-2 text-sm text-danger">{renderErr}</div>}

      <div className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-6">
        <MetricCard label="Current version" value={`v${data.current_version}`} hint={latestVersion?.status || "—"} />
        <MetricCard label="Format / platform" value={data.format || "—"} hint={data.target_platform || "—"} />
        <MetricCard label="Scheduled" value={data.scheduled_at ? new Date(data.scheduled_at).toLocaleDateString() : "—"} hint={data.scheduled_at ? new Date(data.scheduled_at).toLocaleTimeString() : "Not scheduled"} />
        <MetricCard label="Production attempts" value={data.costs?.attempts ?? 0} hint={`${data.costs?.render_attempts ?? 0} render jobs`} />
        <div className="rounded-lg border border-border bg-surface p-3 shadow-card">
          <div className="text-xs font-medium uppercase tracking-wider text-text-muted">Cost summary</div>
          <div className="mt-1 flex items-baseline gap-2">
            <span className="text-lg font-semibold tabular-nums text-text">${Number(costs?.totals?.actual_usd || 0).toFixed(2)}</span>
            <span className="text-xs text-text-muted">actual</span>
          </div>
          <div className="text-xs text-text-muted">Estimated ${Number(costs?.totals?.total_estimated_usd ?? 0).toFixed(2)} · {costs?.cost_status || "NO DATA"}</div>
        </div>
        <div className="rounded-lg border border-border bg-surface p-3 shadow-card">
          <div className="text-xs font-medium uppercase tracking-wider text-text-muted">Video versions</div>
          <div className="mt-1 text-lg font-semibold tabular-nums text-text">{data.videos?.length || 0}</div>
          <div className="text-xs text-text-muted">Accum. ${Number(costs?.accumulated_usd || 0).toFixed(2)}</div>
        </div>
      </div>

      <Tabs tabs={TABS} value={tab} onChange={setTab} />

      {tab === "overview" && (
        <div className="grid gap-3 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader><CardTitle>Content summary</CardTitle></CardHeader>
            <CardBody>
              <div className="grid gap-3 sm:grid-cols-2">
                <div><div className="text-xs uppercase tracking-wider text-text-muted">Topic</div><div className="text-sm text-text">{data.topic || "—"}</div></div>
                <div><div className="text-xs uppercase tracking-wider text-text-muted">Angle</div><div className="text-sm text-text">{data.angle || "—"}</div></div>
                <div><div className="text-xs uppercase tracking-wider text-text-muted">Project</div><div className="text-sm text-text">{project?.name || "—"}</div></div>
                <div><div className="text-xs uppercase tracking-wider text-text-muted">Created</div><div className="text-sm text-text">{data.created_at ? new Date(data.created_at).toLocaleString() : "—"}</div></div>
              </div>
              <div className="mt-3 grid gap-2 sm:grid-cols-3">
                <div className="rounded-lg border border-border p-2.5">
                  <div className="text-xs uppercase tracking-wider text-text-muted">Research</div>
                  <div className="mt-1 text-sm font-medium text-text">{research.sources?.length ? `${research.sources.length} sources` : research.status || "Not started"}</div>
                </div>
                <div className="rounded-lg border border-border p-2.5">
                  <div className="text-xs uppercase tracking-wider text-text-muted">Script</div>
                  <div className="mt-1 text-sm font-medium text-text">{scenes.length ? `${scenes.length} scenes` : "No script"}</div>
                </div>
                <div className="rounded-lg border border-border p-2.5">
                  <div className="text-xs uppercase tracking-wider text-text-muted">Media readiness</div>
                  <div className="mt-1 text-sm font-medium text-text">{mediaAssets.length ? `${mediaAssets.length} assets` : "No assets"}</div>
                </div>
              </div>
            </CardBody>
          </Card>

          <div className="space-y-3">
            <Card>
              <CardHeader><CardTitle>Cost summary</CardTitle></CardHeader>
              <CardBody><CostSummary costs={costs} /></CardBody>
            </Card>
            <Card>
              <CardHeader><CardTitle>Production activity</CardTitle></CardHeader>
              <CardBody>
                <Timeline items={[
                  { label: "Content created", at: data.created_at, status: "Complete", tone: "good" },
                  ...data.executions.slice(0, 6).map((e: any) => ({
                    label: `Execution ${String(e.id).slice(0, 8)}`, at: e.started_at, status: e.status, detail: e.current_stage || undefined,
                    tone: e.status === "failed" ? "bad" : e.status === "running" ? "warn" : "good",
                  })),
                ]} />
              </CardBody>
            </Card>
          </div>
        </div>
      )}

      {tab === "script" && (
        <div className="grid gap-3 lg:grid-cols-[1fr,320px]">
          <Card>
            <CardHeader className="flex items-center justify-between">
              <CardTitle>Script v{data.current_version}</CardTitle>
              <div className="flex items-center gap-2">
                <CostBadge estimated={costs?.totals?.total_estimated_usd} actual={costs?.totals?.actual_usd} status={costs?.cost_status} />
                {approved && !confirm && <Badge tone="amber">Approved — confirm to replace</Badge>}
                {approved && confirm && <Badge tone="red">Will invalidate approval</Badge>}
              </div>
            </CardHeader>
            <CardBody>
              <div className="grid gap-2 sm:grid-cols-3">
                <Field label="Hook"><TextInput value={hook} onChange={(e) => setHook(e.target.value)} /></Field>
                <Field label="Final verdict"><TextInput value={verdict} onChange={(e) => setVerdict(e.target.value)} /></Field>
                <Field label="CTA"><TextInput value={cta} onChange={(e) => setCta(e.target.value)} /></Field>
              </div>
              <div className="mt-3">
                <div className="mb-1 flex items-center justify-between">
                  <span className="text-xs font-medium text-text">Scenes</span>
                  <Button size="sm" variant="ghost" onClick={() => setScenes([...scenes, { index: scenes.length + 1, title: `Scene ${scenes.length + 1}`, narration: "", duration_seconds: 5 }])}>Add scene</Button>
                </div>
                <div className="space-y-2">
                  {scenes.map((s: any, i: number) => (
                    <div key={s.id || i} className="grid gap-1 rounded-lg border border-border p-2 sm:grid-cols-[80px,1fr,120px] sm:items-center">
                      <TextInput value={s.title || `Scene ${i + 1}`} onChange={(e) => { const n = [...scenes]; n[i] = { ...s, title: e.target.value }; setScenes(n); }} />
                      <Textarea rows={1} value={s.narration || ""} onChange={(e) => { const n = [...scenes]; n[i] = { ...s, narration: e.target.value }; setScenes(n); }} />
                      <div className="flex gap-1">
                        <TextInput type="number" min={0} value={s.duration_seconds ?? 5} onChange={(e) => { const n = [...scenes]; n[i] = { ...s, duration_seconds: Number(e.target.value) }; setScenes(n); }} />
                        <Button size="sm" variant="danger" aria-label="Remove scene" onClick={() => setScenes(scenes.filter((_, j) => j !== i))}><X className="h-4 w-4" aria-hidden="true" /></Button>
                      </div>
                    </div>
                  ))}
                  {scenes.length === 0 && <div className="py-4 text-center text-xs text-text-muted">No scenes in this version.</div>}
                </div>
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <Button onClick={saveScript} disabled={busy}>Save script (new version)</Button>
                {approved && <Button size="sm" variant="secondary" onClick={() => setConfirm(true)}>Confirm replacing approval</Button>}
                {confirm && <Button size="sm" variant="danger" onClick={() => setConfirm(false)}>Cancel</Button>}
              </div>
            </CardBody>
          </Card>
          <div className="space-y-3">
            <Card>
              <CardHeader><CardTitle>AI regeneration</CardTitle></CardHeader>
              <CardBody>
                <div className="space-y-2">
                  <Field label="Scope">
                    <Select value={regen.scope} onChange={(e) => setRegen({ ...regen, scope: e.target.value })}>
                      <option value="full">Full video</option><option value="hook">Hook only</option><option value="scene">Selected scene</option>
                      <option value="verdict">Final verdict</option><option value="cta">CTA only</option><option value="narration">Narration</option>
                    </Select>
                  </Field>
                  {regen.scope === "scene" && <Field label="Scene id"><TextInput value={regen.scene_id} onChange={(e) => setRegen({ ...regen, scene_id: e.target.value })} placeholder="scene id or index" /></Field>}
                  <Field label="Instruction (optional)"><Textarea rows={2} value={regen.instruction} onChange={(e) => setRegen({ ...regen, instruction: e.target.value })} placeholder="e.g. make the hook shorter and more suspenseful" /></Field>
                  <Button size="sm" variant="secondary" onClick={regenerate}>Request regeneration</Button>
                </div>
                <p className="mt-2 text-xs text-text-muted">Regeneration creates a new production job and version. Approvals are invalidated.</p>
              </CardBody>
            </Card>
            <Card>
              <CardHeader><CardTitle>Version history</CardTitle></CardHeader>
              <CardBody>
                <ul className="space-y-1">
                  {data.versions.map((v: any) => (
                    <li key={v.id} className="flex items-center justify-between rounded-lg border border-border px-2 py-1 text-xs">
                      <span>v{v.version} <Badge tone={v.version === data.current_version ? "green" : "slate"}>{v.status}</Badge></span>
                      <span className="text-text-muted">{v.created_at ? new Date(v.created_at).toLocaleString() : ""}</span>
                    </li>
                  ))}
                </ul>
                <div className="mt-2 flex flex-wrap gap-1">
                  {data.versions.filter((v: any) => v.version !== data.current_version).slice(0, 3).map((v: any) => (
                    <Button key={v.id} size="sm" variant="secondary" onClick={() => restore(v.version)}>Restore v{v.version}</Button>
                  ))}
                </div>
              </CardBody>
            </Card>
          </div>
        </div>
      )}

      {tab === "research" && (
        <Card>
          <CardHeader><CardTitle>Research & verified claims</CardTitle></CardHeader>
          <CardBody>
            {Object.keys(research).length === 0 ? <EmptyState title="No research recorded" hint="Research is attached to the current content version after a workflow run." /> : (
              <div className="space-y-3">
                {research.sources && (
                  <div>
                    <div className="mb-1 text-xs font-medium text-text">Sources</div>
                    <div className="space-y-1">
                      {research.sources.map((s: any, i: number) => (
                        <div key={s.url || i} className="flex items-center justify-between gap-2 rounded-lg border border-border px-2 py-1.5 text-xs">
                          <a className="text-action hover:underline" href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}</a>
                          <span className="text-text-muted">{s.confidence || s.verification_status || "—"}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
                {research.claims && (
                  <div>
                    <div className="mb-1 text-xs font-medium text-text">Verified claims</div>
                    <ul className="space-y-1 text-xs text-text">{research.claims.map((c: any, i: number) => <li key={i}>• {typeof c === "string" ? c : c.claim || c.text || JSON.stringify(c)}</li>)}</ul>
                  </div>
                )}
                {!research.sources && !research.claims && <div className="text-xs text-text-muted">{JSON.stringify(research)}</div>}
              </div>
            )}
          </CardBody>
        </Card>
      )}

      {tab === "media" && (
        <Card>
          <CardHeader><CardTitle>Media assets</CardTitle></CardHeader>
          <CardBody>
            {mediaAssets.length === 0 ? <EmptyState title="No media attached" hint="Verified media with acceptable licenses is assigned to scenes during production." /> : (
              <DataTable
                density="compact"
                rows={mediaAssets}
                rowKey={(a: any) => a.id || a.file_name || JSON.stringify(a)}
                columns={[
                  { key: "file", label: "Asset", render: (a: any) => <span className="font-medium text-text">{a.file_name || a.file || a.name || "Asset"}</span> },
                  { key: "kind", label: "Kind", render: (a: any) => <Badge tone="slate">{a.kind || "image"}</Badge> },
                  { key: "license", label: "License", render: (a: any) => <span className="text-text">{a.license || "—"}</span> },
                  { key: "verification", label: "Verification", render: (a: any) => <StatusBadge value={a.verification_status || "unknown"} /> },
                  { key: "scene", label: "Scene", render: (a: any) => <span className="tabular-nums text-text">{a.scene_index ?? a.scene ?? "—"}</span> },
                ]}
              />
            )}
          </CardBody>
        </Card>
      )}

      {tab === "storyboard" && (
        <Card>
          <CardHeader><CardTitle>Storyboard & scene timeline</CardTitle></CardHeader>
          <CardBody>
            {storyboardScenes.length === 0 ? <EmptyState title="No storyboard" hint="The storyboard is generated after the script version is ready." /> : (
              <Timeline items={storyboardScenes.map((s: any, i: number) => ({
                label: s.title || `Scene ${i + 1}`,
                at: s.start_seconds != null ? `00:${Math.floor(s.start_seconds).toString().padStart(2, "0")}` : null,
                status: s.duration_seconds ? `${s.duration_seconds}s` : undefined,
                detail: s.visual_direction || s.visual || s.description || s.narration || undefined,
                tone: i === 0 ? "good" : undefined,
              }))} />
            )}
          </CardBody>
        </Card>
      )}

      {tab === "videos" && (
        <div className="space-y-3">
          <Card>
            <CardHeader className="flex items-center justify-between">
              <CardTitle>Rendered videos</CardTitle>
              <Button size="sm" onClick={submitRender} disabled={renderBusy}>{renderBusy ? "Queuing…" : "Submit for production / render"}</Button>
            </CardHeader>
            <CardBody>
              {renderJob && <div className="mb-2 rounded-lg bg-surface-inverse p-2 text-xs text-inverse">Render job {String(renderJob.id).slice(0, 8)} · status {renderJob.status} · scope {renderJob.scope} <button className="underline" onClick={() => setRenderJob(null)}>dismiss</button></div>}
              {data.videos.length === 0 ? <EmptyState title="No rendered video" hint="Submit the content for production to generate a video." /> : (
                <div className="space-y-3">
                  {data.videos.map((v: any) => {
                    const vc = data.video_costs?.find((x: any) => String(x.video_version_id) === String(v.id) || String(x.id) === String(v.id));
                    return (
                      <div key={v.id} className="grid gap-3 rounded-lg border border-border p-3 lg:grid-cols-[1fr,320px]">
                        <div>
                          <div className="mb-1 flex flex-wrap items-center justify-between gap-2 text-xs">
                            <div className="flex items-center gap-2"><span className="font-medium text-text">v{v.version}</span><StatusBadge value={v.status} />
                              {v.qc_status && <Badge tone={v.qc_status === "PASSED" ? "green" : v.qc_status === "FAILED" ? "red" : "amber"}>QC {v.qc_status}</Badge>}</div>
                            <div className="flex gap-1">
                              <Button size="sm" variant="ghost" onClick={() => navigate(`/approvals/${v.id}`)}>Review</Button>
                              <a href={v.download_url || v.file_url || `/api/videos/${v.id}/download?token=${v.token || ""}`} download className="rounded px-2 text-xs text-action hover:underline">Download</a>
                            </div>
                          </div>
                          <div className="overflow-hidden rounded-lg bg-surface-inverse">
                            <VideoPlayer src={v.playback_url || v.file_url || `/api/videos/${v.id}/stream`} title={`${data.title} v${v.version}`} compact />
                          </div>
                          <div className="mt-1 text-xs text-text-muted">{v.duration_seconds ? `${v.duration_seconds}s` : "—"} · {v.width ? `${v.width}×${v.height}` : "—"} · {v.fps ? `${v.fps} fps` : ""}</div>
                        </div>
                        <div className="rounded-lg border border-border p-2.5">
                          <div className="text-xs uppercase tracking-wider text-text-muted">Version cost</div>
                          <div className="mt-1 flex items-baseline justify-between"><span className="text-sm font-semibold tabular-nums text-text">${Number(vc?.totals?.actual_usd ?? 0).toFixed(2)}</span><span className="text-xs text-text-muted">actual</span></div>
                          <div className="text-xs text-text-muted">Estimated ${Number(vc?.totals?.total_estimated_usd ?? 0).toFixed(2)} · {vc?.cost_status || "NO DATA"}</div>
                          <div className="mt-2 text-xs text-text-muted">Content accumulated ${Number(costs?.accumulated_usd || 0).toFixed(2)} across {data.videos.length} version{data.videos.length === 1 ? "" : "s"}.</div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader><CardTitle>Approvals</CardTitle></CardHeader>
            <CardBody>
              {data.approvals.length === 0 ? <EmptyState title="No approvals yet" hint="Approvals are bound to the exact video version." /> : (
                <ul className="divide-y divide-border">
                  {data.approvals.map((a: any) => (
                    <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs">
                      <div className="flex items-center gap-2"><StatusBadge value={a.decision} /><span>v{a.video_version_version ?? a.video_version_id?.slice(0, 8)}</span></div>
                      <span className="text-text-muted">{a.notes || "No notes"}</span>
                      <span className="text-text-subtle">{a.created_at ? new Date(a.created_at).toLocaleString() : ""}{a.invalidated_at ? " · invalidated" : ""}</span>
                    </li>
                  ))}
                </ul>
              )}
            </CardBody>
          </Card>
        </div>
      )}

      {tab === "costs" && (
        <div className="space-y-3">
          <div className="grid gap-3 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader><CardTitle>Cost breakdown</CardTitle></CardHeader>
              <CardBody><CostBreakdown costs={costs} show_events /></CardBody>
            </Card>
            <Card>
              <CardHeader><CardTitle>Budget</CardTitle></CardHeader>
              <CardBody>
                {costs?.budget ? (
                  <div className="space-y-2">
                    <div className="text-sm font-medium text-text">{costs.budget.name}</div>
                    <div className="text-xs text-text-muted">{costs.budget.scope} · limit ${Number(costs.budget.amount_usd || 0).toFixed(2)}</div>
                    <div className="h-2 overflow-hidden rounded-full bg-surface-sunken">
                      <progress
                        value={Math.min(100, (costs.budget.utilization || 0) * 100)}
                        max={100}
                        aria-label="Budget used"
                        className={`h-2 w-full overflow-hidden [&::-webkit-progress-bar]:rounded-full [&::-webkit-progress-value]:rounded-full [&::-moz-progress-bar]:rounded-full [&::-moz-progress-value]:rounded-full ${(costs.budget.utilization || 0) >= 1 ? "[&::-webkit-progress-value]:bg-danger-solid [&::-moz-progress-value]:bg-danger-solid" : (costs.budget.utilization || 0) >= 0.9 ? "[&::-webkit-progress-value]:bg-warning-solid [&::-moz-progress-value]:bg-warning-solid" : "[&::-webkit-progress-value]:bg-success-solid [&::-moz-progress-value]:bg-success-solid"}` }
                      />
                    </div>
                    <div className="text-xs text-text-muted">{(costs.budget.utilization || 0).toFixed(1)}% used · {costs.budget.level || "ok"}</div>
                  </div>
                ) : <EmptyState title="No project budget" hint="Configure a project budget in Test Studio or system settings." />}
              </CardBody>
            </Card>
          </div>
          <Card>
            <CardHeader><CardTitle>Cost by video version</CardTitle></CardHeader>
            <CardBody className="p-0">
              <DataTable
                density="compact"
                rows={data.video_costs || []}
                rowKey={(v: any) => v.video_version_id || v.id}
                columns={[
                  { key: "version", label: "Version", render: (v: any) => <span className="font-medium text-text">v{v.version}</span> },
                  { key: "status", label: "Status", render: (v: any) => <StatusBadge value={v.status} /> },
                  { key: "est", label: "Estimated", render: (v: any) => <span className="tabular-nums">${Number(v.totals?.total_estimated_usd || 0).toFixed(2)}</span> },
                  { key: "actual", label: "Actual", render: (v: any) => <span className="tabular-nums font-medium text-success">${Number(v.totals?.total_actual_usd || 0).toFixed(2)}</span> },
                  { key: "state", label: "State", render: (v: any) => <Badge tone={v.is_current ? "green" : "slate"}>{v.is_current ? "current" : "history"}</Badge> },
                ]}
              />
            </CardBody>
          </Card>
          <Card>
            <CardHeader><CardTitle>Cost events</CardTitle></CardHeader>
            <CardBody className="p-0">
              <DataTable
                density="compact"
                rows={data.costs?.events || []}
                rowKey={(e: any) => e.id}
                columns={[
                  { key: "when", label: "When", render: (e: any) => <span className="text-text-muted">{e.occurred_at ? new Date(e.occurred_at).toLocaleString() : "—"}</span> },
                  { key: "stage", label: "Stage", render: (e: any) => <span className="text-text">{e.stage}</span> },
                  { key: "provider", label: "Provider / model", render: (e: any) => <span>{e.provider}{e.model_service ? ` / ${e.model_service}` : ""}</span> },
                  { key: "usage", label: "Usage", render: (e: any) => <span className="text-text">{e.usage_quantity != null ? `${e.usage_quantity} ${e.unit || ""}` : "—"}</span> },
                  { key: "amount", label: "Amount", render: (e: any) => <span className="tabular-nums font-medium">${Number(e.amount_usd || 0).toFixed(4)}</span> },
                  { key: "type", label: "Type", render: (e: any) => <Badge tone={e.is_estimated ? "amber" : e.is_actual ? "green" : "slate"}>{e.is_estimated ? "ESTIMATED" : e.is_actual ? "ACTUAL" : e.status}</Badge> },
                  { key: "source", label: "Source", render: (e: any) => <span className="text-text-muted">{e.source}</span> },
                ]}
              />
            </CardBody>
          </Card>
        </div>
      )}

      {tab === "activity" && (
        <Card>
          <CardHeader><CardTitle>Workflow executions</CardTitle></CardHeader>
          <CardBody>
            {data.executions.length === 0 ? <EmptyState title="No executions" hint="Run the project workflow to start production." /> : (
              <div className="space-y-3">
                {data.executions.map((e: any, i: number) => (
                  <div key={e.id} className="rounded-lg border border-border p-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2"><span className="font-mono text-xs text-text">{String(e.id).slice(0, 8)}</span><StatusBadge value={e.status} /><span className="text-xs text-text-muted">stage {e.current_stage || "—"}</span></div>
                      <span className="text-xs text-text-muted">{e.started_at ? new Date(e.started_at).toLocaleString() : "—"}</span>
                    </div>
                    {e.error && <div className="mt-2 rounded-lg bg-danger-soft px-2 py-1.5 text-xs text-danger">{e.error}</div>}
                    {e.finished_at && <div className="mt-1 text-xs text-text-muted">Finished {new Date(e.finished_at).toLocaleString()}</div>}
                  </div>
                ))}
              </div>
            )}
          </CardBody>
        </Card>
      )}

      <ConfirmDialog open={confirm} title="Confirm replacing approved content?" body="Saving this script creates a new version and invalidates the approval for the current video version. Publishing will be blocked until the new version is approved."
        confirmLabel="Create new version" onConfirm={() => { setConfirm(false); saveScript(); }} onCancel={() => setConfirm(false)} />
    </>
  );
}
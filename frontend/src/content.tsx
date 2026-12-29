import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useNavigate } from "react-router-dom";
import { api, errorMessage } from "./api";
import { Badge, Button, Card, CardBody, CardHeader, CardTitle, StatCard, StatusBadge, Spinner, EmptyState, ErrorState, PageHeader, ConfirmDialog, Select, TextInput, Textarea, Field } from "./ui";
import { VideoPlayer } from "./VideoPlayer";

type Content = {
  id: string; project_id: string; title: string; description: string; topic: string; angle: string;
  format: string; target_platform: string; status: string; current_version: number; scheduled_at: string | null;
  published_url: string | null; published_at: string | null; archived_at: string | null; created_at: string;
  versions: any[]; script: any | null; storyboard: any | null; videos: any[]; approvals: any[]; executions: any[];
};

export function ContentIndex() {
  const [items, setItems] = useState<any[]>([]);
  const [projects, setProjects] = useState<any[]>([]);
  const [projectId, setProjectId] = useState("");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [newItem, setNewItem] = useState({ project_id: "", title: "", topic: "", angle: "", format: "short_video", target_platform: "tiktok", hook: "" });
  const [creating, setCreating] = useState(false);
  const [createErr, setCreateErr] = useState<string | null>(null);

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
  const navigate = useNavigate();

  const load = () => {
    const params = new URLSearchParams();
    if (projectId) params.set("project_id", projectId);
    if (status) params.set("status", status);
    if (q) params.set("q", q);
    api.get(`/api/content?${params}`).then((d) => setItems(d.items || [])).catch((e) => setErr(errorMessage(e)));
  };
  useEffect(() => { api.get("/api/projects").then((d) => setProjects(d.items || [])).catch(() => {}); }, []);
  useEffect(() => { load(); }, [projectId, status, q]);

  return (
    <>
      <PageHeader title="All Content" subtitle="Every content item across projects. Search and filter by project, status or text." />
      <div className="mb-3 grid gap-2 sm:grid-cols-4">
        <Select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
          <option value="">All projects</option>
          {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
        <Select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">All statuses</option>
          {["IDEA_CREATED", "SCRIPTING", "SCRIPT_EDITED", "READY_FOR_REVIEW", "REVIEW_PENDING", "APPROVED", "REVISION_REQUIRED", "RENDERING", "PUBLISHED", "ARCHIVED"].map((s) => <option key={s} value={s}>{s}</option>)}
        </Select>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search title or description" className="rounded-lg border border-ink-700/70 bg-white px-3 py-2 text-sm" />
        <Button variant="secondary" onClick={load}>Refresh</Button>
        <Button onClick={() => { setShowForm((v) => !v); setCreateErr(null); }}>{showForm ? "Cancel" : "New content"}</Button>
      </div>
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
            {createErr && <div className="mt-2 text-sm text-red-700">{createErr}</div>}
            <div className="mt-3 flex gap-2"><Button onClick={submitNew} disabled={creating}>{creating ? "Creating..." : "Create content"}</Button><Button variant="secondary" onClick={() => setShowForm(false)}>Cancel</Button></div>
          </CardBody>
        </Card>
      )}
      {err && <ErrorState message={err} onRetry={load} />}
      <Card>
        <CardHeader><CardTitle>{items.length} content items</CardTitle></CardHeader>
        <CardBody>
          {items.length === 0 && <EmptyState title="No content matches" hint="Adjust filters or create new content." />}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-[11px] uppercase tracking-wide text-ink-700/70">
                <th className="py-2 pr-3">Title</th><th className="py-2 pr-3">Project</th><th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3">Version</th><th className="py-2 pr-3">Format</th><th className="py-2 pr-3">Updated</th><th className="py-2" />
              </tr></thead>
              <tbody>
                {items.map((c) => (
                  <tr key={c.id} className="border-t border-ink-700/60">
                    <td className="py-2 pr-3">
                      <button className="font-medium text-ink-900 hover:text-accent" onClick={() => navigate(`/content/${c.id}`)}>{c.title}</button>
                      <div className="text-xs text-ink-700/70">{c.topic || c.angle || "—"}</div>
                    </td>
                    <td className="py-2 pr-3 text-xs">{c.project_name || c.project_id.slice(0, 8)}</td>
                    <td className="py-2 pr-3"><StatusBadge value={c.status} /></td>
                    <td className="py-2 pr-3">v{c.current_version}</td>
                    <td className="py-2 pr-3 text-xs">{c.format || "—"}</td>
                    <td className="py-2 pr-3 text-xs">{c.created_at ? new Date(c.created_at).toLocaleDateString() : "—"}</td>
                    <td className="py-2"><Button size="sm" variant="ghost" onClick={() => navigate(`/content/${c.id}`)}>Open</Button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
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
  const [tab, setTab] = useState<"script" | "media" | "activity">("script");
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

  const submitRender = async () => {
    setRenderBusy(true); setRenderErr(null);
    try {
      const d = await api.post("/api/render-jobs", { content_id: id, scope: "full" });
      setRenderJob(d);
      setMsg("Render queued. Watch /production or refresh this page.");
    } catch (e) { setRenderErr(errorMessage(e)); }
    finally { setRenderBusy(false); }
  };
  const [projects, setProjects] = useState<any[]>([]);

  const load = () => api.get(`/api/content/${id}`).then((d) => {
    // The detail endpoint returns { content, current_version, versions, videos,
    // approvals, executions }; the UI expects the content object flattened with
    // the current version's script/storyboard and a numeric current_version.
    const content = d.content || d;
    const cv = d.current_version && typeof d.current_version === "object" ? d.current_version : null;
    const normalized = {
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

  const activeVideo = data.videos[0];
  const approved = data.approvals.some((a: any) => a.decision === "approved" && !a.invalidated_at);
  const busy = ["RENDERING", "REVIEW_PENDING", "SCRIPTING"].includes(data.status);

  return (
    <>
      <div className="mb-2 text-xs"><Link to="/content" className="text-ink-700/70 hover:text-accent">← All content</Link> · <Link to={`/p/${data.project_id}`} className="text-ink-700/70 hover:text-accent">{project?.name || "Project"}</Link></div>
      <PageHeader
        title={data.title}
        subtitle={data.description || data.angle || "No description"}
        actions={
          <>
            <StatusBadge value={data.status} />
            <Button size="sm" variant="secondary" onClick={duplicate}>Duplicate</Button>
            <Button size="sm" variant="ghost" onClick={archive}>Archive</Button>
            <Button size="sm" variant="primary" onClick={() => navigate(`/approvals/${activeVideo?.id}`)} disabled={!activeVideo}>Open video review</Button>
          </>
        } />
      {msg && <div className="mb-3 rounded-lg bg-accent/10 px-3 py-2 text-sm text-accent-dark">{msg}</div>}
      <div className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <StatCard label="Current version" value={`v${data.current_version}`} />
        <StatCard label="Topic" value={data.topic || "—"} />
        <StatCard label="Format" value={data.format || "—"} />
        <StatCard label="Target" value={data.target_platform || "—"} />
        <StatCard label="Scheduled" value={data.scheduled_at ? new Date(data.scheduled_at).toLocaleString() : "—"} />
      </div>

      <div className="mb-3 flex gap-1 border-b border-ink-700/60">
        {(["script", "media", "activity"] as const).map((t) => (
          <button key={t} onClick={() => setTab(t)} className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${tab === t ? "border-accent text-accent" : "border-transparent text-ink-700/70"}`}>
            {t === "script" ? "Script" : t === "media" ? "Video & approvals" : "Production activity"}
          </button>
        ))}
      </div>

      {tab === "script" && (
        <div className="grid gap-4 lg:grid-cols-[1fr,320px]">
          <Card>
            <CardHeader className="flex items-center justify-between">
              <CardTitle>Script v{data.current_version}</CardTitle>
              <div className="flex gap-2">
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
                  <span className="text-xs font-medium text-ink-800">Scenes</span>
                  <Button size="sm" variant="ghost" onClick={() => setScenes([...scenes, { index: scenes.length + 1, title: `Scene ${scenes.length + 1}`, narration: "", duration_seconds: 5 }])}>Add scene</Button>
                </div>
                <div className="space-y-2">
                  {scenes.map((s: any, i: number) => (
                    <div key={s.id || i} className="grid gap-1 rounded-lg border border-ink-700/60 p-2 sm:grid-cols-[80px,1fr,120px] sm:items-center">
                      <TextInput value={s.title || `Scene ${i + 1}`} onChange={(e) => { const n = [...scenes]; n[i] = { ...s, title: e.target.value }; setScenes(n); }} />
                      <Textarea rows={1} value={s.narration || ""} onChange={(e) => { const n = [...scenes]; n[i] = { ...s, narration: e.target.value }; setScenes(n); }} />
                      <div className="flex gap-1">
                        <TextInput type="number" min={0} value={s.duration_seconds ?? 5} onChange={(e) => { const n = [...scenes]; n[i] = { ...s, duration_seconds: Number(e.target.value) }; setScenes(n); }} />
                        <Button size="sm" variant="danger" onClick={() => setScenes(scenes.filter((_, j) => j !== i))}>✕</Button>
                      </div>
                    </div>
                  ))}
                  {scenes.length === 0 && <div className="py-4 text-center text-xs text-ink-700/70">No scenes in this version.</div>}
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
                <p className="mt-2 text-[11px] text-ink-700/70">Regeneration creates a new production job and a new version bound to the current script/asset set. Approvals are invalidated.</p>
              </CardBody>
            </Card>
            <Card>
              <CardHeader><CardTitle>Version history</CardTitle></CardHeader>
              <CardBody>
                <ul className="space-y-1">
                  {data.versions.map((v: any) => (
                    <li key={v.id} className="flex items-center justify-between rounded-lg border border-ink-700/60 px-2 py-1 text-xs">
                      <span>v{v.version} <Badge tone={v.version === data.current_version ? "green" : "slate"}>{v.status}</Badge></span>
                      <span className="text-ink-700/70">{v.created_at ? new Date(v.created_at).toLocaleString() : ""}</span>
                    </li>
                  ))}
                </ul>
                <div className="mt-2">
                  {data.versions.filter((v: any) => v.version !== data.current_version).slice(0, 3).map((v: any) => (
                    <Button key={v.id} size="sm" variant="secondary" onClick={() => restore(v.version)}>Restore v{v.version}</Button>
                  ))}
                </div>
              </CardBody>
            </Card>
          </div>
        </div>
      )}

      {tab === "media" && (
        <div className="grid gap-3 lg:grid-cols-2">
          <Card>
            <CardHeader><CardTitle>Videos</CardTitle><Button size="sm" onClick={submitRender} disabled={renderBusy}>{renderBusy ? "Queuing..." : renderJob ? `Render (${renderJob.status})` : "Submit for production / Render"}</Button></CardHeader>
            <CardBody>
              {renderErr && <div className="mb-2 text-sm text-red-700">{renderErr}</div>}
              {renderJob && <div className="mb-2 rounded-lg bg-ink-950 p-2 text-[11px] text-emerald-200">Render job {renderJob.id} · status {renderJob.status} · scope {renderJob.scope} · <button className="underline" onClick={() => setRenderJob(null)}>dismiss</button></div>}
              {data.videos.length === 0 && <EmptyState title="No rendered video" hint="Submit the content for production to generate a video." />}
              <div className="space-y-3">
                {data.videos.map((v: any) => (
                  <div key={v.id} className="rounded-lg border border-ink-700/60 p-2">
                    <div className="mb-1 flex items-center justify-between text-xs">
                      <span>v{v.version} · <StatusBadge value={v.status} /></span>
                      <div className="flex gap-1">
                        <Button size="sm" variant="ghost" onClick={() => navigate(`/approvals/${v.id}`)}>Review</Button>
                        <a href={v.download_url || v.file_url} download className="rounded px-2 text-xs text-accent hover:underline">Download</a>
                      </div>
                    </div>
                    <VideoPlayer src={v.playback_url || v.file_url || ""} compact />
                  </div>
                ))}
              </div>
            </CardBody>
          </Card>
          <div className="space-y-3">
            <Card>
              <CardHeader><CardTitle>Approvals</CardTitle></CardHeader>
              <CardBody>
                {data.approvals.length === 0 && <EmptyState title="No approvals yet" hint="Approvals are bound to the exact video version." />}
                <ul className="space-y-2">
                  {data.approvals.map((a: any) => (
                    <li key={a.id} className="rounded-lg border border-ink-700/60 p-2 text-xs">
                      <div className="flex items-center justify-between"><StatusBadge value={a.decision} /><span className="text-ink-700/70">v{a.video_version_version}</span></div>
                      <div className="mt-1 text-ink-700/80">{a.notes || "No notes"}</div>
                      <div className="text-[11px] text-ink-700/70">{a.created_at ? new Date(a.created_at).toLocaleString() : ""}{a.invalidated_at ? " · invalidated" : ""}</div>
                    </li>
                  ))}
                </ul>
              </CardBody>
            </Card>
            <Card>
              <CardHeader><CardTitle>Publishing</CardTitle></CardHeader>
              <CardBody>
                <div className="text-xs text-ink-700/80">Status: <StatusBadge value={data.status} /></div>
                <div className="mt-1 text-xs text-ink-700/80">Published URL: {data.published_url || "—"}</div>
                <div className="mt-1 text-xs text-ink-700/80">Published at: {data.published_at ? new Date(data.published_at).toLocaleString() : "—"}</div>
              </CardBody>
            </Card>
          </div>
        </div>
      )}

      {tab === "activity" && (
        <Card>
          <CardHeader><CardTitle>Production executions</CardTitle></CardHeader>
          <CardBody>
            {data.executions.length === 0 && <EmptyState title="No executions" hint="Run the project workflow to start production." />}
            <ul className="divide-y divide-ink-700/60">
              {data.executions.map((e: any) => (
                <li key={e.id} className="flex flex-wrap items-center justify-between py-2 text-xs">
                  <span>{e.id.slice(0, 8)} · <StatusBadge value={e.status} /> · stage {e.current_stage || "—"}</span>
                  <span className="text-ink-700/70">{e.started_at ? new Date(e.started_at).toLocaleString() : ""}</span>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      )}

      <ConfirmDialog open={confirm} title="Confirm replacing approved content?" body="Saving this script creates a new version and invalidates the approval for the current video version. Publishing will be blocked until the new version is approved."
        confirmLabel="Create new version" onConfirm={() => { setConfirm(false); saveScript(); }} onCancel={() => setConfirm(false)} />
    </>
  );
}

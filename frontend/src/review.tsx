import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useNavigate } from "react-router-dom";
import { api, errorMessage } from "./api";
import {
  Badge, Button, Card, CardBody, CardHeader, CardTitle, StatusBadge, Spinner, EmptyState, ErrorState,
  PageHeader, Select, Textarea, Field, CostBadge, CostSummary, CostBreakdown, DataTable, FilterBar,
  SearchInput, Timeline, ActivityFeed, ApprovalPanel, ConfirmationDialog, MetricCard,
} from "./ui";
import { VideoPlayer } from "./VideoPlayer";
import { TimestampComments } from "./TimestampComments";
import { VersionCompare } from "./VersionCompare";

const DECISIONS = [
  { value: "approved", label: "Approve" },
  { value: "rejected", label: "Reject" },
  { value: "request_changes", label: "Request changes" },
  { value: "send_back_script", label: "Send back to script" },
  { value: "send_back_storyboard", label: "Send back to storyboard" },
  { value: "request_asset_replacement", label: "Request asset replacement" },
  { value: "request_voice_regeneration", label: "Request voice regeneration" },
  { value: "request_full_regeneration", label: "Request full regeneration" },
];

export function ApprovalCenter() {
  const [items, setItems] = useState<any[]>([]);
  const [projectId, setProjectId] = useState("");
  const [status, setStatus] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const navigate = useNavigate();

  const load = () => {
    const params = new URLSearchParams();
    if (projectId) params.set("project_id", projectId);
    if (status) params.set("status", status);
    api.get(`/api/review/queue?${params}`).then((d) => setItems(d.items || [])).catch((e) => setErr(errorMessage(e)));
  };
  useEffect(() => { load(); }, [projectId, status]);

  return (
    <>
      <PageHeader eyebrow="Review" title="Approval center" subtitle="Review generated videos, leave timestamped feedback, and approve or reject the exact version."
        actions={<Select value={projectId} onChange={(e) => setProjectId(e.target.value)} className="max-w-220"><option value="">All projects</option>{items.length === 0 && <option value="">…</option>}</Select>} />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Select value={status} onChange={(e) => setStatus(e.target.value)} className="max-w-220">
          <option value="">Any status</option>
          <option value="ready">Ready for review</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
        </Select>
        <Button variant="secondary" onClick={load}>Refresh</Button>
      </div>
      {err && <ErrorState message={err} onRetry={load} />}
      <div className="grid gap-3 xl:grid-cols-2">
        {items.length === 0 && <EmptyState title="No review items" hint="Queue items appear when videos are rendered or approval state changes." />}
        {items.map((v) => (
          <Card key={v.id}>
            <CardHeader className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <CardTitle className="truncate">{v.content_title || v.title || "Untitled"}</CardTitle>
                <div className="mt-1 text-xs text-text-muted">{v.project_name || "Project"} · v{v.version} · {v.status}</div>
              </div>
              <StatusBadge value={v.status} />
            </CardHeader>
            <CardBody>
              <div className="mb-2 aspect-video overflow-hidden rounded-lg bg-surface-inverse">
                {v.playback_url ? <video src={v.playback_url} className="h-full w-full" controls preload="metadata" /> : <div className="grid h-full place-items-center text-xs text-text-inverse">Preview unavailable</div>}
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                {v.qc_status && <Badge tone={v.qc_status === "PASSED" ? "green" : v.qc_status === "FAILED" ? "red" : "amber"}>QC {v.qc_status}</Badge>}
                {v.active_approval && <Badge tone="green">Approved v{v.active_approval.video_version ?? v.version}</Badge>}
                <span className="text-text-muted">{v.duration_seconds ? `${v.duration_seconds}s` : ""}</span>
                <CostBadge estimated={v.estimated_usd} actual={v.actual_usd} status={v.cost_status} />
              </div>
              <div className="mt-2 flex gap-2">
                <Button size="sm" onClick={() => navigate(`/approvals/${v.id}`)}>Open review</Button>
                <a href={v.stream_url || `#`} className="rounded-lg px-2 py-1 text-xs text-action hover:underline">Stream</a>
              </div>
            </CardBody>
          </Card>
        ))}
      </div>
    </>
  );
}

export function VideoReview() {
  const { videoId = "" } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState<any>(null);
  const [detail, setDetail] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [tab, setTab] = useState<"review" | "compare" | "comments">("review");
  const [confirmOpen, setConfirmOpen] = useState(false);

  const load = () => {
    api.get(`/api/videos/${videoId}`).then((d) => setData(d)).catch((e) => setErr(errorMessage(e)));
    api.get(`/api/videos/${videoId}/versions`).then((d) => d).catch(() => null);
    if (data?.content?.id) api.get(`/api/content/${data.content.id}`).then((d) => setDetail(d)).catch(() => {});
  };
  useEffect(() => { load(); // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [videoId]);
  useEffect(() => {
    if (data?.content?.id) api.get(`/api/content/${data.content.id}`).then((d) => setDetail(d)).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data?.content?.id]);

  const submit = async (decision: string, notes: string, confirmVersion?: string) => {
    setBusy(true); setMsg(null);
    try {
      await api.post(`/api/videos/${videoId}/decision`, { decision, notes: notes || undefined, confirm_version: confirmVersion });
      setMsg("Decision recorded."); load();
    } catch (e) { setMsg(errorMessage(e)); }
    finally { setBusy(false); }
  };

  if (err) return <ErrorState message={err} onRetry={load} />;
  if (!data) return <Spinner label="Loading video…" />;

  const video = data.video;
  const project = data.project;
  const content = data.content;
  const current = video;
  const versions: any[] = data.versions || [];
  const contentDetail: any = detail?.current_version || null;
  const script = contentDetail?.script_rows || contentDetail?.script || null;
  const storyboard = contentDetail?.storyboard || null;
  const assets: any[] = contentDetail?.assets || [];
  const cost = data.costs;
  const contentCost = data.content_costs;
  const active = video.active_approval;
  const previous = versions.find((v: any) => v.version === current.version - 1) || null;

  const tabs = [
    { id: "review", label: "Review" },
    { id: "compare", label: "Version comparison" },
    { id: "comments", label: "Comments" },
  ];

  return (
    <>
      <div className="mb-2 text-xs">
        <Link to="/approvals" className="text-text-muted hover:text-action">← Approval center</Link>
        <span className="mx-1 text-text-subtle">/</span>
        <Link to={`/content/${content.id}`} className="text-text-muted hover:text-action">{content.title}</Link>
      </div>

      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="mb-1 flex flex-wrap items-center gap-2">
            <StatusBadge value={video.status} />
            <Badge tone="slate">v{video.version}</Badge>
            {video.qc_status && <Badge tone={video.qc_status === "PASSED" ? "green" : video.qc_status === "FAILED" ? "red" : "amber"}>QC {video.qc_status}</Badge>}
            {active && <Badge tone="green">Approved v{active.video_version ?? video.version}</Badge>}
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-text">{video.title || content.title}</h1>
          <p className="mt-0.5 text-sm text-text-muted">{project?.name} · {content.topic || content.angle || "—"} · {video.duration_seconds ? `${video.duration_seconds}s` : "—"}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <CostBadge estimated={cost?.totals?.total_estimated_usd} actual={cost?.totals?.actual_usd} status={cost?.cost_status} />
          <Button size="sm" variant="secondary" onClick={() => navigate(`/content/${content.id}`)}>Open content</Button>
          <a href={video.download_url || `#`} download className="rounded-lg border border-border px-2.5 py-1.5 text-xs font-medium text-text hover:bg-surface-muted">Download</a>
        </div>
      </div>

      {msg && <div className="mb-3 rounded-lg border border-border bg-action-soft px-3 py-2 text-sm text-action">{msg}</div>}

      <div className="grid gap-3 lg:grid-cols-[1fr,360px]">
        <div>
          <div className="mb-2 overflow-hidden rounded-xl bg-surface-inverse">
            {video.playback_url && <VideoPlayer src={video.playback_url} title={`${video.title || content.title} v${video.version}`} />}
          </div>

          <div className="mb-3 flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium uppercase tracking-wider text-text-muted">Version</span>
            <select value={video.id} onChange={(e) => navigate(`/approvals/${e.target.value}`)}
              className="max-w-260 rounded-lg border border-border bg-surface px-2 py-1.5 text-xs text-text">
              {versions.map((v: any) => <option key={v.id} value={v.id}>v{v.version} · {v.status}{v.id === video.id ? " · current" : ""}</option>)}
            </select>
            <Badge tone="slate">{video.duration_seconds ? `${video.duration_seconds}s` : "—"}</Badge>
            {video.width && video.height && <Badge tone="slate">{video.width}×{video.height}</Badge>}
            {video.fps && <Badge tone="slate">{video.fps} fps</Badge>}
            {video.render_hash && <Badge tone="slate">hash {String(video.render_hash).slice(0, 12)}…</Badge>}
          </div>

          <div className="mb-3 flex gap-1 overflow-x-auto border-b border-border">
            {tabs.map((t) => (
              <button key={t.id} onClick={() => setTab(t.id as any)}
                className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium ${tab === t.id ? "border-action text-action" : "border-transparent text-text-muted hover:text-text"}`}>
                {t.label}
              </button>
            ))}
          </div>

          {tab === "review" && (
            <div className="grid gap-3 sm:grid-cols-2">
              <Card>
                <CardHeader><CardTitle>Video information & QC</CardTitle></CardHeader>
                <CardBody>
                  <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
                    <dt className="text-text-muted">Production status</dt><dd><StatusBadge value={video.status} /></dd>
                    <dt className="text-text-muted">QC status</dt><dd><StatusBadge value={video.qc?.status || "NOT_RUN"} /></dd>
                    <dt className="text-text-muted">Template</dt><dd>{video.template_name ? `${video.template_name} v${video.template_version ?? "?"}` : "—"}</dd>
                    <dt className="text-text-muted">Render job</dt><dd className="truncate">{video.render_job_id ? String(video.render_job_id).slice(0, 8) : "—"}</dd>
                    <dt className="text-text-muted">Created</dt><dd>{video.created_at ? new Date(video.created_at).toLocaleString() : "—"}</dd>
                    <dt className="text-text-muted">Publishing target</dt><dd>{content.target_platform || "—"}</dd>
                  </dl>
                  {video.qc?.failures?.length > 0 && (
                    <div className="mt-2 rounded-lg bg-danger-soft p-2 text-xs text-danger">{video.qc.failures.join("; ")}</div>
                  )}
                  <div className="mt-2 text-xs text-text-muted">
                    Active approval: {active ? `v${active.video_version ?? video.version} by ${active.decided_by ? "reviewer" : "none"}` : "none"}
                  </div>
                  <div className="mt-3 border-t border-border pt-2">
                    <div className="mb-1 text-xs font-medium uppercase tracking-wider text-text-muted">Assets</div>
                    {assets.length === 0 ? <div className="text-xs text-text-muted">No asset metadata on this content version.</div> : (
                      <ul className="space-y-1">
                        {assets.slice(0, 6).map((a: any) => (
                          <li key={a.id || a.file_name} className="flex items-center justify-between gap-2 text-xs">
                            <span className="truncate text-text">{a.file_name || a.name || "Asset"}</span>
                            <span className="text-text-muted">{a.license || "—"}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </CardBody>
              </Card>

              <Card>
                <CardHeader><CardTitle>Decision</CardTitle></CardHeader>
                <CardBody>
                  <ApprovalPanel video={video} onSubmit={submit} busy={busy} />
                </CardBody>
              </Card>
            </div>
          )}

          {tab === "compare" && (
            <VersionCompare current={current} previous={previous} script={script ? JSON.stringify(script) : undefined} />
          )}

          {tab === "comments" && (
            <TimestampComments videoId={video.id} versionId={video.id} comments={data.comments || []} onAdded={load} />
          )}
        </div>

        <div className="space-y-3">
          <Card>
            <CardHeader><CardTitle>Cost summary</CardTitle></CardHeader>
            <CardBody><CostSummary costs={cost} /></CardBody>
          </Card>
          <Card>
            <CardHeader><CardTitle>Content cost</CardTitle></CardHeader>
            <CardBody>
              <CostSummary costs={contentCost} compact />
              <div className="mt-2 text-xs text-text-muted">Accumulated across {contentCost?.video_versions?.length || 0} version{contentCost?.video_versions?.length === 1 ? "" : "s"}.</div>
            </CardBody>
          </Card>
          <Card>
            <CardHeader><CardTitle>Version history</CardTitle></CardHeader>
            <CardBody>
              <ul className="space-y-1">
                {versions.map((v: any) => (
                  <li key={v.id} className={`rounded-lg border px-2 py-1.5 text-xs ${v.id === video.id ? "border-action bg-action-soft" : "border-border"}`}>
                    <div className="flex items-center justify-between">
                      <button className="font-medium text-text hover:text-action" onClick={() => navigate(`/approvals/${v.id}`)}>v{v.version}</button>
                      <StatusBadge value={v.status} />
                    </div>
                    <div className="text-xs text-text-muted">{v.created_at ? new Date(v.created_at).toLocaleString() : ""}{v.is_current ? " · current" : ""}</div>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-xs text-text-muted">Each version is a separate render. Approvals never transfer to a newer version.</p>
            </CardBody>
          </Card>
          <Card>
            <CardHeader><CardTitle>Storyboard / script</CardTitle></CardHeader>
            <CardBody>
              {storyboard?.scenes?.length ? (
                <Timeline items={storyboard.scenes.map((s: any, i: number) => ({ label: s.title || `Scene ${i + 1}`, status: s.duration_seconds ? `${s.duration_seconds}s` : undefined, detail: s.visual_direction || s.narration || undefined }))} />
              ) : script?.scenes?.length ? (
                <Timeline items={script.scenes.map((s: any, i: number) => ({ label: s.title || `Scene ${i + 1}`, status: s.duration_seconds ? `${s.duration_seconds}s` : undefined, detail: s.narration || s.description || undefined }))} />
              ) : <EmptyState title="No script/storyboard" hint="The current content version has no scene data." />}
            </CardBody>
          </Card>
        </div>
      </div>
    </>
  );
}

export function ProductionQueue() {
  const navigate = useNavigate();
  const [projects, setProjects] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [execs, setExecs] = useState<any[]>([]);
  const [costs, setCosts] = useState<Record<string, any>>({});
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState("");
  const [projectFilter, setProjectFilter] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<string[]>([]);
  const [tab, setTab] = useState<"jobs" | "executions">("jobs");

  const load = async () => {
    setErr(null);
    setLoading(true);
    try {
      const [p, j] = await Promise.all([api.get("/api/projects"), api.get("/api/render-jobs?limit=200")]);
      const projectList = p.items || [];
      setProjects(projectList);
      const jobList = Array.isArray(j) ? j : j.items || [];
      setJobs(jobList);
      const ids = [...new Set(jobList.map((x: any) => x.content_id))].slice(0, 100);
      const costList = await Promise.all(ids.map((id) => api.get(`/api/costs/content/${id}`).catch(() => null)));
      setCosts(Object.fromEntries(ids.map((id, i) => [id, costList[i]])));
      const ex = await Promise.all(projectList.slice(0, 20).map((pr: any) =>
        api.get(`/api/projects/${pr.id}/workflow`).then((w) => (w.recent_executions || []).map((e: any) => ({ ...e, project: pr.name, project_id: pr.id }))).catch(() => [])
      ));
      setExecs(ex.flat().filter((e: any) => e && e.id));
    } catch (e) { setErr(errorMessage(e)); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(); }, []);

  const projectName = (id: string) => projects.find((p) => p.id === id)?.name || "—";
  const contentTitle = (id: string) => (costs[id]?.title || "Untitled content");

  const visibleJobs = jobs.filter((j) => {
    if (status && j.status !== status) return false;
    if (projectFilter && j.content_id && !projects.find((p) => p.id === j.content_id)?.id) { /* no-op */ }
    if (projectFilter) {
      const c = costs[j.content_id];
      if (String(c?.project_id || "") !== projectFilter) return false;
    }
    if (q) {
      const hay = `${contentTitle(j.content_id)} ${projectName(j.content_id)} ${j.status} ${j.qc_status || ""}`.toLowerCase();
      if (!hay.includes(q.toLowerCase())) return false;
    }
    return true;
  });

  const pageSize = 20;
  const pageCount = Math.max(1, Math.ceil(visibleJobs.length / pageSize));
  const pageRows = visibleJobs.slice((page - 1) * pageSize, page * pageSize);
  const selectedRows = pageRows.filter((j) => selected.includes(String(j.id)));

  const toggle = (id: string) => setSelected((s) => s.includes(id) ? s.filter((x) => x !== id) : [...s, id]);
  const toggleAll = () => {
    const ids = pageRows.map((j) => String(j.id));
    setSelected((s) => ids.every((id) => s.includes(id)) ? s.filter((id) => !ids.includes(id)) : Array.from(new Set([...s, ...ids])));
  };

  const failed = jobs.filter((j) => j.status === "failed").length;
  const running = jobs.filter((j) => ["queued", "running", "processing"].includes(j.status)).length;
  const actualCost = Object.values(costs).reduce((a: any, c: any) => a + Number(c?.totals?.actual_usd || 0), 0);
  const estimatedCost = Object.values(costs).reduce((a: any, c: any) => a + Number(c?.totals?.total_estimated_usd || 0), 0);

  return (
    <>
      <PageHeader eyebrow="Production" title="Production queue" subtitle="Render jobs and workflow executions across projects. Failed jobs are surfaced without warning-colour overload."
        actions={<Button variant="secondary" onClick={load}>Refresh</Button>} />

      {err && <ErrorState message={err} onRetry={load} />}

      <div className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard label="Render jobs" value={loading ? "—" : jobs.length} hint={loading ? "Loading jobs…" : `${failed} failed · ${running} active`} />
        <MetricCard label="Workflow executions" value={loading ? "—" : execs.length} hint={loading ? "Loading executions…" : "Recent project workflows"} />
        <MetricCard label="Actual cost (visible)" value={loading ? "—" : `$${actualCost.toFixed(2)}`} hint="Sum of loaded content ledgers" tone="good" />
        <MetricCard label="Estimated cost (visible)" value={loading ? "—" : `$${estimatedCost.toFixed(2)}`} hint="Estimates, not charges" />
      </div>

      <div className="mb-2 flex flex-wrap items-center gap-2">
        <div className="flex gap-1">
          <Button size="sm" variant={tab === "jobs" ? "primary" : "secondary"} onClick={() => setTab("jobs")}>Render jobs</Button>
          <Button size="sm" variant={tab === "executions" ? "primary" : "secondary"} onClick={() => setTab("executions")}>Workflow executions</Button>
        </div>
        {tab === "jobs" && <FilterBar search={q} onSearch={setQ} resultCount={visibleJobs.length} onReset={() => { setQ(""); setStatus(""); setProjectFilter(""); }}>
          <Select value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} className="max-w-180">
            <option value="">Any status</option>
            {["queued", "running", "processing", "succeeded", "failed", "cancelled"].map((s) => <option key={s} value={s}>{s}</option>)}
          </Select>
          <Select value={projectFilter} onChange={(e) => { setProjectFilter(e.target.value); setPage(1); }} className="max-w-220">
            <option value="">All projects</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        </FilterBar>}
      </div>

      {tab === "jobs" ? (
        <Card>
          <CardHeader className="flex items-center justify-between">
            <CardTitle>Render jobs</CardTitle>
            <span className="text-xs text-text-muted">{visibleJobs.length} job{visibleJobs.length === 1 ? "" : "s"} · page {page}/{pageCount}</span>
          </CardHeader>
          <CardBody className="p-0">
            {pageRows.length === 0 ? <div className="p-4"><EmptyState title="No render jobs match" hint="Submit content for production or run a project workflow." /></div> : (
              <>
                <div className="flex items-center justify-between border-b border-border bg-surface-muted/50 px-3 py-1.5 text-xs text-text-muted">
                  <label><input type="checkbox" checked={pageRows.length > 0 && selectedRows.length === pageRows.length} onChange={toggleAll} className="mr-1" /> Select page</label>
                  <span>{selected.length} selected</span>
                </div>
                <DataTable
                  density="compact"
                  rows={pageRows}
                  rowKey={(j) => String(j.id)}
                  onRowClick={() => {}}
                  empty={<EmptyState title="No render jobs" />}
                  columns={[
                    { key: "pick", label: "", render: (j: any) => <input type="checkbox" checked={selected.includes(String(j.id))} onChange={() => toggle(String(j.id))} onClick={(e) => e.stopPropagation()} /> },
                    { key: "content", label: "Content", render: (j: any) => (<div><div className="font-medium text-text">{contentTitle(j.content_id)}</div><div className="text-xs text-text-muted">{projectName(j.content_id)} · {j.scope}</div></div>) },
                    { key: "status", label: "Status", render: (j: any) => (<div className="flex items-center gap-1"><StatusBadge value={j.status} />{j.qc_status && <Badge tone={j.qc_status === "PASSED" ? "green" : j.qc_status === "FAILED" ? "red" : "amber"}>QC {j.qc_status}</Badge>}</div>) },
                    { key: "attempt", label: "Attempt", render: (j: any) => <span className="tabular-nums text-text">{j.attempt}/{j.max_attempts}</span> },
                    { key: "cost", label: "Estimated", render: (j: any) => <span className="tabular-nums text-text">${Number(costs[j.content_id]?.totals?.total_estimated_usd || 0).toFixed(2)}</span> },
                    { key: "actual", label: "Actual", render: (j: any) => <span className={`tabular-nums font-medium ${Number(costs[j.content_id]?.totals?.actual_usd || 0) > 0 ? "text-success" : "text-text-muted"}`}>${Number(costs[j.content_id]?.totals?.actual_usd || 0).toFixed(2)}</span> },
                    { key: "queued", label: "Queued", render: (j: any) => <span className="text-text-muted">{j.queued_at ? new Date(j.queued_at).toLocaleString() : "—"}</span> },
                    { key: "error", label: "Error", render: (j: any) => j.error ? <span className="max-w-220 truncate text-danger" title={j.error}>{j.error}</span> : <span className="text-text-subtle">—</span> },
                    { key: "open", label: "", align: "right", render: (j: any) => <Button size="sm" variant="ghost" onClick={(e) => { e.stopPropagation(); navigate(`/content/${j.content_id}`); }}>Open</Button> },
                  ]}
                />
              </>
            )}
          </CardBody>
        </Card>
      ) : (
        <Card>
          <CardHeader><CardTitle>Workflow executions</CardTitle></CardHeader>
          <CardBody className="p-0">
            {execs.length === 0 ? <div className="p-4"><EmptyState title="No executions recorded" hint="Run a project workflow or submit content for production." /></div> : (
              <DataTable
                density="compact"
                rows={execs}
                rowKey={(e: any) => String(e.id)}
                columns={[
                  { key: "id", label: "Execution", render: (e: any) => <span className="font-mono text-xs">{String(e.id).slice(0, 8)}</span> },
                  { key: "project", label: "Project", render: (e: any) => e.project },
                  { key: "status", label: "Status", render: (e: any) => <StatusBadge value={e.status} /> },
                  { key: "stage", label: "Current stage", render: (e: any) => e.current_stage || "—" },
                  { key: "started", label: "Started", render: (e: any) => e.started_at ? new Date(e.started_at).toLocaleString() : "—" },
                  { key: "error", label: "Error", render: (e: any) => e.error ? <span className="max-w-320 truncate text-danger" title={e.error}>{e.error}</span> : <span className="text-text-subtle">—</span> },
                ]}
              />
            )}
          </CardBody>
        </Card>
      )}

      <div className="mt-2 flex items-center justify-between text-xs text-text-muted">
        <span>Showing {pageRows.length} of {visibleJobs.length} render jobs</span>
        <div className="flex gap-1">
          <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>Previous</Button>
          <Button size="sm" variant="secondary" disabled={page >= pageCount} onClick={() => setPage((p) => Math.min(pageCount, p + 1))}>Next</Button>
        </div>
      </div>

      <ConfirmationDialog open={selected.length > 0} title={`${selected.length} render job${selected.length === 1 ? "" : "s"} selected`}
        body="Selection is local to this view. Opening content from a job keeps the full cost history and approvals intact."
        confirmLabel="Clear selection" onConfirm={() => setSelected([])} onCancel={() => setSelected([])} />
    </>
  );
}
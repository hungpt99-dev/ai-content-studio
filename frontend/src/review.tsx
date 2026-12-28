import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useNavigate } from "react-router-dom";
import { api, errorMessage } from "./api";
import { Badge, Button, Card, CardBody, CardHeader, CardTitle, StatCard, StatusBadge, Spinner, EmptyState, ErrorState, PageHeader, Select, Textarea, Field } from "./ui";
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
      <PageHeader title="Approval Center" subtitle="Review generated videos, leave timestamped feedback, and approve or reject the exact version."
        actions={<Select value={projectId} onChange={(e) => setProjectId(e.target.value)} className="max-w-xs"><option value="">All projects</option>{items.length === 0 && <option value="">…</option>}</Select>} />
      <div className="mb-3 flex gap-2">
        <Select value={status} onChange={(e) => setStatus(e.target.value)} className="max-w-xs">
          <option value="">Any status</option>
          <option value="ready">Ready for review</option>
          <option value="approved">Approved</option>
          <option value="rejected">Rejected</option>
        </Select>
        <Button variant="secondary" onClick={load}>Refresh</Button>
      </div>
      {err && <ErrorState message={err} onRetry={load} />}
      <div className="grid gap-3 lg:grid-cols-2">
        {items.length === 0 && <EmptyState title="No review items" hint="Queue items appear when videos are rendered or approval state changes." />}
        {items.map((v) => (
          <Card key={v.id}>
            <CardHeader className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <CardTitle>{v.content_title || v.title || "Untitled"}</CardTitle>
                <div className="mt-1 text-xs text-ink-700/70">{v.project_name || "Project"} · v{v.version} · {v.status}</div>
              </div>
              <StatusBadge value={v.status} />
            </CardHeader>
            <CardBody>
              <div className="mb-2 aspect-video overflow-hidden rounded-lg bg-black">
                {v.playback_url ? <video src={v.playback_url} className="h-full w-full" controls preload="metadata" /> : <div className="grid h-full place-items-center text-xs text-white/60">Preview unavailable</div>}
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                {v.qc_status && <Badge tone={v.qc_status === "PASSED" ? "green" : v.qc_status === "FAILED" ? "red" : "amber"}>QC {v.qc_status}</Badge>}
                {v.active_approval && <Badge tone="green">Approved v{v.active_approval.video_version ?? v.version}</Badge>}
                <span className="text-ink-700/70">{v.duration_seconds ? `${v.duration_seconds}s` : ""}</span>
              </div>
              <div className="mt-2 flex gap-2">
                <Button size="sm" onClick={() => navigate(`/approvals/${v.id}`)}>Open review</Button>
                <a href={v.stream_url || `#`} className="rounded-lg px-2 py-1 text-xs text-accent hover:underline">Stream</a>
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
  const [versions, setVersions] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [decision, setDecision] = useState("approved");
  const [notes, setNotes] = useState("");
  const [confirmVersion, setConfirmVersion] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [tab, setTab] = useState<"review" | "compare" | "comments">("review");

  const load = () => {
    api.get(`/api/videos/${videoId}`).then((d) => setData(d)).catch((e) => setErr(errorMessage(e)));
    api.get(`/api/videos/${videoId}/versions`).then((d) => setVersions(Array.isArray(d) ? d : d.items || d.versions || []))
      .catch(() => setVersions([]));
  };
  useEffect(() => { load(); }, [videoId]);

  const submit = async () => {
    try {
      await api.post(`/api/videos/${videoId}/decision`, {
        decision, notes: notes || undefined,
        confirm_version: decision === "request_full_regeneration" ? (confirmVersion || String(data.video.version)) : undefined,
      });
      setMsg("Decision recorded."); setNotes(""); load();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  if (err) return <ErrorState message={err} onRetry={load} />;
  if (!data) return <Spinner label="Loading video…" />;

  const video = data.video;
  const project = data.project;
  const comments: any[] = video.comments || [];
  const current = video;
  const previous = versions.find((v: any) => v.version === current.version - 1) || null;

  return (
    <>
      <div className="mb-2 text-xs"><Link to="/approvals" className="text-ink-700/70 hover:text-accent">← Approval Center</Link></div>
      <PageHeader title={video.title || data.content?.title || "Video review"} subtitle={`${project?.name || "Project"} · v${video.version} · ${video.status}`}
        actions={<StatusBadge value={video.status} />} />
      {msg && <div className="mb-3 rounded-lg bg-accent/10 px-3 py-2 text-sm text-accent-dark">{msg}</div>}
      <div className="grid gap-4 lg:grid-cols-[1fr,360px]">
        <div>
          <div className="mb-2 overflow-hidden rounded-xl2 bg-black">
            {video.playback_url && <VideoPlayer src={video.playback_url} title={video.title} />}
          </div>
          <div className="mb-3 flex flex-wrap gap-2">
            <Badge tone="blue">v{video.version}</Badge>
            <Badge tone="slate">{video.duration_seconds ? `${video.duration_seconds}s` : "—"}</Badge>
            {video.width && video.height && <Badge tone="slate">{video.width}×{video.height}</Badge>}
            <Badge tone="slate">{video.fps ? `${video.fps} fps` : "—"}</Badge>
            {video.render_hash && <Badge tone="slate">hash {video.render_hash.slice(0, 12)}…</Badge>}
            <a href={video.download_url || `#`} className="rounded-lg px-2 py-1 text-xs text-accent hover:underline">Download</a>
          </div>

          <div className="mb-3 flex gap-1 border-b border-ink-700/60">
            {(["review", "compare", "comments"] as const).map((t) => (
              <button key={t} onClick={() => setTab(t)} className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${tab === t ? "border-accent text-accent" : "border-transparent text-ink-700/70"}`}>
                {t === "review" ? "Review" : t === "compare" ? "Version comparison" : "Comments"}
              </button>
            ))}
          </div>

          {tab === "review" && (
            <div className="grid gap-3 sm:grid-cols-2">
              <Card>
                <CardHeader><CardTitle>Video information</CardTitle></CardHeader>
                <CardBody>
                  <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs">
                    <dt className="text-ink-700/70">Production status</dt><dd><StatusBadge value={video.status} /></dd>
                    <dt className="text-ink-700/70">QC status</dt><dd><StatusBadge value={video.qc?.status || "NOT_RUN"} /></dd>
                    <dt className="text-ink-700/70">Template</dt><dd>{video.template_name ? `${video.template_name} v${video.template_version ?? "?"}` : "—"}</dd>
                    <dt className="text-ink-700/70">Render job</dt><dd className="truncate">{video.render_job_id ? video.render_job_id.slice(0, 8) : "—"}</dd>
                    <dt className="text-ink-700/70">Created</dt><dd>{video.created_at ? new Date(video.created_at).toLocaleString() : "—"}</dd>
                    <dt className="text-ink-700/70">Publishing target</dt><dd>{data.content?.target_platform || "—"}</dd>
                  </dl>
                  {video.qc?.failures?.length > 0 && (
                    <div className="mt-2 rounded-lg bg-red-50 p-2 text-xs text-red-800">{video.qc.failures.join("; ")}</div>
                  )}
                  <div className="mt-2 text-xs text-ink-700/80">
                    Active approval: {video.active_approval ? `v${video.active_approval.video_version ?? video.active_approval.video_version_id?.slice(0, 8) ?? video.version} by ${video.active_approval.approver_name || "reviewer"} (${new Date(video.active_approval.created_at).toLocaleString()})` : "none"}
                  </div>
                </CardBody>
              </Card>
              <Card>
                <CardHeader><CardTitle>Decision</CardTitle></CardHeader>
                <CardBody>
                  <div className="space-y-2">
                    <Select value={decision} onChange={(e) => setDecision(e.target.value)}>
                      {DECISIONS.map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
                    </Select>
                    <Field label="Review notes"><Textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What was reviewed and why (internal note)." /></Field>
                    {decision === "request_full_regeneration" && (
                      <Field label="Confirm version to regenerate"><input value={confirmVersion} onChange={(e) => setConfirmVersion(e.target.value)} className="w-full rounded-lg border border-ink-700/70 px-2 py-1.5 text-sm" /></Field>
                    )}
                    <Button onClick={submit}>Record decision</Button>
                    <p className="text-[11px] text-ink-700/70">Approvals are bound to this exact video version. Any regeneration or script change invalidates the approval and blocks publishing.</p>
                  </div>
                </CardBody>
              </Card>
            </div>
          )}

          {tab === "compare" && (
            <VersionCompare current={current} previous={previous} script={data.content?.script ? JSON.stringify(data.content.script) : undefined} />
          )}

          {tab === "comments" && (
            <TimestampComments videoId={videoId} versionId={current.id} comments={comments} onAdded={load} />
          )}
        </div>

        <div className="space-y-3">
          <Card>
            <CardHeader><CardTitle>Version history</CardTitle></CardHeader>
            <CardBody>
              <ul className="space-y-1">
                {versions.map((v: any) => (
                  <li key={v.id} className={`rounded-lg border px-2 py-1 text-xs ${v.id === current.id ? "border-accent bg-accent/5" : "border-ink-700/60"}`}>
                    <div className="flex items-center justify-between"><span>v{v.version}</span><StatusBadge value={v.status} /></div>
                    <div className="text-[11px] text-ink-700/70">{v.created_at ? new Date(v.created_at).toLocaleString() : ""}</div>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-[11px] text-ink-700/70">Each version is a separate render. An approval never transfers to a newer version.</p>
            </CardBody>
          </Card>
          <Card>
            <CardHeader><CardTitle>Content</CardTitle></CardHeader>
            <CardBody>
              <div className="text-xs">{data.content?.title || video.title}</div>
              <div className="mt-1 text-[11px] text-ink-700/70">v{data.content?.current_version ?? video.version} · {data.content?.status || "—"}</div>
              <div className="mt-2 flex gap-2">
                <Button size="sm" variant="secondary" onClick={() => navigate(`/content/${data.content?.id || video.content_id}`)}>Open content</Button>
              </div>
            </CardBody>
          </Card>
        </div>
      </div>
    </>
  );
}

export function ProductionQueue() {
  const [projects, setProjects] = useState<any[]>([]);
  const [execs, setExecs] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);

  const load = () => {
    setErr(null);
    api.get("/api/projects").then((d) => {
      setProjects(d.items || []);
      Promise.all((d.items || []).map((p: any) =>
        api.get(`/api/projects/${p.id}/workflow`).then((w) => (w.recent_executions || []).map((e: any) => ({ ...e, project: p.name, project_id: p.id }))).catch(() => [])
      )).then((list) => setExecs(list.flat().filter((e: any) => e && e.id).map((e: any) => ({
        ...e,
        id: String(e.id),
        status: String(e.status || ""),
        project: String(e.project || ""),
        current_stage: e.current_stage || "—",
        started_at: e.started_at || null,
        error: e.error || null,
      })))).catch(() => {});
    }).catch((e) => setErr(errorMessage(e)));
  };
  useEffect(() => { load(); }, []);

  return (
    <>
      <PageHeader title="Production Queue" subtitle="Workflow executions across projects, including failures and retries." />
      {err && <ErrorState message={err} onRetry={load} />}
      <div className="mb-3 grid gap-3 sm:grid-cols-4">
        <StatCard label="Projects" value={projects.length} />
        <StatCard label="Executions" value={execs.length} />
        <StatCard label="Running" value={execs.filter((e) => e.status === "running").length} tone="warn" />
        <StatCard label="Failed" value={execs.filter((e) => e.status === "failed").length} tone="bad" />
      </div>
      <Card>
        <CardHeader><CardTitle>Workflow executions</CardTitle></CardHeader>
        <CardBody>
          {execs.length === 0 && <EmptyState title="No executions recorded" hint="Run a project workflow or submit content for production." />}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-[11px] uppercase tracking-wide text-ink-700/70">
                <th className="py-2 pr-3">Execution</th><th className="py-2 pr-3">Project</th><th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3">Current stage</th><th className="py-2 pr-3">Started</th><th className="py-2">Error</th>
              </tr></thead>
              <tbody>
                {execs.map((e) => (
                  <tr key={e.id} className="border-t border-ink-700/60">
                    <td className="py-2 pr-3 font-mono text-xs">{e.id.slice(0, 8)}</td>
                    <td className="py-2 pr-3">{e.project}</td>
                    <td className="py-2 pr-3"><StatusBadge value={e.status} /></td>
                    <td className="py-2 pr-3">{e.current_stage || "—"}</td>
                    <td className="py-2 pr-3 text-xs">{e.started_at ? new Date(e.started_at).toLocaleString() : "—"}</td>
                    <td className="py-2 pr-3 text-xs text-red-700">{e.error || "—"}</td>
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

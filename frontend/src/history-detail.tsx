import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, errorMessage } from "./api";
import { Badge, Button, Card, CardBody, CardHeader, CardTitle, DataTable, MetricCard, StatusBadge, LoadingState, EmptyState } from "./ui";

export function HistoryDetail() {
  const { runId } = useParams();
  const navigate = useNavigate();
  const [run, setRun] = useState<any>(null);
  const [job, setJob] = useState<any>(null);
  const [content, setContent] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    if (!runId) return;
    let active = true;
    setLoading(true);
    setErr(null);
    (async () => {
      try {
        const r = await api.get(`/api/test-studio/runs/${runId}`);
        if (!active) return;
        setRun(r);
        if (r.render_job_id) {
          try { setJob(await api.get(`/api/render-jobs/${r.render_job_id}`)); } catch { /* job detail optional */ }
        }
        if (r.content_id) {
          try { setContent(await api.get(`/api/content/${r.content_id}`)); } catch { /* content summary is enough */ }
        }
      } catch (e) {
        if (active) setErr(errorMessage(e));
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => { active = false; };
  }, [runId]);

  const del = async () => {
    if (!run || !window.confirm(`Delete test run ${String(run.id).slice(0, 8)} and its content/video/media? This cannot be undone.`)) return;
    setDeleting(true);
    try {
      await api.delete(`/api/test-studio/runs/${run.id}`);
      navigate("/test-studio");
    } catch (e) {
      setErr(errorMessage(e));
      setDeleting(false);
    }
  };

  if (loading) return <LoadingState label="Loading test run…" rows={6} />;
  if (err || !run) {
    return (
      <EmptyState
        title="Test run not found"
        hint={err || "This run may have been deleted."}
        action={<Button onClick={() => navigate("/test-studio")}>Back to Test Studio</Button>}
      />
    );
  }

  const script = content?.script || content?.current_version?.script_rows || content?.current_version?.script;
  const scriptObj: any = Array.isArray(script) ? { scenes: script } : script;
  const scenes: any[] = scriptObj?.scenes || [];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <Link to="/test-studio" className="text-xs text-action hover:underline">← Back to Test Studio</Link>
          <h1 className="mt-1 text-xl font-semibold text-text">Test run {String(run.id).slice(0, 8)}</h1>
          <div className="text-xs text-text-muted">{run.name} · {run.execution_mode} · {run.status}</div>
        </div>
        <div className="flex gap-1">
          <Button variant="secondary" onClick={() => navigate("/test-studio")}>Back to history</Button>
          <Button variant="danger" onClick={del} disabled={deleting || run.status === "running"}>{deleting ? "Deleting…" : "Delete run"}</Button>
        </div>
      </div>

      <Card>
        <CardHeader className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle>Run summary</CardTitle>
          <Badge tone={run.status === "succeeded" ? "green" : run.status === "failed" ? "red" : "amber"}>{run.status}</Badge>
        </CardHeader>
        <CardBody className="space-y-2 text-xs text-text-muted">
          <div className="grid gap-2 sm:grid-cols-4">
            <MetricCard label="Estimated" value={`$${Number(run.estimated_total_usd || 0).toFixed(4)}`} />
            <MetricCard label="Actual" value={`$${Number(run.totals?.actual_usd || 0).toFixed(4)}`} hint={run.cost_status} />
            <MetricCard label="Pending" value={`$${Number(run.totals?.pending_usd || 0).toFixed(4)}`} />
            <MetricCard label="Events" value={run.totals?.event_count ?? 0} />
          </div>
          <div>Content: {run.content ? `${run.content.title} · v${run.content.current_version} · is_test: ${String(run.content.is_test)}` : "—"}</div>
          <div>Video: {run.video ? `v${run.video.version} · ${run.video.status}${run.video.duration_seconds ? ` · ${run.video.duration_seconds}s` : ""}` : "—"}</div>
          {job && <div>Render job: {job.status}{job.progress != null ? ` · ${job.progress}%` : ""} · attempt {job.attempt ?? "—"}{job.error ? ` · ${job.error}` : ""}</div>}
          {run.budget_check && <div>Budget check: blocked={String(Boolean(run.budget_check.blocked))} · highest level={run.budget_check.highest_level || "ok"}</div>}
        </CardBody>
      </Card>

      {run.video && (
        <Card>
          <CardHeader><CardTitle>Rendered video</CardTitle></CardHeader>
          <CardBody className="space-y-2">
            <div className="overflow-hidden rounded-lg bg-surface-inverse">
              <video src={`/api/videos/${run.video.id}/stream`} controls className="aspect-video w-full" />
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs text-text-muted">
              <Badge tone="slate">v{run.video.version}</Badge>
              <Badge tone={run.video.status === "ready" ? "green" : "amber"}>{run.video.status}</Badge>
              {run.video.duration_seconds && <span>{run.video.duration_seconds}s</span>}
              {run.video.width && <span>{run.video.width}×{run.video.height}</span>}
              <Button size="sm" variant="secondary" onClick={() => navigate(`/approvals/${run.video.id}`)}>Open review</Button>
            </div>
          </CardBody>
        </Card>
      )}

      {run.content && (
        <Card>
          <CardHeader className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle>Test content</CardTitle>
            <div className="flex gap-1"><Badge tone="amber">test draft</Badge><Badge tone="slate">v{run.content.current_version}</Badge></div>
          </CardHeader>
          <CardBody className="space-y-2 text-xs text-text-muted">
            <div className="font-medium text-text">{content?.title || run.content.title}</div>
            <div>Status: {content?.status || run.content.status} · is_test: {String(run.content.is_test)}</div>
            {scriptObj?.hook && <div><strong>Hook:</strong> {scriptObj.hook}</div>}
            {scenes.length > 0 && (
              <ol className="list-decimal pl-4 space-y-1">
                {scenes.map((s: any, i: number) => (
                  <li key={i}><span className="font-medium text-text">{s.title || `Scene ${i + 1}`}:</span> {s.narration || "—"}</li>
                ))}
              </ol>
            )}
            {!scriptObj && <div className="text-text-muted">Script is not available yet.</div>}
            <Link to={`/content/${run.content.id}`} className="text-action hover:underline">Open content</Link>
          </CardBody>
        </Card>
      )}

      <div>
        <div className="mb-1 text-xs font-medium text-text">Steps</div>
        <DataTable
          density="compact"
          rows={run.steps || []}
          rowKey={(s: any) => String(s.step_index)}
          columns={[
            { key: "i", label: "#", render: (s: any) => s.step_index },
            { key: "name", label: "Step", render: (s: any) => <span className="font-medium text-text">{s.name}</span> },
            { key: "status", label: "Status", render: (s: any) => <StatusBadge value={s.status} /> },
            { key: "ms", label: "ms", render: (s: any) => s.duration_ms ?? "—" },
            { key: "error", label: "Error", render: (s: any) => s.error ? <span className="text-danger">{s.error}</span> : <span className="text-text-subtle">—</span> },
          ]}
        />
      </div>

      <div>
        <div className="mb-1 text-xs font-medium text-text">Cost events</div>
        <DataTable
          density="compact"
          rows={run.cost_events || []}
          rowKey={(e: any) => e.id}
          columns={[
            { key: "stage", label: "Stage", render: (e: any) => e.stage },
            { key: "amount", label: "Amount", render: (e: any) => <span className="tabular-nums font-medium">${Number(e.amount_usd || 0).toFixed(4)}</span> },
            { key: "type", label: "Type", render: (e: any) => <Badge tone={e.is_estimated ? "amber" : e.is_actual ? "green" : "slate"}>{e.is_estimated ? "ESTIMATED" : e.is_actual ? "ACTUAL" : e.status}</Badge> },
            { key: "source", label: "Source", render: (e: any) => <span className="text-text-muted">{e.source}</span> },
            { key: "when", label: "When", render: (e: any) => e.occurred_at ? new Date(e.occurred_at).toLocaleString() : "—" },
          ]}
        />
      </div>
    </div>
  );
}
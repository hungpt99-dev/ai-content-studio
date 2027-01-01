import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertTriangle, ChevronRight, Circle, Clock, Coins, ExternalLink, Loader2, RotateCcw, Square,
} from "lucide-react";
import { api, errorMessage, ApiError } from "./api";
import {
  useContentCost,
  useContentTitles,
  useProductionRun,
  useProductionRuns,
  useProjects,
  type ProductionRun,
  type RunStage,
} from "./studio-data";
import {
  Badge, Button, Card, CardBody, CardHeader, CardTitle, DataTable, EmptyState, ErrorState,
  FilterBar, LoadingState, PageHeader, Select, StatCard, StatusBadge,
} from "./ui";

const RUNNING_STATUSES = ["queued", "running", "processing", "paused"];
const FAILED_STATUSES = ["failed", "cancelled", "canceled"];

const shortId = (id?: string | null) => (id ? String(id).slice(0, 8) : "—");

const money = (n?: number | null) => (n == null ? "—" : `$${Number(n).toFixed(2)}`);

const fmtDuration = (ms?: number | null) => {
  if (ms == null) return "—";
  const n = Number(ms);
  if (!Number.isFinite(n)) return "—";
  if (n >= 60_000) return `${(n / 60_000).toFixed(1)}m`;
  if (n >= 1_000) return `${(n / 1000).toFixed(1)}s`;
  return `${Math.round(n)}ms`;
};

const when = (iso?: string | null) => (iso ? new Date(iso).toLocaleString() : "—");

const dotClass = (status: string) => {
  const s = status.toLowerCase();
  if (["succeeded", "completed", "success", "approved", "published"].includes(s)) return "bg-success border-success";
  if (["failed", "error"].includes(s)) return "bg-danger border-danger";
  if (["running", "processing", "queued"].includes(s)) return "bg-action border-action";
  if (["cancelled", "canceled"].includes(s)) return "bg-neutral border-border";
  return "bg-surface-muted border-border";
};

function runDuration(run: ProductionRun) {
  if (run.duration_ms != null) return run.duration_ms;
  return (run.stages ?? []).reduce((sum, s) => sum + (s.duration_ms ?? 0), 0);
}

function RunDiagram({ run }: { run: ProductionRun }) {
  const stages = run.stages ?? [];
  if (stages.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-border bg-surface-muted/40 p-4 text-xs text-text-muted">
        <div className="flex items-start gap-2">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
          <div>
            <div className="font-medium text-text">No step telemetry returned for this run</div>
            <div className="mt-1">
              The backend did not include stages for this run, so the n8n-style diagram cannot be drawn
              without inventing steps. Run-level facts are still shown below.
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div>
      <div className="mb-2 rounded-lg border border-border bg-surface-muted/40 p-3">
        <div className="text-xs font-semibold uppercase tracking-wide text-text-muted">Run</div>
        <div className="mt-0.5 flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium text-text">{run.workflow_name || "Workflow execution"}</span>
          <StatusBadge value={run.status} />
          <span className="font-mono text-xs text-text-muted">{shortId(run.id)}</span>
        </div>
        <div className="mt-1 text-xs text-text-muted">
          {run.trigger_type ?? "manual"} · started {when(run.started_at)} · duration {fmtDuration(runDuration(run))}
        </div>
      </div>
      <ol className="ml-2 border-l border-border" aria-label="Run steps">
        {stages.map((s, i) => (
          <li key={`${s.key}-${i}`} className="relative pb-3 pl-5 last:pb-0">
            <span
              className={`absolute -left-[9px] top-1.5 h-3.5 w-3.5 rounded-full border-2 ${dotClass(s.status)}`}
              aria-hidden="true"
            />
            <div
              className="rounded-lg border border-border bg-surface p-3"
              aria-label={`Step ${i + 1}: ${s.name}, ${s.status}, ${fmtDuration(s.duration_ms)}`}
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold text-text-muted">Step {i + 1}</span>
                <span className="text-sm font-medium text-text">{s.name}</span>
                <StatusBadge value={s.status} />
                {s.attempt != null && s.attempt > 1 && <Badge tone="amber">attempt {s.attempt}</Badge>}
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-text-muted">
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5" aria-hidden="true" />
                  {fmtDuration(s.duration_ms)}
                </span>
                <span className="inline-flex items-center gap-1">
                  <Coins className="h-3.5 w-3.5" aria-hidden="true" />
                  {money(s.cost_usd)}
                </span>
                {s.started_at && <span>{when(s.started_at)}</span>}
              </div>
              {s.error && (
                <div className="mt-2 rounded-md bg-danger-soft px-2 py-1.5 text-xs text-danger">{s.error}</div>
              )}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

function RunActions({ run, onChanged }: { run: ProductionRun; onChanged: () => void }) {
  const [busy, setBusy] = useState<"retry" | "cancel" | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [unavailable, setUnavailable] = useState(false);

  const canRetry = FAILED_STATUSES.includes(run.status.toLowerCase());
  const canCancel = RUNNING_STATUSES.includes(run.status.toLowerCase());
  const endpointAvailable = run.source === "production-runs";

  const call = async (kind: "retry" | "cancel") => {
    if (!endpointAvailable) return;
    setBusy(kind);
    setMessage(null);
    setUnavailable(false);
    try {
      await api.post(`/api/production/runs/${run.id}/${kind}`);
      setMessage(
        kind === "retry"
          ? "Retry requested. A new execution is created when the worker picks it up."
          : "Cancel requested. The run should stop at its next checkpoint.",
      );
      onChanged();
    } catch (e) {
      if (e instanceof ApiError && (e.status === 404 || e.status === 405 || e.status === 501)) {
        setUnavailable(true);
        setMessage(
          `This backend does not expose /api/production/runs/${run.id}/${kind}. Nothing was changed and no success is reported.`,
        );
      } else {
        setMessage(errorMessage(e));
      }
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between gap-2">
        <CardTitle>Run actions</CardTitle>
        <span className="text-xs text-text-muted">
          {endpointAvailable ? "Calls /api/production/runs/{id}/retry and /cancel" : "Action endpoint not exposed"}
        </span>
      </CardHeader>
      <CardBody>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="primary"
            disabled={!endpointAvailable || !canRetry || busy !== null}
            title={
              !endpointAvailable
                ? "The production run action endpoint is not implemented by this backend."
                : !canRetry
                  ? "This run is not in a retryable state."
                  : undefined
            }
            onClick={() => call("retry")}
          >
            {busy === "retry" ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Retrying…
              </>
            ) : (
              <>
                <RotateCcw className="h-4 w-4" aria-hidden="true" /> Retry
              </>
            )}
          </Button>
          <Button
            size="sm"
            variant="danger"
            disabled={!endpointAvailable || !canCancel || busy !== null}
            title={
              !endpointAvailable
                ? "The production run action endpoint is not implemented by this backend."
                : !canCancel
                  ? "This run is not running and cannot be cancelled."
                  : undefined
            }
            onClick={() => call("cancel")}
          >
            {busy === "cancel" ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Cancelling…
              </>
            ) : (
              <>
                <Square className="h-4 w-4" aria-hidden="true" /> Cancel
              </>
            )}
          </Button>
          {!endpointAvailable && (
            <span className="text-xs text-text-muted">
              Disabled because this run was loaded from workflow executions, not /api/production/runs.
            </span>
          )}
        </div>

        {unavailable && (
          <div role="alert" className="mt-3 rounded-lg border border-warning bg-warning-soft p-3 text-xs text-warning">
            <div className="font-medium">Run actions unavailable</div>
            <div className="mt-1">{message}</div>
          </div>
        )}
        {!unavailable && message && (
          <div className="mt-3 rounded-lg border border-border bg-surface-muted/40 p-3 text-xs text-text-muted">
            {message}
          </div>
        )}
        {!endpointAvailable && (
          <div className="mt-3 rounded-lg border border-border bg-surface-muted/40 p-3 text-xs text-text-muted">
            The documented endpoints <code className="font-mono">/api/production/runs/{run.id}/retry</code> and{" "}
            <code className="font-mono">/api/production/runs/{run.id}/cancel</code> are not implemented by this
            backend, so both buttons are disabled. No request is fabricated and no success is shown.
          </div>
        )}
      </CardBody>
    </Card>
  );
}

export function RunsList() {
  const runsQuery = useProductionRuns();
  const titlesQuery = useContentTitles();
  const projectsQuery = useProjects();
  const navigate = useNavigate();
  const [status, setStatus] = useState("");
  const [projectFilter, setProjectFilter] = useState("");
  const [q, setQ] = useState("");

  const titles = titlesQuery.data ?? {};
  const projects = projectsQuery.data ?? [];
  const all = runsQuery.data?.items ?? [];
  const source = runsQuery.data?.source;

  const visible = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return all.filter((r) => {
      if (status && r.status.toLowerCase() !== status.toLowerCase()) return false;
      if (projectFilter && (r.project_id ?? "") !== projectFilter) return false;
      if (needle) {
        const hay = [
          r.id,
          r.content_title,
          titles[r.content_id],
          r.workflow_name,
          r.project_name,
          r.status,
          r.error,
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      return true;
    });
  }, [all, status, projectFilter, q, titles]);

  const active = all.filter((r) => RUNNING_STATUSES.includes(r.status.toLowerCase())).length;
  const failed = all.filter((r) => FAILED_STATUSES.includes(r.status.toLowerCase())).length;
  const costTotal = all.reduce((sum, r) => sum + (r.cost_usd ?? 0), 0);
  const hasCosts = all.some((r) => r.cost_usd != null);

  return (
    <>
      <PageHeader
        eyebrow="Production"
        title="Runs"
        subtitle="Workflow executions and production runs with step status, duration, errors and cost."
        actions={
          <Button variant="secondary" onClick={() => runsQuery.refetch()} disabled={runsQuery.isLoading}>
            <Circle className="h-4 w-4" aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      {runsQuery.data?.source === "workflow-executions" && (
        <div role="alert" className="mb-3 rounded-lg border border-warning bg-warning-soft px-3 py-2 text-xs text-warning">
          <strong className="font-medium">Fallback source:</strong> this backend does not expose{" "}
          <code className="font-mono">/api/production/runs</code>, so runs are read from{" "}
          <code className="font-mono">/api/projects/{"{id}"}/workflow</code> executions. Run-level retry/cancel
          through the documented production endpoints is unavailable.
        </div>
      )}

      <div className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Runs loaded" value={runsQuery.isLoading ? "—" : all.length} hint="From the run source" />
        <StatCard label="Active" value={runsQuery.isLoading ? "—" : active} hint="Queued, running or paused" />
        <StatCard label="Failed / cancelled" value={runsQuery.isLoading ? "—" : failed} hint="Terminal failures and cancellations" />
        <StatCard
          label="Run cost"
          value={runsQuery.isLoading || !hasCosts ? "—" : money(costTotal)}
          hint={hasCosts ? "Sum of run cost fields" : all.length === 0 ? "No runs yet" : "Cost not available"}
          tone={hasCosts ? "good" : "default"}
        />
      </div>

      {runsQuery.isLoading ? (
        <Card>
          <CardHeader><CardTitle>Runs</CardTitle></CardHeader>
          <CardBody className="p-0">
            <LoadingState label="Loading runs" rows={6} />
          </CardBody>
        </Card>
      ) : runsQuery.isError ? (
        <Card>
          <CardHeader><CardTitle>Runs</CardTitle></CardHeader>
          <CardBody className="p-4">
            <ErrorState message={errorMessage(runsQuery.error)} onRetry={() => runsQuery.refetch()} />
          </CardBody>
        </Card>
      ) : (
        <>
          <FilterBar
            search={q}
            onSearch={setQ}
            resultCount={visible.length}
            onReset={() => { setQ(""); setStatus(""); setProjectFilter(""); }}
          >
            <Select value={status} onChange={(e) => setStatus(e.target.value)} className="max-w-180">
              <option value="">Any status</option>
              {["queued", "running", "processing", "paused", "succeeded", "failed", "cancelled", "canceled"].map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </Select>
            <Select value={projectFilter} onChange={(e) => setProjectFilter(e.target.value)} className="max-w-220">
              <option value="">All projects</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </Select>
          </FilterBar>

          <Card>
            <CardHeader className="flex items-center justify-between">
              <CardTitle>Runs</CardTitle>
              <span className="text-xs text-text-muted">
                {visible.length} of {all.length} loaded · filters apply locally
              </span>
            </CardHeader>
            <CardBody className="p-0">
              {visible.length === 0 ? (
                <div className="p-4">
                  <EmptyState
                    title={all.length === 0 ? "No runs yet" : "No runs match these filters"}
                    hint={
                      all.length === 0
                        ? "Runs appear when a workflow executes or content enters production."
                        : "Clear the filters to see every loaded run."
                    }
                  />
                </div>
              ) : (
                <DataTable
                  density="compact"
                  rows={visible}
                  rowKey={(r) => r.id}
                  onRowClick={(r) => navigate(`/runs/${r.id}`)}
                  empty={<EmptyState title="No runs" />}
                  columns={[
                    {
                      key: "run",
                      label: "Run",
                      render: (r: ProductionRun) => (
                        <div>
                          <div className="font-medium text-text">
                            {r.content_title || titles[r.content_id] || `Run ${shortId(r.id)}`}
                          </div>
                          <div className="font-mono text-xs text-text-muted">{shortId(r.id)} · {r.trigger_type ?? "manual"}</div>
                        </div>
                      ),
                    },
                    { key: "workflow", label: "Workflow", render: (r: ProductionRun) => r.workflow_name || "—" },
                    { key: "project", label: "Project", render: (r: ProductionRun) => r.project_name || "—" },
                    { key: "status", label: "Status", render: (r: ProductionRun) => <StatusBadge value={r.status} /> },
                    { key: "started", label: "Started", render: (r: ProductionRun) => when(r.started_at) },
                    {
                      key: "duration",
                      label: "Duration",
                      align: "right",
                      render: (r: ProductionRun) => <span className="tabular-nums">{fmtDuration(r.duration_ms)}</span>,
                    },
                    {
                      key: "cost",
                      label: "Cost",
                      align: "right",
                      render: (r: ProductionRun) => <span className="tabular-nums">{money(r.cost_usd)}</span>,
                    },
                    {
                      key: "error",
                      label: "Error",
                      render: (r: ProductionRun) =>
                        r.error ? (
                          <span className="max-w-220 truncate text-danger" title={r.error}>{r.error}</span>
                        ) : (
                          <span className="text-text-subtle">—</span>
                        ),
                    },
                    {
                      key: "open",
                      label: "",
                      align: "right",
                      render: (r: ProductionRun) => (
                        <Button size="sm" variant="ghost" onClick={(e) => { e.stopPropagation(); navigate(`/runs/${r.id}`); }}>
                          Open
                        </Button>
                      ),
                    },
                  ]}
                />
              )}
            </CardBody>
          </Card>
          <p className="mt-2 text-xs text-text-muted">
            {source === "workflow-executions"
              ? "Counts come from the workflow-execution fallback and are not API totals."
              : "Counts are for the loaded page; API totals are not filtered per query."}
          </p>
        </>
      )}
    </>
  );
}

export function RunDetail() {
  const { runId } = useParams<{ runId: string }>();
  const navigate = useNavigate();
  const runQuery = useProductionRun(runId);
  const titlesQuery = useContentTitles();
  const contentCost = useContentCost(runQuery.data?.content_id ?? undefined);
  const run = runQuery.data;
  const titles = titlesQuery.data ?? {};
  const contentTitle = run?.content_title || (run?.content_id ? titles[run.content_id] : undefined);

  if (runQuery.isLoading) {
    return (
      <>
        <PageHeader title="Run" subtitle="Loading run details…" />
        <LoadingState label="Loading run" rows={6} />
      </>
    );
  }

  if (runQuery.isError || !run) {
    return (
      <>
        <PageHeader title="Run" subtitle="This run could not be loaded." />
        <ErrorState message={errorMessage(runQuery.error)} onRetry={() => runQuery.refetch()} />
        <Button variant="ghost" size="sm" className="mt-3" onClick={() => navigate("/runs")}>
          Back to runs
        </Button>
      </>
    );
  }

  const runCost = run.cost_usd ?? contentCost.data?.totals?.actual_usd ?? null;
  const stages = run.stages ?? [];
  const allStageCostsMissing = stages.length > 0 && stages.every((s) => s.cost_usd == null);
  const hasError = Boolean(run.error || stages.some((s) => s.error));

  return (
    <>
      <button
        type="button"
        onClick={() => navigate("/runs")}
        className="mb-3 inline-flex items-center gap-1 text-xs font-medium text-text-muted hover:text-text"
      >
        <ChevronRight className="h-3.5 w-3.5 rotate-180" aria-hidden="true" /> Back to runs
      </button>

      <PageHeader
        eyebrow="Run detail"
        title={run.content_title || contentTitle || `Run ${shortId(run.id)}`}
        subtitle={run.workflow_name || "Workflow execution"}
        actions={
          <>
            {run.content_id && (
              <Button size="sm" variant="secondary" onClick={() => navigate(`/content/${run.content_id}`)}>
                <ExternalLink className="h-4 w-4" aria-hidden="true" /> Open content
              </Button>
            )}
            <StatusBadge value={run.status} />
          </>
        }
      />

      {run.source === "workflow-executions" && (
        <div role="alert" className="mb-3 rounded-lg border border-warning bg-warning-soft px-3 py-2 text-xs text-warning">
          <strong className="font-medium">Fallback source:</strong> this run was loaded from{" "}
          <code className="font-mono">/api/workflow-executions/{run.id}</code> because the dedicated production
          run endpoint is not exposed. Retry/cancel through the documented production endpoints is unavailable.
        </div>
      )}

      <div className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Status" value={<StatusBadge value={run.status} />} hint={run.trigger_type ?? "manual trigger"} />
        <StatCard label="Duration" value={fmtDuration(runDuration(run))} hint={run.started_at ? `Started ${when(run.started_at)}` : "Start time not exposed"} />
        <StatCard label="Cost" value={money(runCost)} hint="Run or content ledger actual" tone={runCost != null && runCost > 0 ? "good" : "default"} />
        <StatCard label="Steps" value={stages.length ? stages.length : "—"} hint={stages.length ? "Returned by the run payload" : "No step telemetry"} />
      </div>

      <div className="mb-3 grid gap-3 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Card>
          <CardHeader className="flex items-center justify-between">
            <CardTitle>Execution diagram</CardTitle>
            <span className="text-xs text-text-muted">Read-only</span>
          </CardHeader>
          <CardBody>
            <RunDiagram run={run} />
          </CardBody>
        </Card>

        <div className="space-y-3">
          <Card>
            <CardHeader><CardTitle>Run facts</CardTitle></CardHeader>
            <CardBody>
              <dl className="space-y-2 text-xs">
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="text-text-muted">Run ID</dt>
                  <dd className="font-mono text-right">{run.id}</dd>
                </div>
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="text-text-muted">Workflow</dt>
                  <dd className="text-right">{run.workflow_name || "—"}</dd>
                </div>
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="text-text-muted">Workflow version</dt>
                  <dd className="text-right">{run.workflow_version ?? "—"}</dd>
                </div>
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="text-text-muted">Content</dt>
                  <dd className="text-right">{contentTitle || shortId(run.content_id)}</dd>
                </div>
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="text-text-muted">Project</dt>
                  <dd className="text-right">{run.project_name || "—"}</dd>
                </div>
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="text-text-muted">Trigger</dt>
                  <dd className="text-right">{run.trigger_type ?? "—"}</dd>
                </div>
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="text-text-muted">Started</dt>
                  <dd className="text-right">{when(run.started_at)}</dd>
                </div>
                <div className="flex items-baseline justify-between gap-3">
                  <dt className="text-text-muted">Finished</dt>
                  <dd className="text-right">{when(run.finished_at)}</dd>
                </div>
                {run.error && (
                  <div className="border-t border-border pt-2">
                    <dt className="text-text-muted">Run error</dt>
                    <dd className="mt-1 break-words text-danger">{run.error}</dd>
                  </div>
                )}
              </dl>
            </CardBody>
          </Card>

          <RunActions run={run} onChanged={() => runQuery.refetch()} />
        </div>
      </div>

      <Card>
        <CardHeader className="flex items-center justify-between">
          <CardTitle>Steps</CardTitle>
          <span className="text-xs text-text-muted">{stages.length} step{stages.length === 1 ? "" : "s"}</span>
        </CardHeader>
        <CardBody className="p-0">
          {stages.length === 0 ? (
            <div className="p-4">
              <EmptyState
                title="No step rows returned"
                hint="The backend did not include stage telemetry for this run. Retry/cancel still follow the production endpoint if this build exposes it."
              />
            </div>
          ) : (
            <>
              <DataTable
                density="compact"
                rows={stages}
                rowKey={(s: RunStage) => s.key}
                empty={<EmptyState title="No steps" />}
                columns={[
                  { key: "step", label: "Step", render: (_s: RunStage, i: number) => <span className="tabular-nums text-text-muted">{i + 1}</span> },
                  { key: "name", label: "Stage", render: (s: RunStage) => (
                    <div>
                      <div className="font-medium text-text">{s.name}</div>
                      <div className="font-mono text-xs text-text-muted">{s.key || "—"}</div>
                    </div>
                  ) },
                  { key: "status", label: "Status", render: (s: RunStage) => <StatusBadge value={s.status} /> },
                  { key: "attempt", label: "Attempt", render: (s: RunStage) => <span className="tabular-nums">{s.attempt ?? 1}</span> },
                  { key: "duration", label: "Duration", align: "right", render: (s: RunStage) => <span className="tabular-nums">{fmtDuration(s.duration_ms)}</span> },
                  { key: "started", label: "Started", render: (s: RunStage) => when(s.started_at) },
                  { key: "cost", label: "Cost", align: "right", render: (s: RunStage) => <span className="tabular-nums">{money(s.cost_usd)}</span> },
                  {
                    key: "error",
                    label: "Error",
                    render: (s: RunStage) =>
                      s.error ? (
                        <span className="max-w-220 truncate text-danger" title={s.error}>{s.error}</span>
                      ) : (
                        <span className="text-text-subtle">—</span>
                      ),
                  },
                ]}
              />
              {allStageCostsMissing && (
                <p className="border-t border-border px-3 py-2 text-xs text-text-muted">
                  Per-stage cost is not included in this run payload; the total above comes from the content ledger.
                </p>
              )}
            </>
          )}
        </CardBody>
      </Card>

      {hasError && (
        <div role="alert" className="mt-3 rounded-lg border border-danger bg-danger-soft p-3 text-xs text-danger">
          <div className="font-medium">This run has errors</div>
          <div className="mt-1">
            {run.error ?? stages.find((s) => s.error)?.error ?? "One or more steps failed."}
          </div>
        </div>
      )}
    </>
  );
}
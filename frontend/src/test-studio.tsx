import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, errorMessage } from "./api";
import {
  Badge, Button, Card, CardBody, CardHeader, CardTitle, PageHeader, Select, TextInput, Textarea, Field, Tabs,
  StatusBadge, CostBadge, CostSummary, CostBreakdown, CostChart, DataTable, MetricCard, EmptyState,
  ErrorState, Spinner, LoadingState, ConfirmDialog,
} from "./ui";

const STEPS = [
  { id: 1, label: "Project", short: "1" },
  { id: 2, label: "Content", short: "2" },
  { id: 3, label: "AI settings", short: "3" },
  { id: 4, label: "Media settings", short: "4" },
  { id: 5, label: "Voice settings", short: "5" },
  { id: 6, label: "Video settings", short: "6" },
  { id: 7, label: "Budget & execute", short: "7" },
];

const clone = (v: any) => JSON.parse(JSON.stringify(v));
const getPath = (obj: any, path: string[]) => path.reduce((a: any, k: string) => (a == null ? undefined : a[k]), obj);
const setPath = (obj: any, path: string[], value: any) => {
  const out = clone(obj);
  let cur = out;
  path.slice(0, -1).forEach((k) => { cur = cur[k] = cur[k] ?? {}; });
  cur[path[path.length - 1]] = value;
  return out;
};
const eq = (a: any, b: any) => JSON.stringify(a) === JSON.stringify(b);
const override = (base: any, next: any, path: string[]) => !eq(getPath(base, path), getPath(next, path));

function OverrideBadge({ isOver }: { isOver: boolean }) {
  return isOver ? <Badge tone="amber">Test override</Badge> : <Badge tone="slate">Project default</Badge>;
}

function ResetButton({ onClick }: { onClick: () => void }) {
  return <Button size="sm" variant="ghost" onClick={onClick}>Reset to default</Button>;
}

export function TestStudio() {
  const [projects, setProjects] = useState<any[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [projectsError, setProjectsError] = useState<string | null>(null);
  const bootstrapped = useRef(false);
  const [projectId, setProjectId] = useState("");
  const [defaults, setDefaults] = useState<any>(null);
  const [cfgDefaults, setCfgDefaults] = useState<any>(null);
  const [cfg, setCfg] = useState<any>(null);
  const [step, setStep] = useState(1);
  const [ideas, setIdeas] = useState<any[]>([]);
  const [ideaLoading, setIdeaLoading] = useState(false);
  const navigate = useNavigate();
  const [run, setRun] = useState<any>(null);
  const [job, setJob] = useState<any>(null);
  const [contentDetail, setContentDetail] = useState<any>(null);
  const [history, setHistory] = useState<any[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [historyLoading, setHistoryLoading] = useState(false);
  const [estimate, setEstimate] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"dry_run" | "full_render">("dry_run");
  const [confirmOver, setConfirmOver] = useState(false);
  const [promoteOpen, setPromoteOpen] = useState(false);
  const [changelog, setChangelog] = useState("");

  useEffect(() => {
    if (bootstrapped.current) return;
    bootstrapped.current = true;
    let active = true;
    (async () => {
      setProjectsLoading(true); setProjectsError(null);
      try {
        const d = await api.get("/api/projects");
        if (!active) return;
        const items = d.items || [];
        setProjects(items);
        const last = localStorage.getItem("test-studio:last-project");
        const id = items.some((p: any) => p.id === last) ? last : items[0]?.id;
        if (id) { setProjectId(id); await loadProject(id); }
      } catch (e) {
        if (active) setProjectsError(errorMessage(e));
      } finally {
        if (active) setProjectsLoading(false);
      }
    })();
    return () => { active = false; };
  }, []);

  const loadProject = async (id: string) => {
    if (!id) return;
    setErr(null); setMsg(null); setRun(null); setEstimate(null); setIdeas([]); setPromoteOpen(false); setSelected(new Set());
    try {
      const [d, c] = await Promise.all([
        api.get(`/api/test-studio/projects/${id}/defaults`),
        api.get(`/api/test-studio/projects/${id}/configuration`),
      ]);
      setDefaults(d); setCfgDefaults(c); setCfg(clone(c)); setProjectId(id); setStep(1);
    } catch (e) { setErr(errorMessage(e)); }
  };

  const loadHistory = async () => {
    if (!projectId) return;
    setHistoryLoading(true);
    try {
      const d = await api.get(`/api/test-studio/runs?project_id=${projectId}&limit=50`);
      setHistory(d.items || []);
    } catch (e) { setErr(errorMessage(e)); }
    finally { setHistoryLoading(false); }
  };

  useEffect(() => {
    if (projectId) void loadHistory();
  }, [projectId]);

  useEffect(() => {
    if (!run?.id) return;
    let active = true;
    const tick = async () => {
      try {
        const d = await api.get(`/api/test-studio/runs/${run.id}`);
        if (!active) return;
        setRun(d);
        if (d.render_job_id) {
          const j = await api.get(`/api/render-jobs/${d.render_job_id}`);
          if (active) setJob(j);
        }
        if (d.content_id) {
          const c = await api.get(`/api/content/${d.content_id}`);
          if (active) setContentDetail(c);
        }
      } catch { /* keep polling */ }
    };
    if (run.status === "running") {
      const t = setInterval(tick, 4000);
      tick();
      return () => clearInterval(t);
    }
    tick();
    return () => {};
  }, [run?.id, run?.status]);

  const update = (section: string, key: string, value: any) =>
    setCfg((prev: any) => prev ? { ...prev, [section]: { ...prev[section], [key]: value } } : prev);
  const updateNested = (section: string, sub: string, key: string, value: any) =>
    setCfg((prev: any) => prev ? { ...prev, [section]: { ...prev[section], [sub]: { ...prev[section][sub], [key]: value } } } : prev);
  const resetPath = (section: string, path: string[]) =>
    setCfg((prev: any) => prev ? setPath(prev, [section, ...path], getPath(cfgDefaults, [section, ...path])) : prev);

  const selectedProject = projects.find((p) => p.id === projectId);
  const providerList = defaults?.providers || [];
  const voiceCatalog = (defaults?.voice_catalog && defaults.voice_catalog[cfg?.voice?.tts_provider]) || defaults?.voices?.catalog || [];
  const formats = defaults?.formats || [];
  const templates = defaults?.templates || [];
  const workflows = defaults?.workflows || [];
  const mediaProviders = defaults?.media_providers || [];
  const renderers = defaults?.renderers || [];
  const presets = defaults?.video_presets || {};

  const aiTasks = ["research", "script", "fact_verification", "storyboard", "voice"];
  const taskLabel: Record<string, string> = {
    research: "Research", script: "Script generation", fact_verification: "Fact verification",
    storyboard: "Storyboard", voice: "Voice / TTS",
  };

  const generateIdeas = async () => {
    if (!projectId) return;
    setIdeaLoading(true); setErr(null);
    try {
      const d = await api.post(`/api/test-studio/projects/${projectId}/ideas`, { topic: cfg?.content?.topic || "" });
      setIdeas(d.ideas || []);
      if (!(d.ideas || []).length) setMsg("No idea candidates returned. Connect an AI provider to generate ideas.");
    } catch (e) { setErr(errorMessage(e)); }
    finally { setIdeaLoading(false); }
  };

  const createRun = async (executionMode: "dry_run" | "full_render") => {
    if (!projectId || !cfg) return null;
    setBusy(true); setErr(null); setMsg(null);
    try {
      const name = `Test · ${cfg.content.format} · ${cfg.content.topic || "untopic"}`.slice(0, 160);
      const created = await api.post("/api/test-studio/runs", {
        project_id: projectId, mode: cfg.content.mode || "video", execution_mode: executionMode,
        name, configuration: cfg,
      });
      setRun(created);
      void loadHistory();
      const est = await api.post(`/api/test-studio/runs/${created.id}/estimate`);
      setEstimate(est);
      return { created, est };
    } catch (e) { setErr(errorMessage(e)); return null; }
    finally { setBusy(false); }
  };

  const runTest = async () => {
    const r = await createRun(mode);
    if (!r) return;
    const blocked = r.est?.budget_check?.blocked;
    if (blocked && !cfg.budget?.allow_over_budget) {
      setMsg("Budget policy blocks this run. Configure a higher budget or explicitly allow over-budget execution.");
      return;
    }
    try {
      const d = await api.post(`/api/test-studio/runs/${r.created.id}/execute`, {
        full: mode === "full_render", confirmed_over_budget: Boolean(blocked && confirmOver),
      });
      setRun(d);
      void loadHistory();
      if (d.status === "running") setMsg("Test run started. The full render will finalize when the renderer returns.");
    } catch (e) {
      setMsg(errorMessage(e));
    }
  };

  const promote = async (note?: string) => {
    setPromoteOpen(false); setBusy(true); setErr(null);
    try {
      const d = await api.post(`/api/test-studio/runs/${run.id}/promote`, { confirm: true, changelog: note || changelog });
      setMsg(`Promoted to production. Configuration version ${d.version ?? d.id ?? "created"}.`);
      setChangelog("");
      if (projectId) { await loadProject(projectId); }
    } catch (e) { setMsg(errorMessage(e)); }
    finally { setBusy(false); }
  };

  const estimated = estimate?.total_usd ?? run?.estimated_total_usd ?? 0;
  const blocked = estimate?.budget_check?.blocked || run?.budget_check?.blocked;
  const exceeds = estimate?.budget_check?.exceeds || run?.budget_check?.exceeds;
  const budgets = estimate?.budget_check?.project_budgets?.budgets || defaults?.budgets || [];

  const stepNav = (
    <div className="mb-3 flex flex-wrap gap-1 overflow-x-auto border-b border-border pb-2">
      {STEPS.map((s) => (
        <button key={s.id} onClick={() => setStep(s.id)}
          className={`whitespace-nowrap rounded-md px-2.5 py-1.5 text-xs font-medium ${step === s.id ? "bg-action text-text-inverse" : "text-text-muted hover:bg-surface-sunken"}`}>
          {s.short}. {s.label}
        </button>
      ))}
    </div>
  );

  const projectStep = (
    <div className="grid gap-3 lg:grid-cols-3">
      <Card className="lg:col-span-1">
        <CardHeader><CardTitle>1 · Project</CardTitle></CardHeader>
        <CardBody className="space-y-2">
          <Field label="Project">
            <Select value={projectId} onChange={(e) => loadProject(e.target.value)}>
              <option value="">Select a project</option>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
          {selectedProject && (
            <div className="rounded-lg border border-border p-2.5 text-xs text-text-muted">
              <div><span className="font-medium text-text">{selectedProject.name}</span> · {selectedProject.slug}</div>
              <div>{selectedProject.counts?.total_content ?? 0} content · {selectedProject.counts?.published ?? 0} published · {selectedProject.counts?.pending_approval ?? 0} in review</div>
            </div>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader><CardTitle>Project configuration</CardTitle></CardHeader>
        <CardBody className="text-xs text-text-muted">
          {defaults?.project ? (
            <div className="space-y-1">
              <div>Language: {defaults.project.language} · Currency: {defaults.project.currency}</div>
              <div>Tone: {defaults.project.tone_of_voice || "—"}</div>
              <div>Aspect ratios: {(defaults.project.aspect_ratios || []).join(", ") || "—"}</div>
              <div>Content formats: {(defaults.project.content_formats || []).join(", ") || "—"}</div>
            </div>
          ) : <EmptyState title="No project selected" />}
          <div className="mt-2 border-t border-border pt-2">
            <div className="mb-1 font-medium text-text">AI providers</div>
            {providerList.length === 0 ? <div className="text-text-muted">No provider connections. Generation will be skipped and costs remain estimates.</div> : (
              <ul className="space-y-1">
                {providerList.map((p: any) => (
                  <li key={p.id} className="flex items-center justify-between gap-2">
                    <span>{p.name} <span className="text-text-muted">· {p.provider} · {p.model || "default model"}</span></span>
                    <Badge tone={p.status === "active" ? "green" : "neutral"}>{p.status}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader><CardTitle>Voices, templates, workflows</CardTitle></CardHeader>
        <CardBody className="text-xs text-text-muted">
          <div>TTS provider: {defaults?.voices?.provider || "unconfigured"} · default voice: {defaults?.voices?.default_voice_id || "—"}</div>
          <div className="mt-1">Voice catalog: {Object.keys(defaults?.voice_catalog || {}).length} providers</div>
          <div className="mt-2 font-medium text-text">Templates</div>
          <ul className="mt-1 space-y-0.5">{templates.slice(0, 5).map((t: any) => <li key={t.id}>{t.name} <span className="text-text-muted">v{t.version}</span></li>)}</ul>
          <div className="mt-2 font-medium text-text">Workflows</div>
          <ul className="mt-1 space-y-0.5">{workflows.slice(0, 5).map((w: any) => <li key={w.id}>{w.name} <span className="text-text-muted">· {w.stages} stages</span></li>)}</ul>
          <div className="mt-2 font-medium text-text">Media assets</div>
          <div className="mt-1">{Object.entries(defaults?.media_counts || {}).map(([k, v]) => `${k}: ${v}`).join(" · ") || "no assets"}</div>
        </CardBody>
      </Card>

      <Card className="lg:col-span-2">
        <CardHeader><CardTitle>Budgets and project cost</CardTitle></CardHeader>
        <CardBody className="grid gap-3 sm:grid-cols-2">
          <div>
            <div className="mb-1 text-xs font-medium text-text">Project budgets</div>
            {budgets.length === 0 ? <div className="text-xs text-text-muted">No budgets configured.</div> : (
              <ul className="space-y-1">
                {budgets.map((b: any) => (
                  <li key={b.id} className="flex items-center justify-between gap-2 rounded-lg border border-border px-2 py-1.5">
                    <span>{b.name} <span className="text-text-muted">· {b.scope}</span></span>
                    <span className="tabular-nums">${Number(b.amount_usd || 0).toFixed(2)}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <div className="mb-1 text-xs font-medium text-text">Project cost (actual + estimates)</div>
            {defaults?.cost ? (
              <div className="space-y-1">
                <div className="flex justify-between"><span>Actual</span><span className="tabular-nums font-medium text-success">${Number(defaults.cost.totals?.actual_usd || 0).toFixed(2)}</span></div>
                <div className="flex justify-between"><span>Estimated</span><span className="tabular-nums">${Number((defaults.cost.totals?.total_estimated_usd ?? defaults.cost.totals?.estimated_usd ?? 0)).toFixed(2)}</span></div>
                <div className="flex justify-between"><span>Events</span><span className="tabular-nums">{defaults.cost.totals?.event_count ?? 0}</span></div>
              </div>
            ) : <div className="text-xs text-text-muted">No cost data.</div>}
            {defaults?.cost?.by_stage?.length > 0 && (
              <div className="mt-2"><CostChart data={defaults.cost.by_stage.slice(0, 8).map((r: any) => ({ label: r.key, value: r.actual_usd ?? r.estimated_usd ?? 0 }))} height={90} /></div>
            )}
          </div>
        </CardBody>
      </Card>
    </div>
  );

  const contentStep = (
    <div className="grid gap-3 lg:grid-cols-[1fr,340px]">
      <Card>
        <CardHeader><CardTitle>2 · Content</CardTitle></CardHeader>
        <CardBody className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-2">
            <Field label="Topic"><TextInput value={cfg?.content?.topic || ""} onChange={(e) => update("content", "topic", e.target.value)} placeholder="Why self-hosted DNS still matters" /></Field>
            <Field label="Test type">
              <Select value={cfg?.content?.mode || "video"} onChange={(e) => update("content", "mode", e.target.value)}>
                <option value="video">Test video (full pipeline)</option>
                <option value="content">Test content (research/script)</option>
              </Select>
            </Field>
            <Field label="Format">
              <Select value={cfg?.content?.format || "top5_countdown"} onChange={(e) => update("content", "format", e.target.value)}>
                {formats.map((f: any) => <option key={f.id} value={f.id}>{f.label}</option>)}
              </Select>
            </Field>
            <Field label="Target platform">
              <Select value={cfg?.content?.target_platform || "tiktok"} onChange={(e) => update("content", "target_platform", e.target.value)}>
                <option value="tiktok">tiktok</option><option value="youtube">youtube</option><option value="instagram">instagram</option>
                <option value="facebook">facebook</option><option value="linkedin">linkedin</option><option value="other">other</option>
              </Select>
            </Field>
            <Field label="Reference URL (optional)"><TextInput value={cfg?.content?.reference_url || ""} onChange={(e) => update("content", "reference_url", e.target.value)} placeholder="https://…" /></Field>
          </div>

          <div className="grid gap-2 sm:grid-cols-2">
            <label className="flex items-center gap-2 rounded-lg border border-border p-2 text-xs">
              <input type="checkbox" checked={Boolean(cfg?.content?.generate_idea)} onChange={(e) => update("content", "generate_idea", e.target.checked)} />
              Generate an idea with AI
            </label>
            <label className="flex items-center gap-2 rounded-lg border border-border p-2 text-xs">
              <input type="checkbox" checked={Boolean(cfg?.content?.generate_script)} onChange={(e) => update("content", "generate_script", e.target.checked)} />
              Generate script
            </label>
            <label className="flex items-center gap-2 rounded-lg border border-border p-2 text-xs">
              <input type="checkbox" checked={Boolean(cfg?.content?.generate_fact_check)} onChange={(e) => update("content", "generate_fact_check", e.target.checked)} />
              Fact-check
            </label>
            <label className="flex items-center gap-2 rounded-lg border border-border p-2 text-xs">
              <input type="checkbox" checked={Boolean(cfg?.content?.generate_storyboard)} onChange={(e) => update("content", "generate_storyboard", e.target.checked)} />
              Generate storyboard
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="secondary" onClick={generateIdeas} disabled={ideaLoading}>{ideaLoading ? "Generating…" : "Generate idea with AI"}</Button>
            <Badge tone="slate">Ideas are generated in an isolated dry run and never touch production.</Badge>
          </div>

          {ideas.length > 0 && (
            <div>
              <div className="mb-1 text-xs font-medium text-text">Idea candidates</div>
              <div className="grid gap-2 sm:grid-cols-2">
                {ideas.map((idea: any, i: number) => (
                  <button key={idea.id || i} onClick={() => update("content", "topic", idea.title || idea.topic || idea.idea || "")}
                    className="rounded-lg border border-border p-2 text-left hover:border-action">
                    <div className="text-xs font-medium text-text">{idea.title || idea.idea || idea.title?.[0]}</div>
                    {idea.angle && <div className="mt-0.5 text-xs text-text-muted">{idea.angle}</div>}
                  </button>
                ))}
              </div>
            </div>
          )}

          <Field label="Format notes / custom brief">
            <Textarea rows={2} value={cfg?.content?.custom_brief || ""} onChange={(e) => update("content", "custom_brief", e.target.value)} placeholder="Audience, angle, constraints…" />
          </Field>
        </CardBody>
      </Card>

      <div className="space-y-3">
        <Card>
          <CardHeader><CardTitle>Selected format</CardTitle></CardHeader>
          <CardBody>
            {(formats.find((f: any) => f.id === cfg?.content?.format) || formats[0]) && (
              <div className="text-xs text-text">
                <div className="font-medium text-text">{(formats.find((f: any) => f.id === cfg?.content?.format) || formats[0]).label}</div>
                <p>{(formats.find((f: any) => f.id === cfg?.content?.format) || formats[0]).description}</p>
              </div>
            )}
            <div className="mt-2 border-t border-border pt-2 text-xs text-text-muted">
              Topic: {cfg?.content?.topic || "—"}
            </div>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Test guardrail</CardTitle></CardHeader>
          <CardBody className="text-xs text-text-muted">
            Test runs create a <span className="font-medium">is_test</span> content item and never publish. Promotion is a separate, audited action that snapshots the production settings.
          </CardBody>
        </Card>
      </div>
    </div>
  );

  const aiStep = (
    <div className="grid gap-3 lg:grid-cols-[1fr,340px]">
      <Card>
        <CardHeader><CardTitle>3 · AI settings (temporary overrides)</CardTitle></CardHeader>
        <CardBody className="space-y-3">
          <div className="rounded-lg border border-border bg-warning-soft px-3 py-2 text-xs text-warning">
            These overrides apply only to this test run. They are never written to project production settings. Promotion requires an explicit action and snapshots the current production config.
          </div>

          <div className="grid gap-2 sm:grid-cols-3">
            <Field label="Default AI provider">
              <Select value={cfg?.ai?.provider || ""} onChange={(e) => update("ai", "provider", e.target.value)}>
                <option value="">No provider</option>
                {providerList.map((p: any) => <option key={p.id} value={p.provider}>{p.provider} · {p.model}</option>)}
              </Select>
            </Field>
            <Field label="Temperature"><TextInput type="number" step="0.01" min={0} max={2} value={cfg?.ai?.temperature ?? 0.3} onChange={(e) => update("ai", "temperature", Number(e.target.value))} /></Field>
            <Field label="Max tokens"><TextInput type="number" min={100} value={cfg?.ai?.max_tokens ?? 2000} onChange={(e) => update("ai", "max_tokens", Number(e.target.value))} /></Field>
          </div>

          <div className="space-y-2">
            {aiTasks.map((task) => {
              const t = cfg?.ai?.[task] || {};
              const d = cfgDefaults?.ai?.[task] || {};
              const isOver = override(d, t, ["model"]) || override(d, t, ["provider_connection_id"]);
              return (
                <div key={task} className="rounded-lg border border-border p-2.5">
                  <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-medium text-text">{taskLabel[task] || task}</span>
                    <OverrideBadge isOver={isOver} />
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                    <Field label="Provider">
                      <Select value={t.provider_connection_id || ""} onChange={(e) => updateNested("ai", task, "provider_connection_id", e.target.value || null)}>
                        <option value="">Project default</option>
                        {providerList.map((p: any) => <option key={p.id} value={p.id}>{p.provider} · {p.name}</option>)}
                      </Select>
                    </Field>
                    <Field label="Model">
                      <div className="flex gap-1">
                        <TextInput value={t.model || ""} onChange={(e) => updateNested("ai", task, "model", e.target.value)} placeholder={d.model || "model"} />
                        <ResetButton onClick={() => resetPath("ai", [task, "model"])} />
                      </div>
                    </Field>
                    <Field label="Temperature"><TextInput type="number" step="0.01" value={t.temperature ?? d.temperature ?? 0.3} onChange={(e) => updateNested("ai", task, "temperature", Number(e.target.value))} /></Field>
                    <Field label="Max tokens"><TextInput type="number" value={t.max_tokens ?? d.max_tokens ?? 2000} onChange={(e) => updateNested("ai", task, "max_tokens", Number(e.target.value))} /></Field>
                    {task === "research" && (
                      <>
                        <Field label="Research depth">
                          <Select value={t.research_depth ?? d.research_depth ?? "medium"} onChange={(e) => updateNested("ai", task, "research_depth", e.target.value)}>
                            <option value="quick">quick</option><option value="medium">medium</option><option value="deep">deep</option>
                          </Select>
                        </Field>
                        <Field label="Number of sources"><TextInput type="number" min={1} value={t.num_sources ?? d.num_sources ?? 5} onChange={(e) => updateNested("ai", task, "num_sources", Number(e.target.value))} /></Field>
                      </>
                    )}
                  </div>
                  <div className="mt-1 text-xs text-text-muted">Project default: {d.provider_connection_id ? "connected" : "no provider"} · {d.model || "—"}</div>
                </div>
              );
            })}
          </div>
        </CardBody>
      </Card>

      <div className="space-y-3">
        <Card>
          <CardHeader><CardTitle>Effective settings</CardTitle></CardHeader>
          <CardBody className="text-xs text-text-muted">
            <div className="flex justify-between"><span>Provider</span><span>{cfg?.ai?.provider || "—"}</span></div>
            <div className="flex justify-between"><span>Model</span><span>{cfg?.ai?.model || "—"}</span></div>
            <div className="flex justify-between"><span>Temperature</span><span>{cfg?.ai?.temperature ?? "—"}</span></div>
            <div className="flex justify-between"><span>Max tokens</span><span>{cfg?.ai?.max_tokens ?? "—"}</span></div>
            <div className="mt-2 border-t border-border pt-2 text-xs text-text-muted">
              Fields shown as “Project default” match the project configuration. Overrides are local to this test.
            </div>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Cost note</CardTitle></CardHeader>
          <CardBody className="text-xs text-text-muted">
            AI usage is priced from the versioned registry. If a provider reports usage, the event is ACTUAL; otherwise the calculation is ESTIMATED. Unknown usage stays UNKNOWN.
          </CardBody>
        </Card>
      </div>
    </div>
  );

  const mediaStep = (
    <div className="grid gap-3 lg:grid-cols-[1fr,340px]">
      <Card>
        <CardHeader><CardTitle>4 · Media settings</CardTitle></CardHeader>
        <CardBody className="space-y-3">
          <div>
            <div className="mb-1 text-xs font-medium text-text">Media search providers</div>
            <div className="flex flex-wrap gap-2">
              {mediaProviders.map((p: any) => {
                const active = (cfg?.media?.providers || []).includes(p.id);
                return (
                  <label key={p.id} className={`flex items-center gap-1.5 rounded-lg border px-2 py-1.5 text-xs ${active ? "border-action bg-action-soft" : "border-border"}`}>
                    <input type="checkbox" checked={active} onChange={(e) => {
                      const next = e.target.checked ? [...(cfg?.media?.providers || []), p.id] : (cfg?.media?.providers || []).filter((x: string) => x !== p.id);
                      update("media", "providers", next);
                    }} />
                    {p.label}
                  </label>
                );
              })}
            </div>
          </div>

          <div className="grid gap-2 sm:grid-cols-2">
            <Field label="Image sources">
              <Select multiple value={cfg?.media?.image_sources || []} onChange={(e) => update("media", "image_sources", Array.from(e.target.selectedOptions, (o: any) => o.value))}>
                {mediaProviders.map((p: any) => <option key={p.id} value={p.id}>{p.label}</option>)}
              </Select>
            </Field>
            <Field label="Video footage sources">
              <Select multiple value={cfg?.media?.video_sources || []} onChange={(e) => update("media", "video_sources", Array.from(e.target.selectedOptions, (o: any) => o.value))}>
                {mediaProviders.map((p: any) => <option key={p.id} value={p.id}>{p.label}</option>)}
              </Select>
            </Field>
            <Field label="Image quality">
              <Select value={cfg?.media?.image_quality || "high"} onChange={(e) => update("media", "image_quality", e.target.value)}>
                <option value="low">low</option><option value="medium">medium</option><option value="high">high</option><option value="ultra">ultra</option>
              </Select>
            </Field>
            <Field label="Minimum resolution">
              <Select value={cfg?.media?.min_resolution || "720p"} onChange={(e) => update("media", "min_resolution", e.target.value)}>
                <option value="480p">480p</option><option value="720p">720p</option><option value="1080p">1080p</option><option value="2160p">2160p</option>
              </Select>
            </Field>
            <Field label="License requirements">
              <Select value={cfg?.media?.license_requirements || "commercial"} onChange={(e) => update("media", "license_requirements", e.target.value)}>
                <option value="any">any</option><option value="creative_commons">Creative Commons</option><option value="commercial">commercial</option><option value="owned">owned / verified</option>
              </Select>
            </Field>
            <Field label="Maximum assets"><TextInput type="number" min={1} value={cfg?.media?.max_assets ?? 10} onChange={(e) => update("media", "max_assets", Number(e.target.value))} /></Field>
          </div>

          <div className="grid gap-2 sm:grid-cols-3">
            {[
              ["asset_selection_rules.scene_coverage", "Scene coverage"],
              ["asset_selection_rules.prefer_recent", "Prefer recent"],
              ["asset_selection_rules.deduplicate", "Deduplicate"],
            ].map(([path, label]) => (
              <label key={path} className="flex items-center gap-2 rounded-lg border border-border px-2 py-1.5 text-xs">
                <input type="checkbox" checked={Boolean(getPath(cfg?.media, path.split(".")))} onChange={(e) => {
                  const parts = path.split(".");
                  updateNested("media", parts[0], parts[1], e.target.checked);
                }} />
                {label}
              </label>
            ))}
          </div>

          <div className="grid gap-2 sm:grid-cols-3">
            <Field label="Download timeout (s)"><TextInput type="number" value={cfg?.media?.download_settings?.timeout_s ?? 30} onChange={(e) => updateNested("media", "download_settings", "timeout_s", Number(e.target.value))} /></Field>
            <Field label="Retries"><TextInput type="number" value={cfg?.media?.download_settings?.retries ?? 2} onChange={(e) => updateNested("media", "download_settings", "retries", Number(e.target.value))} /></Field>
            <Field label="Storage policy">
              <Select value={cfg?.media?.download_settings?.storage_policy || "project_media"} onChange={(e) => updateNested("media", "download_settings", "storage_policy", e.target.value)}>
                <option value="project_media">project_media</option><option value="org_media">org_media</option><option value="temp">temp</option>
              </Select>
            </Field>
          </div>

          <label className="flex items-center gap-2 rounded-lg border border-border px-2 py-1.5 text-xs">
            <input type="checkbox" checked={Boolean(cfg?.media?.allow_missing_media)} onChange={(e) => update("media", "allow_missing_media", e.target.checked)} />
            Allow missing media for this test (production validation still requires verified rights)
          </label>
        </CardBody>
      </Card>

      <div className="space-y-3">
        <Card>
          <CardHeader><CardTitle>Media readiness</CardTitle></CardHeader>
          <CardBody className="text-xs text-text-muted">
            {Object.entries(defaults?.media_counts || {}).map(([status, count]) => (
              <div key={status} className="flex justify-between"><span>{status}</span><span className="tabular-nums">{count as any}</span></div>
            ))}
            <p className="mt-2">Only real, relevant media with verified usage rights passes production validation. Test runs may be allowed to proceed with missing media when explicitly enabled.</p>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Asset selection</CardTitle></CardHeader>
          <CardBody className="text-xs text-text-muted">
            Rules: scene coverage {cfg?.media?.asset_selection_rules?.scene_coverage ? "on" : "off"} · prefer recent {cfg?.media?.asset_selection_rules?.prefer_recent ? "on" : "off"} · deduplicate {cfg?.media?.asset_selection_rules?.deduplicate ? "on" : "off"} · max {cfg?.media?.max_assets} assets.
          </CardBody>
        </Card>
      </div>
    </div>
  );

  const voiceStep = (
    <div className="grid gap-3 lg:grid-cols-[1fr,340px]">
      <Card>
        <CardHeader><CardTitle>5 · Voice settings</CardTitle></CardHeader>
        <CardBody className="space-y-3">
          <div className="rounded-lg border border-border p-2.5 text-xs text-text-muted">
            TTS provider: <span className="font-medium text-text">{cfg?.voice?.tts_provider || "unconfigured"}</span>. Unsupported provider settings are ignored by that provider; do not assume every option is available.
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <Field label="TTS provider">
              <Select value={cfg?.voice?.tts_provider || "unconfigured"} onChange={(e) => update("voice", "tts_provider", e.target.value)}>
                <option value="unconfigured">unconfigured</option>
                {Object.keys(defaults?.voice_catalog || {}).map((p) => <option key={p} value={p}>{p}</option>)}
              </Select>
            </Field>
            <Field label="Voice">
              <Select value={cfg?.voice?.voice_id || ""} onChange={(e) => update("voice", "voice_id", e.target.value)}>
                <option value="">Project default</option>
                {voiceCatalog.map((v: any) => <option key={v.id} value={v.id}>{v.name} · {v.gender}</option>)}
              </Select>
            </Field>
            <Field label="Gender">
              <Select value={cfg?.voice?.gender || "male"} onChange={(e) => update("voice", "gender", e.target.value)}>
                <option value="male">male</option><option value="female">female</option><option value="neutral">neutral</option>
              </Select>
            </Field>
            <Field label="Voice model"><TextInput value={cfg?.voice?.voice_model || ""} onChange={(e) => update("voice", "voice_model", e.target.value)} placeholder="provider model" /></Field>
            <Field label="Voice style"><TextInput value={cfg?.voice?.voice_style || ""} onChange={(e) => update("voice", "voice_style", e.target.value)} placeholder="deep_confident" /></Field>
            <Field label="Emotional delivery"><TextInput value={cfg?.voice?.emotional_delivery || ""} onChange={(e) => update("voice", "emotional_delivery", e.target.value)} placeholder="confident" /></Field>
            <Field label="Speech speed"><TextInput type="number" step="0.05" min={0.5} max={2} value={cfg?.voice?.speed ?? 1} onChange={(e) => update("voice", "speed", Number(e.target.value))} /></Field>
            <Field label="Pitch (where supported)"><TextInput type="number" step="0.1" value={cfg?.voice?.pitch ?? ""} onChange={(e) => update("voice", "pitch", e.target.value ? Number(e.target.value) : null)} placeholder="—" /></Field>
            <Field label="Pronunciation" className="sm:col-span-2"><TextInput value={cfg?.voice?.pronunciation || ""} onChange={(e) => update("voice", "pronunciation", e.target.value)} placeholder="Phonetic or respelling hints" /></Field>
          </div>
          <label className="flex items-center gap-2 rounded-lg border border-border px-2 py-1.5 text-xs">
            <input type="checkbox" checked={Boolean(cfg?.voice?.preview)} onChange={(e) => update("voice", "preview", e.target.checked)} />
            Include voice preview in the test output
          </label>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => {
              if (selectedProject?.slug === "top-5-review") {
                setCfg((prev: any) => prev ? setPath(prev, ["voice"], { ...prev.voice, language: "vi", gender: "male", voice_style: "deep_confident", emotional_delivery: "confident" }) : prev);
              }
            }}>Top 5 Review voice preset (Vietnamese male, deep/confident)</Button>
          </div>
        </CardBody>
      </Card>
      <div className="space-y-3">
        <Card>
          <CardHeader><CardTitle>Voice direction</CardTitle></CardHeader>
          <CardBody className="text-xs text-text-muted">
            For the TOP 5 REVIEW project, the default direction is Vietnamese male, deep, confident, strong and expressive. The preset above applies those settings for a test run without changing project settings.
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Capability note</CardTitle></CardHeader>
          <CardBody className="text-xs text-text-muted">
            The catalog advertises supported parameters per voice. If the connected provider does not support pitch or emotional delivery, the run records the effective request and does not claim an unsupported capability.
          </CardBody>
        </Card>
      </div>
    </div>
  );

  const videoStep = (
    <div className="grid gap-3 lg:grid-cols-[1fr,340px]">
      <Card>
        <CardHeader><CardTitle>6 · Video settings</CardTitle></CardHeader>
        <CardBody className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-2">
            <Field label="Renderer">
              <Select value={cfg?.video?.renderer || "hyperframes"} onChange={(e) => update("video", "renderer", e.target.value)}>
                {renderers.map((r: any) => <option key={r.id} value={r.id}>{r.name}</option>)}
              </Select>
            </Field>
            <Field label="Video template">
              <Select value={cfg?.video?.template_id || ""} onChange={(e) => update("video", "template_id", e.target.value || null)}>
                <option value="">Project default</option>
                {templates.map((t: any) => <option key={t.id} value={t.id}>{t.name} · v{t.version}</option>)}
              </Select>
            </Field>
            <Field label="Aspect ratio">
              <Select value={cfg?.video?.aspect_ratio || "9:16"} onChange={(e) => update("video", "aspect_ratio", e.target.value)}>
                {(presets.aspect_ratios || ["9:16", "1:1", "16:9"]).map((a: string) => <option key={a} value={a}>{a}</option>)}
              </Select>
            </Field>
            <Field label="Resolution">
              <Select value={cfg?.video?.resolution || "1080x1920"} onChange={(e) => update("video", "resolution", e.target.value)}>
                {(presets.resolutions || ["1080x1920", "1080x1080", "1920x1080"]).map((r: string) => <option key={r} value={r}>{r}</option>)}
              </Select>
            </Field>
            <Field label="FPS">
              <Select value={cfg?.video?.fps ?? 30} onChange={(e) => update("video", "fps", Number(e.target.value))}>
                {(presets.fps || [24, 30, 60]).map((f: number) => <option key={f} value={f}>{f}</option>)}
              </Select>
            </Field>
            <Field label="Target duration (s)"><TextInput type="number" min={5} max={300} value={cfg?.video?.target_duration ?? 60} onChange={(e) => update("video", "target_duration", Number(e.target.value))} /></Field>
            <Field label="Subtitle style">
              <Select value={cfg?.video?.subtitle_style || "bottom_bar"} onChange={(e) => update("video", "subtitle_style", e.target.value)}>
                {(presets.subtitle_styles || ["bottom_bar", "centered_captions", "word_by_word", "none"]).map((s: string) => <option key={s} value={s}>{s}</option>)}
              </Select>
            </Field>
            <Field label="Background music">
              <Select value={cfg?.video?.background_music || "none"} onChange={(e) => update("video", "background_music", e.target.value)}>
                {(presets.background_music || ["none", "ambient", "electronic", "corporate"]).map((m: string) => <option key={m} value={m}>{m}</option>)}
              </Select>
            </Field>
            <Field label="Transition profile">
              <Select value={cfg?.video?.transition_profile || "fade"} onChange={(e) => update("video", "transition_profile", e.target.value)}>
                {(presets.transition_profiles || ["cut", "fade", "slide", "zoom", "wipe"]).map((t: string) => <option key={t} value={t}>{t}</option>)}
              </Select>
            </Field>
            <Field label="Animation intensity">
              <Select value={cfg?.video?.animation_intensity || "medium"} onChange={(e) => update("video", "animation_intensity", e.target.value)}>
                {(presets.animation_intensity || ["low", "medium", "high"]).map((a: string) => <option key={a} value={a}>{a}</option>)}
              </Select>
            </Field>
            <Field label="Output quality">
              <Select value={cfg?.video?.output_quality || "high"} onChange={(e) => update("video", "output_quality", e.target.value)}>
                {(presets.output_quality || ["draft", "high", "ultrahdr"]).map((q: string) => <option key={q} value={q}>{q}</option>)}
              </Select>
            </Field>
          </div>
          <Field label="Sound effects">
            <Select multiple value={cfg?.video?.sound_effects || []} onChange={(e) => update("video", "sound_effects", Array.from(e.target.selectedOptions, (o: any) => o.value))}>
              {(presets.sound_effects || ["none", "whoosh", "riser", "pop", "stamp"]).map((s: string) => <option key={s} value={s}>{s}</option>)}
            </Select>
          </Field>
        </CardBody>
      </Card>
      <div className="space-y-3">
        <Card>
          <CardHeader><CardTitle>Render summary</CardTitle></CardHeader>
          <CardBody className="text-xs text-text-muted">
            <div>Renderer: {cfg?.video?.renderer || "—"} · Template: {cfg?.video?.template_id || "project default"}</div>
            <div>{cfg?.video?.aspect_ratio} · {cfg?.video?.resolution} · {cfg?.video?.fps} fps · {cfg?.video?.target_duration}s</div>
            <div className="mt-2 text-xs text-text-muted">The bundled renderer produces visual cards; narration requires a connected TTS provider. QC runs after render.</div>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>No auto-publish</CardTitle></CardHeader>
          <CardBody className="text-xs text-text-muted">Full test renders never publish. The resulting content is marked as a test item and must go through normal approval.</CardBody>
        </Card>
      </div>
    </div>
  );

  const budgetStep = (
    <div className="grid gap-3 lg:grid-cols-[1fr,360px]">
      <Card>
        <CardHeader><CardTitle>7 · Budget & execution</CardTitle></CardHeader>
        <CardBody className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="Max estimated cost"><TextInput type="number" step="0.01" min={0} value={cfg?.budget?.max_estimated_cost ?? 5} onChange={(e) => update("budget", "max_estimated_cost", Number(e.target.value))} /></Field>
            <Field label="Max AI budget"><TextInput type="number" step="0.01" min={0} value={cfg?.budget?.max_ai_budget ?? 2} onChange={(e) => update("budget", "max_ai_budget", Number(e.target.value))} /></Field>
            <Field label="Max TTS budget"><TextInput type="number" step="0.01" min={0} value={cfg?.budget?.max_tts_budget ?? 0.5} onChange={(e) => update("budget", "max_tts_budget", Number(e.target.value))} /></Field>
            <Field label="Max media budget"><TextInput type="number" step="0.01" min={0} value={cfg?.budget?.max_media_budget ?? 1} onChange={(e) => update("budget", "max_media_budget", Number(e.target.value))} /></Field>
            <Field label="Max render budget"><TextInput type="number" step="0.01" min={0} value={cfg?.budget?.max_render_budget ?? 2} onChange={(e) => update("budget", "max_render_budget", Number(e.target.value))} /></Field>
            <Field label="Max total budget"><TextInput type="number" step="0.01" min={0} value={cfg?.budget?.max_total_budget ?? 5} onChange={(e) => update("budget", "max_total_budget", Number(e.target.value))} /></Field>
            <Field label="Max retries"><TextInput type="number" min={0} value={cfg?.budget?.max_retries ?? 2} onChange={(e) => update("budget", "max_retries", Number(e.target.value))} /></Field>
          </div>
          <label className="flex items-center gap-2 rounded-lg border border-border px-2 py-1.5 text-xs">
            <input type="checkbox" checked={Boolean(cfg?.budget?.allow_over_budget)} onChange={(e) => update("budget", "allow_over_budget", e.target.checked)} />
            Allow execution above the configured budget (requires explicit confirmation)
          </label>

          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" onClick={async () => { const r = await createRun("dry_run"); if (r) setMsg(`Estimate ready: $${Number(r.est?.total_usd || 0).toFixed(4)}`); }} disabled={busy}>Estimate cost</Button>
            <div className="ml-auto flex items-center gap-2">
              <span className="text-xs text-text-muted">Mode</span>
              <Select value={mode} onChange={(e) => setMode(e.target.value as any)} className="w-180">
                <option value="dry_run">Test / Dry Run</option>
                <option value="full_render">Full Test Render</option>
              </Select>
            </div>
            <Button onClick={runTest} disabled={busy}>{busy ? "Working…" : mode === "dry_run" ? "Run dry test" : "Run full test render"}</Button>
          </div>

          {blocked && (
            <div className="rounded-lg border border-border bg-danger-soft p-2.5 text-xs text-danger">
              Budget policy blocks execution (estimated ${Number(estimated).toFixed(4)}). Configure a higher budget or check “allow over budget” and confirm explicitly.
            </div>
          )}
          {!blocked && exceeds && (
            <div className="rounded-lg border border-border bg-warning-soft p-2.5 text-xs text-warning">
              Estimate ${Number(estimated).toFixed(4)} exceeds a configured limit. Confirm to proceed if the project policy allows it.
            </div>
          )}
          {confirmOver && blocked && (
            <label className="flex items-center gap-2 text-xs text-danger">
              <input type="checkbox" checked={confirmOver} onChange={(e) => setConfirmOver(e.target.checked)} />
              I explicitly authorize over-budget execution for this test run.
            </label>
          )}

          <div className="grid gap-2 sm:grid-cols-2">
            <div className="rounded-lg border border-border p-2.5">
              <div className="text-xs uppercase tracking-wider text-text-muted">Estimated total</div>
              <div className="text-lg font-semibold tabular-nums text-text">${Number(estimated).toFixed(4)}</div>
              <div className="text-xs text-text-muted">Unknown stages: {estimate?.unknown_stages?.length ? estimate.unknown_stages.join(", ") : "none"}</div>
            </div>
            <div className="rounded-lg border border-border p-2.5">
              <div className="text-xs uppercase tracking-wider text-text-muted">Budget check</div>
              <div className="text-sm font-medium text-text">{blocked ? "Blocked" : exceeds ? "Exceeds a limit" : "Within budget"}</div>
              <div className="text-xs text-text-muted">Allow over-budget: {cfg?.budget?.allow_over_budget ? "yes" : "no"}</div>
            </div>
          </div>

          {budgets.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead><tr className="text-left text-xs uppercase tracking-wider text-text-muted"><th className="py-1 pr-2">Budget</th><th className="py-1 pr-2">Limit</th><th className="py-1 pr-2">Spend</th><th className="py-1 pr-2">Used</th><th className="py-1">Level</th></tr></thead>
                <tbody>
                  {budgets.map((b: any) => (
                    <tr key={b.id} className="border-t border-border">
                      <td className="py-1 pr-2">{b.name}</td>
                      <td className="py-1 pr-2 tabular-nums">${Number(b.amount_usd || 0).toFixed(2)}</td>
                      <td className="py-1 pr-2 tabular-nums">${Number(b.spend_usd || 0).toFixed(2)}</td>
                      <td className="py-1 pr-2 tabular-nums">{Number(b.utilization || 0).toFixed(1)}%</td>
                      <td className="py-1"><Badge tone={b.level === "blocked" ? "red" : b.level === "critical" ? "amber" : "green"}>{b.level}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardBody>
      </Card>

      <div className="space-y-3">
        <Card>
          <CardHeader><CardTitle>Run summary</CardTitle></CardHeader>
          <CardBody className="text-xs text-text-muted">
            {run ? (
              <div className="space-y-1">
                <div>Status: <StatusBadge value={run.status} /></div>
                <div>Execution: {run.execution_mode}</div>
                <div>Content: {run.content_id ? "created (test)" : "not created"}</div>
                <div>Render job: {job ? `${job.status}${job.progress != null ? ` · ${job.progress}%` : ""} · attempt ${job.attempt ?? "—"}` : run.render_job_id ? "queued" : "—"}</div>
                <div>Video: {run.video ? `v${run.video.version} (${run.video.status})` : run.status === "running" ? "rendering…" : "—"}</div>
              </div>
            ) : <div className="text-text-muted">No test run yet. Estimate or run to populate this summary.</div>}
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Production settings</CardTitle></CardHeader>
          <CardBody className="text-xs text-text-muted">
            Test overrides are never saved to project settings. Promotion writes an audited <span className="font-medium">ProjectConfigVersion</span> snapshot and then applies the tested values.
          </CardBody>
        </Card>
      </div>
    </div>
  );

  const jobRunning = Boolean(run) && (job?.status === "running" || run.status === "running");
  const jobFinished = Boolean(run) && (job?.status === "succeeded" || run.status === "succeeded");
  const jobPct = job?.progress != null ? Number(job.progress) : null;
  const liveBar = jobRunning && !jobFinished;
  const liveLabel = jobFinished ? "Render complete" : jobRunning ? (jobPct != null && jobPct < 100 ? `Renderer active · job stage ${jobPct}%` : "Renderer active") : job?.status === "failed" ? "Render failed" : "Waiting for the renderer";
  const elapsedSeconds = job?.started_at ? Math.max(0, Math.floor((Date.now() - new Date(job.started_at).getTime()) / 1000)) : 0;
  const elapsedText = elapsedSeconds >= 60 ? `${Math.floor(elapsedSeconds / 60)}m ${elapsedSeconds % 60}s` : `${elapsedSeconds}s`;
  const script = contentDetail?.script || contentDetail?.current_version?.script_rows || contentDetail?.current_version?.script;
  const scriptObj: any = Array.isArray(script) ? { scenes: script } : script;
  const scenes: any[] = scriptObj?.scenes || [];

  const results = run && (
    <div id="test-results" className="mt-3 space-y-3">
      <Card>
        <CardHeader className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle>Test run {String(run.id).slice(0, 8)}</CardTitle>
            <div className="mt-0.5 text-xs text-text-muted">{run.mode} · {run.execution_mode} · {run.status} · est. ${Number(run.estimated_total_usd || estimated).toFixed(4)}</div>
          </div>
          <div className="flex gap-1">
            {["running", "estimated", "draft"].includes(run.status) && <Button size="sm" variant="ghost" onClick={async () => { await api.post(`/api/test-studio/runs/${run.id}/cancel`, {}); loadProject(projectId); }}>Cancel run</Button>}
            {run.status === "succeeded" && (
              <Button size="sm" onClick={() => setPromoteOpen(true)}>Promote to production</Button>
            )}
          </div>
        </CardHeader>
        <CardBody className="space-y-3">
          <div className="grid gap-2 sm:grid-cols-4">
            <MetricCard label="Estimated" value={`$${Number(run.estimated_total_usd || estimated).toFixed(4)}`} hint="Before execution" />
            <MetricCard label="Actual" value={`$${Number(run.totals?.actual_usd || 0).toFixed(4)}`} hint={run.cost_status} tone="good" />
            <MetricCard label="Pending" value={`$${Number(run.totals?.pending_usd || 0).toFixed(4)}`} />
            <MetricCard label="Events" value={run.totals?.event_count ?? 0} />
          </div>

          <Card>
            <CardHeader className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle>Live render</CardTitle>
              <Badge tone={jobFinished ? "green" : jobRunning ? "amber" : job?.status === "failed" ? "red" : "slate"}>{run.status}</Badge>
            </CardHeader>
            <CardBody className="space-y-2 text-xs text-text-muted">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-text">{job ? `Render job ${String(job.id).slice(0, 8)}` : "Render job queued"}</span>
                {job && <Badge tone={job.status === "succeeded" ? "green" : job.status === "failed" ? "red" : "amber"}>{job.status}</Badge>}
                {job && <span>Attempt {job.attempt ?? "—"}</span>}
                <span>Elapsed {elapsedText}</span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded bg-surface-sunken">
                <div className={`h-full ${liveBar ? "w-1/3 animate-pulse bg-action" : jobFinished ? "w-full bg-success-solid" : "w-0 bg-action"}`} />
              </div>
              <div>{liveLabel}</div>
              {job?.error && <div className="text-danger">{job.error}</div>}
              <div className="text-xs text-text-muted">App progress advances when the renderer returns; the bar stays active while the renderer works.</div>
            </CardBody>
          </Card>

          {run.video ? (
            <Card>
              <CardHeader><CardTitle>Rendered test video</CardTitle></CardHeader>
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
          ) : (
            <Card>
              <CardHeader><CardTitle>Rendered test video</CardTitle><Badge tone={jobRunning ? "amber" : "slate"}>{run.status}</Badge></CardHeader>
              <CardBody className="text-xs text-text-muted">
                {jobRunning ? `${liveLabel}. The video appears here when the render job finishes.` : "No video yet."}
              </CardBody>
            </Card>
          )}

          {run.content && (
            <Card>
              <CardHeader className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle>Test content</CardTitle>
                <div className="flex gap-1">
                  <Badge tone="amber">test draft</Badge>
                  <Badge tone="slate">v{run.content.current_version}</Badge>
                </div>
              </CardHeader>
              <CardBody className="space-y-2 text-xs text-text-muted">
                <div className="font-medium text-text">{contentDetail?.title || run.content.title}</div>
                <div>Status: {contentDetail?.status || run.content.status} · is_test: {String(run.content.is_test)}</div>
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
                { key: "output", label: "Output", render: (s: any) => s.output && Object.keys(s.output).length ? <span className="max-w-320 truncate text-text-muted" title={JSON.stringify(s.output)}>{JSON.stringify(s.output).slice(0, 180)}…</span> : <span className="text-text-subtle">—</span> },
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
                { key: "provider", label: "Provider / model", render: (e: any) => `${e.provider}${e.model_service ? ` / ${e.model_service}` : ""}` },
                { key: "amount", label: "Amount", render: (e: any) => <span className="tabular-nums font-medium">${Number(e.amount_usd || 0).toFixed(4)}</span> },
                { key: "type", label: "Type", render: (e: any) => <Badge tone={e.is_estimated ? "amber" : e.is_actual ? "green" : "slate"}>{e.is_estimated ? "ESTIMATED" : e.is_actual ? "ACTUAL" : e.status}</Badge> },
                { key: "source", label: "Source", render: (e: any) => <span className="text-text-muted">{e.source}</span> },
                { key: "when", label: "When", render: (e: any) => e.occurred_at ? new Date(e.occurred_at).toLocaleString() : "—" },
              ]}
            />
          </div>

          {run.budget_check && (
            <div className="text-xs text-text-muted">
              Budget check: blocked={String(Boolean(run.budget_check.blocked))} · highest level={run.budget_check.highest_level || "ok"}
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );

  const deleteRuns = async (ids: string[], confirmMessage: string) => {
    const unique = Array.from(new Set(ids));
    if (!unique.length) return;
    const byId = new Map(history.map((r: any) => [r.id, r]));
    const targets = unique.filter((id) => byId.get(id)?.status !== "running");
    const skipped = unique.length - targets.length;
    if (!targets.length) { setMsg("All selected runs are running. Cancel them first."); return; }
    if (!window.confirm(confirmMessage)) return;
    setBusy(true); setErr(null);
    const deleted: string[] = []; const failed: string[] = [];
    try {
      for (const id of targets) {
        try {
          await api.delete(`/api/test-studio/runs/${id}`);
          deleted.push(id);
        } catch (e) { failed.push(`${String(id).slice(0, 8)}: ${errorMessage(e)}`); }
      }
      setSelected(new Set());
      if (run && deleted.includes(run.id)) { setRun(null); setJob(null); setContentDetail(null); }
      await loadHistory();
      const parts = [`Deleted ${deleted.length} run${deleted.length === 1 ? "" : "s"} and ${deleted.length === 1 ? "its" : "their"} content/media.`];
      if (skipped) parts.push(`${skipped} running run${skipped === 1 ? "" : "s"} skipped — cancel them first.`);
      if (failed.length) parts.push(`${failed.length} failed: ${failed.slice(0, 3).join("; ")}${failed.length > 3 ? "…" : ""}`);
      setMsg(parts.join(" "));
    } finally { setBusy(false); }
  };

  const deleteRun = async (r: any) => {
    if (r.status === "running") { setMsg("Cancel the run first."); return; }
    await deleteRuns([r.id], `Delete test run ${String(r.id).slice(0, 8)} and its content/video/media? This cannot be undone.`);
  };

  const allDeletable = history.filter((r: any) => r.status !== "running");
  const allSelected = allDeletable.length > 0 && allDeletable.every((r: any) => selected.has(r.id));
  const someSelected = selected.size > 0 && !allSelected;
  const toggleAll = () => {
    if (allSelected) { setSelected(new Set()); return; }
    setSelected(new Set(allDeletable.map((r: any) => r.id)));
  };

  const historyColumns = [
    { key: "select", label: "", render: (r: any) => (
      <input type="checkbox" checked={selected.has(r.id)} disabled={r.status === "running"} onChange={() => setSelected((prev) => { const n = new Set(prev); if (n.has(r.id)) n.delete(r.id); else n.add(r.id); return n; })} aria-label={`Select run ${String(r.id).slice(0, 8)}`} className="h-4 w-4" />
    ) },
    { key: "when", label: "When", render: (r: any) => r.created_at ? new Date(r.created_at).toLocaleString() : "—" },
    { key: "run", label: "Run", render: (r: any) => <span className="font-medium tabular-nums">{String(r.id).slice(0, 8)}</span> },
    { key: "name", label: "Name", render: (r: any) => <span className="max-w-260 truncate text-text">{r.name}</span> },
    { key: "mode", label: "Mode", render: (r: any) => `${r.execution_mode}${r.mode ? " · " + r.mode : ""}` },
    { key: "status", label: "Status", render: (r: any) => <StatusBadge value={r.status} /> },
    { key: "content", label: "Content", render: (r: any) => r.content ? <Link to={`/content/${r.content.id}`} className="text-action hover:underline">{r.content.title}</Link> : <span className="text-text-subtle">—</span> },
    { key: "video", label: "Video", render: (r: any) => r.video ? `v${r.video.version} · ${r.video.status}` : <span className="text-text-subtle">—</span> },
    { key: "cost", label: "Cost", render: (r: any) => <span className="tabular-nums">${Number(r.estimated_total_usd || 0).toFixed(4)}</span> },
    { key: "open", label: "", render: (r: any) => (
      <div className="flex justify-end gap-1">
        <Link to={`/test-studio/history/${r.id}`}><Button size="sm" variant={run?.id === r.id ? "secondary" : "ghost"}>{run?.id === r.id ? "Open" : "View"}</Button></Link>
        <Button size="sm" variant="danger" onClick={() => deleteRun(r)} disabled={r.status === "running"} title={r.status === "running" ? "Cancel the run first" : "Delete run, content and media"}>Delete</Button>
      </div>
    ) },
  ];

  const historyPanel = projectId ? (
    <Card className="mb-3">
      <CardHeader className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle>Test history</CardTitle>
          <div className="mt-0.5 text-xs text-text-muted">Past test runs for this project. Select rows to delete, or clear everything. Open one to inspect its content, video and costs.</div>
        </div>
        <Badge tone="slate">{history.length} run{history.length === 1 ? "" : "s"}</Badge>
      </CardHeader>
      <CardBody className="p-0">
        <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-2">
          <label className="flex items-center gap-2 text-xs text-text-muted">
            <input type="checkbox" checked={allSelected} ref={(el) => { if (el) el.indeterminate = someSelected; }} onChange={toggleAll} disabled={historyLoading || history.length === 0} aria-label="Select all history" className="h-4 w-4" />
            Select all
          </label>
          <span className="text-xs text-text-muted">{selected.size} selected</span>
          <div className="ml-auto flex flex-wrap items-center gap-1">
            <Button size="sm" variant="danger" onClick={() => deleteRuns(Array.from(selected), `Delete ${selected.size} selected test run${selected.size === 1 ? "" : "s"} and their content/video/media? This cannot be undone.`)} disabled={selected.size === 0 || busy}>Clear selected ({selected.size})</Button>
            <Button size="sm" variant="danger" onClick={() => {
              const del = allDeletable;
              if (!del.length) { setMsg("No completed test runs to clear."); return; }
              const running = history.length - del.length;
              const message = `Delete all ${del.length} completed test run${del.length === 1 ? "" : "s"} and their content/video/media? This cannot be undone.` + (running ? `\n${running} running run${running === 1 ? "" : "s"} will be skipped — cancel them first.` : "");
              deleteRuns(del.map((r: any) => r.id), message);
            }} disabled={history.length === 0 || busy}>Clear all</Button>
            <Button size="sm" variant="ghost" onClick={loadHistory} disabled={historyLoading}>{historyLoading ? "Loading…" : "Refresh"}</Button>
          </div>
        </div>
        {historyLoading && history.length === 0 ? <LoadingState label="Loading history…" rows={3} /> :
          history.length === 0 ? <EmptyState title="No test runs yet" hint="Run a full test render; it will appear here." /> :
          <div className="max-h-420 overflow-auto"><DataTable density="compact" rows={history} columns={historyColumns} rowKey={(r: any) => r.id} /></div>}
      </CardBody>
    </Card>
  ) : null;

  return (
    <>
      <PageHeader eyebrow="Test Studio" title="Test content & video generation" subtitle="Configure a run, see the estimate, run a dry test or a full render, inspect the result, then promote tested settings with an audited snapshot."
        actions={<Button variant="secondary" onClick={() => projectId && loadProject(projectId)} disabled={!projectId || busy}>Reload configuration</Button>} />

      {msg && <div className="mb-3 rounded-lg border border-border bg-action-soft px-3 py-2 text-sm text-action">{msg}</div>}
      {err && <ErrorState message={err} onRetry={() => projectId && loadProject(projectId)} />}
      {projectsError && <ErrorState message={projectsError} onRetry={() => window.location.reload()} />}

      {!cfg ? (
        projectsLoading ? <LoadingState label="Loading projects…" rows={3} /> :
        <Card>
          <CardBody className="py-10">
            <EmptyState
              title={projects.length ? "Select a project to open the Test Studio" : "No projects available"}
              hint={projects.length ? "Choose a project to load its defaults and a temporary test configuration. Test overrides are never saved to production settings." : "Create or enable a project, then refresh."}
              action={
                <div className="flex flex-wrap items-center gap-2">
                  <Select value={projectId} onChange={(e) => { setProjectId(e.target.value); if (e.target.value) { localStorage.setItem("test-studio:last-project", e.target.value); loadProject(e.target.value); } }} className="max-w-320">
                    <option value="">Select project</option>
                    {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </Select>
                  <Button onClick={() => projectId && loadProject(projectId)} disabled={!projectId || busy}>Open project</Button>
                  <Button variant="secondary" onClick={() => window.location.reload()}>Refresh</Button>
                </div>
              }
            />
          </CardBody>
        </Card>
      ) : (
        <>
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <Select value={projectId} onChange={(e) => { setProjectId(e.target.value); if (e.target.value) { localStorage.setItem("test-studio:last-project", e.target.value); loadProject(e.target.value); } }} className="max-w-320">
              <option value="">Select project</option>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
            <Badge tone="slate">Mode: {mode === "dry_run" ? "Test / Dry Run" : "Full Test Render"}</Badge>
            <Badge tone="amber">Test overrides are not saved to production settings</Badge>
          </div>

          {stepNav}

          <div className="grid gap-3 lg:grid-cols-[1fr,340px]">
            <div className="min-w-0">
              {step === 1 && projectStep}
              {step === 2 && contentStep}
              {step === 3 && aiStep}
              {step === 4 && mediaStep}
              {step === 5 && voiceStep}
              {step === 6 && videoStep}
              {step === 7 && budgetStep}
            </div>

            <div className="space-y-3 lg:sticky lg:top-20 lg:self-start">
              <Card>
                <CardHeader><CardTitle>Effective configuration</CardTitle></CardHeader>
                <CardBody className="space-y-1 text-xs text-text-muted">
                  <div className="flex justify-between gap-2"><span>Project</span><span className="text-right font-medium text-text">{defaults?.project?.name || "—"}</span></div>
                  <div className="flex justify-between gap-2"><span>Format</span><span className="text-right">{cfg?.content?.format || "—"}</span></div>
                  <div className="flex justify-between gap-2"><span>Topic</span><span className="max-w-180 truncate text-right">{cfg?.content?.topic || "—"}</span></div>
                  <div className="flex justify-between gap-2"><span>AI</span><span className="text-right">{cfg?.ai?.provider || "—"} · {cfg?.ai?.model || "—"}</span></div>
                  <div className="flex justify-between gap-2"><span>Voice</span><span className="text-right">{cfg?.voice?.tts_provider || "unconfigured"}</span></div>
                  <div className="flex justify-between gap-2"><span>Video</span><span className="text-right">{cfg?.video?.renderer || "—"} · {cfg?.video?.aspect_ratio || "—"}</span></div>
                  <div className="flex justify-between gap-2"><span>Budget ceiling</span><span className="text-right">${Number(cfg?.budget?.max_total_budget ?? 0).toFixed(2)}</span></div>
                </CardBody>
              </Card>
              <Card>
                <CardHeader><CardTitle>Estimate</CardTitle></CardHeader>
                <CardBody>
                  {estimate ? (
                    <div className="space-y-1 text-xs text-text-muted">
                      <div className="flex justify-between"><span>Total</span><span className="font-medium text-text">${Number(estimate.total_usd || 0).toFixed(4)}</span></div>
                      <div className="flex justify-between"><span>Unknown stages</span><span>{estimate.unknown_stages?.length ? estimate.unknown_stages.join(", ") : "none"}</span></div>
                      <div className="flex justify-between"><span>Blocked</span><span>{estimate.budget_check?.blocked ? "yes" : "no"}</span></div>
                    </div>
                  ) : <div className="text-text-muted">Run “Estimate cost” to calculate from the versioned pricing registry.</div>}
                  {estimate?.by_stage?.length > 0 && (
                    <div className="mt-2"><CostChart data={estimate.by_stage.map((s: any) => ({ label: s.stage, value: s.amount_usd || 0 }))} height={80} /></div>
                  )}
                </CardBody>
              </Card>
              <Card>
                <CardHeader><CardTitle>Next</CardTitle></CardHeader>
                <CardBody className="text-xs text-text-muted">
                  {step < 7 ? "Configure the remaining settings, then estimate and execute." : blocked ? "Resolve the budget block or explicitly authorize over-budget execution." : "Run the test. A full render produces a real MP4 and QC result, never an automatic publish."}
                  <div className="mt-2 flex gap-1">
                    {step > 1 && <Button size="sm" variant="ghost" onClick={() => setStep((s) => s - 1)}>Back</Button>}
                    {step < 7 && <Button size="sm" onClick={() => setStep((s) => s + 1)}>Next</Button>}
                  </div>
                </CardBody>
              </Card>
            </div>
          </div>

          {results}

          {historyPanel}
        </>
      )}

      <ConfirmDialog open={promoteOpen} title="Promote tested settings to production?"
        body={`This snapshots the current production configuration into ProjectConfigVersion and applies the tested values. A changelog is required for audit.\n\nRun: ${run?.name || "test run"}`}
        confirmLabel="Promote settings" onConfirm={() => promote("Promoted from Test Studio after successful render and review.")} onCancel={() => setPromoteOpen(false)} />
    </>
  );
}
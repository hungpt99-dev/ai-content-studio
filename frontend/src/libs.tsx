import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { LayoutTemplate } from "lucide-react";
import { api, errorMessage } from "./api";
import { Badge, Button, Card, CardBody, CardHeader, CardTitle, StatCard, StatusBadge, Spinner, EmptyState, ErrorState, PageHeader, Field, TextInput, Textarea, Select, Tabs, LoadingState } from "./ui";

type Project = { id: string; name: string; slug: string };

export function MediaLibrary() {
  const [items, setItems] = useState<any[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [form, setForm] = useState({ project_id: "", kind: "image", license: "", source_url: "", creator: "" });
  const [file, setFile] = useState<File | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const load = () => {
    const p = new URLSearchParams();
    if (kind) p.set("kind", kind);
    if (q) p.set("q", q);
    api.get(`/api/media?${p}`).then((d) => setItems(d.items || d || [])).catch((e) => setErr(errorMessage(e)));
  };
  useEffect(() => {
    api.get("/api/projects").then((d) => setProjects(d.items || [])).catch(() => {});
    load();
  }, []);

  const upload = async () => {
    if (!file) { setMsg("Choose a file first."); return; }
    const fd = new FormData();
    fd.append("file", file);
    if (form.project_id) fd.append("project_id", form.project_id);
    fd.append("kind", form.kind);
    if (form.license) fd.append("license", form.license);
    if (form.source_url) fd.append("source_url", form.source_url);
    if (form.creator) fd.append("creator", form.creator);
    try { await api.upload("/api/media/upload", fd); setMsg("Asset uploaded."); setFile(null); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  return (
    <>
      <PageHeader title="Media Library" subtitle="Project-aware assets with license verification and usage tracking."
        actions={<Select value={kind} onChange={(e) => { setKind(e.target.value); load(); }} className="max-w-220">
        <option value="">All types</option>
        {["image","video","audio","font","logo","music","sfx","other"].map((k) => <option key={k} value={k}>{k}</option>)}
      </Select>} />
      {msg && <div className="mb-3 rounded-lg bg-action-soft px-3 py-2 text-sm text-action">{msg}</div>}
      {err && <ErrorState message={err} onRetry={load} />}
      <div className="mb-3 grid gap-3 lg:grid-cols-[1fr,360px]">
        <Card>
          <CardHeader><CardTitle>{items.length} assets</CardTitle></CardHeader>
          <CardBody>
            {items.length === 0 && <EmptyState title="No assets" hint="Upload an asset or ingest from a source URL." />}
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-xs uppercase tracking-wide text-text">
                  <th className="py-2 pr-3">Asset</th><th className="py-2 pr-3">Type</th><th className="py-2 pr-3">Project</th>
                  <th className="py-2 pr-3">License</th><th className="py-2 pr-3">Verification</th><th className="py-2">Source</th>
                </tr></thead>
                <tbody>
                  {items.map((a: any) => (
                    <tr key={a.id} className="border-t border-border-strong">
                      <td className="py-2 pr-3"><div className="font-medium">{a.filename || a.name}</div><div className="text-xs text-text">{a.mime_type || ""}{a.file_size ? ` · ${Math.round(a.file_size / 1024)} KB` : ""}</div></td>
                      <td className="py-2 pr-3"><Badge tone="slate">{a.kind}</Badge></td>
                      <td className="py-2 pr-3 text-xs">{a.project_name || (a.project_id ? a.project_id.slice(0, 8) : "global")}</td>
                      <td className="py-2 pr-3 text-xs">{a.license || "—"}</td>
                      <td className="py-2 pr-3"><StatusBadge value={a.verification_status} /></td>
                      <td className="py-2 text-xs">{a.source_url ? <a href={a.source_url} className="text-action hover:underline" target="_blank" rel="noreferrer">source</a> : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Upload asset</CardTitle></CardHeader>
          <CardBody>
            <div className="space-y-2">
              <Field label="File"><input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} /></Field>
              <div className="grid gap-2 sm:grid-cols-2">
                <Field label="Project (optional)"><Select value={form.project_id} onChange={(e) => setForm({ ...form, project_id: e.target.value })}><option value="">Global / unassigned</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
                <Field label="Kind"><Select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
                  {["image","video","audio","font","logo","music","sfx","other"].map((k) => <option key={k} value={k}>{k}</option>)}
                </Select></Field>
                <Field label="License"><TextInput value={form.license} onChange={(e) => setForm({ ...form, license: e.target.value })} placeholder="e.g. CC BY 4.0" /></Field>
                <Field label="Creator"><TextInput value={form.creator} onChange={(e) => setForm({ ...form, creator: e.target.value })} /></Field>
                <Field label="Source URL" className="sm:col-span-2"><TextInput value={form.source_url} onChange={(e) => setForm({ ...form, source_url: e.target.value })} /></Field>
              </div>
              <Button onClick={upload} disabled={!file}>Upload</Button>
              <p className="text-xs text-text">Uploads are recorded with a license and verification status. Unverified assets are not treated as commercially reusable.</p>
            </div>
          </CardBody>
        </Card>
      </div>
    </>
  );
}

export function WorkflowStudio() {
  const [templates, setTemplates] = useState<any[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("");
  const [workflow, setWorkflow] = useState<any>(null);
  const [execs, setExecs] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [changelog, setChangelog] = useState("");
  const [stages, setStages] = useState<any[]>([]);
  const [versions, setVersions] = useState<any[]>([]);
  const [contents, setContents] = useState<any[]>([]);
  const [contentId, setContentId] = useState("");
  const [draft, setDraft] = useState<any>(null);

  const loadWorkflow = () => {
    if (!projectId) { setWorkflow(null); setVersions([]); setContents([]); return; }
    api.get(`/api/projects/${projectId}/workflow`).then((d) => {
      setWorkflow(d.workflow);
      setStages(d.workflow?.stages || []);
      setVersions(d.versions || []);
      setExecs(d.recent_executions || []);
      api.get(`/api/content?project_id=${projectId}&status=READY_FOR_REVIEW`).then((cd) => {
        const items = cd.items || cd || [];
        setContents(items);
        setContentId((cur) => cur || (items[0]?.id || ""));
      }).catch(() => {});
    }).catch((e) => setErr(errorMessage(e)));
  };

  useEffect(() => {
    api.get("/api/workflow-templates").then((d) => setTemplates(d.items || d || [])).catch(() => {});
    api.get("/api/projects").then((d) => setProjects(d.items || [])).catch(() => {});
  }, []);
  useEffect(() => { loadWorkflow(); }, [projectId]);

  const save = async () => {
    if (!workflow) return;
    try {
      const d = await api.patch(`/api/workflows/${workflow.id}`, { stages, changelog: changelog || undefined });
      setDraft(d);
      setMsg(d?.status === "draft"
        ? `Draft v${d?.version} saved. Active v${d?.current_version} is unchanged; approve and activate it to run.`
        : "Workflow configuration saved.");
      setChangelog(""); loadWorkflow();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const approveActivate = async (version: number) => {
    if (!workflow) return;
    try {
      await api.post(`/api/workflows/${workflow.id}/versions/${version}/approve`);
      await api.post(`/api/workflows/${workflow.id}/versions/${version}/activate`);
      setDraft(null); setMsg(`Version ${version} approved and activated.`); loadWorkflow();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const resume = async (executionId: string) => {
    if (!workflow) return;
    try {
      const d = await api.post(`/api/workflows/${workflow.id}/executions/${executionId}/resume`);
      setMsg(`Execution ${executionId.slice(0, 8)} resumed: ${d?.status || "running"}.`); loadWorkflow();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const toggle = (i: number, enabled: boolean) => {
    const next = [...stages];
    next[i] = { ...next[i], enabled };
    setStages(next);
  };

  const run = async () => {
    if (!workflow) return;
    if (!contentId) { setMsg("Select a content item to run."); return; }
    setMsg(null);
    try {
      const d = await api.post(`/api/workflows/${workflow.id}/execute`, { content_id: contentId });
      setMsg(`Execution ${d?.execution_id?.slice(0, 8) || "unknown"} · ${d?.status || "queued"}${d?.paused ? " (paused at approval)" : ""}. Refresh for progress.`);
      loadWorkflow();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  return (
    <>
      <PageHeader title="Workflow Studio" subtitle="Edits save as drafts; only approved and active versions run. Approvals pause the run and resume after your decision."
        actions={<Select value={projectId} onChange={(e) => setProjectId(e.target.value)} className="max-w-xs"><option value="">Select a project</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select>} />
      {msg && <div className="mb-3 rounded-lg bg-action-soft px-3 py-2 text-sm text-action">{msg}</div>}
      {err && <ErrorState message={err} onRetry={loadWorkflow} />}
      <div className="mb-3 grid gap-3 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Workflow templates</CardTitle></CardHeader>
          <CardBody>
            {templates.length === 0 && <EmptyState title="No templates" />}
            <ul className="divide-y divide-border">
              {templates.map((t: any) => (
                <li key={t.id} className="py-2">
                  <div className="text-sm font-medium">{t.name}</div>
                  <div className="text-xs text-text">{t.description || t.kind}</div>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Project workflow</CardTitle></CardHeader>
          <CardBody>
            {!workflow && <EmptyState title="No workflow selected" hint="Choose a project to inspect and configure its workflow." />}
            {workflow && (
              <>
                <div className="text-sm font-medium">{workflow.name} v{workflow.current_version} <StatusBadge value={workflow.status} /> <StatusBadge value={workflow.version_status || "active"} /></div>
                <div className="mt-1 text-xs text-text">Stages: {workflow.stages?.length || 0} · Trigger: {workflow.trigger_type || "manual"} {workflow.schedule_cron ? `(${workflow.schedule_cron})` : ""}</div>
                {workflow.version_status !== "active" && (
                  <div className="mt-2 rounded-lg bg-danger-soft p-2 text-xs text-danger">No active version. Approve and activate a version before running.</div>
                )}
                {draft && (
                  <div className="mt-2 rounded-lg bg-amber-50 p-2 text-xs text-amber-900">
                    Draft v{draft.version} saved. Active v{draft.current_version} is unchanged.
                    {!draft.validation?.ok && <span className="font-medium"> {draft.validation.errors?.length || 0} validation error(s).</span>}
                  </div>
                )}
                <div className="mt-2">
                  <Field label="Run content">
                    <Select value={contentId} onChange={(e) => setContentId(e.target.value)}>
                      <option value="">Select content…</option>
                      {contents.map((c: any) => <option key={c.id} value={c.id}>{c.title} ({c.status})</option>)}
                    </Select>
                  </Field>
                </div>
                <div className="mt-2">
                  <Field label="Changelog"><TextInput value={changelog} onChange={(e) => setChangelog(e.target.value)} placeholder="What changed in this version?" /></Field>
                </div>
                <div className="mt-2 flex flex-wrap gap-2">
                  <Button size="sm" onClick={run} disabled={!contentId || workflow.version_status !== "active"}>Run workflow</Button>
                  <Button size="sm" variant="secondary" onClick={save} disabled={!stages.length}>Save workflow version (draft)</Button>
                  {draft && <Button size="sm" variant="secondary" onClick={() => approveActivate(draft.version)}>Approve &amp; activate v{draft.version}</Button>}
                </div>
                {versions.length > 0 && (
                  <div className="mt-3 border-t border-border pt-2">
                    <div className="mb-1 text-xs font-medium text-text">Versions</div>
                    <ul className="divide-y divide-border text-xs">
                      {versions.map((v: any) => (
                        <li key={v.version} className="flex flex-wrap items-center justify-between gap-2 py-1">
                          <span>v{v.version} · <StatusBadge value={v.status || "active"} /> {v.is_current ? <span className="text-action">(active)</span> : null}</span>
                          {!v.is_current && v.status !== "active" && (
                            <Button size="sm" variant="ghost" onClick={() => approveActivate(v.version)}>Approve &amp; activate</Button>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}
          </CardBody>
        </Card>
      </div>

      {workflow && (
        <Card className="mb-3">
          <CardHeader><CardTitle>Stages</CardTitle></CardHeader>
          <CardBody>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-xs uppercase tracking-wide text-text">
                  <th className="py-2 pr-3">#</th><th className="py-2 pr-3">Enabled</th><th className="py-2 pr-3">Stage</th>
                  <th className="py-2 pr-3">Type</th><th className="py-2 pr-3">Prompt</th><th className="py-2 pr-3">Approval</th>
                  <th className="py-2 pr-3">Timeout</th><th className="py-2 pr-3">Retry</th><th className="py-2">Model</th>
                </tr></thead>
                <tbody>
                  {stages.map((s: any, i: number) => (
                    <tr key={s.id || i} className="border-t border-border-strong">
                      <td className="py-2 pr-3 text-text">{i + 1}</td>
                      <td className="py-2 pr-3"><input type="checkbox" checked={!!s.enabled} onChange={(e) => toggle(i, e.target.checked)} /></td>
                      <td className="py-2 pr-3"><input value={s.name || ""} onChange={(e) => { const n = [...stages]; n[i] = { ...n[i], name: e.target.value }; setStages(n); }} className="w-full rounded border border-border-strong px-2 py-1 text-sm" /></td>
                      <td className="py-2 pr-3 text-xs">{s.type}</td>
                      <td className="py-2 pr-3 text-xs">{s.prompt_id ? s.prompt_id.slice(0, 8) : "—"}</td>
                      <td className="py-2 pr-3"><input type="checkbox" checked={!!s.approval_required} onChange={(e) => { const n = [...stages]; n[i] = { ...n[i], approval_required: e.target.checked }; setStages(n); }} /></td>
                      <td className="py-2 pr-3"><input type="number" value={s.timeout_s ?? 300} onChange={(e) => { const n = [...stages]; n[i] = { ...n[i], timeout_s: Number(e.target.value) }; setStages(n); }} className="w-20 rounded border border-border-strong px-2 py-1 text-sm" /></td>
                      <td className="py-2 pr-3"><input type="number" value={s.retry ?? 0} onChange={(e) => { const n = [...stages]; n[i] = { ...n[i], retry: Number(e.target.value) }; setStages(n); }} className="w-16 rounded border border-border-strong px-2 py-1 text-sm" /></td>
                      <td className="py-2 text-xs">{s.model || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-text">Stage configuration is versioned. Saving creates a draft; execution uses the approved and active version. Disabled stages are skipped.</p>
          </CardBody>
        </Card>
      )}

      <Card>
        <CardHeader><CardTitle>Recent executions</CardTitle></CardHeader>
        <CardBody>
          {execs.length === 0 && <EmptyState title="No executions" />}
          <ul className="divide-y divide-border">
            {execs.map((e: any) => (
              <li key={e.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs">
                <span>{e.id.slice(0, 8)} · <StatusBadge value={e.status} /> · {e.current_stage || "—"}</span>
                <span className="flex flex-wrap items-center gap-2 text-text">
                  {e.error || (e.started_at ? new Date(e.started_at).toLocaleString() : "")}
                  {e.status === "awaiting_approval" && <Button size="sm" variant="ghost" onClick={() => resume(e.id)}>Resume</Button>}
                </span>
              </li>
            ))}
          </ul>
        </CardBody>
      </Card>
    </>
  );
}

export function PromptStudio() {
  const [prompts, setPrompts] = useState<any[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [selected, setSelected] = useState<any>(null);
  const [versions, setVersions] = useState<any[]>([]);
  const [form, setForm] = useState<any>({});
  const [test, setTest] = useState({ sample_input: "", variables: "", model: "", version: "" });
  const [output, setOutput] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const load = () => api.get("/api/prompts").then((d) => setPrompts(d.items || d || [])).catch((e) => setErr(errorMessage(e)));
  useEffect(() => { load(); api.get("/api/projects").then((d) => setProjects(d.items || [])).catch(() => {}); }, []);

  const open = (p: any) => {
    setSelected(p);
    setForm({ name: p.name, description: p.description, system_prompt: p.system_prompt, user_template: p.user_template, output_format: p.output_format, temperature: p.temperature, model: p.model, model_connection_id: p.model_connection_id });
    api.get(`/api/prompts/${p.id}/versions`).then((d) => setVersions(d.versions || d.items || d || [])).catch(() => setVersions([]));
    setOutput(null);
  };

  const save = async () => {
    if (!selected) return;
    try {
      await api.patch(`/api/prompts/${selected.id}`, form);
      setMsg("Prompt saved as a new version."); load(); open(selected);
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const runTest = async () => {
    if (!selected) return;
    setOutput(null);
    try {
      const d = await api.post(`/api/prompts/${selected.id}/test`, {
        sample_input: test.sample_input,
        variables: Object.fromEntries(test.variables.split("\n").filter(Boolean).map((l) => { const [k, ...v] = l.split("="); return [k.trim(), v.join("=").trim()]; })),
        model: test.model || undefined,
        version: test.version ? Number(test.version) : undefined,
      });
      setOutput(d.output ?? d.text ?? JSON.stringify(d));
    } catch (e) { setOutput(errorMessage(e)); }
  };

  const duplicate = async () => {
    if (!selected) return;
    try { const d = await api.post(`/api/prompts/${selected.id}/duplicate`, {}); setMsg(`Duplicated as ${d.name}`); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const archive = async () => {
    if (!selected) return;
    if (!confirm("Archive this prompt?")) return;
    try { await api.post(`/api/prompts/${selected.id}/archive`, {}); setMsg("Archived"); load(); setSelected(null); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  return (
    <>
      <PageHeader title="AI Prompt Studio" subtitle="Project-owned prompt libraries with version history, assignments and a safe test playground."
        actions={<Button onClick={() => setCreating(true)}>New prompt</Button>} />
      {msg && <div className="mb-3 rounded-lg bg-action-soft px-3 py-2 text-sm text-action">{msg}</div>}
      {err && <ErrorState message={err} onRetry={load} />}
      <div className="grid gap-4 lg:grid-cols-[320px,1fr]">
        <Card>
          <CardHeader><CardTitle>Prompts</CardTitle></CardHeader>
          <CardBody>
            {prompts.length === 0 && <EmptyState title="No prompts" />}
            <ul className="space-y-1">
              {prompts.map((p) => (
                <li key={p.id}>
                  <button onClick={() => open(p)} className={`block w-full rounded-lg px-2 py-1.5 text-left text-sm ${selected?.id === p.id ? "bg-action-soft font-medium text-action" : "hover:bg-surface-sunken"}`}>
                    {p.name}
                    <div className="text-xs text-text">{p.category} · v{p.current_version || p.version || "?"} {p.is_archived ? "· archived" : ""}</div>
                  </button>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>

        <div className="space-y-3">
          <Card>
            <CardHeader><CardTitle>{selected ? `Edit ${selected.name}` : "Select a prompt"}</CardTitle></CardHeader>
            <CardBody>
              {!selected && <EmptyState title="No prompt selected" hint="Select a prompt to edit, version or test it." />}
              {selected && (
                <>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <Field label="Name"><TextInput value={form.name || ""} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
                    <Field label="Description"><TextInput value={form.description || ""} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
                    <Field label="Output format"><TextInput value={form.output_format || "text"} onChange={(e) => setForm({ ...form, output_format: e.target.value })} /></Field>
                    <Field label="Model"><TextInput value={form.model || ""} onChange={(e) => setForm({ ...form, model: e.target.value })} /></Field>
                    <Field label="Temperature"><TextInput type="number" step="0.01" value={form.temperature ?? ""} onChange={(e) => setForm({ ...form, temperature: e.target.value === "" ? null : Number(e.target.value) })} /></Field>
                    <Field label="Model connection"><TextInput value={form.model_connection_id || ""} onChange={(e) => setForm({ ...form, model_connection_id: e.target.value })} /></Field>
                  </div>
                  <div className="mt-2"><Field label="System prompt"><Textarea rows={5} value={form.system_prompt || ""} onChange={(e) => setForm({ ...form, system_prompt: e.target.value })} /></Field></div>
                  <div className="mt-2"><Field label="User template ({{variables}})"><Textarea rows={4} value={form.user_template || ""} onChange={(e) => setForm({ ...form, user_template: e.target.value })} /></Field></div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Button onClick={save}>Save new version</Button>
                    <Button size="sm" variant="secondary" onClick={duplicate}>Duplicate</Button>
                    <Button size="sm" variant="ghost" onClick={archive}>Archive</Button>
                  </div>
                  <div className="mt-3">
                    <div className="mb-1 text-xs font-medium">Versions</div>
                    <ul className="flex flex-wrap gap-1">
                      {versions.map((v: any) => <li key={v.id}><Badge tone={v.id === selected.current_version_id ? "green" : "slate"}>v{v.version}</Badge></li>)}
                    </ul>
                  </div>
                </>
              )}
            </CardBody>
          </Card>

          <Card>
            <CardHeader><CardTitle>Test playground</CardTitle></CardHeader>
            <CardBody>
              <div className="grid gap-2 sm:grid-cols-2">
                <Field label="Sample input" className="sm:col-span-2"><Textarea rows={2} value={test.sample_input} onChange={(e) => setTest({ ...test, sample_input: e.target.value })} placeholder="Topic or content to generate" /></Field>
                <Field label="Variables (key=value per line)" className="sm:col-span-2"><Textarea rows={2} value={test.variables} onChange={(e) => setTest({ ...test, variables: e.target.value })} /></Field>
                <Field label="Model override"><TextInput value={test.model} onChange={(e) => setTest({ ...test, model: e.target.value })} /></Field>
                <Field label="Prompt version"><TextInput value={test.version} onChange={(e) => setTest({ ...test, version: e.target.value })} placeholder="latest" /></Field>
              </div>
              <div className="mt-2 flex gap-2">
                <Button onClick={runTest} disabled={!selected}>Run test</Button>
                {!selected && <span className="text-xs text-text">Select a prompt first.</span>}
              </div>
              {output && <pre className="mt-2 max-h-260 overflow-auto rounded-lg bg-surface-inverse p-3 text-xs whitespace-pre-wrap text-inverse">{output}</pre>}
              <p className="mt-2 text-xs text-text">Test runs are not saved to production prompts. Saving creates an explicit new version.</p>
            </CardBody>
          </Card>
        </div>
      </div>

      {creating && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-overlay p-4" onClick={() => setCreating(false)}>
          <div className="w-full max-w-lg rounded-xl2 bg-surface p-5" onClick={(e) => e.stopPropagation()}>
            <div className="text-base font-semibold">New prompt</div>
            <div className="mt-3 grid gap-2">
              <Field label="Name"><TextInput id="np-name" /></Field>
              <Field label="Category"><TextInput id="np-cat" placeholder="script" /></Field>
              <Field label="Project (optional, global if empty)"><Select id="np-proj"><option value="">Global</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>
              <Field label="System prompt"><Textarea id="np-sys" rows={3} /></Field>
              <Field label="User template"><Textarea id="np-user" rows={3} /></Field>
            </div>
            <div className="mt-3 flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setCreating(false)}>Cancel</Button>
              <Button onClick={async () => {
                try {
                  const body = {
                    name: (document.getElementById("np-name") as HTMLInputElement).value,
                    category: (document.getElementById("np-cat") as HTMLInputElement).value || "general",
                    project_id: (document.getElementById("np-proj") as HTMLSelectElement).value || null,
                    system_prompt: (document.getElementById("np-sys") as HTMLTextAreaElement).value,
                    user_template: (document.getElementById("np-user") as HTMLTextAreaElement).value,
                  };
                  await api.post("/api/prompts", body); setMsg("Prompt created"); setCreating(false); load();
                } catch (e) { setMsg(errorMessage(e)); }
              }}>Create</Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

export function TemplatesPage() {
  const [tab, setTab] = useState<"style" | "content">("style");
  const [items, setItems] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [form, setForm] = useState({ name: "", kind: "video", description: "", project_id: "" });
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(false);
  const [styleItems, setStyleItems] = useState<any[]>([]);
  const [styleLoading, setStyleLoading] = useState(false);
  const [styleErr, setStyleErr] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<any>(null);
  const [analysisId, setAnalysisId] = useState<string | null>(null);
  const [showAnalyze, setShowAnalyze] = useState(false);
  const [analysisFile, setAnalysisFile] = useState<File | null>(null);
  const [analysisUrl, setAnalysisUrl] = useState("");
  const [analysisProject, setAnalysisProject] = useState("");
  const [analysisBusy, setAnalysisBusy] = useState(false);
  const [detail, setDetail] = useState<any>(null);
  const [showVersion, setShowVersion] = useState(false);
  const [versionSpec, setVersionSpec] = useState("");
  const [versionBusy, setVersionBusy] = useState(false);
  const [versionMsg, setVersionMsg] = useState<string | null>(null);

  const load = () => {
    setErr(null);
    setLoading(true);
    api.get("/api/templates")
      .then((d) => setItems(d.items || d || []))
      .catch((e) => setErr(errorMessage(e)))
      .finally(() => setLoading(false));
  };

  const loadStyle = () => {
    setStyleErr(null);
    setStyleLoading(true);
    Promise.all([
      api.get("/api/style-templates?limit=100"),
      api.get("/api/style-templates/analyses?limit=20"),
    ]).then(([t, a]) => {
      setStyleItems(t.items || []);
      setAnalysis(null);
      setAnalysisId(null);
    }).catch((e) => setStyleErr(errorMessage(e)))
      .finally(() => setStyleLoading(false));
  };

  useEffect(() => {
    api.get("/api/projects").then((d) => setProjects(d.items || [])).catch(() => {});
    if (tab === "content") load();
    if (tab === "style") loadStyle();
  }, [tab]);

  useEffect(() => {
    if (!analysisId) return;
    let timer: number | undefined;
    const tick = async () => {
      try {
        const d = await api.get(`/api/style-templates/analyses/${analysisId}`);
        setAnalysis(d);
        if (["succeeded", "failed", "unavailable"].includes(d.status)) {
          setAnalysisId(null);
          loadStyle();
        } else {
          timer = window.setTimeout(tick, 3000);
        }
      } catch (e) {
        setAnalysis((prev: any) => ({ ...(prev || {}), error: errorMessage(e) }));
        setAnalysisId(null);
      }
    };
    tick();
    return () => window.clearTimeout(timer);
  }, [analysisId]);

  const startAnalysis = async () => {
    if (!analysisFile && !analysisUrl) {
      setMsg("Choose a video file or a TikTok/YouTube URL.");
      return;
    }
    setAnalysisBusy(true);
    setMsg(null);
    try {
      const fd = new FormData();
      if (analysisFile) fd.append("file", analysisFile);
      else fd.append("url", analysisUrl);
      if (analysisProject) fd.append("project_id", analysisProject);
      fd.append("create_template", "true");
      const d = await api.post("/api/style-templates/analyses", fd);
      setAnalysis(d);
      setAnalysisId(d.id);
      setShowAnalyze(false);
      setAnalysisFile(null);
      setAnalysisUrl("");
    } catch (e) {
      setMsg(errorMessage(e));
    } finally {
      setAnalysisBusy(false);
    }
  };

  const openDetail = async (t: any) => {
    setDetail(null);
    try {
      const d = await api.get(`/api/style-templates/${t.id}`);
      setDetail(d);
      setVersionSpec(d?.spec ? JSON.stringify(d.spec, null, 2) : "");
      setShowVersion(false);
      setVersionMsg(null);
    } catch (e) {
      setMsg(errorMessage(e));
    }
  };

  const createVersion = async () => {
    if (!detail?.template?.id) { setVersionMsg("Select a template first."); return; }
    let spec: any;
    try { spec = JSON.parse(versionSpec); }
    catch { setVersionMsg("The spec is not valid JSON."); return; }
    setVersionBusy(true);
    setVersionMsg(null);
    try {
      await api.post(`/api/style-templates/${detail.template.id}/versions`, { spec });
      setVersionMsg("New version created.");
      setShowVersion(false);
      setDetail(await api.get(`/api/style-templates/${detail.template.id}`));
    } catch (e) {
      setVersionMsg(errorMessage(e));
    } finally {
      setVersionBusy(false);
    }
  };

  const create = async () => {
    try {
      await api.post("/api/templates", { name: form.name, kind: form.kind, description: form.description, project_id: form.project_id || null });
      setMsg("Template created.");
      setForm({ name: "", kind: "video", description: "", project_id: "" });
      load();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const toggle = async (t: any) => {
    try {
      await api.post(`/api/templates/${t.id}/status`, { status: t.active ? "retired" : "active" });
      setMsg("Status updated.");
      load();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const actionUnavailable = "Run creation/instantiation is not wired in this build, so Use stays disabled rather than faking a result.";
  const contentKinds = ["video", "intro", "outro", "ranking", "tier_list", "countdown", "versus", "showcase", "subtitle", "background"];

  return (
    <>
      <PageHeader title="Templates" subtitle="Style templates (brand and layout presets) are kept separate from content templates (video, intro, outro and similar)."
        actions={<Button onClick={() => setTab("content")}>Create content template</Button>} />

      {msg && <div className="mb-3 rounded-lg bg-action-soft px-3 py-2 text-sm text-action">{msg}</div>}
      <div className="mb-3 rounded-lg border border-border bg-surface-muted/40 px-3 py-2 text-xs text-text-muted">
        Style templates are created by analysis-only <code className="font-mono">rea-video decompose</code>; the source
        is never reused in output. Content templates remain separate under <code className="font-mono">/api/templates</code>.
      </div>

      <Tabs
        tabs={[
          { id: "style", label: "Style templates" },
          { id: "content", label: "Content templates" },
        ]}
        value={tab}
        onChange={(id) => setTab(id as "style" | "content")}
      />

      {tab === "style" ? (
        <>
          {analysis && (
            <Card className="mb-3">
              <CardHeader className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle>Analysis {analysis.id ? String(analysis.id).slice(0, 8) : ""}</CardTitle>
                <StatusBadge value={analysis.status} />
              </CardHeader>
              <CardBody>
                <div className="text-sm">
                  {analysis.status === "queued" || analysis.status === "running"
                    ? "Analyzing the source. This is analysis only; no generation or source reuse is started."
                    : analysis.status === "succeeded"
                      ? "Analysis succeeded. A style template version was created when the analysis requested one."
                      : "The analysis did not complete. No style template was generated."}
                </div>
                {analysis.error_message && <div className="mt-2 text-xs text-danger">{analysis.error_message}</div>}
                {analysis.template_id && (
                  <div className="mt-2 text-xs text-text-muted">
                    Template: <code className="font-mono">{analysis.template_id ? String(analysis.template_id).slice(0, 8) : "—"}</code>
                  </div>
                )}
              </CardBody>
            </Card>
          )}

          {showAnalyze && (
            <Card className="mb-3">
              <CardHeader><CardTitle>Analyze a reference video</CardTitle></CardHeader>
              <CardBody>
                <div className="grid gap-2 sm:grid-cols-2">
                  <label className="text-xs text-text-muted">
                    Video file
                    <input
                      type="file"
                      accept="video/*"
                      className="mt-1 w-full rounded-md border border-border bg-surface px-2 py-2 text-sm"
                      onChange={(e) => setAnalysisFile(e.target.files?.[0] || null)}
                    />
                  </label>
                  <TextInput
                    placeholder="Or TikTok/YouTube URL"
                    value={analysisUrl}
                    onChange={(e) => setAnalysisUrl(e.target.value)}
                  />
                  <Select
                    value={analysisProject}
                    onChange={(e) => setAnalysisProject(e.target.value)}
                    className="sm:col-span-2"
                  >
                    <option value="">Org-level / no project</option>
                    {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </Select>
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <Button onClick={startAnalysis} disabled={analysisBusy || (!analysisFile && !analysisUrl)}>
                    {analysisBusy ? "Starting analysis…" : "Start analysis"}
                  </Button>
                  <span className="text-xs text-text-muted">
                    Uploads are size/duration capped; URLs are allowlisted. The source is stored only for this analysis.
                  </span>
                </div>
              </CardBody>
            </Card>
          )}

          <Card>
            <CardHeader className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle>Style templates</CardTitle>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" onClick={() => setShowAnalyze((v) => !v)}>
                  {showAnalyze ? "Cancel" : "Analyze reference video"}
                </Button>
                <Button size="sm" variant="secondary" onClick={loadStyle} disabled={styleLoading}>
                  {styleLoading ? "Loading…" : "Refresh"}
                </Button>
              </div>
            </CardHeader>
            <CardBody>
              {styleLoading ? (
                <LoadingState label="Loading style templates" rows={4} />
              ) : styleErr ? (
                <ErrorState message={styleErr} onRetry={loadStyle} />
              ) : styleItems.length === 0 ? (
                <EmptyState
                  title="No style templates yet"
                  hint="Analyze an uploaded video or an allowlisted TikTok/YouTube URL. The result is saved as an editable, versioned style spec."
                />
              ) : (
                <div className="grid gap-3 md:grid-cols-2">
                  {styleItems.map((t) => (
                    <div key={t.id} className="rounded-lg border border-border p-3">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-medium text-text">{t.name}</div>
                          <div className="mt-0.5 text-xs text-text-muted">
                            v{t.current_version} · {t.status} · {t.kind}
                          </div>
                        </div>
                        <Badge tone="slate">{String(t.id).slice(0, 8)}</Badge>
                      </div>
                      <div className="mt-2 flex flex-wrap gap-2">
                        <Button size="sm" variant="secondary" onClick={() => openDetail(t)}>Details</Button>
                        <Button size="sm" disabled title={actionUnavailable}>Use</Button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardBody>
          </Card>

          {detail && (
            <Card className="mt-3">
              <CardHeader className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle>Template detail</CardTitle>
                <Button size="sm" variant="ghost" onClick={() => setDetail(null)}>Close</Button>
              </CardHeader>
              <CardBody>
                <div className="grid gap-2 sm:grid-cols-3">
                  <div><div className="text-xs text-text-muted">Shots</div><div className="text-sm">{detail.shot_count ?? 0}</div></div>
                  <div><div className="text-xs text-text-muted">Unknowns</div><div className="text-sm">{detail.unknown_count ?? 0}</div></div>
                  <div><div className="text-xs text-text-muted">Version</div><div className="text-sm">{detail.version?.version || "—"}</div></div>
                </div>
                {detail.spec && (
                  <details className="mt-3">
                    <summary className="cursor-pointer text-sm font-medium">Normalized style spec</summary>
                    <pre className="mt-2 overflow-auto rounded-md bg-surface-muted p-3 text-xs">
                      {JSON.stringify(detail.spec, null, 2)}
                    </pre>
                  </details>
                )}
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <Button size="sm" onClick={() => setShowVersion((v) => !v)}>
                    {showVersion ? "Cancel new version" : "New version"}
                  </Button>
                  {versionMsg && <span className="text-xs text-text-muted">{versionMsg}</span>}
                </div>
                {showVersion && (
                  <div className="mt-2">
                    <label className="text-xs text-text-muted">New version spec (JSON)</label>
                    <textarea
                      className="mt-1 w-full rounded-md border border-border bg-surface p-2 font-mono text-xs"
                      rows={8}
                      value={versionSpec}
                      onChange={(e) => setVersionSpec(e.target.value)}
                    />
                    <div className="mt-2 flex items-center gap-2">
                      <Button size="sm" variant="primary" disabled={versionBusy} onClick={createVersion}>
                        {versionBusy ? "Creating…" : "Create version"}
                      </Button>
                      <span className="text-xs text-text-muted">
                        The new version becomes current; the previous version stays available.
                      </span>
                    </div>
                  </div>
                )}
              </CardBody>
            </Card>
          )}
        </>
      ) : (
        <>
          <Card className="mb-3">
            <CardHeader><CardTitle>Create content template</CardTitle></CardHeader>
            <CardBody>
              <div className="grid gap-2 sm:grid-cols-4">
                <TextInput placeholder="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                <Select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
                  {contentKinds.map((k) => <option key={k} value={k}>{k}</option>)}
                </Select>
                <TextInput placeholder="Description" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
                <Select value={form.project_id} onChange={(e) => setForm({ ...form, project_id: e.target.value })}>
                  <option value="">Global / shared</option>
                  {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </Select>
              </div>
              <div className="mt-2 flex items-center gap-2">
                <Button onClick={create}>Create template</Button>
                <span className="text-xs text-text-muted">Content templates only; style templates need a separate API.</span>
              </div>
            </CardBody>
          </Card>

          {err && <ErrorState message={err} onRetry={load} />}
          <Card>
            <CardHeader className="flex items-center justify-between">
              <CardTitle>Content templates</CardTitle>
              <span className="text-xs text-text-muted">
                {loading ? "Loading…" : `${items.length} active template${items.length === 1 ? "" : "s"}`}
              </span>
            </CardHeader>
            <CardBody>
              {loading ? (
                <LoadingState label="Loading content templates" rows={4} />
              ) : err ? null : items.length === 0 ? (
                <EmptyState title="No content templates" hint="Create one above or import one from the renderer library." />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="text-left text-xs uppercase tracking-wide text-text">
                        <th className="py-2 pr-3">Name</th><th className="py-2 pr-3">Kind</th><th className="py-2 pr-3">Project</th>
                        <th className="py-2 pr-3">Status</th><th className="py-2 pr-3">Formats</th><th className="py-2">Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {items.map((t) => (
                        <tr key={t.id} className="border-t border-border-strong align-top">
                          <td className="py-2 pr-3">
                            <div className="font-medium">{t.name}</div>
                            <div className="text-xs text-text">v{t.version}</div>
                          </td>
                          <td className="py-2 pr-3"><Badge tone="slate">{t.kind}</Badge></td>
                          <td className="py-2 pr-3 text-xs">{t.project_name || "shared"}</td>
                          <td className="py-2 pr-3"><StatusBadge value={t.status || (t.active ? "active" : "retired")} /></td>
                          <td className="py-2 pr-3 text-xs">{(t.supported_formats || []).join(", ") || "—"}</td>
                          <td className="py-2">
                            <div className="flex flex-wrap gap-1">
                              <Button size="sm" variant="ghost" disabled title={actionUnavailable}>Analyze</Button>
                              <Button size="sm" variant="ghost" disabled title={actionUnavailable}>Use</Button>
                              <Button size="sm" variant="secondary" onClick={() => toggle(t)}>
                                {t.active ? "Retire" : "Activate"}
                              </Button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </CardBody>
          </Card>
          <p className="mt-2 text-xs text-text-muted">
            Analyze and Use call endpoints that do not exist in this build; they are disabled. Status changes still use
            the implemented template status endpoint.
          </p>
        </>
      )}
    </>
  );
}

export function SocialAccounts() {
  const [accounts, setAccounts] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [form, setForm] = useState({ platform: "tiktok", account_label: "", handle: "", capabilities: "{}" });
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = () => {
    api.get("/api/social/accounts").then((d) => setAccounts(d.items || d || [])).catch((e) => setErr(errorMessage(e)));
    api.get("/api/publishing").then((d) => setJobs(d.items || d || [])).catch(() => {});
    api.get("/api/projects").then((d) => setProjects(d.items || [])).catch(() => {});
  };
  useEffect(() => { load(); }, []);

  const connect = async () => {
    try {
      await api.post("/api/social/accounts", {
        platform: form.platform, account_label: form.account_label, handle: form.handle || null,
        capabilities: JSON.parse(form.capabilities || "{}"),
      });
      setMsg("Account connected."); setForm({ platform: "tiktok", account_label: "", handle: "", capabilities: "{}" }); load();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const disconnect = async (id: string) => {
    if (!confirm("Disconnect this account?")) return;
    try { await api.post(`/api/social/accounts/${id}/disconnect`, {}); setMsg("Disconnected."); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const retry = async (id: string) => {
    try { await api.post(`/api/publishing/${id}/retry`, {}); setMsg("Retry queued."); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  return (
    <>
      <PageHeader title="Social Accounts" subtitle="Connect publishing accounts per project, inspect capabilities and retry failed publishing."
        actions={<Select value={form.platform} onChange={(e) => setForm({ ...form, platform: e.target.value })} className="max-w-200">
        {["tiktok","youtube","facebook","instagram","x","linkedin"].map((p) => <option key={p} value={p}>{p}</option>)}
      </Select>} />
      {msg && <div className="mb-3 rounded-lg bg-action-soft px-3 py-2 text-sm text-action">{msg}</div>}
      {err && <ErrorState message={err} onRetry={load} />}
      <div className="mb-3 grid gap-3 lg:grid-cols-[1fr,360px]">
        <Card>
          <CardHeader><CardTitle>Accounts ({accounts.length})</CardTitle></CardHeader>
          <CardBody>
            {accounts.length === 0 && <EmptyState title="No accounts" hint="Connect a platform account to enable publishing." />}
            <ul className="divide-y divide-border">
              {accounts.map((a) => (
                <li key={a.id} className="flex flex-wrap items-center justify-between py-2">
                  <div>
                    <div className="text-sm font-medium">{a.account_label} <Badge tone="slate">{a.platform}</Badge></div>
                    <div className="text-xs text-text">{a.handle || a.platform_account_id || "—"} · {a.status}</div>
                  </div>
                  <div className="flex gap-2">
                    <Button size="sm" variant="danger" onClick={() => disconnect(a.id)}>Disconnect</Button>
                  </div>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Connect account</CardTitle></CardHeader>
          <CardBody>
            <div className="space-y-2">
              <Field label="Label"><TextInput value={form.account_label} onChange={(e) => setForm({ ...form, account_label: e.target.value })} placeholder="TikTok - Main" /></Field>
              <Field label="Handle / id"><TextInput value={form.handle} onChange={(e) => setForm({ ...form, handle: e.target.value })} /></Field>
              <Field label="Capabilities (JSON)"><Textarea rows={2} value={form.capabilities} onChange={(e) => setForm({ ...form, capabilities: e.target.value })} /></Field>
              <Button onClick={connect}>Connect</Button>
              <p className="text-xs text-text">Credentials are stored server-side and never returned to the browser.</p>
            </div>
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader><CardTitle>Publishing jobs ({jobs.length})</CardTitle></CardHeader>
        <CardBody>
          {jobs.length === 0 && <EmptyState title="No publishing jobs" hint="Submit approved content to a connected account to create a job." />}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs uppercase tracking-wide text-text">
                <th className="py-2 pr-3">Job</th><th className="py-2 pr-3">Content</th><th className="py-2 pr-3">Account</th><th className="py-2 pr-3">Status</th><th className="py-2 pr-3">Created</th><th className="py-2">Action</th>
              </tr></thead>
              <tbody>
                {jobs.map((j) => (
                  <tr key={j.id} className="border-t border-border-strong">
                    <td className="py-2 pr-3 font-mono text-xs">{j.id.slice(0, 8)}</td>
                    <td className="py-2 pr-3 text-xs">{j.content_title || j.content_id?.slice(0, 8)}</td>
                    <td className="py-2 pr-3 text-xs">{j.account_label || j.social_account_id?.slice(0, 8)}</td>
                    <td className="py-2 pr-3"><StatusBadge value={j.status} /></td>
                    <td className="py-2 pr-3 text-xs">{j.created_at ? new Date(j.created_at).toLocaleString() : "—"}</td>
                    <td className="py-2"><Button size="sm" variant="secondary" onClick={() => retry(j.id)}>Retry</Button></td>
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

export function Analytics() {
  const [items, setItems] = useState<any[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [filters, setFilters] = useState({ project_id: "", platform: "", fmt: "", start: "", end: "" });
  const [err, setErr] = useState<string | null>(null);

  const load = () => {
    const p = new URLSearchParams();
    if (filters.project_id) p.set("project_id", filters.project_id);
    if (filters.platform) p.set("platform", filters.platform);
    if (filters.fmt) p.set("fmt", filters.fmt);
    if (filters.start) p.set("start", filters.start);
    if (filters.end) p.set("end", filters.end);
    api.get(`/api/analytics?${p}`).then((d) => setItems(d.items || [])).catch((e) => setErr(errorMessage(e)));
  };
  useEffect(() => { api.get("/api/projects").then((d) => setProjects(d.items || [])).catch(() => {}); }, []);
  useEffect(() => { load(); }, [filters]);

  const views = items.reduce((a, r) => a + (r.views || 0), 0);
  const likes = items.reduce((a, r) => a + (r.likes || 0), 0);
  const comments = items.reduce((a, r) => a + (r.comments || 0), 0);
  const shares = items.reduce((a, r) => a + (r.shares || 0), 0);

  return (
    <>
      <PageHeader title="Analytics" subtitle="Imported performance snapshots. Calculated metrics derive from imported rows; missing data is unavailable."
        actions={<Button variant="secondary" onClick={load}>Refresh</Button>} />
      <div className="mb-3 grid gap-2 sm:grid-cols-6">
        <Select value={filters.project_id} onChange={(e) => setFilters({ ...filters, project_id: e.target.value })}><option value="">All projects</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select>
        <TextInput placeholder="Platform" value={filters.platform} onChange={(e) => setFilters({ ...filters, platform: e.target.value })} />
        <TextInput placeholder="Format" value={filters.fmt} onChange={(e) => setFilters({ ...filters, fmt: e.target.value })} />
        <input type="date" value={filters.start} onChange={(e) => setFilters({ ...filters, start: e.target.value })} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm" />
        <input type="date" value={filters.end} onChange={(e) => setFilters({ ...filters, end: e.target.value })} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm" />
        <Button variant="secondary" onClick={load}>Apply</Button>
      </div>
      <div className="mb-3 grid gap-3 sm:grid-cols-4">
        <StatCard label="Views (imported)" value={views || "—"} />
        <StatCard label="Likes" value={likes || "—"} />
        <StatCard label="Comments" value={comments || "—"} />
        <StatCard label="Shares" value={shares || "—"} />
      </div>
      <Card>
        <CardHeader><CardTitle>Snapshot rows ({items.length})</CardTitle></CardHeader>
        <CardBody>
          {items.length === 0 && <EmptyState title="No imported metrics" hint="Connect accounts or ingest platform metrics to populate analytics." />}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs uppercase tracking-wide text-text">
                <th className="py-2 pr-3">Date</th><th className="py-2 pr-3">Project</th><th className="py-2 pr-3">Platform</th><th className="py-2 pr-3">Views</th>
                <th className="py-2 pr-3">Likes</th><th className="py-2 pr-3">Comments</th><th className="py-2 pr-3">Shares</th><th className="py-2">Source</th>
              </tr></thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.id} className="border-t border-border-strong">
                    <td className="py-2 pr-3">{r.metric_date}</td>
                    <td className="py-2 pr-3 text-xs">{r.project_id?.slice(0, 8)}</td>
                    <td className="py-2 pr-3"><Badge tone="slate">{r.platform}</Badge></td>
                    <td className="py-2 pr-3">{r.views}</td>
                    <td className="py-2 pr-3">{r.likes}</td>
                    <td className="py-2 pr-3">{r.comments}</td>
                    <td className="py-2 pr-3">{r.shares}</td>
                    <td className="py-2 text-xs text-text">{r.source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-text">Imported snapshots are labelled imported. Calculated metrics (engagement rate, totals) are derived from these rows only.</p>
        </CardBody>
      </Card>
    </>
  );
}

export function Settings() {
  const [status, setStatus] = useState<any>(null);
  const [audit, setAudit] = useState<any[]>([]);
  const [users, setUsers] = useState<any[]>([]);
  const [providers, setProviders] = useState<any[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [newUser, setNewUser] = useState({ email: "", password: "", display_name: "", global_role: "viewer" });
  const [newProvider, setNewProvider] = useState({ name: "", provider: "openai_compatible", base_url: "", api_key: "", default_model: "", is_default: true });
  const [savingProvider, setSavingProvider] = useState(false);

  const load = () => {
    api.get("/api/system/status").then(setStatus).catch((e) => setErr(errorMessage(e)));
    api.get("/api/system/audit").then((d) => setAudit(d.items || d || [])).catch(() => {});
    api.get("/api/system/users").then((d) => setUsers(d.items || d || [])).catch(() => {});
    api.get("/api/system/providers").then((d) => setProviders(d.items || d || [])).catch(() => {});
  };
  useEffect(() => { load(); }, []);

  const createUser = async () => {
    try { await api.post("/api/system/users", newUser); setMsg("User created."); setNewUser({ email: "", password: "", display_name: "", global_role: "viewer" }); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const createProvider = async (e: FormEvent) => {
    e.preventDefault();
    if (!newProvider.name.trim()) { setMsg("Provider name is required."); return; }
    setSavingProvider(true);
    try {
      await api.post("/api/system/providers", {
        name: newProvider.name.trim(),
        provider: newProvider.provider,
        base_url: newProvider.base_url || null,
        api_key: newProvider.api_key || null,
        default_model: newProvider.default_model || null,
        is_default: newProvider.is_default,
      });
      setNewProvider({ name: "", provider: "openai_compatible", base_url: "", api_key: "", default_model: "", is_default: false });
      setMsg("Provider connection saved.");
      load();
    } catch (e) {
      setMsg(errorMessage(e));
    } finally {
      setSavingProvider(false);
    }
  };

  const testProvider = async (id: string) => {
    try { await api.post(`/api/system/providers/${id}/test`, {}); setMsg("Provider tested."); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const revokeProvider = async (id: string) => {
    if (!window.confirm("Revoke this provider's stored key? You can add a new one afterward.")) return;
    try { await api.post(`/api/providers/${id}/revoke`, {}); setMsg("Provider key revoked."); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const activeProviders = providers.filter((p) => p.status !== "revoked");

  return (
    <>
      <PageHeader title="System Settings" subtitle="Health, audit trail, users and provider connections. Secrets are never exposed." />
      {msg && <div className="mb-3 rounded-lg bg-action-soft px-3 py-2 text-sm text-action">{msg}</div>}
      {err && <ErrorState message={err} onRetry={load} />}
      <div className="mb-3 grid gap-3 sm:grid-cols-3">
        <StatCard label="Database schema" value={status?.database || "—"} />
        <StatCard label="n8n executions (recent)" value={status?.n8n?.recent_executions ?? "—"} />
        <StatCard label="Renderer" value={status?.renderer?.configured ? "reachable" : "—"} />
      </div>

      <div className="mb-3 grid gap-3 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle>Users</CardTitle></CardHeader>
          <CardBody>
            <ul className="divide-y divide-border">
              {users.map((u) => (
                <li key={u.id} className="flex flex-wrap items-center justify-between py-2 text-sm">
                  <span>{u.display_name || u.email}<span className="ml-2 text-xs text-text">{u.email} · {u.global_role}</span></span>
                  <Badge tone={u.is_active ? "green" : "red"}>{u.is_active ? "active" : "inactive"}</Badge>
                </li>
              ))}
            </ul>
            <div className="mt-3 grid gap-2 sm:grid-cols-2">
              <Field label="Email"><TextInput value={newUser.email} onChange={(e) => setNewUser({ ...newUser, email: e.target.value })} /></Field>
              <Field label="Display name"><TextInput value={newUser.display_name} onChange={(e) => setNewUser({ ...newUser, display_name: e.target.value })} /></Field>
              <Field label="Password"><TextInput type="password" value={newUser.password} onChange={(e) => setNewUser({ ...newUser, password: e.target.value })} /></Field>
              <Field label="Role"><Select value={newUser.global_role} onChange={(e) => setNewUser({ ...newUser, global_role: e.target.value })}>
                <option value="owner">Owner</option><option value="admin">Administrator</option><option value="manager">Project Manager</option>
                <option value="editor">Editor</option><option value="reviewer">Reviewer</option><option value="viewer">Viewer</option>
              </Select></Field>
            </div>
            <div className="mt-2"><Button onClick={createUser}>Create user</Button></div>
          </CardBody>
        </Card>
        <Card>
          <CardHeader><CardTitle>Provider connections</CardTitle></CardHeader>
          <CardBody>
            {activeProviders.length === 0 && <EmptyState title="No providers configured" hint="Add a connection below; secrets stay server-side." />}
            <ul className="divide-y divide-border">
              {activeProviders.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                  <span>{p.name || p.provider}<span className="ml-2 text-xs text-text">{p.provider}{p.default_model ? ` · ${p.default_model}` : ""}</span></span>
                  <span className="flex items-center gap-2">
                    <StatusBadge value={p.status} />
                    <Button size="sm" variant="subtle" onClick={() => testProvider(p.id)}>Test</Button>
                    <Button size="sm" variant="ghost" onClick={() => revokeProvider(p.id)}>Revoke</Button>
                  </span>
                </li>
              ))}
            </ul>
            <form onSubmit={createProvider} className="mt-4 grid gap-2 sm:grid-cols-2">
              <Field label="Name" className="sm:col-span-2">
                <TextInput value={newProvider.name} onChange={(e) => setNewProvider({ ...newProvider, name: e.target.value })} placeholder="e.g. Local model" />
              </Field>
              <Field label="Provider">
                <Select value={newProvider.provider} onChange={(e) => setNewProvider({ ...newProvider, provider: e.target.value })}>
                  <option value="openai_compatible">OpenAI-compatible</option>
                  <option value="local">Local</option>
                  <option value="openai">OpenAI</option>
                  <option value="anthropic">Anthropic</option>
                </Select>
              </Field>
              <Field label="Default model">
                <TextInput value={newProvider.default_model} onChange={(e) => setNewProvider({ ...newProvider, default_model: e.target.value })} placeholder="gpt-4o-mini / llama3.1" />
              </Field>
              <Field label="Base URL" className="sm:col-span-2">
                <TextInput value={newProvider.base_url} onChange={(e) => setNewProvider({ ...newProvider, base_url: e.target.value })} placeholder="https://api.openai.com/v1 or http://host:11434/v1" />
              </Field>
              <Field label="API key" className="sm:col-span-2">
                <TextInput type="password" value={newProvider.api_key} onChange={(e) => setNewProvider({ ...newProvider, api_key: e.target.value })} placeholder="Stored encrypted; never returned" autoComplete="new-password" />
              </Field>
              <label className="flex items-center gap-2 text-sm sm:col-span-2">
                <input type="checkbox" checked={newProvider.is_default} onChange={(e) => setNewProvider({ ...newProvider, is_default: e.target.checked })} />
                Default provider
              </label>
              <div className="flex items-center gap-2 sm:col-span-2">
                <Button type="submit" disabled={savingProvider}>{savingProvider ? "Saving…" : "Add provider"}</Button>
                <span className="text-xs text-text-muted">Key is encrypted at rest and never shown again.</span>
              </div>
            </form>
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader><CardTitle>Audit trail (recent)</CardTitle></CardHeader>
        <CardBody>
          {audit.length === 0 && <EmptyState title="No audit events" />}
          <ul className="divide-y divide-border">
            {audit.slice(0, 30).map((a, i) => (
              <li key={a.id || i} className="flex flex-wrap items-center justify-between py-1.5 text-xs">
                <span>{a.action} <span className="text-text">· {a.target_type} {a.target_id ? a.target_id.slice(0, 8) : ""}</span></span>
                <span className="text-text">{a.actor_email || a.actor_id?.slice(0, 8)} · {a.created_at ? new Date(a.created_at).toLocaleString() : ""}</span>
              </li>
            ))}
          </ul>
        </CardBody>
      </Card>
    </>
  );
}

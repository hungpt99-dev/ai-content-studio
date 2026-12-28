import { useState } from "react";
import { api, errorMessage } from "./api";
import { Badge, Button, Field, Select, Textarea, Card, CardHeader, CardTitle, CardBody } from "./ui";

type Comment = {
  id: string; author_name?: string; author_id?: string; timestamp_seconds: number | null;
  category: string; severity: string; body: string; target_field?: string | null; created_at?: string;
};

export function TimestampComments({ videoId, versionId, comments, onAdded }: {
  videoId: string; versionId: string; comments: Comment[]; onAdded: () => void;
}) {
  const [time, setTime] = useState<number | "">("");
  const [category, setCategory] = useState("visual");
  const [severity, setSeverity] = useState("normal");
  const [body, setBody] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const submit = async () => {
    if (!body.trim()) { setError("Comment text is required."); return; }
    setSaving(true); setError(null);
    try {
      await api.post(`/api/videos/${videoId}/comments`, {
        timestamp_seconds: time === "" ? null : Number(time),
        category, severity, body: body.trim(),
        target_field: category === "script" || category === "narration" ? "script" : undefined,
      });
      setBody("");
      setTime("");
      onAdded();
    } catch (e) { setError(errorMessage(e)); } finally { setSaving(false); }
  };

  const fmt = (s: number | null) => (s === null || s === undefined ? "—" : `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`);

  return (
    <div className="grid gap-3 lg:grid-cols-[260px,1fr]">
      <Card>
        <CardHeader><CardTitle>Comments</CardTitle></CardHeader>
        <CardBody>
          {comments.length === 0 && <div className="py-6 text-center text-xs text-ink-700/70">No comments on this version yet.</div>}
          <ul className="max-h-[360px] space-y-2 overflow-auto">
            {comments.map((c) => (
              <li key={c.id} className="rounded-lg border border-ink-700/60 p-2">
                <button className="text-left text-[11px] font-medium text-accent hover:underline"
                  onClick={() => { /* seek handled by parent via custom event */ window.dispatchEvent(new CustomEvent("seek-video", { detail: c.timestamp_seconds })); }}>
                  {fmt(c.timestamp_seconds)}
                </button>{" "}
                <Badge tone={c.severity === "critical" ? "red" : c.severity === "minor" ? "slate" : "amber"}>{c.category}</Badge>
                <div className="mt-1 text-xs text-ink-900">{c.body}</div>
                <div className="mt-1 text-[10px] text-ink-700/70">{c.author_name || "Reviewer"} · {c.created_at ? new Date(c.created_at).toLocaleString() : ""}</div>
              </li>
            ))}
          </ul>
        </CardBody>
      </Card>
      <Card>
        <CardHeader><CardTitle>Add timestamp comment</CardTitle></CardHeader>
        <CardBody>
          <div className="grid gap-2 sm:grid-cols-3">
            <Field label="Timestamp (s)"><input type="number" min={0} value={time} onChange={(e) => setTime(e.target.value === "" ? "" : Number(e.target.value))} className="w-full rounded-lg border border-ink-700/70 px-2 py-1.5 text-sm" /></Field>
            <Field label="Category"><Select value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="visual">Visual / image</option><option value="narration">Narration</option>
              <option value="subtitle">Subtitles</option><option value="audio">Audio / voice</option>
              <option value="script">Script / text</option><option value="general">General</option>
            </Select></Field>
            <Field label="Severity"><Select value={severity} onChange={(e) => setSeverity(e.target.value)}>
              <option value="minor">Minor</option><option value="normal">Normal</option><option value="critical">Critical</option>
            </Select></Field>
          </div>
          <div className="mt-2"><Field label="Feedback"><Textarea rows={3} value={body} onChange={(e) => setBody(e.target.value)} placeholder="Describe the issue or desired change, with context." /></Field></div>
          {error && <div className="mt-1 text-xs text-red-700">{error}</div>}
          <div className="mt-2 flex gap-2">
            <Button size="sm" onClick={submit} disabled={saving}>{saving ? "Saving…" : "Add comment"}</Button>
            <Button size="sm" variant="secondary" onClick={() => setTime("")}>Clear</Button>
          </div>
        </CardBody>
      </Card>
    </div>
  );
}

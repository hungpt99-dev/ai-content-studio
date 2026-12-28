import { useMemo, useState } from "react";
import { VideoPlayer } from "./VideoPlayer";
import { Badge, Card, CardBody, CardHeader, CardTitle, StatusBadge } from "./ui";

type Video = {
  id: string;
  version: number;
  status: string;
  duration_seconds: number | null;
  width?: number | null;
  height?: number | null;
  fps?: number | null;
  render_hash?: string | null;
  template_name?: string | null;
  template_version?: number | null;
  created_at?: string;
  file_url?: string | null;
  playback_url?: string | null;
  qc?: { status?: string; checks?: any[]; failures?: string[] } | null;
};

function diffLines(a: string, b: string): string[] {
  const al = a.split("\n");
  const bl = b.split("\n");
  const dp: number[][] = Array.from({ length: al.length + 1 }, () => Array(bl.length + 1).fill(0));
  for (let i = al.length - 1; i >= 0; i--)
    for (let j = bl.length - 1; j >= 0; j--)
      dp[i][j] = al[i] === bl[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const out: string[] = [];
  let i = 0, j = 0;
  while (i < al.length && j < bl.length) {
    if (al[i] === bl[j]) { out.push("  " + al[i]); i++; j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { out.push("- " + al[i]); i++; }
    else { out.push("+ " + bl[j]); j++; }
  }
  while (i < al.length) { out.push("- " + al[i]); i++; }
  while (j < bl.length) { out.push("+ " + bl[j]); j++; }
  return out;
}

export function VersionCompare({ current, previous, script, scriptPrevious }: {
  current: Video; previous: Video | null; script?: string; scriptPrevious?: string;
}) {
  const [mode, setMode] = useState<"metadata" | "diff" | "side">("metadata");
  const lines = useMemo(() => {
    if (!script || !scriptPrevious) return [];
    return diffLines(scriptPrevious, script);
  }, [script, scriptPrevious]);

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle>Version comparison</CardTitle>
          <div className="mt-1 text-xs text-ink-700/70">
            Current v{current.version}
            {previous ? ` vs v${previous.version}` : " (first version)"}
          </div>
        </div>
        <div className="flex gap-1">
          {(["metadata", "diff", "side"] as const).map((m) => (
            <button key={m} onClick={() => setMode(m)}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium ${mode === m ? "bg-accent text-white" : "bg-ink-100 text-ink-800"}`}>
              {m === "metadata" ? "Metadata" : m === "diff" ? "Script diff" : "Side by side"}
            </button>
          ))}
        </div>
      </CardHeader>
      <CardBody>
        <div className="mb-3 flex flex-wrap gap-2">
          <StatusBadge value={current.status} />
          {current.qc?.status && <Badge tone={current.qc.status === "PASSED" ? "green" : current.qc.status === "FAILED" ? "red" : "amber"}>QC {current.qc.status}</Badge>}
          {previous && <Badge tone="slate">Previous v{previous.version}</Badge>}
        </div>

        {mode === "metadata" && (
          <div className="grid gap-3 md:grid-cols-2">
            <table className="w-full text-xs">
              <tbody>
                {[
                  ["Render job", current.id.slice(0, 8)],
                  ["Duration", current.duration_seconds ? `${current.duration_seconds}s` : "—"],
                  ["Resolution", current.width && current.height ? `${current.width}×${current.height}` : "—"],
                  ["Frame rate", current.fps ? `${current.fps} fps` : "—"],
                  ["Template", current.template_name ? `${current.template_name} v${current.template_version ?? "?"}` : "—"],
                  ["Render hash", current.render_hash ? current.render_hash.slice(0, 16) + "…" : "—"],
                  ["Created", current.created_at ? new Date(current.created_at).toLocaleString() : "—"],
                ].map(([k, v]) => (
                  <tr key={k} className="border-b border-ink-700/40">
                    <td className="py-1.5 pr-3 text-ink-700/70">{k}</td>
                    <td className="py-1.5 font-medium text-ink-900">{v}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="rounded-lg border border-ink-700/60 p-3">
              <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-ink-700/70">Checks</div>
              {current.qc?.checks?.length ? (
                <ul className="space-y-1 text-xs">
                  {current.qc.checks.map((c: any, i: number) => (
                    <li key={i} className="flex justify-between gap-2"><span>{c.name ?? c.check ?? `check ${i + 1}`}</span>
                      <span className={c.passed === false ? "text-red-700" : "text-emerald-700"}>{c.passed === false ? "FAIL" : "PASS"}</span>
                    </li>
                  ))}
                </ul>
              ) : <div className="text-xs text-ink-700/70">No detailed QC checks recorded.</div>}
            </div>
          </div>
        )}

        {mode === "diff" && (
          <div>
            {lines.length ? (
              <pre className="max-h-[420px] overflow-auto rounded-lg bg-ink-950 p-3 text-[11px] leading-5 text-emerald-200">
                {lines.map((l, i) => (
                  <div key={i} className={l.startsWith("+") ? "text-emerald-300" : l.startsWith("-") ? "text-red-300" : "text-slate-400"}>{l}</div>
                ))}
              </pre>
            ) : (
              <div>No script text was stored for comparison.</div>
            )}
          </div>
        )}

        {mode === "side" && (
          <div>
            {previous ? (
              <div className="grid gap-3 md:grid-cols-2">
                <div><div className="mb-1 text-xs font-medium">Current v{current.version}</div><VideoPlayer src={current.playback_url || current.file_url || ""} compact /></div>
                <div><div className="mb-1 text-xs font-medium">Previous v{previous.version}</div><VideoPlayer src={previous.playback_url || previous.file_url || ""} compact /></div>
              </div>
            ) : (
              <div>No previous version.</div>
            )}
          </div>
        )}
</CardBody>
    </Card>
  );
}

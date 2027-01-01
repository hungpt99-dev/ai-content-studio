import {
  useEffect, useMemo, useRef, useState,
  type ReactNode, type ButtonHTMLAttributes, type InputHTMLAttributes,
  type SelectHTMLAttributes, type TextareaHTMLAttributes,
} from "react";
import {
  AlertTriangle, ArrowUpDown, ChevronDown, ChevronUp, Inbox, RefreshCw, Search,
} from "lucide-react";

/* ------------------------------------------------------------------ */
/* Buttons & primitives                                                 */
/* ------------------------------------------------------------------ */

type Variant = "primary" | "secondary" | "ghost" | "danger" | "subtle";

const variants: Record<Variant, string> = {
  primary: "bg-action text-text-on-action hover:bg-action-hover",
  secondary: "bg-surface text-text border border-border hover:bg-surface-muted",
  ghost: "text-text-muted hover:bg-surface-muted hover:text-text",
  danger: "bg-danger-solid text-text-on-danger hover:opacity-90",
  subtle: "bg-surface-muted text-text hover:bg-surface-sunken",
};

const sizes: Record<string, string> = {
  sm: "h-8 px-2.5 text-xs",
  md: "h-10 px-3.5 text-sm",
  lg: "h-11 px-5 text-base",
};

const focus =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2 disabled:opacity-50 disabled:cursor-not-allowed";

export function Button({ variant = "primary", size = "md", className = "", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: string }) {
  return <button className={`inline-flex items-center justify-center gap-2 rounded-md font-medium transition-colors duration-150 ${variants[variant]} ${sizes[size]} ${focus} ${className}`} {...rest} />;
}

export function Panel({
  children, className = "", variant = "bordered",
}: {
  children: ReactNode; className?: string; variant?: "bordered" | "flat" | "muted";
}) {
  const shapes = {
    bordered: "rounded-lg border border-border bg-surface shadow-xs",
    flat: "bg-transparent",
    muted: "rounded-lg border border-border bg-surface-muted",
  } as const;
  return <div className={`${shapes[variant]} ${className}`}>{children}</div>;
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <Panel variant="bordered" className={className}>{children}</Panel>;
}

export function CardHeader({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`border-b border-border px-4 py-3 ${className}`}>{children}</div>;
}

export function CardTitle({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <h3 className={`text-sm font-semibold tracking-tight text-text ${className}`}>{children}</h3>;
}

export function CardBody({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`p-4 ${className}`}>{children}</div>;
}

const inputCls =
  "w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-text placeholder:text-text-subtle focus:border-action focus:outline-none focus:ring-2 focus:ring-focus disabled:cursor-not-allowed disabled:bg-surface-sunken disabled:text-text-muted";

export function TextInput(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={inputCls} {...props} />;
}

export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={`${inputCls} min-h-32 leading-relaxed`} {...props} />;
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={inputCls} {...props} />;
}

export function Field({ label, hint, children, className = "" }: { label: string; hint?: string; children: ReactNode; className?: string }) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-1 block text-xs font-medium text-text">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-text-muted">{hint}</span>}
    </label>
  );
}

/* ------------------------------------------------------------------ */
/* Badges                                                              */
/* ------------------------------------------------------------------ */

const badgeColors: Record<string, string> = {
  neutral: "bg-neutral-soft text-neutral",
  success: "bg-success-soft text-success",
  warning: "bg-warning-soft text-warning",
  danger: "bg-danger-soft text-danger",
  info: "bg-info-soft text-info",
  accent: "bg-action-soft text-action",
  purple: "bg-info-soft text-info",
  slate: "bg-neutral-soft text-neutral",
};

export function Badge({ children, tone = "neutral", className = "" }: { children: ReactNode; tone?: string; className?: string }) {
  return (
    <span className={`inline-flex items-center rounded-full border border-border px-2 py-0.5 text-xs font-medium ${badgeColors[tone] || badgeColors.neutral} ${className}`}>
      {children}
    </span>
  );
}

const STATUS_TONES: Record<string, string> = {
  APPROVED: "success", PUBLISHED: "success", CONNECTED: "success", SUCCEEDED: "success",
  COMPLETED: "success", DONE: "success",
  READY_FOR_REVIEW: "warning", REVIEW_PENDING: "warning", PENDING: "warning", REVISION_REQUIRED: "warning",
  SCRIPTING: "info", RENDERING: "info", RUNNING: "info", QUEUED: "info", SCRIPT_EDITED: "info",
  PROCESSING: "info",
  REJECTED: "danger", FAILED: "danger", BLOCKED: "danger", ERROR: "danger", DISCONNECTED: "danger",
  CANCELLED: "neutral", CANCELED: "neutral", DRAFT: "neutral", IDEA_CREATED: "neutral",
  ARCHIVED: "neutral", EXPIRED: "neutral",
};

const LOWERCASE_WORDS = new Set(["for", "and", "or", "to", "of", "in", "on"]);

function formatStatus(value: string) {
  const words = value.replace(/_/g, " ").trim().split(/\s+/);
  return words
    .map((word, i) => {
      const lower = word.toLowerCase();
      if (i > 0 && LOWERCASE_WORDS.has(lower)) return lower;
      return lower.charAt(0).toUpperCase() + lower.slice(1);
    })
    .join(" ");
}

export function StatusBadge({ value, className = "" }: { value?: string | null; className?: string }) {
  if (!value) return null;
  const key = String(value).toUpperCase();
  return <Badge tone={STATUS_TONES[key] || "neutral"} className={className}>{formatStatus(key)}</Badge>;
}

/* ------------------------------------------------------------------ */
/* Page & state primitives                                             */
/* ------------------------------------------------------------------ */

export function PageHeader({ title, subtitle, actions, eyebrow }: { title: string; subtitle?: string; actions?: ReactNode; eyebrow?: string }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        {eyebrow && <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-action">{eyebrow}</div>}
        <h1 className="text-2xl font-semibold tracking-tight text-text">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-text-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function StatCard({ label, value, hint, tone = "default" }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "default" | "good" | "warn" | "bad" }) {
  const tones = { default: "text-text", good: "text-success", warn: "text-warning", bad: "text-danger" }[tone];
  return (
    <Panel variant="muted" className="p-4">
      <div className="text-xs font-medium text-text-muted">{label}</div>
      <div className={`mt-1 text-2xl font-semibold tabular-nums ${tones}`}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-text-muted">{hint}</div>}
    </Panel>
  );
}

export function MetricCard({ label, value, hint, tone = "default" }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "default" | "good" | "warn" | "bad" }) {
  return <StatCard label={label} value={value} hint={hint} tone={tone} />;
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-text-muted" role="status" aria-live="polite">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-border border-t-action" />
      {label}
    </div>
  );
}

export function LoadingState({ label = "Loading…", rows = 4 }: { label?: string; rows?: number }) {
  return (
    <div className="space-y-2" role="status" aria-label={label}>
      <div className="h-4 w-1/3 animate-pulse rounded bg-surface-sunken" />
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="h-8 w-full animate-pulse rounded bg-surface-muted" />
      ))}
      <span className="sr-only">{label}</span>
    </div>
  );
}

export function EmptyState({ title, hint, action, icon: Icon = Inbox }: { title: string; hint?: string; action?: ReactNode; icon?: typeof Inbox }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-12 text-center">
      <div className="grid h-10 w-10 place-items-center rounded-full bg-surface-muted text-text-muted">
        <Icon className="h-5 w-5" aria-hidden="true" />
      </div>
      <div className="text-sm font-medium text-text">{title}</div>
      {hint && <div className="max-w-md text-xs text-text-muted">{hint}</div>}
      {action}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="rounded-lg border border-border bg-danger-soft p-4 text-sm text-danger">
      <div className="flex items-start gap-2 font-medium">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        Could not load this view
      </div>
      <div className="mt-1 break-words pl-6 text-xs">{message}</div>
      {onRetry && (
        <button type="button" onClick={onRetry} className="mt-2 ml-6 inline-flex items-center gap-1.5 rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium text-danger">
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" /> Retry
        </button>
      )}
    </div>
  );
}

export function ConfirmDialog({ open, title, body, confirmLabel = "Confirm", destructive = false, onConfirm, onCancel }: {
  open: boolean; title: string; body: ReactNode; confirmLabel?: string; destructive?: boolean;
  onConfirm: () => void; onCancel: () => void;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onCancel();
    window.addEventListener("keydown", onKey);
    dialogRef.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onCancel]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-overlay p-4" onClick={onCancel}>
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        tabIndex={-1}
        className="w-full max-w-md rounded-lg bg-surface p-5 shadow-lg"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="text-base font-semibold text-text">{title}</div>
        <div className="mt-1 text-sm text-text-muted">{body}</div>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" onClick={onCancel}>Cancel</Button>
          <Button variant={destructive ? "danger" : "primary"} onClick={onConfirm}>{confirmLabel}</Button>
        </div>
      </div>
    </div>
  );
}

export function ConfirmationDialog(props: { open: boolean; title: string; body: ReactNode; confirmLabel?: string; destructive?: boolean; onConfirm: () => void; onCancel: () => void }) {
  return <ConfirmDialog {...props} />;
}

export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: string }[]; value: string; onChange: (id: string) => void }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto border-b border-border" role="tablist">
      {tabs.map((t) => (
        <button
          key={t.id}
          role="tab"
          aria-selected={t.id === value}
          onClick={() => onChange(t.id)}
          className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium ${
            t.id === value ? "border-action text-action" : "border-transparent text-text-muted hover:text-text"
          }`}
        >
          {t.label}
        </button>
      ))}
    </div>
  );
}

export function useLocalStorage<T>(key: string, initial: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => {
    try {
      const raw = sessionStorage.getItem(key);
      return raw ? (JSON.parse(raw) as T) : initial;
    } catch {
      return initial;
    }
  });
  const set = (next: T) => { setV(next); try { sessionStorage.setItem(key, JSON.stringify(next)); } catch { /* ignore */ } };
  return [v, set];
}

export function useRefObject<T>(initial: T) {
  return useRef<T>(initial);
}

/* ------------------------------------------------------------------ */
/* Cost components (values come from the server ledger only)            */
/* ------------------------------------------------------------------ */

const money = (n?: number | null, currency = "USD") =>
  n == null ? "—" : new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 4 }).format(n);

export function CostBadge({ estimated, actual, status, currency = "USD", className = "" }: {
  estimated?: number | null; actual?: number | null; status?: string | null; currency?: string; className?: string;
}) {
  const has = estimated != null || actual != null;
  const tone = !has ? "neutral" : status === "actual" || status === "finalized" ? "success" : status === "estimated" ? "warning" : "neutral";
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border border-border px-1.5 py-0.5 text-xs font-medium ${badgeColors[tone] || badgeColors.neutral} ${className}`}
      title={`Estimated ${money(estimated, currency)} · Actual ${money(actual, currency)}`}
    >
      {!has && <span>NO DATA</span>}
      {has && (
        <>
          {actual != null && <span>{money(actual, currency)}</span>}
          {actual == null && estimated != null && <span>≈ {money(estimated, currency)}</span>}
        </>
      )}
    </span>
  );
}

function Meter({ utilization, level }: { utilization: number; level?: string }) {
  const filled = Math.max(0, Math.min(20, Math.round(utilization * 20)));
  const tone = level === "blocked" || level === "critical" ? "bg-danger-solid" : level === "warning" ? "bg-warning-solid" : "bg-success-solid";
  return (
    <div className="flex h-2 overflow-hidden rounded-full border border-border bg-surface-sunken" role="img" aria-label={`${Math.round(utilization * 100)}% used`}>
      {Array.from({ length: 20 }).map((_, i) => (
        <div key={i} className={`h-full ${i < filled ? tone : ""}`} />
      ))}
    </div>
  );
}

export function CostSummary({ costs, compact = false }: { costs: any; compact?: boolean }) {
  if (!costs) return <EmptyState title="Cost data unavailable" hint="The cost ledger has not been returned for this item." />;
  const t = costs.totals || {};
  const budget = costs.budget;
  const events: any[] = costs.events || [];
  if (!t.event_count && events.length === 0) {
    return (
      <div className="rounded-md border border-dashed border-border bg-surface-muted p-3 text-xs text-text-muted">
        <div className="font-medium text-text">No cost events yet</div>
        <div className="mt-0.5">Estimated costs appear before execution; actual costs are appended when a provider reports usage or a render completes. Unknown values stay UNKNOWN — never a fabricated number.</div>
      </div>
    );
  }
  return (
    <div className="space-y-3">
      <div className={`grid gap-2 ${compact ? "grid-cols-2" : "grid-cols-2 lg:grid-cols-4"}`}>
        <div className="rounded-md border border-border bg-surface p-2.5">
          <div className="text-xs font-medium text-text-muted">Estimated</div>
          <div className="mt-0.5 text-sm font-semibold text-text">{money(t.total_estimated_usd ?? t.estimated_usd)}</div>
        </div>
        <div className="rounded-md border border-border bg-surface p-2.5">
          <div className="text-xs font-medium text-text-muted">Actual</div>
          <div className="mt-0.5 text-sm font-semibold text-success">{money(t.total_actual_usd ?? t.actual_usd)}</div>
        </div>
        <div className="rounded-md border border-border bg-surface p-2.5">
          <div className="text-xs font-medium text-text-muted">Pending</div>
          <div className="mt-0.5 text-sm font-semibold text-text">{money(t.pending_usd)}</div>
        </div>
        <div className="rounded-md border border-border bg-surface p-2.5">
          <div className="text-xs font-medium text-text-muted">Failed / refunded</div>
          <div className="mt-0.5 text-sm font-semibold text-text">{money((t.failed_usd || 0) + (t.refunded_usd || 0))}</div>
        </div>
      </div>
      {budget && (
        <div>
          <div className="mb-1 flex items-center justify-between text-xs text-text-muted">
            <span>{budget.name} budget</span>
            <span>{budget.utilization != null ? `${(budget.utilization * 100).toFixed(1)}%` : "—"} · {budget.level || "ok"}</span>
          </div>
          <Meter utilization={budget.utilization || 0} level={budget.level} />
        </div>
      )}
      {costs.breakdown?.by_stage && costs.breakdown.by_stage.length > 0 && (
        <div className="space-y-1">
          {costs.breakdown.by_stage.map((s: any) => (
            <div key={s.stage} className="flex items-center justify-between text-xs">
              <span className="text-text-muted">{String(s.stage).replace(/_/g, " ")}</span>
              <span className="font-medium text-text">{money(s.actual_usd ?? s.estimated_usd)}</span>
            </div>
          ))}
        </div>
      )}
      <div className="text-xs text-text-muted">{t.event_count ?? events.length} events · ledger {costs.currency || "USD"}</div>
    </div>
  );
}

export function CostBreakdown({ costs, show_events = false }: { costs: any; show_events?: boolean }) {
  if (!costs) return null;
  const byStage = costs.breakdown?.by_stage || [];
  const versions: any[] = costs.video_versions || [];
  const events: any[] = costs.events || [];
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-md border border-border p-3">
          <div className="text-xs font-medium text-text">By production stage</div>
          <div className="mt-2 space-y-1.5">
            {byStage.length === 0 && <div className="text-xs text-text-muted">No recorded stages.</div>}
            {byStage.map((s: any) => (
              <div key={s.stage} className="flex items-center justify-between text-xs">
                <span className="text-text-muted">{String(s.stage).replace(/_/g, " ")}</span>
                <span className="text-text">{money(s.actual_usd ?? s.estimated_usd)}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="rounded-md border border-border p-3">
          <div className="text-xs font-medium text-text">By video version</div>
          <div className="mt-2 space-y-1.5">
            {versions.length === 0 && <div className="text-xs text-text-muted">No rendered versions yet.</div>}
            {versions.map((v: any) => (
              <div key={v.id} className="flex items-center justify-between text-xs">
                <span className="text-text-muted">v{v.version} {v.label ? `· ${v.label}` : ""}</span>
                <span className="text-text">{money(v.actual_usd ?? v.estimated_usd)}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
      {show_events && (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wide text-text-muted">
                <th className="py-1 pr-2">When</th><th className="py-1 pr-2">Stage</th><th className="py-1 pr-2">Provider / model</th>
                <th className="py-1 pr-2">Usage</th><th className="py-1 pr-2">Amount</th><th className="py-1 pr-2">Status</th><th className="py-1">Source</th>
              </tr>
            </thead>
            <tbody>
              {events.map((e: any) => (
                <tr key={e.id} className="border-t border-border">
                  <td className="py-1 pr-2 text-text-muted">{e.occurred_at ? new Date(e.occurred_at).toLocaleString() : "—"}</td>
                  <td className="py-1 pr-2 text-text">{e.stage}</td>
                  <td className="py-1 pr-2 text-text">{e.provider}{e.model_service ? ` / ${e.model_service}` : ""}</td>
                  <td className="py-1 pr-2 text-text-muted">{e.usage_quantity != null ? `${e.usage_quantity} ${e.unit || ""}` : "—"}</td>
                  <td className="py-1 pr-2 font-medium text-text">{money(e.amount_usd)}</td>
                  <td className="py-1 pr-2"><Badge tone={e.is_estimated ? "warning" : e.is_actual ? "success" : "neutral"}>{e.is_estimated ? "ESTIMATED" : e.is_actual ? "ACTUAL" : e.status}</Badge></td>
                  <td className="py-1 text-text-muted">{e.source}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const CHART_HEIGHT: Record<string, string> = { small: "h-28", medium: "h-40", large: "h-56" };

export function CostChart({ data, height = 160 }: { data: { label: string; value: number }[]; height?: number }) {
  if (!data.length) return <div className="py-6 text-center text-xs text-text-muted">No cost data for this period.</div>;
  const max = Math.max(1, ...data.map((d) => Math.abs(d.value)));
  const bucket = height <= 120 ? "small" : height <= 200 ? "medium" : "large";
  const label = data.map((d) => `${d.label}: ${money(d.value)}`).join(", ");
  return (
    <div className={`mt-2 flex items-end gap-2 ${CHART_HEIGHT[bucket]}`} role="img" aria-label={`Cost by stage. ${label}`}>
      {data.map((d) => {
        const h = Math.max(2, (Math.abs(d.value) / max) * 100);
        return (
          <div key={d.label} className="flex flex-1 flex-col items-center gap-1">
            <div className="flex h-full w-full items-end">
              <svg viewBox="0 0 10 100" className="h-full w-full text-action" preserveAspectRatio="none" aria-hidden="true">
                <rect x="0" y={100 - h} width="10" height={h} fill="currentColor" />
              </svg>
            </div>
            <span className="w-full truncate text-center text-xs text-text-muted" title={d.label}>{d.label}</span>
          </div>
        );
      })}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Table & filters                                                     */
/* ------------------------------------------------------------------ */

export function DataTable({
  columns, rows, rowKey, onRowClick, empty, density = "normal",
}: {
  columns: { key: string; label: string; render?: (row: any, index: number) => ReactNode; align?: "left" | "right" | "center"; className?: string; sortable?: boolean; sortValue?: (row: any) => string | number }[];
  rows: any[]; rowKey: (row: any) => string; onRowClick?: (row: any) => void; empty?: ReactNode;
  density?: "normal" | "compact";
}) {
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [dir, setDir] = useState<1 | -1>(1);

  const visible = useMemo(() => {
    if (!sortKey) return rows;
    const col = columns.find((c) => c.key === sortKey);
    return [...rows].sort((a, b) => {
      const av = col?.sortValue ? col.sortValue(a) : a[sortKey];
      const bv = col?.sortValue ? col.sortValue(b) : b[sortKey];
      if (typeof av === "number" && typeof bv === "number") return (av - bv) * dir;
      return String(av ?? "").localeCompare(String(bv ?? ""), undefined, { numeric: true }) * dir;
    });
  }, [rows, sortKey, dir, columns]);

  const toggle = (key: string) => {
    if (sortKey === key) setDir((d) => (d === 1 ? -1 : 1));
    else { setSortKey(key); setDir(1); }
  };

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-border bg-surface-muted text-left text-xs font-medium uppercase tracking-wide text-text-muted">
            {columns.map((c) => (
              <th
                key={c.key}
                aria-sort={sortKey === c.key ? (dir === 1 ? "ascending" : "descending") : undefined}
                className={`whitespace-nowrap px-3 py-2 font-medium ${c.align === "right" ? "text-right" : c.align === "center" ? "text-center" : "text-left"}`}
              >
                {c.sortable ? (
                  <button type="button" onClick={() => toggle(c.key)} className="inline-flex items-center gap-1 uppercase tracking-wide text-text-muted hover:text-text">
                    {c.label}
                    {sortKey === c.key
                      ? (dir === 1 ? <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" /> : <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />)
                      : <ArrowUpDown className="h-3.5 w-3.5 opacity-50" aria-hidden="true" />}
                  </button>
                ) : c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {visible.length === 0 && (
            <tr>
              <td colSpan={columns.length} className="px-3 py-4">
                {empty || <EmptyState title="No records" />}
              </td>
            </tr>
          )}
          {visible.map((row, index) => (
            <tr
              key={rowKey(row)}
              tabIndex={onRowClick ? 0 : undefined}
              onKeyDown={onRowClick ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onRowClick(row); } } : undefined}
              className={`border-b border-border last:border-0 ${onRowClick ? "cursor-pointer hover:bg-surface-muted" : ""}`}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
            >
              {columns.map((c) => (
                <td key={c.key} className={`px-3 py-2 align-middle ${c.align === "right" ? "text-right" : c.align === "center" ? "text-center" : "text-left"} ${c.className || ""}`}>
                  {c.render ? c.render(row, index) : row[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function SearchInput({ value, onChange, placeholder = "Search…", className = "" }: {
  value: string; onChange: (v: string) => void; placeholder?: string; className?: string;
}) {
  return (
    <div className={`relative ${className}`}>
      <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-text-subtle" aria-hidden="true" />
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
        className="w-full rounded-md border border-border bg-surface py-2 pl-8 pr-3 text-sm text-text placeholder:text-text-subtle focus:border-action focus:outline-none focus:ring-2 focus:ring-focus" />
    </div>
  );
}

export function FilterBar({ search, onSearch, children, resultCount, onReset }: {
  search?: string; onSearch?: (v: string) => void; children?: ReactNode; resultCount?: number; onReset?: () => void;
}) {
  return (
    <div className="mb-3 flex flex-wrap items-center gap-2">
      {onSearch && <SearchInput value={search || ""} onChange={onSearch} className="min-w-48 flex-1" />}
      {children}
      {resultCount != null && <span className="text-xs text-text-muted">{resultCount} result{resultCount === 1 ? "" : "s"}</span>}
      {onReset && <Button size="sm" variant="ghost" onClick={onReset}>Reset</Button>}
    </div>
  );
}

export function Timeline({ items }: { items: { label: string; status?: string; at?: string | null; detail?: ReactNode; tone?: string }[] }) {
  return (
    <div>
      {items.map((it, i) => (
        <div key={it.label + i} className="relative flex gap-3 pb-4 last:pb-0">
          <div className="flex flex-col items-center">
            <span className={`mt-1 h-2.5 w-2.5 shrink-0 rounded-full ${it.tone === "bad" ? "bg-danger-solid" : it.tone === "warn" ? "bg-warning-solid" : it.tone === "good" ? "bg-success-solid" : "bg-action"}`} />
            {i < items.length - 1 && <span className="w-px flex-1 bg-border" />}
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-baseline justify-between gap-x-2">
              <span className="text-sm font-medium text-text">{it.label}</span>
              {it.at && <span className="text-xs text-text-muted">{new Date(it.at).toLocaleString()}</span>}
            </div>
            {it.status && <div className="text-xs text-text-muted">{it.status}</div>}
            {it.detail && <div className="mt-0.5 text-xs text-text-muted">{it.detail}</div>}
          </div>
        </div>
      ))}
    </div>
  );
}

export function ActivityFeed({ items, empty = "No activity yet." }: { items: any[]; empty?: string }) {
  if (!items.length) return <div className="py-6 text-center text-xs text-text-muted">{empty}</div>;
  return (
    <ul className="space-y-2.5">
      {items.slice(0, 30).map((it: any, i: number) => (
        <li key={it.id || i} className="flex gap-2 text-xs">
          <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${it.tone === "bad" ? "bg-danger-solid" : it.tone === "warn" ? "bg-warning-solid" : "bg-action"}`} />
          <div className="min-w-0">
            <div className="text-text">{it.title || it.action || it.event}</div>
            {it.detail && <div className="text-text-muted">{it.detail}</div>}
            {it.at && <div className="text-xs text-text-subtle">{new Date(it.at).toLocaleString()}</div>}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function ProjectSwitcher({ projects, value, onChange, includeAll = true }: {
  projects: any[]; value: string; onChange: (id: string) => void; includeAll?: boolean;
}) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}
      className="w-full rounded-md border border-border bg-surface px-2 py-1.5 text-xs text-text focus:border-action focus:outline-none focus:ring-2 focus:ring-focus">
      {includeAll && <option value="">All projects (global)</option>}
      {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
    </select>
  );
}

export function ApprovalPanel({ video, onSubmit, busy, disabled }: {
  video: any; onSubmit: (decision: string, notes: string, confirmVersion?: string) => void; busy?: boolean; disabled?: boolean;
}) {
  const [decision, setDecision] = useState("approved");
  const [notes, setNotes] = useState("");
  const [confirmVersion, setConfirmVersion] = useState("");
  const active = video?.active_approval;
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-xs">
        <span className="text-text-muted">Active approval</span>
        {active ? <Badge tone="success">v{active.video_version ?? video.version} · {active.decision || "approved"}</Badge> : <Badge tone="neutral">None</Badge>}
      </div>
      <Select value={decision} onChange={(e) => setDecision(e.target.value)} disabled={disabled}>
        <option value="approved">Approve</option>
        <option value="rejected">Reject</option>
        <option value="request_changes">Request changes</option>
        <option value="send_back_script">Send back to script</option>
        <option value="send_back_storyboard">Send back to storyboard</option>
        <option value="request_asset_replacement">Request asset replacement</option>
        <option value="request_voice_regeneration">Request voice regeneration</option>
        <option value="request_full_regeneration">Request full regeneration</option>
      </Select>
      {decision === "request_full_regeneration" && (
        <Field label="Confirm video version" hint="Regeneration must target the exact version reviewed.">
          <TextInput value={confirmVersion} onChange={(e) => setConfirmVersion(e.target.value)} placeholder={String(video?.version ?? "")} />
        </Field>
      )}
      <Field label="Review notes">
        <Textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What was reviewed and why (internal note)." />
      </Field>
      <Button onClick={() => onSubmit(decision, notes, decision === "request_full_regeneration" ? (confirmVersion || String(video?.version)) : undefined)} disabled={busy || disabled}>
        {busy ? "Recording…" : "Record decision"}
      </Button>
      <p className="text-xs text-text-muted">Approvals are bound to this exact video version. Regeneration or a script change invalidates the approval.</p>
    </div>
  );
}
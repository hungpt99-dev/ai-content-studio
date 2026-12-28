import { useEffect, useRef, useState, ReactNode, ButtonHTMLAttributes, InputHTMLAttributes, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "subtle";
const variants: Record<Variant, string> = {
  primary: "bg-accent text-white hover:bg-accent-dark shadow-sm",
  secondary: "bg-white text-ink-900 border border-ink-700 hover:bg-ink-50",
  ghost: "text-ink-800 hover:bg-ink-100",
  danger: "bg-red-600 text-white hover:bg-red-700",
  subtle: "bg-ink-100 text-ink-800 hover:bg-ink-200",
};
const sizes: Record<string, string> = {
  sm: "h-8 px-2.5 text-xs",
  md: "h-10 px-3.5 text-sm",
  lg: "h-11 px-5 text-base",
};

export function Button({ variant = "primary", size = "md", className = "", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: string }) {
  return <button className={`inline-flex items-center justify-center gap-2 rounded-lg font-medium transition disabled:opacity-50 disabled:cursor-not-allowed ${variants[variant]} ${sizes[size]} ${className}`} {...rest} />;
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-xl2 border border-ink-700/60 bg-white shadow-sm ${className}`}>{children}</div>;
}
export function CardHeader({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`border-b border-ink-700/60 px-4 py-3 ${className}`}>{children}</div>;
}
export function CardTitle({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <h3 className={`text-sm font-semibold text-ink-900 ${className}`}>{children}</h3>;
}
export function CardBody({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`p-4 ${className}`}>{children}</div>;
}

const inputCls = "w-full rounded-lg border border-ink-700/70 bg-white px-3 py-2 text-sm text-ink-900 placeholder:text-ink-700/60 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/30";
export function TextInput(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={inputCls} {...props} />;
}
export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={`${inputCls} min-h-[120px] leading-relaxed`} {...props} />;
}
export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={inputCls} {...props} />;
}
export function Field({ label, hint, children, className = "" }: { label: string; hint?: string; children: ReactNode; className?: string }) {
  return (
    <label className={`block ${className}`}>
      <span className="mb-1 block text-xs font-medium text-ink-800">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-ink-700/70">{hint}</span>}
    </label>
  );
}

const badgeColors: Record<string, string> = {
  neutral: "bg-ink-100 text-ink-800",
  blue: "bg-blue-50 text-blue-800 border-blue-200",
  green: "bg-emerald-50 text-emerald-800 border-emerald-200",
  amber: "bg-amber-50 text-amber-900 border-amber-200",
  red: "bg-red-50 text-red-800 border-red-200",
  purple: "bg-purple-50 text-purple-800 border-purple-200",
  slate: "bg-slate-100 text-slate-700 border-slate-200",
};
export function Badge({ children, tone = "neutral", className = "" }: { children: ReactNode; tone?: string; className?: string }) {
  return <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${badgeColors[tone] || badgeColors.neutral} ${className}`}>{children}</span>;
}

const statusTones: Record<string, string> = {
  APPROVED: "green", READY_FOR_REVIEW: "amber", REVIEW_PENDING: "amber", SCRIPT_EDITED: "blue",
  REVISION_REQUIRED: "red", RENDERING: "blue", PUBLISHED: "green", IDEA_CREATED: "neutral",
  BLOCKED: "red", FAILED: "red", CANCELLED: "neutral", RUNNING: "blue", QUEUED: "neutral",
  CONNECTED: "green", DISCONNECTED: "red", PENDING: "amber", DRAFT: "neutral",
};
export function StatusBadge({ value, className = "" }: { value?: string | null; className?: string }) {
  if (!value) return null;
  const key = String(value).toUpperCase();
  return <Badge tone={statusTones[key] || "slate"} className={className}>{value}</Badge>;
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold text-ink-900">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-ink-700/80">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function StatCard({ label, value, hint, tone = "default" }: { label: string; value: ReactNode; hint?: string; tone?: "default" | "good" | "warn" | "bad" }) {
  const tones = { default: "text-ink-900", good: "text-emerald-700", warn: "text-amber-700", bad: "text-red-700" }[tone];
  return (
    <Card>
      <CardBody>
        <div className="text-[11px] font-medium uppercase tracking-wide text-ink-700/70">{label}</div>
        <div className={`mt-1 text-2xl font-semibold ${tones}`}>{value}</div>
        {hint && <div className="mt-0.5 text-[11px] text-ink-700/70">{hint}</div>}
      </CardBody>
    </Card>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return <div className="flex items-center justify-center gap-2 py-10 text-sm text-ink-700/70"><span className="h-4 w-4 animate-spin rounded-full border-2 border-accent/30 border-t-accent" />{label}</div>;
}
export function EmptyState({ title, hint, action }: { title: string; hint?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-14 text-center">
      <div className="text-2xl">◇</div>
      <div className="text-sm font-medium text-ink-900">{title}</div>
      {hint && <div className="max-w-md text-xs text-ink-700/70">{hint}</div>}
      {action}
    </div>
  );
}
export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="rounded-xl2 border border-red-200 bg-red-50 p-4 text-sm text-red-800">
      <div className="font-medium">Could not load this view</div>
      <div className="mt-1 break-words text-xs">{message}</div>
      {onRetry && <button className="mt-2 rounded-lg border border-red-300 bg-white px-2.5 py-1 text-xs font-medium text-red-800" onClick={onRetry}>Retry</button>}
    </div>
  );
}

export function ConfirmDialog({ open, title, body, confirmLabel = "Confirm", destructive = false, onConfirm, onCancel }: {
  open: boolean; title: string; body: ReactNode; confirmLabel?: string; destructive?: boolean;
  onConfirm: () => void; onCancel: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onCancel();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onCancel]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink-950/50 p-4" onClick={onCancel}>
      <div className="w-full max-w-md rounded-xl2 bg-white p-5 shadow-xl" onClick={(e) => e.stopPropagation()}>
        <div className="text-base font-semibold text-ink-900">{title}</div>
        <div className="mt-1 text-sm text-ink-700/80">{body}</div>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="secondary" onClick={onCancel}>Cancel</Button>
          <Button variant={destructive ? "danger" : "primary"} onClick={onConfirm}>{confirmLabel}</Button>
        </div>
      </div>
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: string }[]; value: string; onChange: (id: string) => void }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto border-b border-ink-700/60">
      {tabs.map((t) => (
        <button key={t.id} onClick={() => onChange(t.id)}
          className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium ${t.id === value ? "border-accent text-accent" : "border-transparent text-ink-700/70 hover:text-ink-900"}`}>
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
    } catch { return initial; }
  });
  const set = (next: T) => { setV(next); try { sessionStorage.setItem(key, JSON.stringify(next)); } catch { /* ignore */ } };
  return [v, set];
}

export function useRefObject<T>(initial: T) { return useRef<T>(initial); }

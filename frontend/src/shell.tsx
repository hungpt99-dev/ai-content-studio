import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  AlertTriangle, BarChart3, CheckCircle2, ChevronRight, Activity, FileText, FolderKanban, Image as ImageIcon,
  LayoutDashboard, LayoutTemplate, LogOut, Menu, Moon, PanelLeftClose, PanelLeftOpen,
  Plus, RefreshCw, Settings as SettingsIcon, Share2, Sparkles, Sun, Workflow,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useAuth } from "./auth";
import { api, errorMessage } from "./api";
import { useOverviewSummary, useProjects, useRenderJobs, useReviewQueue, useTheme } from "./studio-data";
import {
  Button, CostChart, DataTable, EmptyState, ErrorState, LoadingState, PageHeader, Panel,
  ProjectSwitcher, StatCard, StatusBadge, Textarea, TextInput, Field, CardTitle,
} from "./ui";

type Project = {
  id: string; name: string; slug: string; status: string;
  counts?: {
    total_content: number; statuses: Record<string, number>; pending_approval: number;
    published: number; failed_executions: number; running_executions: number;
  };
};

const NAV_GROUPS: { label: string; items: { to: string; label: string; icon: LucideIcon; end?: boolean }[] }[] = [
  {
    label: "Work",
    items: [
      { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
      { to: "/content", label: "Content", icon: FileText },
      { to: "/runs", label: "Runs", icon: Activity },
      { to: "/approvals", label: "Approvals", icon: CheckCircle2 },
    ],
  },
  {
    label: "Create",
    items: [
      { to: "/templates", label: "Templates", icon: LayoutTemplate },
      { to: "/media", label: "Media", icon: ImageIcon },
      { to: "/projects", label: "Projects", icon: FolderKanban },
    ],
  },
  {
    label: "System",
    items: [
      { to: "/workflows", label: "Workflows", icon: Workflow },
      { to: "/social", label: "Social accounts", icon: Share2 },
      { to: "/analytics", label: "Analytics", icon: BarChart3 },
      { to: "/settings", label: "Settings", icon: SettingsIcon },
    ],
  },
];

function useMediaQuery(query: string) {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mql = window.matchMedia(query);
    const onChange = () => setMatches(mql.matches);
    onChange();
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, [query]);
  return matches;
}

const SECTION_TITLES: Record<string, string> = {
  "/": "Overview", "/projects": "Projects", "/content": "Content", "/production": "Queue",
  "/approvals": "Approvals", "/test-studio": "Test Studio", "/workflows": "Workflows",
  "/prompts": "Prompts", "/templates": "Templates", "/media": "Media", "/analytics": "Analytics",
  "/social": "Social accounts", "/settings": "Settings",
};

export function Layout({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const { theme, toggleTheme } = useTheme();
  const projects = useProjects();
  const queue = useReviewQueue();
  const jobs = useRenderJobs();
  const isMobile = useMediaQuery("(max-width: 1023px)");
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem("sidebar_collapsed") === "1"; } catch { return false; }
  });
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    try { localStorage.setItem("sidebar_collapsed", collapsed ? "1" : "0"); } catch { /* ignore */ }
  }, [collapsed]);

  useEffect(() => {
    if (!isMobile) setMobileOpen(false);
  }, [isMobile]);

  const switchProject = (id: string) => navigate(id ? `/p/${id}` : "/");
  const projectMatch = location.pathname.match(/^\/p\/([^/]+)/);
  const projectId = projectMatch ? projectMatch[1] : "";
  const current = (projects.data ?? []).find((p) => p.id === projectId);
  const firstSegment = location.pathname.split("/")[1] ?? "";
  const title = location.pathname.startsWith("/p/") ? (current?.name || "Project") : (SECTION_TITLES[firstSegment] || "Workspace");
  const totalContent = (projects.data ?? []).reduce((sum, p) => sum + (p.counts?.total_content ?? 0), 0);
  const projectsReady = !projects.isLoading && !projects.isError;
  const queueTotal = queue.data?.total ?? queue.data?.items.length ?? 0;
  const runningJobs = (jobs.data ?? []).filter((j) => ["queued", "running", "processing"].includes(j.status.toLowerCase())).length;
  const failedJobRuns = (jobs.data ?? []).filter((j) => ["failed", "canceled", "cancelled"].includes(j.status.toLowerCase())).length;
  const failedProjectJobs = (projects.data ?? []).reduce((sum, p) => sum + (p.counts?.failed_executions ?? 0), 0);

  const signOut = async () => {
    await logout().then(() => navigate("/login"));
  };

  // Never render a count (especially 0) before the query that owns it has
  // settled; return null so the badge simply is not shown while loading.
  const badgeFor = (to: string) => {
    if (queue.isLoading || jobs.isLoading) return null;
    if (to === "/approvals") return queueTotal > 0 ? queueTotal : null;
    if (to === "/production") {
      const n = runningJobs + failedJobRuns + failedProjectJobs;
      return n > 0 ? n : null;
    }
    return null;
  };

  return (
    <div className="min-h-screen bg-surface text-text">
      {isMobile && mobileOpen && (
        <div className="fixed inset-0 z-30 bg-overlay lg:hidden" onClick={() => setMobileOpen(false)} aria-hidden="true" />
      )}
      <aside
        id="app-sidebar"
        aria-label="Sidebar"
        className={`fixed inset-y-0 left-0 z-40 flex flex-col border-r border-chrome-border bg-chrome text-chrome-text transition-[transform,width] duration-200 ${
          isMobile
            ? `w-64 ${mobileOpen ? "translate-x-0" : "-translate-x-full"}`
            : collapsed
              ? "w-20 translate-x-0"
              : "w-60 translate-x-0"
        }`}
      >
        <div className={`flex h-14 shrink-0 items-center gap-2 border-b border-chrome-border px-3 ${collapsed && !isMobile ? "justify-center px-2" : ""}`}>
          <div className="grid h-8 w-8 shrink-0 place-items-center rounded-md bg-action text-text-on-action">
            <Sparkles className="h-4 w-4" aria-hidden="true" />
          </div>
          {(!collapsed || isMobile) && (
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold text-chrome-text">AI Content Studio</div>
              <div className="truncate text-xs text-chrome-muted">AI content operations</div>
            </div>
          )}
        </div>

        {(!collapsed || isMobile) && (
          <div className="mx-2 mt-3 rounded-md border border-chrome-border bg-chrome-active/40 p-2">
            <div className="px-1 pb-1 text-xs font-semibold uppercase tracking-wider text-chrome-muted">Project</div>
            <ProjectSwitcher projects={projects.data ?? []} value={projectId} onChange={switchProject} />
          </div>
        )}

        <nav className="flex-1 overflow-y-auto px-2 pb-4">
          {NAV_GROUPS.map((group) => (
            <div key={group.label} className="mb-4">
              {(!collapsed || isMobile) && (
                <div className="px-3 pb-1 pt-3 text-xs font-semibold uppercase tracking-wider text-chrome-muted">{group.label}</div>
              )}
              {group.items.map((item) => {
                const badge = badgeFor(item.to);
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    title={collapsed && !isMobile ? item.label : undefined}
                    className={({ isActive }) =>
                      `relative flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm transition-colors ${
                        isActive ? "bg-chrome-active font-medium text-chrome-text" : "text-chrome-muted hover:bg-chrome-hover hover:text-chrome-text"
                      } ${collapsed && !isMobile ? "justify-center px-2" : ""}`
                    }
                  >
                    <item.icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    {(!collapsed || isMobile) && <span className="flex-1 truncate text-left">{item.label}</span>}
                    {badge > 0 && (
                      <span
                        className={`tabular-nums ${
                          collapsed && !isMobile
                            ? "absolute -right-1 -top-1 rounded-full bg-action px-1.5 text-xs font-semibold text-text-on-action"
                            : "bg-chrome-active px-1.5 text-xs font-semibold text-chrome-text"
                        }`}
                      >
                        {badge}
                      </span>
                    )}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>

        <div className="border-t border-chrome-border p-2">
          <div className={`flex items-center gap-2 rounded-md px-2 py-1.5 ${collapsed && !isMobile ? "justify-center" : ""}`}>
            <div className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-chrome-active text-xs font-semibold text-chrome-text">
              {(user?.display_name || "W").slice(0, 1).toUpperCase()}
            </div>
            {(!collapsed || isMobile) && (
              <div className="min-w-0 flex-1">
                <div className="truncate text-xs text-chrome-text">{user?.display_name || "Workspace"}</div>
                <div className="truncate text-xs text-chrome-muted">{user?.global_role}</div>
              </div>
            )}
            <button
              type="button"
              onClick={signOut}
              title="Sign out"
              aria-label="Sign out"
              className="rounded-md p-1.5 text-chrome-muted hover:bg-chrome-hover hover:text-chrome-text"
            >
              <LogOut className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </aside>

      <div className={`min-h-screen ${isMobile ? "pl-0" : collapsed ? "pl-20" : "pl-60"}`}>
        <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b border-border bg-surface px-3 sm:px-4">
          <button
            type="button"
            onClick={() => (isMobile ? setMobileOpen((v) => !v) : setCollapsed((v) => !v))}
            aria-label={isMobile ? (mobileOpen ? "Close navigation" : "Open navigation") : collapsed ? "Expand navigation" : "Collapse navigation"}
            aria-expanded={isMobile ? mobileOpen : !collapsed}
            aria-controls="app-sidebar"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-text-muted hover:bg-surface-muted hover:text-text"
          >
            {isMobile ? <Menu className="h-5 w-5" aria-hidden="true" /> : collapsed ? <PanelLeftOpen className="h-5 w-5" aria-hidden="true" /> : <PanelLeftClose className="h-5 w-5" aria-hidden="true" />}
          </button>

          <div className="hidden min-w-0 items-center gap-1.5 text-xs text-text-muted sm:flex">
            <Link to="/" className="hover:text-text">Studio</Link>
            <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="truncate font-medium text-text">{title}</span>
          </div>

          <div className="flex-1" />

          {projectsReady && (
            <span className="hidden text-xs text-text-muted lg:inline">
              {projects.data!.length} projects · {totalContent} content items
            </span>
          )}

          <Button size="sm" onClick={() => navigate("/content?new=1")}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            New content
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={toggleTheme}
            aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            aria-pressed={theme === "dark"}
          >
            {theme === "dark" ? <Sun className="h-4 w-4" aria-hidden="true" /> : <Moon className="h-4 w-4" aria-hidden="true" />}
          </Button>
          <div className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-surface-muted text-xs font-semibold text-text-muted">
            {(user?.display_name || "W").slice(0, 1).toUpperCase()}
          </div>
        </header>

        <main className="mx-auto max-w-92 px-4 py-5 sm:px-6">{children}</main>
      </div>
    </div>
  );
}

export function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("admin@home.arpa");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email, password);
      navigate("/");
    } catch (e2) {
      setError(errorMessage(e2));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.05fr,1fr]">
      <div className="hidden flex-col justify-between bg-chrome p-10 text-chrome-text lg:flex">
        <div className="flex items-center gap-3">
          <div className="grid h-10 w-10 place-items-center rounded-lg bg-action text-text-on-action">
            <Sparkles className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <div className="text-base font-semibold text-chrome-text">AI Content Studio</div>
            <div className="text-xs text-chrome-muted">Multi-project production operations</div>
          </div>
        </div>
        <div>
          <h1 className="max-w-md text-3xl font-semibold leading-tight tracking-tight text-chrome-text">
            Test before you publish. Track every token, render and asset.
          </h1>
          <p className="mt-3 max-w-md text-sm leading-relaxed text-chrome-muted">
            A single operations workspace for content, video production, approvals and cost accountability across every project.
          </p>
          <div className="mt-6 grid max-w-md grid-cols-3 gap-3 text-center">
            {[
              ["Test studio", "Dry run to full render"],
              ["Cost ledger", "Estimates vs actual"],
              ["Approvals", "Version-bound decisions"],
            ].map(([t, d]) => (
              <div key={t} className="rounded-lg border border-chrome-border bg-chrome-active/40 p-3">
                <div className="text-xs font-medium text-chrome-text">{t}</div>
                <div className="mt-0.5 text-xs text-chrome-muted">{d}</div>
              </div>
            ))}
          </div>
        </div>
        <div className="text-xs uppercase tracking-wider text-chrome-muted">Internal workspace · access controlled</div>
      </div>

      <div className="flex items-center justify-center bg-surface-muted p-6">
        <div className="w-full max-w-sm rounded-lg border border-border bg-surface p-6 shadow-sm">
          <div className="mb-4 flex items-center gap-2 lg:hidden">
            <div className="grid h-9 w-9 place-items-center rounded-lg bg-action text-text-on-action">
              <Sparkles className="h-4 w-4" aria-hidden="true" />
            </div>
            <div className="text-sm font-semibold text-text">Content Studio</div>
          </div>
          <h2 className="text-lg font-semibold tracking-tight text-text">Sign in to your workspace</h2>
          <p className="mt-0.5 text-xs text-text-muted">Project permissions are enforced server-side; out-of-project requests return 403.</p>
          <form onSubmit={submit} className="mt-4 space-y-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-text">Email</label>
              <TextInput value={email} onChange={(e) => setEmail(e.target.value)} type="email" required autoComplete="email" />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-text">Password</label>
              <TextInput value={password} onChange={(e) => setPassword(e.target.value)} type="password" required autoComplete="current-password" />
            </div>
            {error && <div role="alert" className="rounded-md border border-border bg-danger-soft px-3 py-2 text-xs text-danger">{error}</div>}
            <Button type="submit" size="lg" className="w-full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
          </form>
        </div>
      </div>
    </div>
  );
}

const money = (n?: number | null) =>
  n == null ? "—" : new Intl.NumberFormat(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 2 }).format(n);

function formatStage(key: string) {
  return key
    .replace(/_/g, " ")
    .split(" ")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase())
    .join(" ");
}

function periodLabel(period: { start: string | null; end: string | null } | null | undefined) {
  if (!period || (!period.start && !period.end)) return "All time";
  const fmt = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
  return period.start && period.end ? `${fmt(period.start)} – ${fmt(period.end)}` : fmt(period.start || period.end);
}

function AttentionRow({
  icon: Icon, title, detail, state, count, href, onRetry, zeroLabel,
}: {
  icon: LucideIcon;
  title: string;
  detail: string;
  state: "loading" | "ready" | "error";
  count?: number;
  href?: string;
  onRetry?: () => void;
  zeroLabel?: string;
}) {
  if (state === "loading") {
    return (
      <div className="flex items-center gap-3 px-4 py-3" aria-busy="true">
        <div className="h-8 w-8 animate-pulse rounded-full bg-surface-muted" />
        <div className="flex-1 space-y-1.5">
          <div className="h-3 w-36 animate-pulse rounded bg-surface-muted" />
          <div className="h-3 w-56 animate-pulse rounded bg-surface-muted" />
        </div>
      </div>
    );
  }

  if (state === "error") {
    return (
      <div className="flex items-center gap-3 px-4 py-3">
        <div className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-danger-soft text-danger">
          <Icon className="h-4 w-4" aria-hidden="true" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-medium text-text">{title} unavailable</div>
          <div className="text-xs text-text-muted">{detail}</div>
        </div>
        {onRetry && (
          <Button size="sm" variant="secondary" onClick={onRetry}>Retry</Button>
        )}
      </div>
    );
  }

  const hasCount = count != null && count > 0;
  return (
    <div className="flex items-center gap-3 px-4 py-3">
      <div className={`grid h-8 w-8 shrink-0 place-items-center rounded-full ${hasCount ? "bg-warning-soft text-warning" : "bg-surface-muted text-text-muted"}`}>
        <Icon className="h-4 w-4" aria-hidden="true" />
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-baseline gap-x-2">
          <span className="text-sm font-medium text-text">{title}</span>
          {hasCount && <span className="text-xs font-semibold tabular-nums text-text">{count}</span>}
        </div>
        <div className="text-xs text-text-muted">{hasCount ? detail : zeroLabel ?? detail}</div>
      </div>
      {href ? (
        <Link to={href} className="shrink-0 rounded-md p-1 hover:bg-surface-sunken" aria-label={hasCount ? `View ${title}: ${count}` : `View ${title}`}>
          <ChevronRight className="h-4 w-4 text-text-subtle" aria-hidden="true" />
        </Link>
      ) : hasCount ? null : (
        <AlertTriangle className="h-4 w-4 shrink-0 text-warning" aria-hidden="true" />
      )}
    </div>
  );
}

export function Overview() {
  const s = useOverviewSummary();
  const navigate = useNavigate();

  const projectsLoading = s.projectsQuery.isLoading;
  const projectsError = s.projectsQuery.isError;
  const costsLoading = s.costsQuery.isLoading;
  const costsError = s.costsQuery.isError;
  const queueLoading = s.queueQuery.isLoading;
  const queueError = s.queueQuery.isError;
  const jobsLoading = s.jobsQuery.isLoading;
  const jobsError = s.jobsQuery.isError;
  const auditLoading = s.auditQuery.isLoading;
  const auditError = s.auditQuery.isError;

  const reviewCount = queueError ? s.pendingReview : s.queueTotal;
  const reviewUnavailable = queueError && projectsError;
  const failedCount = s.failedJobs + s.failedJobRuns;
  const failedUnavailable = jobsError && projectsError;
  const alertCount = s.alerts.length;
  const allClear = !projectsLoading && !projectsError && !costsLoading && !costsError && !queueLoading && !queueError && !jobsLoading && !jobsError
    && reviewCount === 0 && failedCount === 0 && alertCount === 0;

  const stageRows = (s.costs?.by_stage ?? []).map((r) => ({
    label: formatStage(r.key || r.stage || "Stage"),
    value: r.actual_usd || r.estimated_usd || 0,
  }));
  const stageTotal = stageRows.reduce((sum, r) => sum + r.value, 0);
  const hasStageData = stageRows.length > 0 && stageTotal > 0;
  const costEvents = s.costs ? (s.costs.totals.event_count ?? 0) > 0 || s.costs.totals.total_estimated_usd > 0 || s.costs.totals.total_actual_usd > 0 : false;

  const perfRows = s.performance?.items ?? [];
  const anyMetric = perfRows.some((r) => (r.views ?? 0) + (r.likes ?? 0) + (r.comments ?? 0) > 0);
  const accountsReady = !s.accountsQuery.isLoading && !s.accountsQuery.isError;
  const perfReady = !s.performanceQuery.isLoading && !s.performanceQuery.isError;

  const alertDetail = alertCount > 0 ? String(s.alerts[0]?.message || "A budget threshold was reached") : "Budgets that reached a threshold or are blocked";

  return (
    <>
      <PageHeader
        eyebrow="Operations overview"
        title="Overview"
        subtitle="What needs your attention, what is in production, and what it costs."
        actions={
          <Button variant="secondary" onClick={() => s.refetch()}>
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            Refresh
          </Button>
        }
      />

      <section aria-labelledby="needs-attention" className="mb-4">
        <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="needs-attention" className="text-sm font-semibold text-text">Needs attention</h2>
          <span className="text-xs text-text-muted">
            {allClear ? "All clear" : reviewUnavailable || failedUnavailable ? "Some counts unavailable" : "Waiting on review, production or budgets"}
          </span>
        </div>
        <Panel variant="bordered" className="overflow-hidden">
          {allClear ? (
            <div className="flex items-start gap-3 px-4 py-5">
              <div className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-success-soft text-success">
                <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
              </div>
              <div className="min-w-0">
                <div className="text-sm font-medium text-text">Nothing needs your attention right now</div>
                <div className="text-xs text-text-muted">New approval requests, failed jobs and budget alerts will appear here.</div>
              </div>
            </div>
          ) : (
            <>
              <AttentionRow
                icon={CheckCircle2}
                title="Awaiting review"
                detail="Videos waiting for an approval decision"
                state={queueLoading || projectsLoading ? "loading" : reviewUnavailable ? "error" : "ready"}
                count={reviewUnavailable ? undefined : reviewCount}
                href="/approvals?status=ready"
                onRetry={() => s.queueQuery.refetch()}
                zeroLabel="Nothing waiting for review"
              />
              <AttentionRow
                icon={AlertTriangle}
                title="Failed jobs"
                detail="Workflow executions and render jobs that did not complete"
                state={jobsLoading || projectsLoading ? "loading" : failedUnavailable ? "error" : "ready"}
                count={failedUnavailable ? undefined : failedCount}
                href="/production?status=failed"
                onRetry={() => Promise.all([s.jobsQuery.refetch(), s.projectsQuery.refetch()])}
                zeroLabel="No failed jobs"
              />
              <AttentionRow
                icon={AlertTriangle}
                title="Budget alerts"
                detail={alertDetail}
                state={costsLoading ? "loading" : costsError ? "error" : "ready"}
                count={costsError ? undefined : alertCount}
                href="/analytics"
                onRetry={() => s.costsQuery.refetch()}
                zeroLabel="No unresolved budget alerts"
              />
            </>
          )}
        </Panel>
      </section>

      <section aria-labelledby="pipeline" className="mb-4">
        <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="pipeline" className="text-sm font-semibold text-text">Production pipeline</h2>
          <span className="text-xs text-text-muted">
            {projectsLoading ? "Loading counts…" : projectsError ? "Counts unavailable" : `${s.pipeline.reduce((sum, p) => sum + p.count, 0)} items in flight${s.archived ? ` · ${s.archived} archived` : ""}`}
          </span>
        </div>
        <Panel variant="bordered" className="overflow-hidden">
          {projectsLoading ? (
            <LoadingState label="Loading production pipeline" rows={3} />
          ) : projectsError ? (
            <div className="p-4">
              <ErrorState message="Could not load production counts." onRetry={() => s.projectsQuery.refetch()} />
            </div>
          ) : (
            <ol className="grid grid-cols-2 divide-y divide-border sm:grid-cols-3 lg:grid-cols-5 sm:divide-y-0 sm:divide-x">
              {s.pipeline.map((stage) => (
                <li key={stage.id}>
                  <Link
                    to={stage.href}
                    className="block h-full px-4 py-3 transition-colors hover:bg-surface-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-focus"
                  >
                    <div className="text-xs text-text-muted">{stage.label}</div>
                    <div className="mt-1 text-2xl font-semibold tabular-nums text-text">{stage.count}</div>
                    <div className="mt-0.5 text-xs text-text-subtle">content items</div>
                  </Link>
                </li>
              ))}
            </ol>
          )}
          {!projectsLoading && !projectsError && s.unmappedCount > 0 && (
            <div className="border-t border-border px-4 py-2 text-xs text-text-muted">
              {s.unmappedCount} item{s.unmappedCount === 1 ? "" : "s"} in statuses outside this pipeline.
            </div>
          )}
        </Panel>
      </section>

      <section aria-labelledby="projects-and-activity" className="mb-4 grid gap-4 lg:grid-cols-3">
        <Panel variant="bordered" className="lg:col-span-2 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
            <div>
              <h2 id="projects-and-activity" className="text-sm font-semibold text-text">Projects</h2>
              <p className="text-xs text-text-muted">Status, volume and cost per project.</p>
            </div>
            <Link to="/projects" className="rounded-md text-xs font-medium text-action hover:underline">
              All projects
            </Link>
          </div>
          {projectsLoading ? (
            <div className="p-4"><LoadingState label="Loading projects" rows={4} /></div>
          ) : projectsError ? (
            <div className="p-4"><ErrorState message="Could not load projects." onRetry={() => s.projectsQuery.refetch()} /></div>
          ) : s.projects.length === 0 ? (
            <EmptyState
              title="No projects yet"
              hint="Create a project to start production."
              action={<Button size="sm" onClick={() => navigate("/projects")}>New project</Button>}
            />
          ) : (
            <DataTable
              density="compact"
              rows={s.projects}
              rowKey={(p) => p.id}
              onRowClick={(p) => navigate(`/p/${p.id}`)}
              empty={<EmptyState title="No projects" />}
              columns={[
                {
                  key: "project", label: "Project", sortValue: (p: Project) => p.name,
                  render: (p: Project) => (
                    <div>
                      <Link to={`/p/${p.id}`} className="font-medium text-text hover:text-action">{p.name}</Link>
                      <div className="text-xs text-text-muted">{p.slug}</div>
                    </div>
                  ),
                },
                { key: "status", label: "Status", render: (p: Project) => <StatusBadge value={p.status} /> },
                { key: "items", label: "Items", sortValue: (p: Project) => p.counts?.total_content ?? 0, render: (p: Project) => <span className="tabular-nums">{p.counts?.total_content ?? 0}</span> },
                { key: "reviews", label: "Pending reviews", sortValue: (p: Project) => p.counts?.pending_approval ?? 0, render: (p: Project) => <span className="tabular-nums">{p.counts?.pending_approval ?? 0}</span> },
                {
                  key: "cost", label: "Cost", align: "right",
                  render: (p: Project) => {
                    const c = s.costByProject.get(p.id);
                    if (!c) return <span className="text-text-subtle">—</span>;
                    const actual = c.actual_usd ?? 0;
                    const estimated = c.estimated_usd ?? 0;
                    return (
                      <div className="text-right">
                        <div className="font-medium tabular-nums text-text">{actual > 0 ? money(actual) : `≈ ${money(estimated)}`}</div>
                        <div className="text-xs text-text-muted">{actual > 0 ? `est. ${money(estimated)}` : "estimate only"}</div>
                      </div>
                    );
                  },
                },
              ]}
            />
          )}
        </Panel>

        <Panel variant="bordered" className="lg:col-span-1 min-w-0">
          <div className="border-b border-border px-4 py-3">
            <h2 className="text-sm font-semibold text-text">Recent activity</h2>
            <p className="text-xs text-text-muted">Latest workspace events.</p>
          </div>
          <div className="min-h-[12rem] p-4">
            {auditLoading ? <LoadingState label="Loading activity" rows={4} /> : auditError ? <ErrorState message="Could not load activity." onRetry={() => s.auditQuery.refetch()} /> : s.audit.length === 0 ? <EmptyState title="No activity yet" hint="Events from projects, content and production will appear here." /> : (
              <div className="space-y-3">
                {s.audit.slice(0, 8).map((a: any) => {
                  const bad = /fail|error|denied/i.test(a.action || "");
                  return (
                    <div key={a.id} className="flex gap-2">
                      <span className={`mt-1 h-1.5 w-1.5 shrink-0 rounded-full ${bad ? "bg-danger-solid" : "bg-action"}`} />
                      <div className="min-w-0">
                        <div className="text-xs text-text">{String(a.action || "event").replace(/_/g, " ")}</div>
                        <div className="text-xs text-text-muted">{a.target_id ? String(a.target_id).slice(0, 12) : "Workspace"}</div>
                        <div className="text-xs text-text-subtle">{a.created_at ? new Date(a.created_at).toLocaleString() : ""}</div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </Panel>
      </section>

      <section aria-labelledby="cost-performance">
        <Panel variant="bordered" className="overflow-hidden">
          <div className="border-b border-border px-4 py-3">
            <h2 id="cost-performance" className="text-sm font-semibold text-text">Cost and performance</h2>
            <p className="text-xs text-text-muted">One ledger, one period. Performance is imported from connected accounts.</p>
          </div>
          <div className="grid lg:grid-cols-2">
            <div className="border-b border-border p-4 lg:border-b-0 lg:border-r">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-text-muted">Cost by stage</h3>
                <span className="text-xs text-text-muted">{periodLabel(s.costs?.period)}</span>
              </div>
              <div className="mt-2">
                {costsLoading ? <LoadingState label="Loading cost by stage" rows={3} /> : costsError ? <ErrorState message="Could not load cost data." onRetry={() => s.costsQuery.refetch()} /> : !s.costs ? <EmptyState title="Cost data unavailable" /> : !costEvents ? <EmptyState title="No cost events for this period" hint="Estimates appear before execution and actuals when a provider reports usage." /> : !hasStageData ? <div className="py-6 text-center text-xs text-text-muted">Stage breakdown is being computed. Totals below still reflect the ledger.</div> : (
                  <>
                    <CostChart data={stageRows} height={170} />
                    <ul className="mt-2 space-y-1">
                      {stageRows.map((r) => (
                        <li key={r.label} className="flex items-baseline justify-between gap-2 text-xs">
                          <span className="text-text-muted">{r.label}</span>
                          <span className="tabular-nums text-text">{money(r.value)}</span>
                        </li>
                      ))}
                    </ul>
                    <div className="mt-3 grid grid-cols-3 gap-2 border-t border-border pt-3 text-xs">
                      <div>
                        <div className="text-text-muted">Actual</div>
                        <div className="font-semibold tabular-nums text-text">{money(s.costs.totals.total_actual_usd)}</div>
                      </div>
                      <div>
                        <div className="text-text-muted">Estimated</div>
                        <div className="font-semibold tabular-nums text-text">{money(s.costs.totals.total_estimated_usd)}</div>
                      </div>
                      <div>
                        <div className="text-text-muted">Pending</div>
                        <div className="font-semibold tabular-nums text-text">{money(s.costs.totals.pending_usd)}</div>
                      </div>
                    </div>
                  </>
                )}
              </div>
            </div>

            <div className="p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-text-muted">Performance</h3>
              <div className="mt-2">
                {!accountsReady ? <LoadingState label="Loading social accounts" rows={3} /> : s.accountsQuery.isError ? <ErrorState message="Could not load connected accounts." onRetry={() => s.accountsQuery.refetch()} /> : s.accounts.length === 0 ? (
                  <div className="rounded-md border border-border bg-surface-muted p-4">
                    <Share2 className="h-5 w-5 text-text-muted" aria-hidden="true" />
                    <div className="mt-2 text-sm font-medium text-text">Connect a social account</div>
                    <p className="mt-0.5 text-xs text-text-muted">Performance is imported from connected accounts. Connect one to see views, likes and comments.</p>
                    <Button size="sm" className="mt-3" onClick={() => navigate("/social")}>
                      <Plus className="h-4 w-4" aria-hidden="true" />
                      Connect account
                    </Button>
                  </div>
                ) : perfReady ? (s.performanceQuery.isError ? <ErrorState message="Could not load performance." onRetry={() => s.performanceQuery.refetch()} /> : perfRows.length === 0 ? <EmptyState title="No imported performance yet" hint="Snapshots appear after a platform sync." action={<Button size="sm" variant="secondary" onClick={() => navigate("/social")}>Manage accounts</Button>} /> : !anyMetric ? <EmptyState title="No metrics recorded yet" hint="Imported snapshots are waiting for platform data." /> : (
                  <>
                    <div className="grid grid-cols-3 gap-2">
                      {[
                        ["Views", s.totals.views],
                        ["Likes", s.totals.likes],
                        ["Comments", s.totals.comments],
                      ].map(([label, value]) => (
                        <div key={String(label)} className="rounded-md border border-border bg-surface p-3">
                          <div className="text-xs text-text-muted">{label}</div>
                          <div className="mt-1 text-lg font-semibold tabular-nums text-text">{value.toLocaleString()}</div>
                        </div>
                      ))}
                    </div>
                    <p className="mt-3 text-xs text-text-muted">
                      Imported snapshots · {perfRows.length} row{perfRows.length === 1 ? "" : "s"}
                    </p>
                  </>
                )) : <LoadingState label="Loading performance" rows={3} />}
              </div>
            </div>
          </div>
        </Panel>
      </section>
    </>
  );
}

export function Projects() {
  const [items, setItems] = useState<Project[]>([]);
  const [costs, setCosts] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [show, setShow] = useState(false);
  const [form, setForm] = useState({ name: "", slug: "", description: "", category: "", language: "en", topics: "", content_pillars: "", tone_of_voice: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const navigate = useNavigate();

  const load = () => {
    setErr(null);
    let pending = 2;
    const settle = () => {
      pending -= 1;
      if (pending <= 0) setLoading(false);
    };
    api.get("/api/projects").then((d) => setItems(d.items || [])).catch((e) => setErr(errorMessage(e))).finally(settle);
    api.get("/api/costs/analytics").then(setCosts).catch(() => {}).finally(settle);
  };
  useEffect(() => { load(); }, []);

  const create = async () => {
    try {
      const d = await api.post("/api/projects", {
        name: form.name, slug: form.slug || undefined, description: form.description,
        category: form.category, language: form.language,
        topics: form.topics.split(",").map((s) => s.trim()).filter(Boolean),
        content_pillars: form.content_pillars.split(",").map((s) => s.trim()).filter(Boolean),
        tone_of_voice: form.tone_of_voice,
      });
      setMsg(`Created ${d.name}`); setShow(false); load();
    } catch (e) { setMsg(errorMessage(e)); }
  };

  const duplicate = async (p: Project) => {
    try { const d = await api.post(`/api/projects/${p.id}/duplicate`, {}); setMsg(`Duplicated as ${d.name}`); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const archive = async (p: Project) => {
    if (!window.confirm(`Archive "${p.name}"?`)) return;
    try { await api.post(`/api/projects/${p.id}/archive`, {}); setMsg("Archived"); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const remove = async (p: Project) => {
    if (!window.confirm(`Permanently delete "${p.name}"? This cannot be undone.`)) return;
    const name = window.prompt("Type the project name to confirm permanent deletion:");
    if (name !== p.name) { setMsg("Deletion cancelled (name mismatch)."); return; }
    try { await api.post(`/api/projects/${p.id}/delete`, { confirmation: name }); setMsg("Deleted"); load(); }
    catch (e) { setMsg(errorMessage(e)); }
  };

  const byProject = new Map(((costs?.by_project || []) as any[]).map((r: any) => [r.project, r]));
  const totalContent = items.reduce((a, p) => a + (p.counts?.total_content || 0), 0);
  const review = items.reduce((a, p) => a + (p.counts?.pending_approval || 0), 0);
  const published = items.reduce((a, p) => a + (p.counts?.published || 0), 0);

  return (
    <>
      <PageHeader eyebrow="Projects" title="Projects" subtitle="Independent channels with their own prompts, workflows, accounts, budgets and cost history."
        actions={<Button onClick={() => setShow(true)}>New project</Button>} />
      {msg && <div className="mb-3 rounded-md border border-border bg-action-soft px-3 py-2 text-sm text-action">{msg}</div>}
      {err && <ErrorState message={err} onRetry={load} />}

      <div className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Projects" value={loading ? "—" : items.length} />
        <StatCard label="Content" value={loading ? "—" : totalContent} />
        <StatCard label="Awaiting review" value={loading ? "—" : review} tone={!loading && review ? "warn" : "default"} />
        <StatCard label="Published" value={loading ? "—" : published} tone="good" />
      </div>

      <Panel variant="bordered" className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
          <CardTitle>All projects</CardTitle>
          <span className="text-xs text-text-muted">Cost is actual spend plus labelled estimates from the append-only ledger.</span>
        </div>
        <div className="overflow-x-auto">
          {loading ? (
            <div className="p-4"><LoadingState label="Loading projects" rows={4} /></div>
          ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border bg-surface-muted text-left text-xs font-medium uppercase tracking-wide text-text-muted">
                <th className="px-4 py-2">Project</th><th className="px-4 py-2">Status</th><th className="px-4 py-2 text-right">Content</th>
                <th className="px-4 py-2 text-right">Review</th><th className="px-4 py-2 text-right">Published</th>
                <th className="px-4 py-2 text-right">Actual</th><th className="px-4 py-2 text-right">Estimated</th><th className="px-4 py-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 && (
                <tr>
                  <td colSpan={8} className="p-4">
                    <EmptyState title="No projects" hint="Create your first project to begin." />
                  </td>
                </tr>
              )}
              {items.map((p) => {
                const c = byProject.get(p.name) || {};
                return (
                  <tr key={p.id} className="border-b border-border last:border-0 hover:bg-surface-muted">
                    <td className="px-4 py-2.5">
                      <Link to={`/p/${p.id}`} className="font-medium text-text hover:text-action">{p.name}</Link>
                      <div className="text-xs text-text-muted">{p.slug}</div>
                    </td>
                    <td className="px-4 py-2.5"><StatusBadge value={p.status} /></td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{p.counts?.total_content ?? 0}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{p.counts?.pending_approval ?? 0}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{p.counts?.published ?? 0}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{money(c.actual_usd)}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-text-muted">{money(c.estimated_usd)}</td>
                    <td className="px-4 py-2.5">
                      <div className="flex justify-end gap-1">
                        <Button size="sm" variant="secondary" onClick={() => duplicate(p)}>Duplicate</Button>
                        <Button size="sm" variant="ghost" onClick={() => archive(p)}>Archive</Button>
                        <Button size="sm" variant="danger" onClick={() => remove(p)}>Delete</Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          )}
        </div>
      </Panel>

      {show && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-overlay p-4" onClick={() => setShow(false)}>
          <div className="w-full max-w-lg rounded-lg bg-surface p-5 shadow-lg" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
            <div className="text-base font-semibold text-text">Create project</div>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <Field label="Name"><TextInput value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
              <Field label="Slug (auto if empty)"><TextInput value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} /></Field>
              <Field label="Category"><TextInput value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} /></Field>
              <Field label="Language"><TextInput value={form.language} onChange={(e) => setForm({ ...form, language: e.target.value })} /></Field>
              <Field label="Description" className="sm:col-span-2"><Textarea rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
              <Field label="Topics (comma separated)" className="sm:col-span-2"><TextInput value={form.topics} onChange={(e) => setForm({ ...form, topics: e.target.value })} /></Field>
              <Field label="Content pillars (comma separated)" className="sm:col-span-2"><TextInput value={form.content_pillars} onChange={(e) => setForm({ ...form, content_pillars: e.target.value })} /></Field>
              <Field label="Tone of voice" className="sm:col-span-2"><TextInput value={form.tone_of_voice} onChange={(e) => setForm({ ...form, tone_of_voice: e.target.value })} /></Field>
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setShow(false)}>Cancel</Button>
              <Button onClick={create}>Create project</Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
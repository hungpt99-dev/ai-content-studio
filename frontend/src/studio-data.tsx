import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

/* ------------------------------------------------------------------ */
/* Shared data: one source of truth for the shell header and Overview. */
/* ------------------------------------------------------------------ */

export type ProjectCounts = {
  total_content: number;
  statuses: Record<string, number>;
  pending_approval: number;
  published: number;
  failed_executions: number;
  running_executions: number;
};

export type Project = {
  id: string;
  name: string;
  slug: string;
  status: string;
  category?: string;
  language?: string;
  role?: string;
  counts?: ProjectCounts;
};

export type CostRow = {
  project?: string;
  project_id?: string;
  estimated_usd: number;
  actual_usd: number;
  event_count: number;
};

export type StageCostRow = {
  key: string;
  stage?: string;
  estimated_usd: number;
  actual_usd: number;
  event_count: number;
};

export type CostAnalytics = {
  period: { start: string | null; end: string | null } | null;
  totals: {
    estimated_usd: number;
    actual_usd: number;
    pending_usd: number;
    failed_usd: number;
    refunded_usd: number;
    total_estimated_usd: number;
    total_actual_usd: number;
    event_count: number;
  };
  cost_status?: string;
  by_project: CostRow[];
  by_stage?: StageCostRow[];
  unresolved_budget_alerts: { id: string; level: string; message: string; created_at: string }[];
};

export type ReviewItem = {
  id: string;
  content_id: string;
  content_title?: string;
  project_id: string;
  project_name?: string;
  version: number;
  status: string;
  playback_url?: string;
  stream_url?: string;
  qc_status?: string | null;
  estimated_usd?: number | null;
  actual_usd?: number | null;
  cost_status?: string | null;
};

export type RenderJob = {
  id: string;
  content_id: string;
  status: string;
  qc_status?: string | null;
  created_at?: string;
};

export type SocialAccount = {
  id: string;
  platform: string;
  account_label: string;
  status: string;
  is_active: boolean;
  handle?: string | null;
};

export type PerformanceRow = {
  id: string;
  project_id: string;
  content_id: string | null;
  platform: string;
  metric_date: string;
  views: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
};

const throwOnError = (error: Error) => {
  throw error;
};

export function useProjects() {
  return useQuery({
    queryKey: ["studio", "projects"],
    queryFn: async () => (await api.get("/api/projects")).items ?? [],
  });
}

export function useCosts() {
  return useQuery({
    queryKey: ["studio", "costs"],
    queryFn: async () => (await api.get("/api/costs/analytics")) as CostAnalytics,
  });
}

export function usePerformance() {
  return useQuery({
    queryKey: ["studio", "performance"],
    queryFn: async () => (await api.get("/api/system/analytics")) as { items: PerformanceRow[]; total: number },
  });
}

export function useReviewQueue() {
  return useQuery({
    queryKey: ["studio", "review-queue"],
    queryFn: async () => (await api.get("/api/review/queue")) as { items: ReviewItem[]; total: number },
  });
}

export function useRenderJobs() {
  return useQuery({
    queryKey: ["studio", "render-jobs"],
    queryFn: async () => {
      const data = await api.get("/api/render-jobs?limit=200");
      return (Array.isArray(data) ? data : (data as any).items ?? []) as RenderJob[];
    },
  });
}

export function useSocialAccounts() {
  return useQuery({
    queryKey: ["studio", "social-accounts"],
    queryFn: async () => {
      const data = await api.get("/api/social/accounts");
      return ((data as any).items ?? data) as SocialAccount[];
    },
  });
}

export function useAudit() {
  return useQuery({
    queryKey: ["studio", "audit"],
    queryFn: async () => (await api.get("/api/system/audit")).items ?? [],
  });
}

export type PipelineStage = {
  id: "draft" | "generating" | "review" | "approved" | "published";
  label: string;
  statuses: string[];
  count: number;
  href: string;
};

const PIPELINE: Omit<PipelineStage, "count">[] = [
  { id: "draft", label: "Draft", statuses: ["IDEA_CREATED", "SCRIPT_EDITED", "SCRIPTING"], href: "/content" },
  { id: "generating", label: "Generating", statuses: ["RENDERING"], href: "/content?status=RENDERING" },
  { id: "review", label: "Review", statuses: ["READY_FOR_REVIEW", "REVIEW_PENDING", "REVISION_REQUIRED"], href: "/content?status=READY_FOR_REVIEW" },
  { id: "approved", label: "Approved", statuses: ["APPROVED"], href: "/content?status=APPROVED" },
  { id: "published", label: "Published", statuses: ["PUBLISHED"], href: "/content?status=PUBLISHED" },
];

const ARCHIVED = "ARCHIVED";

export function useOverviewSummary() {
  const projects = useProjects();
  const costs = useCosts();
  const performance = usePerformance();
  const queue = useReviewQueue();
  const jobs = useRenderJobs();
  const accounts = useSocialAccounts();
  const audit = useAudit();

  const projectList: Project[] = projects.data ?? [];
  const statuses = useMemo(() => {
    const acc: Record<string, number> = {};
    for (const p of projectList) {
      for (const [status, count] of Object.entries(p.counts?.statuses ?? {})) acc[status] = (acc[status] ?? 0) + count;
    }
    return acc;
  }, [projectList]);

  const pipeline = useMemo<PipelineStage[]>(
    () =>
      PIPELINE.map((stage) => ({
        ...stage,
        count: stage.statuses.reduce((sum, status) => sum + (statuses[status] ?? 0), 0),
      })),
    [statuses],
  );

  const archived = statuses[ARCHIVED] ?? 0;
  const unmapped = Object.entries(statuses).filter(([s]) => !PIPELINE.some((stage) => stage.statuses.includes(s)) && s !== ARCHIVED);
  const unmappedCount = unmapped.reduce((sum, [, count]) => sum + count, 0);

  const pendingReview = projectList.reduce((sum, p) => sum + (p.counts?.pending_approval ?? 0), 0);
  const failedJobs = projectList.reduce((sum, p) => sum + (p.counts?.failed_executions ?? 0), 0);
  const published = projectList.reduce((sum, p) => sum + (p.counts?.published ?? 0), 0);
  const totalContent = projectList.reduce((sum, p) => sum + (p.counts?.total_content ?? 0), 0);
  const runningJobs = (jobs.data ?? []).filter((j) => ["queued", "running", "processing"].includes(j.status.toLowerCase())).length;
  const failedJobRuns = (jobs.data ?? []).filter((j) => ["failed", "canceled", "cancelled"].includes(j.status.toLowerCase())).length;
  const queueTotal = queue.data?.total ?? queue.data?.items.length ?? 0;
  const alerts = costs.data?.unresolved_budget_alerts ?? [];
  const accountsList = accounts.data ?? [];
  const connectedAccounts = accountsList.filter((a) => a.status !== "revoked" && a.is_active !== false);

  const costByProject = useMemo(() => {
    const map = new Map<string, CostRow>();
    for (const row of costs.data?.by_project ?? []) map.set(row.project_id ?? row.project, row);
    return map;
  }, [costs.data]);

  const performanceRows = performance.data?.items ?? [];
  const totals = performanceRows.reduce(
    (acc, r) => {
      acc.views += r.views ?? 0;
      acc.likes += r.likes ?? 0;
      acc.comments += r.comments ?? 0;
      return acc;
    },
    { views: 0, likes: 0, comments: 0 },
  );

  const queries = [projects, costs, performance, queue, jobs, accounts, audit];
  const isLoading = queries.some((q) => q.isLoading);
  const isError = queries.some((q) => q.isError);
  const firstError = queries.find((q) => q.isError)?.error;

  return {
    projects: projectList,
    projectsQuery: projects,
    projectsError: projects.error,
    costs: costs.data ?? null,
    costsQuery: costs,
    costsError: costs.error,
    performance: performance.data ?? null,
    performanceQuery: performance,
    performanceError: performance.error,
    queue: queue.data ?? null,
    queueQuery: queue,
    queueError: queue.error,
    jobs: jobs.data ?? [],
    jobsQuery: jobs,
    jobsError: jobs.error,
    accounts: accountsList,
    accountsQuery: accounts,
    accountsError: accounts.error,
    audit: audit.data ?? [],
    auditQuery: audit,
    auditError: audit.error,
    statuses,
    pipeline,
    archived,
    unmappedCount,
    pendingReview,
    failedJobs,
    published,
    totalContent,
    runningJobs,
    failedJobRuns,
    queueTotal,
    alerts,
    connectedAccounts,
    costByProject,
    totals,
    isLoading,
    isError,
    firstError,
    refetch: () => Promise.all(queries.map((q) => q.refetch())),
  };
}

/* ------------------------------------------------------------------ */
/* Theme                                                               */
/* ------------------------------------------------------------------ */

export type Theme = "light" | "dark";

type ThemeValue = { theme: Theme; setTheme: (t: Theme) => void; toggleTheme: () => void };
const ThemeContext = createContext<ThemeValue | null>(null);

const THEME_KEY = "studio_theme";

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      const saved = localStorage.getItem(THEME_KEY);
      if (saved === "light" || saved === "dark") return saved;
    } catch {
      /* ignore */
    }
    return "light";
  });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch {
      /* ignore */
    }
  }, [theme]);

  const value = useMemo<ThemeValue>(
    () => ({ theme, setTheme, toggleTheme: () => setTheme((t) => (t === "dark" ? "light" : "dark")) }),
    [theme],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside ThemeProvider");
  return ctx;
}
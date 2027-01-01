import { useEffect, useState } from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import { Layout, Login, Overview, Projects } from "./shell";
import { ContentIndex, ContentDetail } from "./content";
import { ApprovalCenter, VideoReview, ProductionQueue } from "./review";
import { MediaLibrary, WorkflowStudio, PromptStudio, TemplatesPage, SocialAccounts, Analytics, Settings } from "./libs";
import { ProjectWorkspace } from "./project_pages";
import { TestStudio } from "./test-studio";
import { HistoryDetail } from "./history-detail";
import { RunsList, RunDetail } from "./runs";
import { Spinner } from "./ui";

function Authed() {
  const { user, loading } = useAuth();
  const [path, setPath] = useState(window.location.pathname);

  useEffect(() => {
    const onPop = () => setPath(window.location.pathname);
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  if (loading) return <div className="grid min-h-screen place-items-center bg-surface-inverse text-text-muted"><Spinner label="Loading workspace…" /></div>;
  if (!user) return <Login />;

  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/projects" element={<Projects />} />
        <Route path="/content" element={<ContentIndex />} />
        <Route path="/content/:id" element={<ContentDetail />} />
        <Route path="/production" element={<ProductionQueue />} />
        <Route path="/runs" element={<RunsList />} />
        <Route path="/runs/:runId" element={<RunDetail />} />
        <Route path="/approvals" element={<ApprovalCenter />} />
        <Route path="/approvals/:videoId" element={<VideoReview />} />
        <Route path="/test-studio/history/:runId" element={<HistoryDetail />} />
        <Route path="/test-studio" element={<TestStudio />} />
        <Route path="/media" element={<MediaLibrary />} />
        <Route path="/workflows" element={<WorkflowStudio />} />
        <Route path="/prompts" element={<PromptStudio />} />
        <Route path="/templates" element={<TemplatesPage />} />
        <Route path="/social" element={<SocialAccounts />} />
        <Route path="/analytics" element={<Analytics />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/p/:projectId" element={<ProjectWorkspace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Authed />
      </AuthProvider>
    </BrowserRouter>
  );
}

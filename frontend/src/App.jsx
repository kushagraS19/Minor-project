import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AppLayout } from './components/layout/AppLayout';
import { LandingPage } from './pages/LandingPage';
import {
  AnalysisPage,
  DelaysPage,
  EvidencePage,
  OverviewPage,
  ProgressPage,
  ProjectsPage,
  ReportsPage,
} from './pages/WorkspacePages';

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/app" element={<AppLayout />}>
          <Route index element={<OverviewPage />} />
          <Route path="projects" element={<ProjectsPage />} />
          <Route path="evidence" element={<EvidencePage />} />
          <Route path="analysis" element={<AnalysisPage />} />
          <Route path="progress" element={<ProgressPage />} />
          <Route path="delays" element={<DelaysPage />} />
          <Route path="reports" element={<ReportsPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;

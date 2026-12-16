import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AdminLayout } from './components/admin/AdminLayout';
import { RoleRouteGuard } from './components/auth/RoleRouteGuard';
import { AppLayout } from './components/layout/AppLayout';
import { AuthProvider } from './context/AuthContext';
import { LandingPage } from './pages/LandingPage';
import {
  AdminActivityLogsPage,
  AdminAnalysesPage,
  AdminEvidencePage,
  AdminOverviewPage,
  AdminProgressDelaysPage,
  AdminProjectsPage,
  AdminSchedulesPage,
  AdminSettingsPage,
  AdminUsersPage,
} from './pages/AdminPages';
import { ForgotPasswordPage } from './pages/auth/ForgotPasswordPage';
import { LoginPage } from './pages/auth/LoginPage';
import { RegisterPage } from './pages/auth/RegisterPage';
import {
  AnalysisPage,
  AssistantPage,
  DelaysPage,
  EvidencePage,
  OverviewPage,
  ProgressPage,
  ProjectDetailPage,
  ProjectsPage,
  ReportsPage,
  SchedulePage,
} from './pages/WorkspacePages';

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route
            path="/admin"
            element={
              <RoleRouteGuard allowedRoles={['super_admin']}>
                <AdminLayout />
              </RoleRouteGuard>
            }
          >
            <Route index element={<AdminOverviewPage />} />
            <Route path="users" element={<AdminUsersPage />} />
            <Route path="projects" element={<AdminProjectsPage />} />
            <Route path="schedules" element={<AdminSchedulesPage />} />
            <Route path="evidence" element={<AdminEvidencePage />} />
            <Route path="analyses" element={<AdminAnalysesPage />} />
            <Route path="progress-delays" element={<AdminProgressDelaysPage />} />
            <Route path="activity-logs" element={<AdminActivityLogsPage />} />
            <Route path="settings" element={<AdminSettingsPage />} />
          </Route>
          <Route
            path="/app"
            element={
              <RoleRouteGuard allowedRoles={['project_manager', 'site_engineer']}>
                <AppLayout />
              </RoleRouteGuard>
            }
          >
          <Route
            index
            element={
              <RoleRouteGuard allowedRoles={['project_manager']} redirectTo="/app/projects">
                <OverviewPage />
              </RoleRouteGuard>
            }
          />
          <Route path="projects" element={<ProjectsPage />} />
          <Route path="projects/:projectId" element={<ProjectDetailPage />} />
          <Route
            path="schedule"
            element={
              <RoleRouteGuard allowedRoles={['project_manager']} redirectTo="/app/projects">
                <SchedulePage />
              </RoleRouteGuard>
            }
          />
          <Route path="evidence" element={<EvidencePage />} />
          <Route
            path="analysis"
            element={
              <RoleRouteGuard allowedRoles={['project_manager']} redirectTo="/app/projects">
                <AnalysisPage />
              </RoleRouteGuard>
            }
          />
          <Route
            path="progress"
            element={
              <RoleRouteGuard allowedRoles={['project_manager']} redirectTo="/app/projects">
                <ProgressPage />
              </RoleRouteGuard>
            }
          />
          <Route
            path="delays"
            element={
              <RoleRouteGuard allowedRoles={['project_manager']} redirectTo="/app/projects">
                <DelaysPage />
              </RoleRouteGuard>
            }
          />
          <Route
            path="reports"
            element={
              <RoleRouteGuard allowedRoles={['project_manager']} redirectTo="/app/projects">
                <ReportsPage />
              </RoleRouteGuard>
            }
          />
          <Route
            path="assistant"
            element={
              <RoleRouteGuard allowedRoles={['project_manager']} redirectTo="/app/projects">
                <AssistantPage />
              </RoleRouteGuard>
            }
          />
        </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;

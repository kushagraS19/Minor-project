import { AnalysisWorkspace } from '../components/analysis/AnalysisWorkspace';
import { ProjectManagerDashboard } from '../components/dashboard/ProjectManagerDashboard';
import { DelaysWorkspace } from '../components/delays/DelaysWorkspace';
import { SiteEngineerWorkspace } from '../components/engineer/SiteEngineerWorkspace';
import { EvidenceWorkspace } from '../components/evidence/EvidenceWorkspace';
import { ProgressWorkspace } from '../components/progress/ProgressWorkspace';
import { ProjectDetailWorkspace } from '../components/projects/ProjectDetailWorkspace';
import { ProjectsWorkspace } from '../components/projects/ProjectsWorkspace';
import { ReportsWorkspace } from '../components/reports/ReportsWorkspace';
import { useAuthSession } from '../hooks/useAuthSession';

export function OverviewPage() {
  const { user, isAuthenticated } = useAuthSession();
  if (isAuthenticated && user?.role === 'site_engineer') {
    return <SiteEngineerWorkspace />;
  }
  return <ProjectManagerDashboard />;
}

export function ProjectsPage() {
  return <ProjectsWorkspace />;
}

export function ProjectDetailPage() {
  return <ProjectDetailWorkspace />;
}

export function EvidencePage() {
  return <EvidenceWorkspace />;
}

export function AnalysisPage() {
  return <AnalysisWorkspace />;
}

export function ProgressPage() {
  return <ProgressWorkspace />;
}

export function DelaysPage() {
  return <DelaysWorkspace />;
}

export function ReportsPage() {
  return <ReportsWorkspace />;
}

import { AnalysisWorkspace } from '../components/analysis/AnalysisWorkspace';
import { ProjectManagerDashboard } from '../components/dashboard/ProjectManagerDashboard';
import { DelaysWorkspace } from '../components/delays/DelaysWorkspace';
import { SiteEngineerWorkspace } from '../components/engineer/SiteEngineerWorkspace';
import { EvidenceWorkspace } from '../components/evidence/EvidenceWorkspace';
import { ProgressWorkspace } from '../components/progress/ProgressWorkspace';
import { ProjectDetailWorkspace } from '../components/projects/ProjectDetailWorkspace';
import { ProjectsWorkspace } from '../components/projects/ProjectsWorkspace';
import { useAuthSession } from '../hooks/useAuthSession';
import { WorkspaceModuleView } from './WorkspaceModuleView';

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
  return (
    <WorkspaceModuleView
      title="Project Reports"
      subtitle="Consolidated schedule, evidence verification, progress authority, and delay audit views."
      filterPlaceholder="Search report scope..."
      columns={[
        { key: 'project', label: 'Project' },
        { key: 'scope', label: 'Report Scope' },
        { key: 'status', label: 'Availability' },
        { key: 'updated_at', label: 'Last Synced', align: 'right' },
      ]}
      emptyTitle="No generated reports"
      emptyDescription="Reporting endpoints will populate project-wide summaries once backend integration is connected."
    />
  );
}

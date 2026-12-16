import { AnalysisWorkspace } from '../components/analysis/AnalysisWorkspace';
import { AssistantWorkspace } from '../components/assistant/AssistantWorkspace';
import { ProjectManagerDashboard } from '../components/dashboard/ProjectManagerDashboard';
import { DelaysWorkspace } from '../components/delays/DelaysWorkspace';
import { EvidenceWorkspace } from '../components/evidence/EvidenceWorkspace';
import { ProgressWorkspace } from '../components/progress/ProgressWorkspace';
import { ProjectDetailWorkspace } from '../components/projects/ProjectDetailWorkspace';
import { ProjectsWorkspace } from '../components/projects/ProjectsWorkspace';
import { ReportsWorkspace } from '../components/reports/ReportsWorkspace';
import { ScheduleManagementWorkspace } from '../components/schedule/ScheduleManagementWorkspace';

export function OverviewPage() {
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

export function AssistantPage() {
  return <AssistantWorkspace />;
}

export function SchedulePage() {
  return <ScheduleManagementWorkspace />;
}

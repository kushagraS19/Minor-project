import { AnalysisWorkspace } from '../components/analysis/AnalysisWorkspace';
import { ProjectManagerDashboard } from '../components/dashboard/ProjectManagerDashboard';
import { EvidenceWorkspace } from '../components/evidence/EvidenceWorkspace';
import { ProgressWorkspace } from '../components/progress/ProgressWorkspace';
import { ProjectDetailWorkspace } from '../components/projects/ProjectDetailWorkspace';
import { ProjectsWorkspace } from '../components/projects/ProjectsWorkspace';
import { WorkspaceModuleView } from './WorkspaceModuleView';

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
  return (
    <WorkspaceModuleView
      title="Delay Analysis"
      subtitle="Rule-based schedule variance assessments and RAG-grounded diagnostic explanations."
      actionLabel="Evaluate Delays"
      filterPlaceholder="Filter by activity or delay status..."
      columns={[
        { key: 'activity', label: 'Activity' },
        { key: 'expected_vs_actual', label: 'Expected / Actual' },
        { key: 'status', label: 'Delay Status' },
        { key: 'variance_days', label: 'Variance', align: 'right' },
        { key: 'assessed_at', label: 'Assessed At', align: 'right' },
      ]}
      emptyTitle="No delay assessments loaded"
      emptyDescription="Rule-based evaluations from /delay-assessments and grounded explanations will appear here once connected."
      modalTitle="Evaluate Project Delays (Preview)"
      modalFields={[
        { name: 'project', label: 'Project', type: 'select', placeholder: 'Select project' },
        { name: 'evaluation_date', label: 'Evaluation Date', type: 'date' },
      ]}
    />
  );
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
